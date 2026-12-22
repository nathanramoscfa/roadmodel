"""Opt-in long-input and visual reading checks. See docs/long-context.md for the protocol."""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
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
VISION_DOC = REPO_ROOT / "docs" / "vision.json"
VISION_VERSION = "visual-sheet-v1"
IMAGE_PRICE_LIMIT = 0.005
IMAGE_TOKENS = 4096
CACHE = Path.home() / ".cache" / "roadmodel" / VERSION
TASKS = ("lookup", "trace", "latest")
SIZES = (4096, 32768)
COUNT = 8
OUTPUT = 1024
RETRY_OUTPUT = 4096
RECOVERY_OUTPUT = 12288
# Leave room for the account's automatic refill below $5. A refill never
# increases the cumulative grant or the opening ceiling for a running job.
RESERVE = 4.00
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
    image: bytes | None = None
    form: int = 0


def visual_sheet() -> Probe:
    image = (REPO_ROOT / "web/public/vision-sheet.png").read_bytes()
    if (
        hashlib.sha256(image).hexdigest()
        != "bdd542fe85152c142e0910dac52bd588e0e35466fe21035603214d9614451754"
    ):
        raise ValueError("Unexpected stimulus. Update the answer key and test version together.")
    return Probe(
        VISION_VERSION,
        0,
        "Read the three panels in this image. Return a single flat JSON array of 24 integers "
        "in the following order. No labels, nested arrays or explanation. Use -1 for unknowns. "
        "First, the eight bar heights, in order A through H. "
        "Next, the eight table values at D2, A4, C1, B3, C4, A2, B1, D3, in that order. "
        "Finally, for the Shape board ONLY, give eight counts in order: "
        "circles, upright squares, triangles, diamonds (rotated squares), "
        "red shapes, green shapes, blue shapes, orange shapes. Count each shape once by type and once by color.",
        (
            "7",
            "3",
            "8",
            "5",
            "2",
            "9",
            "4",
            "6",
            "72",
            "23",
            "44",
            "32",
            "28",
            "59",
            "97",
            "49",
            "5",
            "5",
            "7",
            "7",
            "7",
            "6",
            "7",
            "4",
        ),
        image,
    )


def visual_hits(content: str, answers: tuple[str, ...]) -> list[bool]:
    decoder = json.JSONDecoder()
    if "[" not in content:
        raise ValueError("Missing visual answers")
    guesses, end = decoder.raw_decode(content[content.index("[") :])
    if "[" in content[content.index("[") + end :] or not isinstance(guesses, list):
        raise ValueError("Ambiguous visual answers")
    if (
        len(answers) == 24
        and len(guesses) == 3
        and all(isinstance(part, list) and len(part) == 8 for part in guesses)
    ):
        guesses = [a for group in guesses for a in group]
    if len(guesses) != len(answers) or not all(type(g) in (int, str) for g in guesses):
        raise ValueError("Incomplete visual answers")
    return [str(g).strip() == a for g, a in zip(guesses, answers, strict=True)]


def vision_scores(content: str, answers: tuple[str, ...]) -> dict[str, int]:
    hits = visual_hits(content, answers)
    return {"bars": sum(hits[:8]), "table": sum(hits[8:16]), "shapes": sum(hits[16:])}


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


def text_hits(content: str, answers: tuple[str, ...]) -> list[bool]:
    # Some providers wrap the array in prose or a Markdown fence. Only one
    # unambiguous array of eight ordered strings is a scorable result.
    if content.count("[") == content.count("]") == 1:
        guesses = json.loads(content[content.index("[") : content.index("]") + 1])
    else:
        # Also accept eight explicitly numbered items, in order, with no prose.
        numbered = re.fullmatch(
            r"\s*"
            + r"\s+".join(rf"{i}[.)]\s+([a-zA-Z]+(?: [a-zA-Z]+)?)" for i in range(1, COUNT + 1))
            + r"\s*",
            content,
        )
        if not numbered:
            raise ValueError("Expected one set of ordered answers")
        guesses = list(numbered.groups())
    if (
        not isinstance(guesses, list)
        or len(guesses) != COUNT
        or not all(isinstance(g, str) for g in guesses)
    ):
        raise ValueError("Incomplete answer")
    return [" ".join(g.lower().split()) == a for g, a in zip(guesses, answers, strict=True)]


