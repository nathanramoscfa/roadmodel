"""update/split_identity.py — a new model no longer stalls the typed refresh.

From 2026-10-14 every catalog refresh failed: one decline line for Gemini 4
Argon made automation_integrity refuse the whole candidate, so the prices and
letters in the same run never shipped either (#1120). The split keeps the part
the gate admits and holds the rest for a reviewed PR.
"""

from __future__ import annotations

import datetime as dt
import importlib.util
import json
import shutil
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
UPDATE_DIR = REPO_ROOT / "update"
if str(UPDATE_DIR) not in sys.path:
    sys.path.insert(0, str(UPDATE_DIR))


def _load(name: str):  # type: ignore[no-untyped-def]
    spec = importlib.util.spec_from_file_location(name, UPDATE_DIR / f"{name}.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ai = _load("automation_integrity")
build_catalog = _load("build_catalog")
dd = _load("dispose_discoveries")
render_md = _load("render_md")
si = _load("split_identity")

DAY = dt.date(2026, 10, 19)
GOOGLE = "update/catalog-google.json"
PATHS = [ai.SELECTOR, ai.MARKDOWN, ai.COST, ai.CATALOG, GOOGLE]
NOVA = dd.Flag("google", "Gemini 9 Nova", 2.0, 10.0, "provider page", "us")
DECLINE = "- google/Gemini 9 Test — a test decline (declined 2026-10-19)\n"
RULE_DECLINE = f"- google/Gemini 9 Test — {dd.NO_PRICE} (declined 2026-10-19)\n"


def _tree(root: Path) -> None:
    for path in {*ai.READS, *PATHS}:
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / path, root / path)
    for snapshot in UPDATE_DIR.glob("catalog-*.json"):
        shutil.copyfile(snapshot, root / "update" / snapshot.name)


