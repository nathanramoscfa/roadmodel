"""scripts/eval_engine_accuracy.py and scripts/accuracy_questions.json: whether a
recommender engine reads a task correctly, asked before it becomes the default.
No network: every answer is a stand-in."""

from __future__ import annotations

import datetime
import importlib.util
import json
import pathlib
import sys
from collections import Counter
from typing import Any

import pytest

from roadmodel import scoring

ROOT = pathlib.Path(__file__).resolve().parents[1]
for sub in ("update", "scripts"):
    if str(ROOT / sub) not in sys.path:
        sys.path.insert(0, str(ROOT / sub))

import engine_rules  # noqa: E402

LUNA = "openai-gpt-6-luna"


@pytest.fixture
def acc(monkeypatch: pytest.MonkeyPatch) -> Any:
    spec = importlib.util.spec_from_file_location(
        "eval_engine_accuracy", ROOT / "scripts/eval_engine_accuracy.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def blocked(*a: Any, **k: Any) -> None:
        raise AssertionError("Unexpected network/model operation")

    monkeypatch.setattr(module.battery, "_run_via_service", blocked)
    # As in the daily job's bare checkout, where the bundled data is not built.
    monkeypatch.setattr(module.battery.cost, "_load_catalog", blocked)
    return module


def _questions() -> list[dict[str, Any]]:
    text = (ROOT / "scripts/accuracy_questions.json").read_text(encoding="utf-8")
    return list(json.loads(text)["questions"])


# --- The questions ----------------------------------------------------------------


def test_there_are_100_questions_across_every_category_and_complexity() -> None:
    questions = _questions()
    assert len(questions) == len({q["id"] for q in questions}) == 100
    assert len({q["task"] for q in questions}) == 100
    keys = {scoring.table_key(*k) for k in scoring.table_keys()}
    for q in questions:
        assert q["task"].strip() and q["label"] in keys, q["id"]
        assert set(q) <= {"id", "task", "label", "also"}, q["id"]
        also = q.get("also", [])
        assert set(also) <= keys - {q["label"]} and len(also) == len(set(also)), q["id"]
    spread = Counter(q["label"].split("/")[0] for q in questions)
    assert set(spread) == set(scoring.CATEGORIES) and min(spread.values()) >= 8
    assert {q["label"].split("/")[1] for q in questions} == set(scoring.COMPLEXITIES)
    assert any(q["label"].endswith("/novel") for q in questions)


def test_the_questions_are_not_the_soaks() -> None:
    """The soak's probes tune the prompt; these only measure it."""
    soak = json.loads((ROOT / "scripts/soak_probes.json").read_text(encoding="utf-8"))["probes"]
    assert not {p["task"] for p in soak} & {q["task"] for q in _questions()}


def test_every_recorded_score_is_from_the_questions_in_the_tree(acc: Any) -> None:
    scores = json.loads((ROOT / "docs/engine-eval.json").read_text(encoding="utf-8"))["accuracy"]
    for hint, score in scores.items():
        assert score["question_set"] == acc.question_set(_questions()), (
            f"{hint} was scored on other questions: empty `accuracy` in docs/engine-eval.json "
            "and its service copy, and the daily run measures again"
        )


# --- One engine's run -------------------------------------------------------------


def _answer(read: str | None) -> dict[str, Any]:
    return {
        "classification": read,
        "usage": {
            "input_tokens": 200_000,
            "cached_input_tokens": 190_000,
            "cache_write_tokens": 0,
            "output_tokens": 800,
        },
    }


def _measure(acc: Any, answers: dict[str, Any], room: float = 10.0, usd: float = 0.003) -> Any:
    """Every question read right, but for ``answers``: what a question gets on
    each ask in turn, the last one repeating."""
    questions = _questions()
    ids = {q["task"]: q for q in questions}
    asks: Counter[str] = Counter()

    def ask(task: str) -> dict[str, Any]:
        q = ids[task]
        turns = answers.get(q["id"])
        asks[q["id"]] += 1
        if turns is None:
            return _answer(q["label"])
        turn = turns[min(asks[q["id"]], len(turns)) - 1]
        return {"error": turn[1:]} if turn.startswith("!") else _answer(turn)

    got = acc.measure(questions, ask, lambda a: usd if a.get("usage") else None, room)
    return got, asks


def test_a_reading_any_reader_gave_is_right_and_no_other_is(acc: Any) -> None:
    got, asks = _measure(acc, {})
    assert got["right"] == 100 and got["misread"] == {} and set(asks.values()) == {1}
    assert got["usd"] == pytest.approx(0.3)
    got, _ = _measure(acc, {"kn-fermat": ["knowledge/medium"], "code-raft": ["coding/high/novel"]})
    # kn-fermat lists the Medium reading; nobody read Raft as novel.
    assert got["right"] == 99 and got["misread"] == {"code-raft": "coding/high/novel"}


def test_a_failed_question_is_asked_once_more_then_counts_as_wrong(acc: Any) -> None:
    got, asks = _measure(
        acc,
        {
            "code-raft": ["!unexpected_engine", "coding/high"],
            "mm-plant": ["!unexpected_engine"],
            "kn-capital": ["!HTTP 504", "knowledge/low"],
        },
    )
    assert got["right"] == 99 and got["misread"] == {"mm-plant": "no answer"}
    assert asks["code-raft"] == asks["mm-plant"] == asks["kn-capital"] == 2


def test_an_outage_is_never_scored(acc: Any) -> None:
    first = _questions()[0]["id"]
    got, asks = _measure(acc, {first: ["!unexpected_engine"]})
    assert "NOT ANSWERING" in got["why"] and sum(asks.values()) == 1
    got, asks = _measure(acc, {q["id"]: ["!unexpected_engine"] for q in _questions()[20:]})
    assert "NOT ANSWERING" in got["why"] and sum(asks.values()) < 40
    got, _ = _measure(acc, {"kn-capital": ["!HTTP 504"]})
    assert "NOT ANSWERING" in got["why"]


def test_a_run_stops_at_its_budget_without_a_score(acc: Any) -> None:
    got, asks = _measure(acc, {}, room=0.1, usd=0.01)
    assert "Not recorded" in got["why"] and sum(asks.values()) <= 10 + acc.WORKERS


# --- The whole script ---------------------------------------------------------------


def _run(
    acc: Any, monkeypatch: pytest.MonkeyPatch, path: pathlib.Path, *flags: str, read: Any = None
) -> int:
    labels = {q["task"]: q["label"] for q in _questions()}
    calls = []

    def service(eng: Any, task: str, url: str, token: str) -> dict[str, Any]:
        calls.append(eng.key)
        assert (url, token) == ("https://service.test", "synthetic")
        return _answer(read or labels[task])

    monkeypatch.setattr(acc.battery, "_run_via_service", service)
    monkeypatch.setenv("ROADMODEL_INTERNAL_TOKEN", "synthetic")
    argv = ["--engines", LUNA, "--via-service", "https://service.test", "--summary-json", str(path)]
    assert acc.main([*argv, *flags]) == 0
    return len(calls)


def _summary(path: pathlib.Path, **extra: Any) -> dict[str, Any]:
    summary = json.loads((ROOT / "docs/engine-eval.json").read_text(encoding="utf-8"))
    summary["accuracy"] = {}
    # The live records carry real spend, dated the day the job ran them: date them out of
    # any budget window, so a test's day and month budgets count only what it spent.
    for record in summary["engines"].values():
        record["evaluated_on"] = "2000-01-01"
    summary.update(extra)
    path.write_text(json.dumps(summary))
    return dict(summary)


def test_the_score_it_writes_is_one_the_gate_admits(
    acc: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    path = tmp_path / "engine-eval.json"
    before = _summary(path)
    assert _run(acc, monkeypatch, path, "--max-usd", "10") == 100
    after = json.loads(path.read_text())
    assert after["accuracy"][LUNA]["right"] == after["accuracy"][LUNA]["questions"] == 100
    assert after["engines"] == before["engines"]
    engine_rules.check_evals(before, after)


def test_the_day_and_month_budgets_count_what_the_records_spent(
    acc: Any, monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> None:
    today = datetime.date.today().isoformat()
    path = tmp_path / "engine-eval.json"
    spent = {"evaluated_on": today, "questions": 100, "mean_cost_usd": 0.0975}
    _summary(path, accuracy={"openai-gpt-x": spent})  # $9.75 today
    assert acc.battery.spend_on(path, today) == pytest.approx(9.75)
    assert _run(acc, monkeypatch, path, "--max-usd", "10") == 0
    assert _run(acc, monkeypatch, path, "--max-usd", "20", "--month-max-usd", "10") == 0
    assert LUNA not in json.loads(path.read_text())["accuracy"]
    assert _run(acc, monkeypatch, path, "--max-usd", "20", "--month-max-usd", "25") == 100
