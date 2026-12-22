"""Plan or run the two progressive tests. See docs/long-context.md for the promotion policy."""

from __future__ import annotations

import argparse
import json
import math
from itertools import combinations
from pathlib import Path
from typing import Any

import measure_long_context as runner
from benchmark_forms import FORMS, LEVELS, VERSION, fingerprint, forms
from measure_effort_tokens import REPO_ROOT, USER_AGENT, _keychain

DOC = REPO_ROOT / "docs/progressive.json"
APPROVAL = runner.CACHE / "progressive-budget.json"
KINDS = ("vision", "long")
MINIMUM = 10
MAX_ADDITIONAL = 10.0

Snapshot = dict[str, Any]
Scores = dict[str, tuple[int, int]]


def limit() -> float:
    """Local approval is cumulative, never replenished by a new date, model or level."""
    grant = json.loads(APPROVAL.read_text())
    start = float(grant["opening_usd"])
    amount = float(grant["additional_usd"])
    if not (math.isfinite(start) and 0 <= start <= runner.MAX_USD and 0 < amount <= MAX_ADDITIONAL):
        raise ValueError("Invalid progressive test budget")
    entries = json.loads((runner.CACHE / "usage.json").read_text())
    costs = [float(x["usd"]) for x in entries.values()]
    if any(not math.isfinite(x) or x < 0 for x in costs) or math.fsum(costs) < start:
        raise ValueError("Restore the original measurement ledger before resuming")
    return start + amount


def baseline(kind: str, doc: Snapshot, current: set[str]) -> Scores:
    scores = {}
    for mid in current.intersection(doc["models"]):
        runs = doc["models"][mid]["runs"]
        if kind == "vision":
            scores[mid] = (sum(runs[0][k] for k in ("bars", "table", "shapes")), 24)
        else:
            scores[mid] = (sum(row["correct"] for row in runs), 48)
    return scores


def checked(kind: str, row: Snapshot) -> tuple[int, int]:
    """Validate all components and return the separate totals on forms A and B."""
    vision = kind == "vision"
    expected = [(f, n) for f in FORMS for n in ((0,) if vision else runner.SIZES)]
    runs = row["runs"]
    if (
        not row.get("model")
        or not row.get("date")
        or not row.get("effort")
        or [(r["form"], r["target"]) for r in runs] != expected
    ):
        raise ValueError("Incomplete progressive test")
    totals = [0, 0]
    for r in runs:
        parts = r["parts"]
        tokens = r["tokens"]
        size = r["target"]
        if (
            len(parts) != (3 if vision else 2)
            or any(type(n) is not int or not 0 <= n <= 4 for n in parts)
            or type(r["correct"]) is not int
            or sum(parts) != r["correct"]
            or r["task"] != ("board" if vision else "chains")
            or type(tokens) is not int
            or not (
                250 <= tokens <= runner.IMAGE_TOKENS
                if vision
                else size * 0.8 <= tokens <= size * 1.5
            )
        ):
            raise ValueError("Invalid progressive component")
        totals[r["form"] - 1] += r["correct"]
    return totals[0], totals[1]


def scores(kind: str, level: Snapshot, current: set[str]) -> Scores:
    return {
        mid: (sum(checked(kind, row)), 24 if kind == "vision" else 32)
        for mid, row in level["models"].items()
        if mid in current
    }


def saturated(results: Scores) -> bool:
    return len(results) >= MINIMUM and 4 * sum(c == n for c, n in results.values()) >= len(results)


def eligible(kind: str, previous: Scores, candidate: Snapshot) -> bool:
    """Promote only on complete, comparable coverage with reproducible separation."""
    if not saturated(previous) or not previous.keys() <= candidate["models"].keys():
        return False
    totals = {mid: checked(kind, candidate["models"][mid]) for mid in previous}
    # Require separation on BOTH forms, including a previously perfect pair.
    agreed = disagreed = 0
    split = False
    for a, b in combinations(totals, 2):
        order = (totals[a][0] - totals[b][0]) * (totals[a][1] - totals[b][1])
        if order > 0:
            agreed += 1
            if all(previous[m][0] == previous[m][1] for m in [a, b]):
                split = True
        elif order < 0:
            disagreed += 1
    pairs = math.comb(len(previous), 2)
    full = 24 if kind == "vision" else 32
    bands = {
        sum(100 * sum(row) >= pct * full for pct in (50, 70, 85, 95)) for row in totals.values()
    }
    return (
        split
        and len(bands) > 1
        and 5 * (agreed + disagreed) >= pairs
        and agreed >= 3 * disagreed
        and sum(sum(r) == full for r in totals.values()) < sum(c == n for c, n in previous.values())
    )


def level_doc(section: Snapshot, kind: str, level: int) -> tuple[Snapshot, list[runner.Probe]]:
    cases = forms(kind, level)
    digest = fingerprint(cases)
    entry = section["levels"].setdefault(str(level), {"digest": digest, "models": {}})
    if entry["digest"] != digest:
        raise ValueError(
            f"{kind} level {level} inputs changed. Do not combine different test versions."
        )
    return entry, cases


