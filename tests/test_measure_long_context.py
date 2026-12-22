"""Records v1 can be verified offline. No test calls a model."""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "update"))
import measure_long_context as logs  # noqa: E402

ROUTE = logs.Route("vendor/model", "low", 1, 5)


def test_public_prompts_and_answer_keys() -> None:
    digest = hashlib.sha256()
    for n in logs.SIZES:
        for task in logs.TASKS:
            case = logs.probe(task, n)
            digest.update(case.prompt.encode())
            lines = case.prompt.splitlines()
            records = [line.split(" = ") for line in lines if " = " in line]
            table = dict(records)
            queries = lines[-2].removeprefix("Keys in order: ").removesuffix(".").split(", ")
            assert len(set(queries)) == logs.COUNT
            for q in queries:
                assert sum(k == q for k, _ in records) == (3 if task == "latest" else 1)
            expected = tuple(table[table[q]] if task == "trace" else table[q] for q in queries)
            assert case.answers == expected
            assert logs.score(json.dumps(expected), expected) == logs.COUNT
            guesses = ["unknown", *expected[1:]]
            assert logs.score("```json\n" + json.dumps(guesses).upper() + "\n```", expected) == 7
    # Existing results must never be pooled with altered prompts.
    assert digest.hexdigest() == "f5cd619e476985021a4ba6332d78199805e5e73989639a802d93780b676f76a8"


def response(case: logs.Probe) -> dict[str, Any]:
    return {
        "model": ROUTE.model,
        "usage": {"prompt_tokens": case.size, "completion_tokens": 40},
        "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(case.answers)}}],
    }


def test_only_complete_comparable_responses_are_scored() -> None:
    case = logs.probe("lookup", 4096)
    data = response(case)
    assert logs.result(data, ROUTE, case)["correct"] == 8
    for key, bad in (
        ("prompt_tokens", 100),
        ("prompt_tokens", 50_000),
        ("completion_tokens", 2000),
    ):
        with pytest.raises(ValueError):
            logs.result({**data, "usage": {**data["usage"], key: bad}}, ROUTE, case)
    with pytest.raises(ValueError):
        logs.result({**data, "model": "other"}, ROUTE, case)
    for invalid in ("[]", "prose", "[1]", "{}", json.dumps([None] * 8)):
        with pytest.raises(ValueError):
            logs.score(invalid, case.answers)
    data["choices"][0]["finish_reason"] = "length"
    with pytest.raises(ValueError):
        logs.result(data, ROUTE, case)


def test_snapshot_has_only_full_runs() -> None:
    doc = json.loads(logs.DOC.read_text())
    assert doc["protocol"] == logs.VERSION
    for row in doc["models"].values():
        assert [(r["target"], r["task"]) for r in row["runs"]] == [
            (n, t) for n in logs.SIZES for t in logs.TASKS
        ]
        for sample in row["runs"]:
            assert 0 <= sample["correct"] <= logs.COUNT
            assert sample["target"] * 0.8 <= sample["tokens"] <= sample["target"] * 1.5


def test_dry_run_and_cap_require_explicit_execution(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(logs, "routes", lambda: {"test": ROUTE})
    monkeypatch.setattr(logs, "_keychain", lambda _: pytest.fail("Touched credentials"))
    monkeypatch.setattr(sys, "argv", ["measure"])
    logs.main()
    for args in ([], ["--max-usd", "nan"], ["--max-usd", "0"], ["--max-usd", "7"]):
        monkeypatch.setattr(sys, "argv", ["measure", "--execute", *args])
        with pytest.raises(SystemExit):
            logs.main()


@pytest.mark.skipif(sys.platform == "win32", reason="The live measurement ledger uses flock")
def test_reserve_resume_retry_and_publish(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(logs, "CACHE", tmp_path)
    monkeypatch.setattr(logs, "DOC", tmp_path / "snapshot.json")
    monkeypatch.setattr(logs, "headroom", lambda _: 1)
    calls = []

    def request(
        headers: dict[str, str], route: logs.Route, case: logs.Probe, hold: float, output: int
    ) -> dict[str, Any]:
        calls.append((case.task, case.size, output))
        if len(calls) == 2:
            return {"usd": hold}
        return {
            "usd": 0.01,
            "date": "2026-12-21",
            "result": logs.result(response(case), route, case),
        }

    monkeypatch.setattr(logs, "request_case", request)
    doc: dict[str, Any] = {"models": {"prior": {}}}
    todo = {"test": ROUTE}
    logs.run(todo, doc, 0.001, {})
    assert not calls
    logs.run(todo, doc, 1, {})
    logs.run(todo, doc, 1, {})
    assert len(calls) == 2
    assert "test" not in doc["models"]
    assert doc["incomplete"]["test"] == "unavailable"
    logs.run(todo, doc, 1, {}, retry=True)
    assert "test" not in doc["incomplete"]
    assert calls[2] == ("trace", 4096, logs.RETRY_OUTPUT)
    assert len(calls) == 7
    published = json.loads(logs.DOC.read_text())["models"]
    assert "prior" in published and len(published["test"]["runs"]) == 6
    assert sum(x["usd"] for x in json.loads((tmp_path / "usage.json").read_text()).values()) > 0.06


def test_request_limits_and_transport_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    case = logs.probe("lookup", 4096)
    payload = logs.payload(ROUTE, case)
    assert payload["provider"]["max_price"] == {"prompt": 1, "completion": 5, "request": 0}
    assert payload["max_tokens"] == logs.OUTPUT
    assert payload["reasoning"] == {"effort": "low"}

    def timeout(*args: Any, **kwargs: Any) -> None:
        assert not kwargs["allow_redirects"]
        raise logs.requests.Timeout()

    monkeypatch.setattr(logs.requests, "post", timeout)
    assert logs.request_case({}, ROUTE, case, 0.5, logs.OUTPUT) == {"usd": 0.5, "error": "Timeout"}