def score(content: str, answers: tuple[str, ...]) -> int:
    return sum(text_hits(content, answers))


@dataclass(frozen=True)
class Route:
    model: str
    effort: str | None
    prompt: float
    output: float
    image_input: bool | None = None
    minimum_output_hold: int = 0

    def cost(self, tokens: int, output: int = OUTPUT) -> float:
        return (
            tokens * self.prompt + max(output, self.minimum_output_hold) * self.output
        ) / 1_000_000


def current_ids() -> set[str]:
    return {
        m["id"]
        for m in json.loads((REPO_ROOT / "docs/catalog.json").read_text())["models"]
        if not (m.get("superseded_by") or m.get("shutdown_on"))
    }


def routes() -> dict[str, Route]:
    selector = (REPO_ROOT / "docs/model-selector.txt").read_text()
    active = current_ids()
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
        # The Large 4 endpoint returned HTTP 400 for the advertised "none"
        # setting. Use its native default and disclose that setting on the card.
        if mid == "mistral-large-4" and effort == "none":
            effort = None
        inputs = (entry.get("architecture") or {}).get("input_modalities")
        # Grok has reported more billed output tokens than requested. Keep
        # the request and scoring limits, but reserve its entire window.
        hold = int(entry["context_length"]) if model.startswith("x-ai/") else 0
        out[mid] = Route(model, effort, p, c, "image" in inputs if inputs else None, hold)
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
    content: str | list[dict[str, Any]] = case.prompt
    prices = {"prompt": route.prompt, "completion": route.output, "request": 0}
    if case.image:
        if not route.image_input:
            raise ValueError("This route cannot accept the visual test")
        prices["image"] = IMAGE_PRICE_LIMIT
        uri = "data:image/png;base64," + base64.b64encode(case.image).decode("ascii")
        content = [
            {"type": "text", "text": case.prompt},
            {"type": "image_url", "image_url": {"url": uri}},
        ]
    return {
        "model": route.model,
        "messages": [{"role": "user", "content": content}],
        "max_tokens": output,
        **({"reasoning": {"effort": route.effort}} if route.effort else {}),
        "provider": {"max_price": prices},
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
        or not (
            250 <= inputs <= IMAGE_TOKENS
            if case.image
            else case.size * 0.8 <= inputs <= case.size * 1.5
        )
        or type(outputs) is not int
        or not 0 < outputs <= output
    ):
        raise ValueError("Incompatible run")
    if case.form:
        check = visual_hits if case.image else text_hits
        hits = check(choice["message"]["content"], case.answers)
        return {
            "form": case.form,
            "task": case.task,
            "target": case.size,
            "tokens": inputs,
            "parts": [sum(hits[i : i + 4]) for i in range(0, len(hits), 4)],
            "correct": sum(hits),
        }
    if case.image:
        return vision_scores(choice["message"]["content"], case.answers)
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


def attempt(
    state: dict[str, Any],
    base: str,
    initial: int,
    *,
    retry: bool,
    recover: bool,
    extended: bool,
    automatic: bool = False,
) -> tuple[str, int, bool]:
    """Choose at most one new attempt. Always prefer a usable cached answer."""
    tags = [k for k in state if k == base or k.startswith(base + "/")]
    for tag in tags:
        if "result" in state[tag]:
            return tag, initial, False
    if not tags:
        return (base + "/extended", 32768, False) if extended else (base, initial, False)
    tag = max(tags, key=len)
    previous = state[tag]
    truncated = previous.get("finish") == "length"
    if tag.endswith("/final"):
        return tag, initial, False
    # A single model missing one form blocks promotion for the whole group.
    # Escalate only confirmed truncations and only once after recovery.
    if automatic and recover and truncated:
        if tag.endswith("/recovery"):
            return tag + "/final", 65536 if previous.get("output") == 32768 else 32768, True
        if tag.endswith("/extended"):
            return tag + "/64k", 65536, True
    if extended and truncated and tag.endswith("/extended"):
        return tag + "/64k", 65536, True
    if not tag.endswith(("/extended", "/64k")):
        if extended and truncated:
            return tag + "/extended", 32768, True
        if recover and not tag.endswith("/recovery"):
            return tag + "/recovery", RECOVERY_OUTPUT if truncated else RETRY_OUTPUT, True
        if retry and tag == base:
            return tag + "/retry", RETRY_OUTPUT, True
    return tag, initial, False


