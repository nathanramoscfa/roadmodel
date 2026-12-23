"""Models a test needs, picked from the committed catalog by what they are.

A model leaves the catalog on its own retirement date, by rule and with no
review (update/supersede.py). A test that names one passes until that day, then
fails on the refresh's own pull request and holds up every model waiting in it.
So a test that reads the live catalog asks here for a model that fits, and only
a test over a fixture names one.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

_CATALOG = Path(__file__).resolve().parent.parent / "docs" / "catalog.json"


def models_on(*methods: str) -> list[dict[str, Any]]:
    """The catalog's models every one of these access methods offers, the
    superseded ones last. Never empty: a test with no model checks nothing."""
    catalog = json.loads(_CATALOG.read_text(encoding="utf-8"))
    offered = [set(m["supports_models"]) for m in catalog["access_methods"] if m["id"] in methods]
    assert len(offered) == len(methods), f"unknown access method in {methods}"
    found = [m for m in catalog["models"] if all(m["id"] in ids for ids in offered)]
    assert found, f"no catalog model is offered on all of {methods}"
    return sorted(found, key=lambda m: bool(m["superseded_by"]))


def always_thinking() -> list[dict[str, Any]]:
    """The models on Claude Code whose thinking cannot be turned off."""
    found = [m for m in models_on("claude-code") if m["always_thinks"]]
    assert found, "no model on Claude Code is marked always-thinks"
    return found
