# service/tests/conftest.py
"""Shared service test fixtures."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

_CATALOG = Path(__file__).resolve().parents[2] / "docs" / "catalog.json"


@pytest.fixture(autouse=True)
def _no_live_data(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep every test off the network: the app fetches main's catalog before
    each authenticated request (app/auth.py, app/live_data.py) unless ROADMODEL_LIVE_DATA is off. The
    live-data tests turn it back on with a fake transport."""
    monkeypatch.setenv("ROADMODEL_LIVE_DATA", "0")


@pytest.fixture(scope="session")
def claude_model() -> tuple[str, str]:
    """The id and name of a current Claude model that always thinks and that
    Claude Code and Cursor both offer. Picked from the catalog, never named: a
    model leaves it on its retirement date by rule, and a test that names one
    then fails on the refresh's own pull request."""
    catalog = json.loads(_CATALOG.read_text(encoding="utf-8"))
    on = {m["id"]: set(m["supports_models"]) for m in catalog["access_methods"]}
    return next(
        (m["id"], m["name"])
        for m in catalog["models"]
        if m["id"] in on["claude-code"] & on["cursor"]
        and m["always_thinks"]
        and not m["superseded_by"]
    )
