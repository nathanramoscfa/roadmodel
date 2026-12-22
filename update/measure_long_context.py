"""One-off, opt-in long-input checks. See docs/long-context.md for the protocol."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import random
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import extract_openrouter_models as orm
import requests
from measure_effort_tokens import OR_CHAT_URL, REPO_ROOT, USER_AGENT, _keychain

VERSION = "records-v1"
DOC = REPO_ROOT / "docs" / "long-context.json"
CACHE = Path.home() / ".cache" / "roadmodel" / VERSION
TASKS = ("lookup", "trace", "latest")
SIZES = (4096, 32768)
COUNT = 8
OUTPUT = 1024
RETRY_OUTPUT = 4096
RESERVE = 6.00
MAX_USD = 6.74
WORDS = """air apple arm art baby bag ball bank bar base bear bird blue boat book box boy
bread bus car card cat chair city cloud club code cold cup day desk dog door east egg end
eye face farm fast field fire fish flag floor food foot game girl gold grass green hair hand
hat head heart hill home horse house ice key king lake land left light line list long love
man map market milk moon name night north note office old page park party pen place plant
play point rain red right river road rock room round sea seat set ship shop side sky snow
song south star stone stop story street sun table team time top town train tree wall water
west white wind work year young""".split()


@dataclass(frozen=True)
class Probe:
    task: str
    size: int
    prompt: str
    answers: tuple[str, ...]


def probe(task: str, size: int) -> Probe:
    """Keep identical UTF-8 prompts across models. Spread targets across eight depths."""
    rng = random.Random(f"{VERSION}/{task}/{size}")  # noqa: S311 - fixed test fixture
    names = [a + " " + b for a in WORDS for b in WORDS]
    rng.shuffle(names)
    n = (size - 140) // 6
    keys = names[:n]
    values = names[n : 2 * n]
    positions = [rng.randrange(i * n // COUNT, (i + 1) * n // COUNT) for i in range(COUNT)]
    rng.shuffle(positions)
    queries = [keys[i] for i in positions]
    instruction = "Return the value of each requested key."
    if task == "trace":
        instruction = "Follow exactly two links for each requested key. Return the second value."
        for j, i in enumerate(positions):
            # Link to another record in a different eighth of the input.
            pivot = (i + n // 2) % n
            while keys[pivot] in queries or pivot in positions[:j]:
                pivot = (pivot + 1) % n
            values[i] = keys[pivot]
            positions[j] = pivot
    elif task == "latest":
        instruction = (
            "Each update replaces the previous value. Return the LAST value of each requested key."
        )
        for j, i in enumerate(positions):
            for delta in (n // 3, 2 * n // 3):
                other = (i + delta) % n
                while keys[other] in queries:
                    other = (other + 1) % n
                keys[other] = queries[j]
                positions[j] = max(positions[j], other)
    elif task != "lookup":
        raise ValueError("Unknown task")
    records = "\n".join(f"{k} = {v}" for k, v in zip(keys, values, strict=True))
    prompt = (
        f"Read this ordered log of two-word keys and two-word values. {instruction}\n"
        f"{records}\nEnd of log. {instruction}\n"
        f"Keys in order: {', '.join(queries)}.\n"
        "Return only a JSON array of eight two-word strings in that order. "
        'Use "unknown" if unsure. No explanation.'
    )
    return Probe(task, size, prompt, tuple(values[i] for i in positions))


def score(content: str, answers: tuple[str, ...]) -> int:
    raw = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", content, flags=re.I)
    guesses = json.loads(raw)
    if (
        not isinstance(guesses, list)
        or len(guesses) != COUNT
        or not all(isinstance(g, str) for g in guesses)
    ):
        raise ValueError("Incomplete answer")
    return sum(" ".join(g.lower().split()) == a for g, a in zip(guesses, answers, strict=True))


@dataclass(frozen=True)
class Route:
    model: str
    effort: str | None
    prompt: float
    output: float

    def cost(self, tokens: int, output: int = OUTPUT) -> float:
        return (tokens * self.prompt + output * self.output) / 1_000_000


def routes() -> dict[str, Route]:
    selector = (REPO_ROOT / "docs/model-selector.txt").read_text()
    active = {
        m["id"]
        for m in json.loads((REPO_ROOT / "docs/catalog.json").read_text())["models"]
        if not (m.get("superseded_by") or m.get("shutdown_on"))
    }
    mapped = orm.map_entries(orm.fetch_entries(), selector, orm.load_exceptions())
    out = {}
    for mid, entry in mapped:
        model = entry["id"]
        if mid not in active or ":" in model or entry["context_length"] < 40000:
            continue
        prices = entry["pricing"]
        p, c = (round(float(prices[k]) * 1e6, 8) for k in ("prompt", "completion"))
        if not (0 < p <= 10 and 0 < c <= 50) or float(prices.get("request", 0)):
            continue
        efforts = (entry.get("reasoning") or {}).get("supported_efforts") or []
        effort = next((e for e in ("low", "none") if e in efforts), None)
        out[mid] = Route(model, effort, p, c)
    return out


def headroom(headers: dict[str, str]) -> float:
    def get(path: str) -> dict[str, Any]:
        r = requests.get(
            f"https://openrouter.ai/api/v1/{path}",
            headers=headers,
            timeout=15,
            allow_redirects=False,
        )
        r.raise_for_status()
        return dict(r.json()["data"])

    credits = get("credits")
    balance = float(credits["total_credits"]) - float(credits["total_usage"])
    limit = get("key")["limit_remaining"]
    return min(balance - RESERVE, float(limit) if limit is not None else math.inf)


def payload(route: Route, case: Probe, output: int = OUTPUT) -> dict[str, Any]:
    return {
        "model": route.model,
        "messages": [{"role": "user", "content": case.prompt}],
        "max_tokens": output,
        **({"reasoning": {"effort": route.effort}} if route.effort else {}),
        "provider": {
            "max_price": {"prompt": route.prompt, "completion": route.output, "request": 0}
        },
        "usage": {"include": True},
    }


def result(data: dict[str, Any], route: Route, case: Probe, output: int = OUTPUT) -> dict[str, Any]:
    choice = data["choices"][0]
    inputs = data["usage"]["prompt_tokens"]
    outputs = data["usage"]["completion_tokens"]
    if (
        data["model"] != route.model
        or choice["finish_reason"] != "stop"
        or type(inputs) is not int
        or not case.size * 0.8 <= inputs <= case.size * 1.5
        or type(outputs) is not int
        or not 0 < outputs <= output
    ):
        raise ValueError("Incompatible run")
    return {
        "target": case.size,
        "task": case.task,
        "tokens": inputs,
        "correct": score(choice["message"]["content"], case.answers),
    }


def save(path: Path, doc: dict[str, Any]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, sort_keys=True, indent=2, allow_nan=False) + "\n")
    tmp.replace(path)


def incomplete_reason(row: dict[str, Any]) -> str:
    if row.get("finish") == "length":
        return "length"
    if row.get("finish") == "stop":
        return "invalid"
    return "unavailable"


def run(
    todo: dict[str, Route],
    doc: dict[str, Any],
    cap: float,
    headers: dict[str, str],
    *,
    retry: bool = False,
) -> None:
    # One reservation ledger for this protocol, including interrupted or ambiguous requests.
    import fcntl  # noqa: PLC0415

    CACHE.mkdir(parents=True, exist_ok=True)
    ledger = CACHE / "usage.json"
    with (CACHE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads(ledger.read_text()) if ledger.exists() else {}
        cases = [probe(t, n) for n in SIZES for t in TASKS]
        mutex = threading.Lock()
        available = headroom(headers)
        budget = min(cap, available + sum(x["usd"] for x in state.values()))

        def measure(mid: str) -> None:
            route = todo[mid]
            rows = []
            dates: list[str] = []
            for case in cases:
                tag = f"{OUTPUT}/{mid}/{route.model}/{route.effort}/{case.size}/{case.task}"
                with mutex:
                    output = OUTPUT
                    cached = state.get(tag)
                    if cached and "result" not in cached and (retry or tag + "/retry" in state):
                        tag += "/retry"
                        cached = state.get(tag)
                        output = RETRY_OUTPUT
                    if cached is None:
                        hold = route.cost(len(case.prompt.encode()) + 512, output)
                        remaining = budget - sum(x["usd"] for x in state.values())
                        if hold > remaining or not headroom(headers) >= hold:
                            print(f"{mid}: budget exhausted, skipping", flush=True)
                            return
                        state[tag] = {"usd": hold}
                        save(ledger, state)
                if cached is None:
                    cached = request_case(headers, route, case, hold, output)
                    with mutex:
                        state[tag] = cached
                        save(ledger, state)
                if "result" not in cached:
                    with mutex:
                        reason = incomplete_reason(cached)
                        doc.setdefault("incomplete", {})[mid] = reason
                        save(DOC, doc)
                    print(mid, case.task, case.size, reason, flush=True)
                    return
                rows.append(cached["result"])
                dates.append(cached["date"])
            with mutex:
                doc.get("incomplete", {}).pop(mid, None)
                doc["models"][mid] = {
                    "model": route.model,
                    "effort": route.effort or "default",
                    "date": max(dates),
                    "runs": rows,
                }
                save(DOC, doc)
                print(mid, sum(row["correct"] for row in rows), "/", COUNT * len(rows), flush=True)

        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(measure, todo))
        print(f"Spent or reserved ${sum(x['usd'] for x in state.values()):.5f}", flush=True)


def request_case(
    headers: dict[str, str], route: Route, case: Probe, hold: float, output: int
) -> dict[str, Any]:
    row: dict[str, Any] = {"usd": hold}
    try:
        response = requests.post(
            OR_CHAT_URL,
            headers=headers,
            json=payload(route, case, output),
            timeout=130,
            allow_redirects=False,
        )
        response.raise_for_status()
        data = response.json()
        cost = float(data["usage"]["cost"])
        if not 0 < cost <= hold:
            raise RuntimeError("Check reported costs before resuming")
        row["usd"] = cost
        row["finish"] = data["choices"][0].get("finish_reason")
        row["same_model"] = data.get("model") == route.model
        row["output"] = data["usage"].get("completion_tokens")
        row["input"] = data["usage"].get("prompt_tokens")
        row["result"] = result(data, route, case, output)
        if output != OUTPUT:
            row["result"]["retry"] = True
        row["date"] = dt.datetime.now(dt.UTC).date().isoformat()
    except (requests.RequestException, ValueError, TypeError, KeyError, IndexError) as exc:
        row["error"] = type(exc).__name__
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--retry-incomplete", action="store_true")
    parser.add_argument("--max-usd", type=float)
    parser.add_argument("models", nargs="*")
    args = parser.parse_args()
    doc = json.loads(DOC.read_text()) if DOC.exists() else {"protocol": VERSION, "models": {}}
    if doc["protocol"] != VERSION:
        parser.error("Migrate the snapshot before changing protocol")
    options = routes()
    order = args.models or sorted(options, key=lambda m: -options[m].prompt)
    todo = {m: options[m] for m in order if m in options and m not in doc["models"]}
    estimate = sum(route.cost(size) * len(TASKS) for route in todo.values() for size in SIZES)
    print(f"{len(todo)} missing, approx. ${estimate:.3f}", flush=True)
    for mid, route in todo.items():
        print(f"  {mid} ({route.model})")
    if not args.execute:
        return
    if not args.max_usd or not 0 < args.max_usd <= MAX_USD:
        parser.error(f"Specify --max-usd up to {MAX_USD} for the cumulative run")
    key = _keychain("OPENROUTER_API_KEY")
    if not key:
        parser.error("OpenRouter key unavailable")
    run(
        todo,
        doc,
        args.max_usd,
        {"Authorization": f"Bearer {key}", "User-Agent": USER_AGENT},
        retry=args.retry_incomplete,
    )


if __name__ == "__main__":
    main()