def save_partial(doc: dict[str, Any], mid: str, rows: list[dict[str, Any]], reason: str) -> None:
    """Keep the evidence for a gap out of the set used to assign grades."""
    doc.setdefault("incomplete", {})[mid] = reason
    if rows and len(rows) >= len(doc.get("partial", {}).get(mid, [])):
        doc.setdefault("partial", {})[mid] = [
            {k: r[k] for k in ("target", "tokens", "task", "correct", "form", "parts") if k in r}
            for r in rows
        ]


def run(
    todo: dict[str, Route],
    doc: dict[str, Any],
    cap: float,
    headers: dict[str, str],
    *,
    retry: bool = False,
    recover: bool = False,
    extended: bool = False,
    generated: list[Probe] | None = None,
    automatic: bool = False,
) -> None:
    # One reservation ledger for this protocol, including interrupted or ambiguous requests.
    import fcntl  # noqa: PLC0415

    CACHE.mkdir(parents=True, exist_ok=True)
    ledger = CACHE / "usage.json"
    with (CACHE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads(ledger.read_text()) if ledger.exists() else {}
        vision = bool(generated[0].image) if generated else doc.get("protocol") == VISION_VERSION
        path = VISION_DOC if vision else DOC
        cases = generated or (
            [visual_sheet()] if vision else [probe(t, n) for n in SIZES for t in TASKS]
        )

        # The progressive runner publishes the whole level after the worker pool exits.
        # Its paid responses are durable in the same write-ahead ledger as v1.
        def publish() -> None:
            if not generated:
                save(path, doc)

        mutex = threading.Lock()
        halted = threading.Event()
        available = headroom(headers)
        budget = min(cap, available + sum(x["usd"] for x in state.values()))

        def measure(mid: str) -> None:
            route = todo[mid]
            rows: list[dict[str, Any]] = []
            dates: list[str] = []
            failures = []
            for case in cases:
                tag = f"{OUTPUT}/{mid}/{route.model}/{route.effort}/{case.size}/{case.task}"
                if generated:
                    tag = f"{doc['digest']}/{case.form}/{tag}"
                with mutex:
                    if halted.is_set():
                        return
                    initial = (
                        2048
                        if vision
                        else RETRY_OUTPUT
                        if generated or mid == "mistral-large-4"
                        else OUTPUT
                    )
                    tag, output, repeated = attempt(
                        state,
                        tag,
                        initial,
                        retry=retry,
                        recover=recover,
                        extended=extended and not vision,
                        automatic=automatic,
                    )
                    if generated and not vision and repeated and output == RECOVERY_OUTPUT:
                        output = 32768
                    cached = state.get(tag)
                    if cached is None:
                        hold = (
                            route.cost(IMAGE_TOKENS, output) + IMAGE_PRICE_LIMIT
                            if case.image
                            else route.cost(len(case.prompt.encode()) + 512, output)
                        )
                        remaining = budget - sum(x["usd"] for x in state.values())
                        if hold > remaining or not headroom(headers) >= hold:
                            failures.append("budget")
                            continue
                        state[tag] = {"usd": hold}
                        save(ledger, state)
                if cached is None:
                    cached = request_case(headers, route, case, hold, output)
                    if "result" in cached and repeated:
                        cached["result"]["retry"] = True
                    with mutex:
                        state[tag] = cached
                        save(ledger, state)
                        if cached.get("error") == "CostMismatch":
                            halted.set()
                            raise RuntimeError(
                                f"{mid} cost outside reservation. Check ledger before resuming"
                            )
                if "result" not in cached:
                    failures.append(incomplete_reason(cached))
                    continue
                rows.append(cached["result"])
                dates.append(cached["date"])
            with mutex:
                if failures:
                    # A failed case does not invalidate the other independent prompts.
                    reason = next((f for f in failures if f != "budget"), "budget")
                    if reason != "budget" or len(rows) > len(doc.get("partial", {}).get(mid, [])):
                        save_partial(
                            doc,
                            mid,
                            rows,
                            doc.get("incomplete", {}).get(mid, reason)
                            if reason == "budget"
                            else reason,
                        )
                        publish()
                    print(mid, reason, f"{len(rows)}/{len(cases)} complete", flush=True)
                    return
                doc.get("incomplete", {}).pop(mid, None)
                doc.get("partial", {}).pop(mid, None)
                doc["models"][mid] = {
                    "model": route.model,
                    "effort": route.effort or "default",
                    "date": max(dates),
                    "runs": rows,
                }
                publish()
                if vision and not generated:
                    print(mid, [rows[0][key] for key in ("bars", "table", "shapes")], flush=True)
                else:
                    print(
                        mid,
                        sum(row["correct"] for row in rows),
                        "/",
                        sum(len(c.answers) for c in cases),
                        flush=True,
                    )

        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(measure, todo))
        print(f"Spent or reserved ${sum(x['usd'] for x in state.values()):.5f}", flush=True)


