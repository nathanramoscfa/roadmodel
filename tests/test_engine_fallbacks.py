# tests/test_engine_fallbacks.py
"""The engine-fallback alarm (scripts/check_engine_fallbacks.py).

It must fire when the week's answers keep coming from backup engines, overall
or for one requested engine the default's traffic would hide; stay quiet on a
stray fallback and on rows that are not engine calls; page through the ledger;
and print engine hints and counts only.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location(
    "check_engine_fallbacks", REPO / "scripts" / "check_engine_fallbacks.py"
)
assert _spec and _spec.loader
alarm = importlib.util.module_from_spec(_spec)
sys.modules["check_engine_fallbacks"] = alarm
_spec.loader.exec_module(alarm)

A, B, C = "openai-a", "google-b", "anthropic-c"


def row(requested: str, answered: str, **stats: Any) -> dict[str, Any]:
    return {
        "cache_stats": {
            "provider": "recommend-engine",
            "requested_engine": requested,
            "engine": answered,
            "funding_reason": "bypass",
            **stats,
        }
    }


def test_a_healthy_week_and_a_stray_fallback_are_quiet() -> None:
    rows = [row(A, A)] * 20 + [row(A, B)] * 2
    assert alarms(rows) == []


def alarms(rows: list[dict[str, Any]]) -> list[str]:
    return alarm.alarms(alarm.tally(rows))


def test_the_default_falling_back_fires() -> None:
    rows = [row(A, A)] * 6 + [row(A, B)] * 3
    found = alarms(rows)
    assert len(found) == 1 and found[0].startswith("3 of 9 answers (33%)")


def test_a_broken_menu_engine_the_default_hides_fires() -> None:
    rows = [row(A, A)] * 40 + [row(C, A)] * 3
    found = alarms(rows)
    assert found == [
        f"{C}: 3 of 3 answers (100%) came from a backup engine (alarm at 3+ calls and 50%+)"
    ]


def test_rows_that_are_not_engine_calls_are_ignored() -> None:
    rows = [
        {"cache_stats": None},
        {"cache_stats": {"provider": "openrouter", "engine": B, "requested_engine": A}},
        {"cache_stats": {"provider": "recommend-engine", "engine": B}},  # no requested hint
        {},
    ] * 5
    t = alarm.tally(rows)
    assert t.total == 0 and alarm.alarms(t) == []


def test_the_reader_pages_through_the_ledger() -> None:
    pages: list[tuple[int, int]] = []

    def page(since: str, start: int, end: int) -> list[dict[str, Any]]:
        pages.append((start, end))
        return [row(A, A)] * (alarm.PAGE if start < 2 * alarm.PAGE else 7)

    assert len(alarm.read_rows("2026-11-23T00:00:00+00:00", page)) == 2 * alarm.PAGE + 7
    assert pages == [(0, 999), (1000, 1999), (2000, 2999)]


def test_the_report_names_engines_and_counts_only() -> None:
    t = alarm.tally([row(A, A, user_id="u-secret"), row(A, B, ip_hash="h-secret")])
    text = "\n".join(alarm.report(t, 168))
    assert f"{A}: 2 asked, 1 answered by a backup ({B} x1)" in text
    assert "secret" not in text


def test_main_needs_the_ledger_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_SERVICE_ROLE_KEY", raising=False)
    assert alarm.main([]) == 2
    monkeypatch.setenv("SUPABASE_URL", "http://insecure.example")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "k")
    assert alarm.main([]) == 2


def test_main_exits_one_when_falling_back(monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    monkeypatch.setenv("SUPABASE_URL", "https://ledger.example")
    monkeypatch.setenv("SUPABASE_SERVICE_ROLE_KEY", "k")
    monkeypatch.setattr(
        alarm, "postgrest_page", lambda *_: lambda s, a, b: [row(A, B)] * 4 if a == 0 else []
    )
    assert alarm.main([]) == 1
    assert "FALLING BACK" in capsys.readouterr().out


def test_cron_health_runs_it_and_files_its_own_issue() -> None:
    text = (REPO / ".github/workflows/cron-health.yml").read_text()
    data = yaml.safe_load(text)
    steps = (
        data["jobs"]["health"]["steps"]
        if "health" in data["jobs"]
        else next(iter(data["jobs"].values()))["steps"]
    )
    names = [s.get("name", "") for s in steps]
    check = next(s for s in steps if "check_engine_fallbacks.py" in s.get("run", ""))
    assert check.get("continue-on-error") is True
    assert set(check["env"]) == {"SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY"}
    issue = next(s for s in steps if "ENGINE_FALLBACK_OUTCOME" in str(s.get("env", {})))
    assert names.index(check["name"]) < names.index(issue["name"])
    assert "recommender keeps answering from its backup engines" in issue["run"]