def verify_promotions(kind: str, section: Snapshot, base: Snapshot) -> None:
    """Replay the gate on the original group, even after later admissions or retirements."""
    active = section["active"]
    if type(active) is not int or active not in (0, *LEVELS):
        raise ValueError("Invalid active level")
    while active:
        candidate = section["levels"][str(active)]
        proof = candidate.get("promotion")
        if not proof or not 0 <= proof["previous"] < active:
            raise ValueError("Missing promotion evidence")
        group = set(proof["models"])
        active = proof["previous"]
        prior = (
            scores(kind, section["levels"][str(active)], group)
            if active
            else baseline(kind, base, group)
        )
        if prior.keys() != group or not eligible(kind, prior, candidate):
            raise ValueError("Cannot reproduce level promotion")


def plan(
    kind: str, section: Snapshot, base: Snapshot, current: set[str]
) -> tuple[Scores, int | None]:
    active = section["active"]
    results = (
        scores(kind, section["levels"][str(active)], current)
        if active
        else baseline(kind, base, current)
    )
    if saturated(results):
        for level in LEVELS:
            if level <= active:
                continue
            candidate = section["levels"].get(str(level))
            if not candidate or not results.keys() <= candidate["models"].keys():
                return results, level
            if eligible(kind, results, candidate):
                return results, level
            if not saturated(scores(kind, candidate, set(results))):
                break
    return results, None


def collect(
    doc: Snapshot,
    routes: dict[str, runner.Route],
    cap: float,
    headers: dict[str, str],
    cases: list[runner.Probe] | None = None,
) -> None:
    # Complete independent cases first. One bounded recovery pass for rejected
    # answers, with a persistent attempt tag even if the scheduler restarts.
    for recover in (False, True):
        todo = {mid: r for mid, r in routes.items() if mid not in doc["models"]}
        if not todo or (
            recover
            and not any(
                doc.get("incomplete", {}).get(mid) in {"length", "invalid", "unavailable"}
                for mid in todo
            )
        ):
            break
        runner.run(todo, doc, cap, headers, generated=cases, recover=recover, automatic=True)


def refresh(
    snapshot: Snapshot,
    bases: dict[str, Snapshot],
    current: set[str],
    routes: dict[str, runner.Route],
    cap: float,
    headers: dict[str, str],
) -> None:
    for kind in KINDS:
        section = snapshot[kind]
        base = bases[kind]
        active = section["active"]
        options = {
            m: r for m, r in routes.items() if m in current and (kind == "long" or r.image_input)
        }
        if kind == "vision":
            # Keep known text-only routes when temporarily absent from the feed.
            text_only = set(base["text_only"])
            text_only.update(m for m, r in routes.items() if r.image_input is False)
            base["text_only"] = sorted(text_only - options.keys())
            runner.save(runner.VISION_DOC, base)
        if active:
            entry, cases = level_doc(section, kind, active)
            collect(entry, options, cap, headers, cases)
        else:
            collect(base, options, cap, headers)
        results, level = plan(kind, section, base, current)
        if level:
            candidate, cases = level_doc(section, kind, level)
            collect(
                candidate, {m: r for m, r in options.items() if m in results}, cap, headers, cases
            )
            if eligible(kind, results, candidate):
                candidate["promotion"] = {"previous": active, "models": sorted(results)}
                section["active"] = level
                verify_promotions(kind, section, base)
                print(f"Promoted {kind} level {level} on {len(results)} matched models")
        runner.save(DOC, snapshot)


def opening_cap(cap: float, headers: dict[str, str]) -> float:
    entries = json.loads((runner.CACHE / "usage.json").read_text())
    spent = math.fsum(float(x["usd"]) for x in entries.values())
    available = max(0.0, min(cap - spent, runner.headroom(headers)))
    print(f"Available for the whole run after credit reserve and grant: ${available:.5f}")
    return min(cap, spent + available)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Use the existing local grant")
    parser.add_argument(
        "--export", type=Path, help="Write synthetic questions, answer keys and PNGs offline"
    )
    args = parser.parse_args()
    snapshot = json.loads(DOC.read_text())
    if snapshot["protocol"] != VERSION:
        parser.error("Unknown progressive test protocol")
    bases = {
        "vision": json.loads(runner.VISION_DOC.read_text()),
        "long": json.loads(runner.DOC.read_text()),
    }
    current = runner.current_ids()
    for kind in KINDS:
        section = snapshot[kind]
        verify_promotions(kind, section, bases[kind])
        results, level = plan(kind, section, bases[kind], current)
        print(
            f"{kind}: active level {section['active']}, {len(results)} complete, "
            f"{sum(c == n for c, n in results.values())} perfect, next pilot {level or 'none'}"
        )
        if args.export:
            args.export.mkdir(parents=True, exist_ok=True)
            for n in LEVELS:
                for case in forms(kind, n):
                    name = f"{kind}-L{n}-F{case.form}-{case.size}"
                    (args.export / f"{name}.txt").write_text(case.prompt)
                    (args.export / f"{name}.answers.json").write_text(json.dumps(case.answers))
                    if case.image:
                        (args.export / f"{name}.png").write_bytes(case.image)
    if not args.execute:
        return
    cap = limit()
    key = _keychain("OPENROUTER_API_KEY")
    if not key:
        parser.error("OpenRouter key unavailable")
    headers = {"Authorization": f"Bearer {key}", "User-Agent": USER_AGENT}
    options = runner.routes()
    if not options:
        parser.error("No usable provider routes")
    # OpenRouter credits can lag behind settled requests. Never start the next
    # pool with a fresh allowance based solely on that stale credit figure.
    cap = opening_cap(cap, headers)
    refresh(snapshot, bases, current, dict(sorted(options.items())), cap, headers)


if __name__ == "__main__":
    main()