def request_case(
    headers: dict[str, str], route: Route, case: Probe, hold: float, output: int
) -> dict[str, Any]:
    row: dict[str, Any] = {"usd": hold}
    # A 32K/64K completion can take several minutes on slower routes.
    timeout_seconds = 600 if output >= 32768 else 130
    try:
        response = requests.post(
            OR_CHAT_URL,
            headers=headers,
            json=payload(route, case, output),
            timeout=timeout_seconds,
            allow_redirects=False,
        )
        response.raise_for_status()
        data = response.json()
        cost = float(data["usage"]["cost"])
        if not math.isfinite(cost) or not 0 < cost <= hold:
            # Save any larger actual charge before stopping the batch. An
            # untrusted cost can never release the original reservation.
            return {
                "usd": cost if math.isfinite(cost) and cost > hold else hold,
                "reserved": hold,
                "error": "CostMismatch",
            }
        row["usd"] = cost
        row["finish"] = data["choices"][0].get("finish_reason")
        row["same_model"] = data.get("model") == route.model
        row["output"] = data["usage"].get("completion_tokens")
        row["input"] = data["usage"].get("prompt_tokens")
        row["result"] = result(data, route, case, output)
        if output > (2048 if case.image else OUTPUT):
            row["result"]["output_limit"] = output
        row["date"] = dt.datetime.now(dt.UTC).date().isoformat()
    except (requests.RequestException, ValueError, TypeError, KeyError, IndexError) as exc:
        row["error"] = type(exc).__name__
        if isinstance(exc, requests.HTTPError) and exc.response is not None:
            row["status"] = exc.response.status_code
    return row


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vision", action="store_true", help="Use the 24-question visual sheet")
    parser.add_argument("--execute", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--retry-incomplete", action="store_true")
    mode.add_argument(
        "--recover",
        action="store_true",
        help="Recheck rejected responses, allowing up to 12K for truncation",
    )
    mode.add_argument(
        "--extended",
        action="store_true",
        help="Allow 32K output on log probes or 64K after truncation at 32K",
    )
    parser.add_argument("--max-usd", type=float)
    parser.add_argument("models", nargs="*")
    args = parser.parse_args()
    if args.extended and args.vision:
        parser.error("--extended is for long-context tests only")
    path, version = (VISION_DOC, VISION_VERSION) if args.vision else (DOC, VERSION)
    doc = json.loads(path.read_text()) if path.exists() else {"protocol": version, "models": {}}
    if doc["protocol"] != version:
        parser.error("Migrate the snapshot before changing protocol")
    options = routes()
    if args.vision:
        doc["text_only"] = sorted(mid for mid, r in options.items() if r.image_input is False)
        options = {mid: r for mid, r in options.items() if r.image_input}
    order = args.models or sorted(options, key=lambda m: -options[m].prompt)
    todo = {m: options[m] for m in order if m in options and m not in doc["models"]}
    print(f"{len(todo)} missing", flush=True)
    for mid, route in todo.items():
        print(f"  {mid} ({route.model}) at ${route.prompt:g} in / ${route.output:g} out per 1M")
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
        recover=args.recover,
        extended=args.extended,
    )


if __name__ == "__main__":
    main()
