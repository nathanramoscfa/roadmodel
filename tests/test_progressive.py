"""Offline reconstructions, simulated paid runs and rollout gates for both capabilities."""

from __future__ import annotations

import hashlib
import json
import re
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "update"))
import benchmark_forms as forms  # noqa: E402
import measure_long_context as runner  # noqa: E402
import measure_progressive as rollout  # noqa: E402


def test_pinned_forms() -> None:
    # Level 1 is pinned to the first real pilot. Images, prompts and keys must match.
    assert (
        forms.fingerprint(forms.forms("vision", 1))
        == "a7229eb121f05bd0b00e74ee77348ff79f1633d55d5ee9364ad3ee340e819a60"
    )
    boards = [asdict(forms.board(n, f)) for n in forms.LEVELS for f in forms.FORMS]
    assert (
        hashlib.sha256(json.dumps(boards, sort_keys=True).encode()).hexdigest()
        == "48ece93ead5c24364e0e431e3e5d769b273d9607891262a53bda78a9a96b5087"
    )
    assert (
        forms.fingerprint([p for n in forms.LEVELS for p in forms.forms("long", n)])
        == "d1a44009265a1f9c1eadcf0a135aa20da5c18d2288410a90361afa5dde67c539"
    )


@pytest.mark.parametrize("level", forms.LEVELS)
def test_log_answers_reconstructed_from_prompt(level: int) -> None:
    cases = forms.forms("long", level)
    assert len({p.prompt for p in cases}) == 4
    for p in cases:
        table: dict[str, list[str]] = {}
        for line in p.prompt.splitlines():
            if " = " in line:
                name, value = line.split(" = ")
                table.setdefault(name, []).append(value)
        queries = p.prompt.splitlines()[-2][15:-1].split(", ")
        assert len(queries) == 8
        for i, name in enumerate(queries):
            for _ in range(level + 2):
                assert len(table[name]) == (1 if i < 4 else level + 3)
                name = table[name][-1]
            assert name == p.answers[i]
        assert runner.score(json.dumps(p.answers), p.answers) == 8


