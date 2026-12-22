"""Audit the five displayed categories over the default model pool."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "update"))

from grade_coverage import coverage, report  # noqa: E402


def test_partial_and_related_results_remain_distinct_from_complete_pairs() -> None:
    snapshot = coverage(
        [
            {"id": "paired"},
            {"id": "single"},
            {"id": "related"},
            {"id": "absent"},
            {"id": "gone", "retires_on": "2026-01-02"},
            {"id": "old", "superseded_by": "paired"},
        ],
        {
            "paired": {"evaluations": {"gpqa_diamond": 0, "simpleqa_verified": 0.2}},
            "single": {"evaluations": {"gpqa_diamond": 0.9, "lmarena_agent": -0.1}},
            "related": {"evaluations": {"lmarena_coding": 1500, "lmarena_factuality": 1400}},
        },
        {"related": 300, "single": 250},
        {"related"},
        "2026-01-02",
    )
    assert len(snapshot) == 4 * 5
    assert snapshot["paired", "knowledge"] == ("measured", ())
    assert snapshot["single", "knowledge"] == ("partial", ("simpleqa_verified",))
    assert snapshot["single", "agentic"] == ("measured", ())
    assert snapshot["single", "coding"] == ("partial", ("lmarena_webdev",))
    assert snapshot["single", "speed"] == ("measured", ())
    assert snapshot["related", "speed"] == ("partial", ("host timing",))
    assert snapshot["related", "knowledge"] == ("partial", ("gpqa_diamond", "simpleqa_verified"))
    assert snapshot["related", "coding"] == ("partial", ("lmarena_webdev", "lmarena_agent"))
    assert snapshot["absent", "knowledge"][0] == "estimated"
    assert "| Knowledge | 1 | 2 | 1 |" in report(snapshot, {})


def test_lost_inputs_warn_even_when_a_related_result_remains(
    capsys: pytest.CaptureFixture[str],
) -> None:
    report(
        {("kept", "knowledge"): ("partial", ("gpqa_diamond", "simpleqa_verified"))},
        {
            ("kept", "knowledge"): ("partial", ("simpleqa_verified",)),
            ("removed", "knowledge"): ("measured", ()),
        },
    )
    warnings = capsys.readouterr().err
    assert "::warning::Lost grade evidence for kept knowledge" in warnings
    assert "removed" not in warnings


def test_refresh_is_observed_by_merger_and_health_check() -> None:
    workflows = ROOT / ".github" / "workflows"
    producer = (workflows / "update-benchmarks.yml").read_text()
    name = next(
        line.removeprefix("name: ") for line in producer.splitlines() if line.startswith("name: ")
    )
    # Two completed dry runs with a literal "+" in both names never
    # triggered the merger. Keep the event name free of pattern syntax.
    assert name.replace(" ", "").isalnum()
    assert f"      - {name}\n" in (workflows / "merge-refresh.yml").read_text()
    assert producer.index("python update/split_identity.py") < producer.index(
        "grade_coverage.py --base-docs"
    )
    assert '$(cat "$RUNNER_TEMP/coverage.md")' in producer
    health = (workflows / "cron-health.yml").read_text()
    assert "chore/benchmarks-refresh-" in health and "statusCheckRollup" in health
