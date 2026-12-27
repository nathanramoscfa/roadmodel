"""Report the evidence behind the default catalog's five headline grades."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path
from typing import Any

from derive_ratings import (
    CATEGORY_EVIDENCE,
    COMPOSITES,
    HOST_METHODS,
    POINT_MEANS,
    SPEED_KEY,
    load_speeds,
)

# Same definitions as web/lib/grade-evidence.ts. Related tests are descriptive
# only and never participate in derive_ratings.py or its comparison groups.
RELATED = {"knowledge": "lmarena_factuality", "coding": "lmarena_coding"}
STATES = ("measured", "partial", "estimated")
Coverage = dict[tuple[str, str], tuple[str, tuple[str, ...]]]


def coverage(
    models: list[dict[str, Any]],
    benchmarks: dict[str, dict[str, Any]],
    speeds: dict[str, float],
    hosted: set[str],
    today: str,
) -> Coverage:
    live = {m["id"] for m in models if not m.get("retires_on") or m["retires_on"] > today}
    result: Coverage = {}
    for model in models:
        mid = model["id"]
        if mid not in live or model.get("superseded_by") in live:
            continue
        row = benchmarks.get(mid, {})
        figures = row.get("evaluations", {})
        for category, (key, _, _) in CATEGORY_EVIDENCE.items():
            missing: tuple[str, ...]
            if key == SPEED_KEY:
                timed = (row.get(key) or speeds.get(mid, 0)) > 0
                missing = ("host timing",) if mid in hosted else (() if timed else ("timing",))
                partial = timed
            else:
                required = (COMPOSITES | POINT_MEANS).get(key, (key,))
                missing = tuple(k for k in required if figures.get(k) is None)
                partial = (
                    len(missing) < len(required)
                    or figures.get(RELATED.get(category, "")) is not None
                )
            state = "measured" if not missing else "partial" if partial else "estimated"
            result[mid, category] = state, missing
    return result


def snapshot(docs: Path) -> Coverage:
    catalog = json.loads((docs / "catalog.json").read_text())
    hosted = {
        mid
        for method in catalog["access_methods"]
        if method["id"] in HOST_METHODS
        for mid in method["supports_models"]
    }
    return coverage(
        catalog["models"],
        json.loads((docs / "benchmarks.json").read_text())["models"],
        load_speeds(docs / "effort-tokens.json"),
        hosted,
        dt.datetime.now(dt.timezone.utc).date().isoformat(),
    )


def report(current: Coverage, previous: Coverage) -> str:
    lines = [
        "### Grade coverage for the default catalog",
        "",
        "| Category | Measured | Partially measured | Estimated |",
        "|---|---:|---:|---:|",
    ]
    for cat in CATEGORY_EVIDENCE:
        states = [state for (_, category), (state, _) in current.items() if category == cat]
        counts = " | ".join(str(states.count(key)) for key in STATES)
        lines.append(f"| {cat.title()} | {counts} |")
    lines.extend(["", "Partial evidence still requires an estimate. Missing results by model", ""])
    for cell, (state, missing) in sorted(current.items()):
        mid, category = cell
        if missing:
            lines.append(f"- `{mid}` {category} ({state}) needs {', '.join(missing)}.")
        if cell in previous:
            was, gaps = previous[cell]
            if STATES.index(state) > STATES.index(was) or set(missing) - set(gaps):
                print(
                    f"::warning::Lost grade evidence for {mid} {category} ({was} to {state})",
                    file=sys.stderr,
                )
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-docs", type=Path)
    args = parser.parse_args()
    print(report(snapshot(Path("docs")), snapshot(args.base_docs) if args.base_docs else {}))