@pytest.mark.parametrize("level", forms.LEVELS)
def test_board_keys_from_visible_geometry(level: int) -> None:
    cases = forms.forms("vision", level)
    assert cases[0].image != cases[1].image
    assert forms.fingerprint(cases) == forms.fingerprint(forms.forms("vision", level))
    for case in cases:
        b = forms.board(level, case.form)
        assert case.image and case.image.startswith(b"\x89PNG")
        seen = set()
        for i, line in enumerate(case.prompt.splitlines()[1:-1]):
            nums = [int(v) for v in re.findall(r"\d+", line)][1:]
            if i < 4:
                w, steps, end = nums
                marker = ord(line.split("start on ")[1][0]) - 65
                bars = b.series[w - 1]
                below = sorted((h for h in bars if h < bars[marker]), reverse=True)
                value = b.series[end - 1][bars.index(below[steps - 1])]
            elif i < 8:
                row, steps = nums
                for _ in range(steps):
                    row = b.following[row - 1] + 1
                value = b.cells[row - 1][ord(line[-2]) - 65]
            else:
                code, steps = nums
                pos = b.codes.index(code)
                for _ in range(steps):
                    assert pos not in seen
                    seen.add(pos)
                    nxt = b.moves[pos]
                    assert (
                        abs(nxt // b.cols - pos // b.cols) + abs(nxt % b.cols - pos % b.cols) == 1
                    )
                    pos = nxt
                assert pos not in seen
                seen.add(pos)
                value = b.codes[pos]
            assert str(value) == case.answers[i]
        assert len(case.answers) == 12


def make_record(kind: str, a: int, b: int) -> dict[str, Any]:
    runs = []
    for f, total in enumerate((a, b), 1):
        for target in (0,) if kind == "vision" else runner.SIZES:
            parts = [max(0, min(4, total - 4 * i)) for i in range(2 if target else 3)]
            total -= sum(parts)
            runs.append(
                dict(
                    form=f,
                    target=target,
                    task="chains" if target else "board",
                    tokens=target or 2000,
                    parts=parts,
                    correct=sum(parts),
                )
            )
    return dict(model="route", effort="low", date="2026-12-22", runs=runs)


@pytest.mark.parametrize("kind", rollout.KINDS)
def test_promotion_requires_full_coverage_repeatability_and_less_saturation(kind: str) -> None:
    current = {str(i) for i in range(12)}
    prior = {m: (24 if int(m) < 3 else 19, 24) for m in current}
    assert rollout.saturated(prior)
    assert not rollout.saturated(dict(list(prior.items())[:9]))
    assert not rollout.saturated({**prior, "1": (23, 24)})
    clean = {m: make_record(kind, int(m) + 1, int(m) + 1) for m in current}
    assert rollout.eligible(kind, prior, {"models": clean})
    for bad in [
        {m: r for m, r in clean.items() if m != "0"},
        {m: make_record(kind, int(m) + 1, 12 - int(m)) for m in current},
        {m: make_record(kind, 6, 6) for m in current},
        {m: make_record(kind, 11, 11) if int(m) < 3 else r for m, r in clean.items()},
    ]:
        assert not rollout.eligible(kind, prior, {"models": bad})
    for change in [{"parts": [-1, 3]}, {"tokens": 0}, {"correct": 9}, {"form": 2}]:
        row = make_record(kind, 8, 10)
        row["runs"][0].update(change)
        with pytest.raises(ValueError):
            rollout.checked(kind, row)


def test_failed_trials_and_version_isolation() -> None:
    section: dict[str, Any] = {"active": 0, "levels": {}}
    doc = {"models": {str(i): {"runs": [{"bars": 8, "table": 8, "shapes": 8}]} for i in range(10)}}
    current = set(doc["models"])
    for n in forms.LEVELS:
        assert rollout.plan("vision", section, doc, current)[1] == n
        entry, _ = rollout.level_doc(section, "vision", n)
        entry["models"] = {m: make_record("vision", 12, 12) for m in current}
    assert rollout.plan("vision", section, doc, current)[1] is None
    entry["digest"] = "changed"
    with pytest.raises(ValueError, match="inputs changed"):
        rollout.level_doc(section, "vision", 4)


@pytest.mark.parametrize(
    ("balance", "remaining", "expected"),
    [
        (5.999, None, 1.999),
        (5.0, None, 1.0),
        (4.80, None, 0.80),
        (4.00, None, 0),
        (3.99, None, 0),
        (5.99, 0.25, 0.25),
        (54.99, None, 9.99),
    ],
)
def test_auto_top_up_does_not_expand_the_grant(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    balance: float,
    remaining: float | None,
    expected: float,
) -> None:
    monkeypatch.setattr(runner, "CACHE", tmp_path)
    runner.save(tmp_path / "usage.json", {"prior": {"usd": 6.63}})

    def get(url: str, **kwargs: Any) -> runner.requests.Response:
        data = (
            {"total_credits": 60, "total_usage": 60 - balance}
            if url.endswith("/credits")
            else {"limit_remaining": remaining}
        )
        response = runner.requests.Response()
        response.status_code = 200
        response._content = json.dumps({"data": data}).encode()
        return response

    monkeypatch.setattr(runner.requests, "get", get)
    assert rollout.opening_cap(16.62, {}) == pytest.approx(6.63 + expected)


def test_delayed_credit_reports_do_not_reset_the_opening_cap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(runner, "CACHE", tmp_path)
    monkeypatch.setattr(runner, "headroom", lambda _: 0.007)
    runner.save(tmp_path / "usage.json", {"old": {"usd": 6.62}})
    assert rollout.opening_cap(16.62, {}) == pytest.approx(6.627)
    assert rollout.opening_cap(6.623, {}) == 6.623
    monkeypatch.setattr(runner, "headroom", lambda _: -0.01)
    assert rollout.opening_cap(16.62, {}) == 6.62


def test_local_grant_never_resets(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(runner, "CACHE", tmp_path)
    monkeypatch.setattr(rollout, "APPROVAL", tmp_path / "grant.json")
    runner.save(rollout.APPROVAL, {"opening_usd": 6.5, "additional_usd": 10})
    with pytest.raises(FileNotFoundError):
        rollout.limit()
    runner.save(tmp_path / "usage.json", {})
    with pytest.raises(ValueError):
        rollout.limit()
    for used in (6.5, 10, 16.5):
        runner.save(tmp_path / "usage.json", {"prior": {"usd": used}})
        assert rollout.limit() == 16.5
    for amount in ("nan", 0, 11):
        runner.save(rollout.APPROVAL, {"opening_usd": 6.5, "additional_usd": amount})
        with pytest.raises(ValueError):
            rollout.limit()


@pytest.mark.skipif(sys.platform == "win32", reason="The live ledger uses flock")
def test_end_to_end_refill_recovery_promotion_and_new_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(rollout, "DOC", tmp_path / "progressive.json")
    monkeypatch.setattr(runner, "DOC", tmp_path / "logs.json")
    monkeypatch.setattr(runner, "VISION_DOC", tmp_path / "vision.json")
    monkeypatch.setattr(runner, "CACHE", tmp_path)
    monkeypatch.setattr(runner, "headroom", lambda _: 100)
    routes = {str(i): runner.Route(f"vendor/{i}", "low", 0.5, 3, True) for i in range(10)}
    bases = {
        "vision": {"protocol": runner.VISION_VERSION, "models": {}, "text_only": []},
        "long": {"protocol": runner.VERSION, "models": {}},
    }
    snapshot = {k: {"active": 0, "levels": {}} for k in rollout.KINDS}
    calls = []

    def request(
        headers: dict[str, str], route: runner.Route, case: runner.Probe, hold: float, output: int
    ) -> dict[str, Any]:
        calls.append((route.model, case.form, case.size, output))
        if route.model == "vendor/1" and case.form == 1 and case.size == 0 and output == 2048:
            return {"usd": 0.001, "finish": "length"}
        hits = int(route.model.split("/")[1]) if case.form else len(case.answers)
        content = [a if i < hits else "unknown" for i, a in enumerate(case.answers)]
        payload = {
            "model": route.model,
            "usage": {"prompt_tokens": case.size or 1800, "completion_tokens": 100},
            "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(content)}}],
        }
        return {
            "usd": 0.001,
            "result": runner.result(payload, route, case, output),
            "date": "2026-12-22",
        }

    monkeypatch.setattr(runner, "request_case", request)

    def refresh(cap: float = 10) -> None:
        rollout.refresh(snapshot, bases, set(routes), routes, cap, {})

    refresh(0.00001)
    assert not calls
    refresh()
    assert all(snapshot[k]["active"] == 1 for k in rollout.KINDS)
    assert calls.count(("vendor/1", 1, 0, runner.RECOVERY_OUTPUT)) == 1
    # 7 baseline prompts and 6 trial prompts per route, plus one retry.
    assert len(calls) == 131
    refresh()
    assert len(calls) == 131
    routes["10"] = runner.Route("vendor/10", "low", 0.5, 3, False)
    refresh()
    # The new perfect model takes Long ctx from 2/10 to 3/11, which
    # triggers a level 2 trial for all eleven, but does not split the tie.
    assert len(calls) == 135 + 11 * 4 and all(c[2] for c in calls[131:])
    assert snapshot["long"]["active"] == 1
    assert len(snapshot["long"]["levels"]["2"]["models"]) == 11
    assert "10" in snapshot["long"]["levels"]["1"]["models"]
    assert "10" in bases["vision"]["text_only"]
    rollout.verify_promotions("long", snapshot["long"], bases["long"])
    del snapshot["long"]["levels"]["1"]["models"]["4"]
    with pytest.raises(ValueError, match="reproduce"):
        rollout.verify_promotions("long", snapshot["long"], bases["long"])


def test_deployed_versions_and_dry_plan(monkeypatch: pytest.MonkeyPatch) -> None:
    snapshot = json.loads(rollout.DOC.read_text())
    for k in rollout.KINDS:
        section = snapshot[k]
        assert section["active"] == 0 or str(section["active"]) in section["levels"]
        for n, level in section["levels"].items():
            assert int(n) in forms.LEVELS and len(level["digest"]) == 64
            for row in level["models"].values():
                rollout.checked(k, row)
    monkeypatch.setattr(rollout, "_keychain", lambda _: pytest.fail("accessed credentials"))
    monkeypatch.setattr(runner, "routes", lambda: pytest.fail("made a network call"))
    monkeypatch.setattr(sys, "argv", ["progressive"])
    rollout.main()


def test_final_automatic_retry_requires_confirmed_truncation_and_cannot_repeat() -> None:
    flags = dict(retry=False, recover=True, extended=False, automatic=True)
    for limit, following in [(12288, 32768), (32768, 65536)]:
        state: dict[str, Any] = {"a/recovery": {"finish": "length", "output": limit}}
        assert runner.attempt(state, "a", 2048, **flags) == ("a/recovery/final", following, True)
        state["a/recovery/final"] = {"finish": "length", "output": following}
        assert runner.attempt(state, "a", 2048, **flags) == ("a/recovery/final", 2048, False)
    for record in (
        {"finish": "stop", "result": {"correct": 0}},
        {"error": "Timeout"},
        {"finish": "stop"},
    ):
        assert runner.attempt({"a/recovery": record}, "a", 1024, **flags) == (
            "a/recovery",
            1024,
            False,
        )
    assert runner.attempt({"a/extended": {"finish": "length"}}, "a", 1024, **flags) == (
        "a/extended/64k",
        65536,
        True,
    )


def test_grok_reserves_the_whole_output_window_without_changing_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "current_ids", lambda: {"grok", "other"})
    monkeypatch.setattr(runner.orm, "fetch_entries", lambda: [])
    monkeypatch.setattr(
        runner.orm,
        "map_entries",
        lambda *_: [
            (
                mid,
                dict(
                    id=route,
                    context_length=500000,
                    pricing={"prompt": "0.000002", "completion": "0.000006"},
                ),
            )
            for mid, route in [("grok", "x-ai/grok-4.7"), ("other", "vendor/model")]
        ],
    )
    routes = runner.routes()
    assert routes["grok"].cost(15000, 4096) == pytest.approx(3.03)
    assert routes["other"].cost(15000, 4096) == pytest.approx(0.054576)
    assert runner.payload(routes["grok"], runner.probe("lookup", 4096), 4096)["max_tokens"] == 4096


@pytest.mark.skipif(sys.platform == "win32", reason="The live ledger uses flock")
@pytest.mark.parametrize("cost", [0, 0.5])
def test_unexpected_cost_is_saved_before_halting(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, cost: float
) -> None:
    monkeypatch.setattr(runner, "CACHE", tmp_path)
    monkeypatch.setattr(runner, "DOC", tmp_path / "logs.json")
    monkeypatch.setattr(runner, "headroom", lambda _: 10.0)

    def post(*args: Any, **kwargs: Any) -> runner.requests.Response:
        response = runner.requests.Response()
        response.status_code = 200
        response._content = json.dumps({"usage": {"cost": cost}}).encode()
        return response

    monkeypatch.setattr(runner.requests, "post", post)
    with pytest.raises(RuntimeError, match="cost outside reservation"):
        runner.run({"test": runner.Route("test/model", "low", 1, 4)}, {"models": {}}, 10, {})
    (row,) = json.loads((tmp_path / "usage.json").read_text()).values()
    assert row["error"] == "CostMismatch"
    assert 0 < row["reserved"] < 0.5
    assert row["usd"] == max(row["reserved"], cost)
    assert not runner.DOC.exists()