@pytest.fixture
def work(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    base, head, hold = tmp_path / "base", tmp_path / "work", tmp_path / "hold"
    _tree(base)
    _tree(head)
    hold.mkdir()
    monkeypatch.setattr(si, "ROOT", head)
    monkeypatch.setattr(si, "UPDATE", head / "update")
    monkeypatch.setattr(si, "REPORT", head / "update" / ".last-held.md")
    monkeypatch.setattr(build_catalog, "SELECTOR_PATH", head / ai.SELECTOR)
    monkeypatch.setattr(build_catalog, "COST_SCALE_PATH", head / ai.COST)
    monkeypatch.setattr(build_catalog, "_UPDATE_DIR", head / "update")
    return {"base": base, "work": head, "hold": hold}


def _regenerate(root: Path) -> None:
    """What the refresh does after editing the selector and the cost scale."""
    selector = (root / ai.SELECTOR).read_text()
    (root / ai.MARKDOWN).write_text(render_md.render(selector))
    (root / ai.CATALOG).write_text(build_catalog.render_json(build_catalog.build_catalog()))


def _render(root: Path) -> None:
    """The workflow's update/render_md.py step after the split."""
    (root / ai.MARKDOWN).write_text(render_md.render((root / ai.SELECTOR).read_text()))


def _reader(root: Path) -> Any:
    return lambda path: (root / path).read_text(encoding="utf-8")


def _muse_price(text: str) -> str:
    rows, _ = ai.models(text)
    return str(rows["muse-spark-1.3"]["output-price-per-1m"])


def test_a_typed_refresh_ships_as_it_is(work: dict[str, Path]) -> None:
    root = work["work"]
    selector = (root / ai.SELECTOR).read_text()
    (root / ai.SELECTOR).write_text(
        selector.replace(
            'id="muse-spark-1.3" name="Muse Spark 1.3"\n             input-price-per-1m="$1.25" output-price-per-1m="$4.25"',
            'id="muse-spark-1.3" name="Muse Spark 1.3"\n             input-price-per-1m="$1.25" output-price-per-1m="$4.50"',
        )
    )
    _regenerate(root)
    before = {p: (root / p).read_text() for p in PATHS}
    assert si.split(work["base"], work["hold"], PATHS, DAY) is None
    assert {p: (root / p).read_text() for p in PATHS} == before
    assert not any(work["hold"].iterdir())
    # An empty report: this run held nothing, so an older draft is stale.
    assert (root / "update" / ".last-held.md").read_text() == ""


def _add_nova(root: Path, decline: str) -> str:
    """A refresh that adds Gemini 9 Nova by rule, edits a price and declines
    another flag; returns the new id."""
    selector = (root / ai.SELECTOR).read_text()
    selector, model_id = dd.add_model(selector, NOVA, None)
    selector = selector.replace('output-price-per-1m="$4.25"', 'output-price-per-1m="$4.50"', 1)
    (root / ai.SELECTOR).write_text(selector)
    cost = (root / ai.COST).read_text()
    cost = cost.replace("| $0.15      | $4.25  | Requires", "| $0.15      | $4.50  | Requires", 1)
    (root / ai.COST).write_text(cost.rstrip("\n") + "\n" + decline)
    snapshot = json.loads((root / GOOGLE).read_text())
    snapshot["unexpected_slugs"] = ["Gemini 9 Nova"]
    (root / GOOGLE).write_text(json.dumps(snapshot, indent=2) + "\n")
    _regenerate(root)
    return str(model_id)


def test_a_model_added_by_rule_ships_whole(work: dict[str, Path]) -> None:
    """A new model from the discovery lane's template, a rule decline and the
    snapshot that flagged them merge without review (2026-11)."""
    root = work["work"]
    model_id = _add_nova(root, RULE_DECLINE)
    assert model_id == "gemini-9-nova"
    ai.validate_documents(_reader(work["base"]), _reader(root), DAY)
    before = {p: (root / p).read_text() for p in PATHS}

    assert si.split(work["base"], work["hold"], PATHS, DAY) is None

    assert {p: (root / p).read_text() for p in PATHS} == before
    shipped = (root / ai.SELECTOR).read_text()
    assert "gemini-9-nova" in shipped and _muse_price(shipped) == "$4.50"
    assert RULE_DECLINE in (root / ai.COST).read_text()
    assert "Gemini 9 Nova" in (root / GOOGLE).read_text()
    assert not any(work["hold"].iterdir())


def test_a_change_outside_the_rules_is_held_and_the_typed_part_ships(
    work: dict[str, Path],
) -> None:
    """A decline line with the curation pass's own reason is not a rule's: the
    whole candidate waits, and the typed part ships."""
    root = work["work"]
    _add_nova(root, DECLINE)
    with pytest.raises(ValueError, match="costscale_decline_line"):
        ai.validate_documents(_reader(work["base"]), _reader(root), DAY)

    reason = si.split(work["base"], work["hold"], PATHS, DAY)

    assert reason == "costscale_decline_line"
    # update/render_md.py stays the one writer of the markdown: the access-method
    # billing labels it renders are allowed at that sink only (CodeQL
    # codeql-public-billing-render), so the split leaves the file to it.
    assert (root / ai.MARKDOWN).read_text() == (work["hold"] / ai.MARKDOWN).read_text()
    _render(root)
    # The typed part: the gate admits it, and it keeps the price edit only.
    ai.validate_documents(_reader(work["base"]), _reader(root), DAY)
    shipped = (root / ai.SELECTOR).read_text()
    assert "gemini-9-nova" not in shipped
    assert _muse_price(shipped) == "$4.50"
    assert "| $0.15      | $4.50  | Requires" in (root / ai.COST).read_text()
    assert DECLINE not in (root / ai.COST).read_text()
    assert (root / GOOGLE).read_text() == (work["base"] / GOOGLE).read_text()
    # The held part: the whole candidate, for the review PR.
    hold = work["hold"]
    assert "gemini-9-nova" in (hold / ai.SELECTOR).read_text()
    assert DECLINE in (hold / ai.COST).read_text()
    assert "Gemini 9 Nova" in (hold / GOOGLE).read_text()
    report = (root / "update" / ".last-held.md").read_text()
    assert "- new model `gemini-9-nova` (Gemini 9 Nova, $2.00/$10.00)" in report
    assert "- `google-api` adds `gemini-9-nova`" in report
    assert "- decline line: google/Gemini 9 Test" in report
    assert f"- `{GOOGLE}` changed (held with the rest)" in report


def test_a_provider_price_ships_with_its_snapshot(work: dict[str, Path]) -> None:
    """Google's own price change and the snapshot it came from merge together
    (until 2026-11 the snapshot was outside the data set and both waited)."""
    root = work["work"]
    snapshot = json.loads((root / GOOGLE).read_text())
    row = next(m for m in snapshot["models"] if m["id"] == "gemini-3.1-pro")
    row["output_price_per_1m"] = 13.0
    (root / GOOGLE).write_text(json.dumps(snapshot, indent=2) + "\n")
    selector = (root / ai.SELECTOR).read_text()
    (root / ai.SELECTOR).write_text(
        selector.replace(
            'id="gemini-3.1-pro" name="Gemini 3.1 Pro"\n             input-price-per-1m="$2.00" output-price-per-1m="$12.00"',
            'id="gemini-3.1-pro" name="Gemini 3.1 Pro"\n             input-price-per-1m="$2.00" output-price-per-1m="$13.00"',
        )
    )
    _regenerate(root)

    assert si.split(work["base"], work["hold"], PATHS, DAY) is None
    assert 'output-price-per-1m="$13.00"' in (root / ai.SELECTOR).read_text()
    assert '"output_price_per_1m": 13.0' in (root / GOOGLE).read_text()


def test_new_benchmark_rows_wait_and_known_rows_ship() -> None:
    base = json.dumps({"model_count": 1, "models": {"a": {"aa_name": "A", "evaluations": {}}}})
    proposed = {
        "model_count": 2,
        "models": {
            "a": {"aa_name": "A", "evaluations": {"hle": 0.5}},
            "b": {"aa_name": "B", "evaluations": {}},
        },
    }
    typed = json.loads(si.typed_benchmarks(base, json.dumps(proposed), "{}"))
    assert typed["models"] == {"a": {"aa_name": "A", "evaluations": {"hle": 0.5}}}
    assert typed["model_count"] == 1
    renamed = {"model_count": 1, "models": {"a": {"aa_name": "Z", "evaluations": {}}}}
    assert (
        json.loads(si.typed_benchmarks(base, json.dumps(renamed), "{}"))["models"]["a"]["aa_name"]
        == "A"
    )


def test_a_near_match_waits_while_exact_new_boards_ship() -> None:
    def doc(**names: dict[str, str]) -> str:
        rows = {
            m: {"lmarena_names": n, "evaluations": {"n": float(len(n))}} for m, n in names.items()
        }
        return json.dumps({"model_count": len(rows), "models": rows})

    names = json.dumps({m: {"lmarena": m.title()} for m in ("nova", "comet")})
    base = doc(nova={"agent": "Nova (High)"}, comet={"agent": "Comet (High)"})
    head = doc(
        nova={"agent": "Nova (High)", "text": "Nova (Medium)"},
        comet={"agent": "Comet (High)", "text": "Comet Lite (Medium)"},
    )
    typed = json.loads(si.typed_benchmarks(base, head, names))["models"]
    assert typed["nova"] == json.loads(head)["models"]["nova"]
    assert typed["comet"] == json.loads(base)["models"]["comet"]


def _refresh_with_a_held_row(root: Path) -> str:
    """A benchmark refresh that moves a known model's figures and brings a row
    for a model base has none for, as on 2026-12-24; returns the held id. The
    files derived from the numbers follow the whole candidate, held row too."""
    selector = (root / ai.SELECTOR).read_text()
    doc = json.loads((root / ai.BENCH).read_text())
    rows = doc["models"]
    live = si.derive_ratings.live_ids(selector)
    held = min(live - rows.keys(), default=None)
    if held is None:
        pytest.skip("every live model has a benchmark row")
    index = {m: r["evaluations"].get("eci") for m, r in rows.items() if m in live}
    ranked = sorted((m for m, v in index.items() if v is not None), key=lambda m: -index[m])
    # The field's second model drops far enough to change its letters, and the
    # held row leads the field, so its presence moves everyone else's gap.
    moved = rows[ranked[1]]["evaluations"]
    moved["eci"] = round(moved["eci"] - 12, 2)
    rows[held] = json.loads(json.dumps(rows[ranked[0]]))
    rows[held]["epoch_model"] = held
    rows[held]["evaluations"]["eci"] = index[ranked[0]] + 20
    doc["model_count"] = len(rows)
    (root / ai.BENCH).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    selector = si.settle(selector, (root / ai.BENCH).read_text())
    (root / ai.SELECTOR).write_text(selector)
    _regenerate(root)
    return held


def _drift(root: Path) -> list[str]:
    """The derived files that disagree with the numbers beside them: what
    update/derive_ratings.py --check, update/build_index_estimates.py --check
    and tests/test_doc_schema.py's tier test would refuse in CI."""
    selector = (root / ai.SELECTOR).read_text()
    bench_text = (root / ai.BENCH).read_text()
    bench = json.loads(bench_text)["models"]
    estimates = (root / ai.INDEX_ESTIMATES).read_text()
    rows = json.loads(estimates)["models"]
    derive, builder = si.derive_ratings, si.build_index_estimates
    prices = build_catalog.PriceData.from_texts(
        bench_text, estimates, (root / ai.EFFORT_TOKENS).read_text()
    )
    fresh = builder.render(
        builder.build(
            (root / ai.LAUNCH_TABLES).read_bytes(),
            bench,
            json.loads((root / ai.CATALOG).read_text()),
        )
    )
    letters = derive.render_effort_ratings(derive.effort_letters(selector, bench, rows))
    checks = {
        "letters": derive.plan_changes(selector, bench, rows)[0] == [],
        "tiers": si.merge_catalog.apply_tier_moves(selector, prices)[1] == [],
        ai.INDEX_ESTIMATES: estimates == fresh,
        ai.EFFORT_RATINGS: (root / ai.EFFORT_RATINGS).read_text() == letters,
    }
    return [name for name, ok in checks.items() if not ok]


def test_a_held_row_leaves_nothing_stale_in_the_part_that_ships(work: dict[str, Path]) -> None:
    """One held row must not stop the rest (#1924, #1932): the split took the
    effort letters and index estimates back to base's copies, which no longer
    matched the numbers that shipped, so every refresh PR failed CI."""
    root = work["work"]
    held = _refresh_with_a_held_row(root)
    full = {p: (root / p).read_text() for p in (*si.DERIVED, ai.BENCH)}

    reason = si.split(work["base"], work["hold"], [*PATHS, ai.BENCH, *si.DERIVED], DAY)

    assert reason == "benchmark_identity_requires_review"
    _render(root)
    ai.validate_documents(_reader(work["base"]), _reader(root), DAY)
    shipped = json.loads((root / ai.BENCH).read_text())["models"]
    assert held not in shipped
    assert shipped != json.loads((work["base"] / ai.BENCH).read_text())["models"]
    assert _drift(root) == []
    # Its own letters: neither base's nor the candidate's, which the held row moved.
    ratings = (root / ai.EFFORT_RATINGS).read_text()
    assert ratings != (work["base"] / ai.EFFORT_RATINGS).read_text()
    assert ratings != full[ai.EFFORT_RATINGS]
    # The review PR still gets the whole candidate, and names what differs.
    assert {p: (work["hold"] / p).read_text() for p in full} == full
    report = (root / "update" / ".last-held.md").read_text()
    assert f"row for `{held}`" in report
    assert f"- `{ai.EFFORT_RATINGS}` changed (held with the rest)" in report


def test_a_typed_part_that_cannot_settle_is_refused(
    work: dict[str, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Letters that keep moving stop the run; they never ship half-derived."""
    selector = (work["work"] / ai.SELECTOR).read_text()
    flips = iter("SASASASA")
    mid = next(iter(ai.models(selector)[0]))
    monkeypatch.setattr(
        si.derive_ratings,
        "plan_changes",
        lambda *_: ([{"id": mid, "category": "coding", "to": next(flips)}], {}),
    )
    with pytest.raises(ValueError, match="typed_letters_did_not_settle"):
        si.settle(selector, (work["work"] / ai.BENCH).read_text())


def test_both_refresh_workflows_split_before_the_gate() -> None:
    for name in ("update-models.yml", "update-benchmarks.yml"):
        text = (REPO_ROOT / ".github" / "workflows" / name).read_text()
        assert text.index("update/split_identity.py") < text.index(
            "python update/automation_integrity.py"
        ), name
        assert "chore/catalog-review" in text, name


def test_a_retirement_ships_with_the_letters_it_moves(
    work: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Retiring a model narrows the field ranks are taken over, so the candidate's
    letters move with it. Since 2026-11 the retirement tag ships with them by rule
    (until then it waited for review); the letters stay derived over the field
    the shipped selector keeps, or the refresh PR fails the drift test (#1309)."""
    supersede = _load("supersede")
    derive = _load("derive_ratings")
    root = work["work"]
    text = (root / ai.SELECTOR).read_text()
    due = sorted((t.since, mid) for mid, t in supersede.base_tags(text).items() if not t.retired)
    if not due:
        pytest.skip("no superseded (unretired) model in the committed selector")
    day = dt.date.fromisoformat(due[0][0]) + dt.timedelta(days=supersede.RETIRE_AFTER_DAYS)
    admitted = text.count("retired-on=")
    monkeypatch.setattr(supersede, "EFFORT_RATINGS_PATH", tmp_path / "effort-ratings.json")
    supersede.main(["--write", "--today", day.isoformat(), "--selector", str(root / ai.SELECTOR)])
    assert (root / ai.SELECTOR).read_text().count("retired-on=") > admitted
    _regenerate(root)

    assert si.split(work["base"], work["hold"], PATHS, day) is None
    ai.validate_documents(_reader(work["base"]), _reader(root), day)
    shipped = (root / ai.SELECTOR).read_text()
    assert shipped.count("retired-on=") > admitted
    bench = json.loads((root / ai.BENCH).read_text())["models"]
    assert derive.plan_changes(shipped, bench)[0] == []
    assert not any(work["hold"].iterdir())
