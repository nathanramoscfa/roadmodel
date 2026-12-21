#!/usr/bin/env python3
"""Measure how many output tokens each model spends at each effort.

The frontier's price axis is a model's blended list price times the tokens it
draws at the effort it runs (src/roadmodel/scoring.py ``frontier_price``). A
per-token price is the same at every effort (Artificial Analysis lists one
price for every effort row), so the cost of running a model at a higher
effort is all in the extra tokens. Those are not published anywhere we may
read them: AA's API carries no token counts, and its Terms of Use (§3.3)
forbid scraping the site that shows them. So this script measures them.

    python update/measure_effort_tokens.py --plan          # what would run
    python update/measure_effort_tokens.py                 # run + write the file
    python update/measure_effort_tokens.py --summarize     # rewrite from saved runs
    python update/measure_effort_tokens.py --models gpt-6-luna --levels low,high

Every current catalog model with an AA Intelligence Index runs a fixed probe
set (``PROBES``, eight short tasks across the categories) ``--samples`` times
at every ladder effort its lane can set: a roadmap ladder can show a model at
any level of its dial (a lower rung steps one level down, a phase session's
Quality runs at the top), not only at the efforts AA measured. One lane per
model:

- ``claude-code``: Anthropic models, ``claude -p --effort <level>`` on the
  operator's Claude subscription, isolated from settings, hooks, MCP and
  tools so a probe draws a few thousand input tokens, not fifty.
- ``codex``: the GPT models a ChatGPT sign-in runs (``CODEX_MODELS``),
  ``codex exec -c model_reasoning_effort=<level>`` on the operator's ChatGPT
  plan. Codex before 0.162 cannot run GPT-6.1 Sol on a ChatGPT account;
  ``--codex-bin`` points at a current one.
- ``openrouter``: everything else, ``reasoning.effort`` on OpenRouter's chat
  endpoint, paid per token; ``--max-usd`` stops new OpenRouter calls once
  this invocation's reported cost reaches it.

An effort a lane cannot set (OpenRouter's ``supported_efforts``) is skipped.
Runs go out first sample first, so a cap that stops the OpenRouter lane
leaves each of its efforts measured once. Each run is appended to ``--runs``
as one JSON line, and a run already there is not repeated, so an interrupted
measurement resumes.

Then up to ``--rounds`` top-up rounds: an effort whose price (scoring's
``effort_price``: the input share fixed, the output share scaled by the
tokens) is not yet known to within ``--target`` (the 90% half-width,
relative) gets more samples per probe, up to ``--max-samples``. Only the
noisy efforts are re-run, so the precision costs little.

docs/effort-tokens.json then holds, per model and effort, the mean output
tokens per probe (reasoning included), its ``ci90`` (that 90% half-width,
relative to the mean) and its ``multiplier``: that mean, fitted so it never
falls as the effort rises, over the reference: what a typical model writes
at ``high``, the median across the measured models when the probe set was
set (673 tokens over 23 models, 2026-10-09), kept while it is unchanged so
measuring more models moves no price. A typical model at high reads 1.0.
``derived`` fills every ladder level a lane cannot measure from the model's
measured ones, and ``settable`` lists the levels each model's own API offers
(scoring.token_use, scoring.settable_levels). An effort needs at least ``MIN_SUCCESS_SHARE``
of the probes to have a successful run to be written.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeGuard

import requests

UPDATE_DIR = Path(__file__).resolve().parent
REPO_ROOT = UPDATE_DIR.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from roadmodel import series  # noqa: E402

BENCH_PATH = REPO_ROOT / "docs" / "benchmarks.json"
CATALOG_PATH = REPO_ROOT / "docs" / "catalog.json"
ESTIMATES_PATH = REPO_ROOT / "docs" / "index-estimates.json"
OUT_PATH = REPO_ROOT / "docs" / "effort-tokens.json"
RUNS_PATH = Path.home() / ".cache" / "roadmodel" / "effort-token-runs.jsonl"
OR_MODELS_URL = "https://openrouter.ai/api/v1/models"
OR_CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
USER_AGENT = "roadmodel-updater/1.0 (+https://github.com/nathanramoscfa/roadmodel)"

SCHEMA_VERSION = 1
# The scorer's effort ladder (scoring.EFFORT_LADDER): the levels a pick runs at.
LEVELS: tuple[str, ...] = ("low", "medium", "high", "xhigh", "max")
REFERENCE_LEVEL = "high"
MIN_SUCCESS_SHARE = 0.75
CALL_TIMEOUT_S = 1200
# The 90% two-sided normal quantile: ``ci90`` is this many standard errors.
Z90 = 1.645
# Each catalog surface whose dial a lane runs: the levels it documents for a
# model are the levels that lane measures it at.
LANE_DIALS: dict[str, str] = {"claude-code": "claude-code", "codex": "codex-cli"}
# What one OpenRouter probe costs before any run of the model is saved: a
# probe's prompt and answer, in tokens (the measured runs average about this).
EST_PROMPT_TOKENS = 600
EST_OUTPUT_TOKENS = 1500
# The GPT models a ChatGPT sign-in runs in Codex (Codex's own model list for
# the account, plus GPT-6.1 Sol, which needs Codex 0.162 or later).
CODEX_MODELS: frozenset[str] = frozenset(
    {
        "gpt-5.5",
        "gpt-5.6-luna",
        "gpt-5.6-sol",
        "gpt-5.6-terra",
        "gpt-6-astra",
        "gpt-6-luna",
        "gpt-6-sol",
        "gpt-6.1-sol",
    }
)
# Models run on their subscription lane AND on OpenRouter, at these efforts,
# to measure how the lanes differ: the same model draws more tokens through
# OpenRouter's bare API than inside a coding agent (about 1.3x), and the
# OpenRouter-only models are scaled by that before they are compared.
CALIBRATION_MODELS: tuple[str, ...] = ("claude-sonnet-5-5", "gpt-5.5", "gpt-6-luna", "gpt-6.1-sol")
CALIBRATION_LEVELS: tuple[str, ...] = ("low", "medium", "high", "xhigh")
LANE_WORKERS: dict[str, int] = {"claude-code": 3, "codex": 4, "openrouter": 8}

PREAMBLE = "Be concise.\n\n"
# Codex is the one lane whose agent can run commands; the others run with no
# tools. (xAI refuses a prompt that carries this line, so it is Codex's only.)
CODEX_PREAMBLE = "Answer from your own reasoning: do not run commands or create files.\n"
_CONTRACT = """\
MASTER SERVICES AGREEMENT (excerpt)

1. Parties. This Agreement is made on 14 March 2026 between Halvorsen Freight AS, a company
registered in Norway ("Customer"), and Brightline Data Systems Ltd, a company registered in
Ireland ("Supplier").

2. Term. The Agreement starts on 1 April 2026 and runs for an initial term of thirty-six (36)
months. It renews automatically for successive twelve (12) month periods unless either party
gives written notice of non-renewal at least ninety (90) days before the end of the then-current
term.

3. Fees. Customer shall pay a platform fee of EUR 18,500 per month, invoiced quarterly in
advance. Usage above 40 million API calls in a calendar month is charged at EUR 0.12 per
thousand calls, invoiced monthly in arrears. Invoices are payable within forty-five (45) days.
Late amounts bear interest at 1.5% per month.

4. Service Levels. Supplier shall make the platform available 99.9% of each calendar month,
excluding scheduled maintenance notified at least five (5) business days in advance. For each
full 0.1% below that level, Customer receives a service credit of 5% of that month's platform
fee, capped at 30%. Service credits are Customer's sole remedy for availability failures, except
where availability falls below 97% in two consecutive months, in which case Customer may
terminate under clause 9.2.

5. Data Protection. Supplier processes personal data only on Customer's documented
instructions and shall notify Customer of a personal data breach without undue delay and in any
event within thirty-six (36) hours of becoming aware of it. Supplier shall not transfer personal
data outside the European Economic Area without Customer's prior written consent.

6. Liability. Each party's total liability under this Agreement in any contract year is limited to
the fees paid or payable in the twelve (12) months before the event giving rise to the claim. The
cap does not apply to breaches of clause 5, to either party's indemnity obligations, or to
liability that cannot be limited by law; for breaches of clause 5 the cap is three (3) times
that amount.

7. Governing Law. This Agreement is governed by the laws of England and Wales, and the courts of
London have exclusive jurisdiction.

9.2 Termination for Cause. Either party may terminate this Agreement with immediate effect by
written notice if the other party commits a material breach that is not remedied within thirty
(30) days of written notice of it.
"""

# id, task. Fixed: changing a probe changes ``probe_set_sha256`` and every
# saved run is then measured again.
PROBES: tuple[tuple[str, str], ...] = (
    (
        "dice",
        "A fair six-sided die is rolled repeatedly until the running total is at least 10. "
        "What is the probability that the final total is exactly 10? Give the exact fraction "
        "and one sentence of justification.",
    ),
    (
        "zeros",
        "What is the smallest positive integer n such that n! has at least 100 trailing zeros? "
        "Give n and a one-line check.",
    ),
    (
        "intervals",
        "Write a Python function `merge_intervals(intervals: list[tuple[int, int]]) -> "
        "list[tuple[int, int]]` that merges overlapping and touching closed intervals, plus "
        "three assert-based tests covering edge cases. Reply with the code only.",
    ),
    (
        "lru-bug",
        "This LRU cache has bugs. Name each bug in one line, then give the corrected class.\n\n"
        "```python\n"
        "class LRU:\n"
        "    def __init__(self, cap):\n"
        "        self.cap = cap\n"
        "        self.d = {}\n"
        "        self.order = []\n"
        "    def get(self, k):\n"
        "        if k in self.d:\n"
        "            self.order.append(k)\n"
        "            return self.d[k]\n"
        "        return -1\n"
        "    def put(self, k, v):\n"
        "        if len(self.d) > self.cap:\n"
        "            old = self.order.pop()\n"
        "            del self.d[old]\n"
        "        self.d[k] = v\n"
        "        self.order.append(k)\n"
        "```",
    ),
    (
        "migration",
        "Give a 6-step plan to migrate a Postgres-backed Django app from a single VM to "
        "Kubernetes with zero downtime, naming the main risk at each step.",
    ),
    (
        "tool-plan",
        "You are an agent with these tools: search_orders(customer_email) -> list of "
        "{order_id, status, total}; get_order(order_id) -> {items, shipped_at, carrier}; "
        "refund(order_id, amount, reason); send_email(to, subject, body). A customer, "
        "ana@example.com, writes that one of her two recent orders arrived damaged but does not "
        "say which. Give the ordered list of tool calls you would make, as a JSON array of "
        "{tool, args, why}, stopping where you would need her answer.",
    ),
    (
        "contract",
        _CONTRACT + "\nFrom the excerpt above, return JSON with these keys: initial_term_months, "
        "notice_days_for_non_renewal, monthly_platform_fee_eur, max_service_credit_pct, "
        "breach_notification_hours, liability_cap_for_data_breach (a short phrase), "
        "governing_law. Then list any clause that lets Customer terminate early, in one line.",
    ),
    (
        "latency",
        "Explain to a product manager the difference between p50 and p99 latency, and why p99 "
        "matters more for a service that fans one request out to 50 backends. Under 150 words.",
    ),
)


def probe_set_sha256() -> str:
    blob = json.dumps([PREAMBLE, CODEX_PREAMBLE, PROBES], sort_keys=True).encode()
    return hashlib.sha256(blob).hexdigest()


@dataclass(frozen=True)
class Job:
    model_id: str
    level: str
    lane: str
    target: str  # the lane's model id
    probe: str
    sample: int
    # A run of a subscription-lane model on OpenRouter, measuring the lane.
    calibration: bool = False
    # A run scheduled purely for API output-speed timing (e.g. a Codex model
    # timed on OpenRouter's API lane so it never shifts Codex effort-token counts).
    speed_only: bool = False

    @property
    def key(self) -> str:
        base = f"{self.model_id}|{self.level}|{self.probe}|{self.sample}"
        if self.speed_only:
            return f"{base}|speed"
        return f"{base}|calibration" if self.calibration else base


MIN_SPEED_TOKENS = 10
MIN_SPEED_SECONDS = 0.1
# Lanes that hit a model's API endpoint directly rather than a consumer coding
# harness; preferred for output-speed aggregation when present.
API_SPEED_LANES: frozenset[str] = frozenset({"openrouter", "claude-code"})


def _calc_tps(tokens: int | None, elapsed_s: float | None) -> float | None:
    if tokens is None or elapsed_s is None:
        return None
    if tokens < MIN_SPEED_TOKENS or elapsed_s < MIN_SPEED_SECONDS:
        return None
    return round(tokens / elapsed_s, 1)


def _is_valid_number(value: Any) -> TypeGuard[int | float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _effective_tps(rows: Iterable[dict[str, Any]]) -> tuple[float | None, int]:
    """Effective end-to-end output throughput (tokens/s) across successful timed
    runs.

    Uses total ``output_tokens / duration_s`` whenever both fields are recorded
    so providers that hide or buffer reasoning tokens until a short final SSE
    burst are measured on the same footing as streaming providers, and short
    prefill-dominated probes do not outweigh long generation probes. Falls back
    to the median of ``output_tokens_per_second`` for legacy rows without
    ``duration_s``.
    """
    tot_toks = 0
    tot_dur = 0.0
    dur_runs = 0
    fallback_tps: list[float] = []
    for r in rows:
        if r.get("error") is not None:
            continue
        toks = r.get("output_tokens")
        dur = r.get("duration_s")
        if (
            _is_valid_number(toks)
            and _is_valid_number(dur)
            and int(toks) >= MIN_SPEED_TOKENS
            and float(dur) >= MIN_SPEED_SECONDS
        ):
            tot_toks += int(toks)
            tot_dur += float(dur)
            dur_runs += 1
            continue
        tps = r.get("output_tokens_per_second")
        if _is_valid_number(tps) and float(tps) > 0:
            fallback_tps.append(float(tps))
    if dur_runs and tot_dur >= MIN_SPEED_SECONDS:
        return round(tot_toks / tot_dur, 1), dur_runs
    if fallback_tps:
        return round(statistics.median(fallback_tps), 1), len(fallback_tps)
    return None, 0


@dataclass(frozen=True)
class RunResult:
    output_tokens: int | None
    cost_usd: float = 0.0
    error: str | None = None
    truncated: bool = False
    duration_s: float | None = None
    ttft_s: float | None = None
    output_tokens_per_second: float | None = None


# --- planning -----------------------------------------------------------------


def measured_levels(row: dict[str, Any]) -> list[str]:
    """The ladder levels AA measured a model at: its headline row's effort and
    each ``effort_variants`` level, lowest first. Empty when AA names one or
    no effort (nothing to compare a multiplier across)."""
    levels = set(row.get("effort_variants") or {})
    headline_lv = row.get("effort") or row.get("aa_effort")
    if headline_lv:
        levels.add(str(headline_lv))
    out = [lv for lv in LEVELS if lv in levels]
    return out if len(out) > 1 else []


def codex_models(catalog: dict[str, Any] | None) -> frozenset[str]:
    """The GPT models Codex CLI runs, read dynamically from ``codex-cli`` in
    ``catalog['access_methods']`` when present, else :data:`CODEX_MODELS`."""
    if catalog:
        for method in catalog.get("access_methods", []):
            if method.get("id") == "codex-cli":
                supported = method.get("supports_models")
                if isinstance(supported, list) and supported:
                    return frozenset(str(m) for m in supported)
    return CODEX_MODELS


def ladder_models(
    catalog: dict[str, Any],
    bench: dict[str, Any],
    estimates: dict[str, Any] | None = None,
) -> list[str]:
    """The catalog models a ladder can show: every one not superseded or
    retiring that carries an AA Intelligence Index or a launch-table estimate."""
    rows = bench.get("models") or {}
    est_rows = (estimates or {}).get("models") or {}
    out = []
    for m in catalog.get("models", []):
        mid = str(m.get("id", ""))
        if m.get("superseded_by") or m.get("retires_on"):
            continue
        evals = (rows.get(mid) or {}).get("evaluations") or {}
        has_index = isinstance(
            evals.get("eci")
            if "eci" in evals
            else evals.get("artificial_analysis_intelligence_index"),
            int | float,
        )
        est = est_rows.get(mid) or {}
        has_est = isinstance(est.get("index"), int | float)
        if has_index or has_est:
            out.append(mid)
    return sorted(out)


def headline_efforts(
    catalog: dict[str, Any],
    bench: dict[str, Any],
    estimates: dict[str, Any] | None = None,
) -> dict[str, set[str]]:
    """The headline and AA-measured effort levels across every live model in
    ``catalog`` (including superseded models until their leave date)."""
    rows = bench.get("models") or {}
    est_rows = (estimates or {}).get("models") or {}
    out: dict[str, set[str]] = {}
    for m in catalog.get("models", []):
        mid = str(m.get("id", ""))
        if not mid:
            continue
        levels: set[str] = set()
        b = rows.get(mid) or {}
        b_effort = b.get("effort") or b.get("aa_effort")
        if b_effort in LEVELS:
            levels.add(str(b_effort))
        for lv in b.get("effort_variants") or {}:
            if lv in LEVELS:
                levels.add(str(lv))
        e = est_rows.get(mid) or {}
        if e.get("effort") in LEVELS:
            levels.add(str(e["effort"]))
        if levels:
            out[mid] = levels
    return out


def dial_levels(catalog: dict[str, Any], method_id: str, model_id: str) -> list[str]:
    """The ladder levels ``method_id``'s dial documents for ``model_id``
    (scoring.native_levels): its ``effort_levels_by_model`` entry where the
    surface's docs distinguish models, else its ``effort_levels``."""
    for method in catalog.get("access_methods", []):
        if method.get("id") != method_id:
            continue
        by_model = method.get("effort_levels_by_model")
        levels = (
            by_model.get(model_id) if isinstance(by_model, dict) else method.get("effort_levels")
        )
        return [lv for lv in LEVELS if lv in (levels or [])]
    return []


def lane_for(model_id: str, creator: str = "", catalog: dict[str, Any] | None = None) -> str:
    if creator.lower() == "anthropic" or model_id.startswith("claude-"):
        return "claude-code"
    if model_id in codex_models(catalog):
        return "codex"
    return "openrouter"


def claude_code_id(model_id: str) -> str:
    """Claude Code's id for a catalog id: dots become dashes."""
    return model_id.replace(".", "-")


def openrouter_routes() -> dict[str, tuple[str, list[str]]]:
    """Catalog id -> (OpenRouter id, the efforts it accepts), for every
    catalogued model OpenRouter routes as text."""
    sys.path.insert(0, str(UPDATE_DIR))
    import extract_openrouter_models as orm  # noqa: PLC0415

    entries = orm.fetch_entries()
    selector = (REPO_ROOT / "docs" / "model-selector.txt").read_text()
    out: dict[str, tuple[str, list[str]]] = {}
    for mid, entry in orm.map_entries(entries, selector, orm.load_exceptions()):
        if mid in out:
            continue
        reasoning = entry.get("reasoning") or {}
        efforts = reasoning.get("supported_efforts") if isinstance(reasoning, dict) else None
        out[mid] = (str(entry["id"]).split(":", 1)[0], [str(e) for e in efforts or []])
    return out


def plan(
    bench: dict[str, Any],
    catalog: dict[str, Any],
    *,
    samples: int,
    models: set[str] | None,
    levels: set[str] | None,
    routes: dict[str, tuple[str, list[str]]],
    estimates: dict[str, Any] | None = None,
) -> tuple[list[Job], dict[str, str]]:
    """Every run to make, and why each ladder model left out is: each model
    :func:`ladder_models` names, at every ladder level its lane can set."""
    jobs: list[Job] = []
    skipped: dict[str, str] = {}
    rows = bench.get("models", {})
    for mid in ladder_models(catalog, bench, estimates):
        if models is not None and mid not in models:
            continue
        row_m = rows.get(mid) or {}
        lane = lane_for(mid, str(row_m.get("creator") or row_m.get("aa_creator") or ""), catalog)
        target = mid
        if lane == "openrouter":
            if mid not in routes:
                skipped[mid] = "no lane serves it (not on OpenRouter, no subscription lane)"
                continue
            target, accepted = routes[mid]
            lvls = [lv for lv in LEVELS if lv in accepted]
            for lv in LEVELS:
                if lv not in accepted:
                    skipped[f"{mid}@{lv}"] = "OpenRouter cannot set this effort"
        else:
            if lane == "claude-code":
                target = claude_code_id(mid)
            lvls = dial_levels(catalog, LANE_DIALS[lane], mid)
        if len(lvls) < 2:
            skipped[mid] = f"its lane sets {lvls or 'no'} efforts"
            continue
        for lv in lvls:
            if levels is not None and lv not in levels:
                continue
            for probe, _ in PROBES:
                for s in range(samples):
                    jobs.append(Job(mid, lv, lane, target, probe, s))
    for mid in CALIBRATION_MODELS:
        row = bench.get("models", {}).get(mid)
        if row is None or mid not in routes or (models is not None and mid not in models):
            continue
        target, accepted = routes[mid]
        for lv in measured_levels(row):
            if lv in CALIBRATION_LEVELS and lv in accepted and (levels is None or lv in levels):
                for probe, _ in PROBES:
                    jobs.append(Job(mid, lv, "openrouter", target, probe, 0, calibration=True))
    # Every first sample before any second, so a spend cap that stops the
    # OpenRouter lane early still leaves each of its efforts measured once.
    jobs.sort(key=lambda j: j.sample)
    return jobs, skipped


# --- lanes ----------------------------------------------------------------------


def _prompt(probe: str, lane: str = "") -> str:
    return (CODEX_PREAMBLE if lane == "codex" else "") + PREAMBLE + dict(PROBES)[probe]


def run_claude_code(job: Job, claude_bin: str) -> RunResult:
    t_start = time.monotonic()
    with tempfile.TemporaryDirectory() as cwd:
        proc = subprocess.run(  # noqa: S603 - fixed argv, no shell
            [
                claude_bin,
                "-p",
                "--model",
                job.target,
                "--effort",
                job.level,
                "--output-format",
                "json",
                "--setting-sources",
                "",
                "--strict-mcp-config",
                "--tools",
                "",
                "--no-session-persistence",
            ],
            input=_prompt(job.probe),
            capture_output=True,
            text=True,
            cwd=cwd,
            timeout=CALL_TIMEOUT_S,
            check=False,
        )
    line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith("{")), "")
    if not line:
        return RunResult(None, error=f"exit {proc.returncode}: {proc.stderr.strip()[:200]}")
    data = json.loads(line)
    if data.get("is_error"):
        return RunResult(None, error=str(data.get("result"))[:200])
    # Claude Code also makes small Haiku side calls; count the model's own.
    model_usage = data.get("modelUsage") or {}
    usage = model_usage.get(job.target)
    if not isinstance(usage, dict):
        usage = next(
            (
                v
                for k, v in model_usage.items()
                if isinstance(v, dict)
                and (k.startswith(f"{job.target}-") or k.startswith(f"{job.target}["))
            ),
            None,
        )
    if not isinstance(usage, dict):
        return RunResult(None, error=f"no usage for {job.target}")
    wall_s = time.monotonic() - t_start
    api_ms = data.get("duration_api_ms")
    dur_s = (
        round(float(api_ms) / 1000.0, 3)
        if isinstance(api_ms, (int, float)) and api_ms > 0
        else round(wall_s, 3)
    )
    out_toks = int(usage["outputTokens"])
    return RunResult(
        out_toks,
        truncated=data.get("stop_reason") == "max_tokens",
        duration_s=dur_s,
        output_tokens_per_second=_calc_tps(out_toks, dur_s),
    )


def run_codex(job: Job, codex_bin: str) -> RunResult:
    total = 0
    turns = 0
    error = None
    t_start = time.monotonic()
    t_turn_start: float | None = None
    t_first_item: float | None = None
    t_turn_end: float | None = None
    with tempfile.TemporaryDirectory() as cwd:
        proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
            [
                codex_bin,
                "exec",
                "--json",
                "--skip-git-repo-check",
                "-s",
                "read-only",
                "-m",
                job.target,
                "-c",
                f"model_reasoning_effort={job.level}",
                _prompt(job.probe, "codex"),
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=cwd,
        )
        timer = threading.Timer(CALL_TIMEOUT_S, proc.kill)
        timer.start()
        try:
            if proc.stdout is not None:
                for ln in proc.stdout:
                    now = time.monotonic()
                    try:
                        event = json.loads(ln)
                    except json.JSONDecodeError:
                        continue
                    etype = event.get("type")
                    if etype == "turn.started" and t_turn_start is None:
                        t_turn_start = now
                    elif (
                        etype in ("item.started", "item.updated", "item.completed")
                        and t_first_item is None
                    ):
                        t_first_item = now
                    elif etype == "turn.completed":
                        # output_tokens already includes reasoning_output_tokens.
                        total += int(event["usage"]["output_tokens"])
                        turns += 1
                        t_turn_end = now
                    elif etype in ("turn.failed", "error"):
                        error = str(event.get("error") or event.get("message"))[:200]
            proc.wait(timeout=10)
        finally:
            timer.cancel()
            if proc.poll() is None:
                proc.kill()
                proc.wait()
    if turns == 0:
        return RunResult(None, error=error or f"exit {proc.returncode}")
    t0 = t_turn_start if t_turn_start is not None else t_start
    t1 = t_turn_end if t_turn_end is not None else time.monotonic()
    dur_s = round(max(0.0, t1 - t0), 3)
    ttft_s = (
        round(max(0.0, t_first_item - t0), 3)
        if t_first_item is not None and t_first_item >= t0
        else None
    )
    return RunResult(
        total,
        duration_s=dur_s,
        ttft_s=ttft_s,
        output_tokens_per_second=_calc_tps(total, dur_s),
    )


def _delta_has_output(delta: dict[str, Any]) -> bool:
    return any(
        delta.get(k) for k in ("content", "reasoning", "reasoning_content", "reasoning_details")
    )


def run_openrouter(job: Job, key: str) -> RunResult:
    t_start = time.monotonic()
    response = requests.post(
        OR_CHAT_URL,
        headers={
            "Authorization": f"Bearer {key}",
            "User-Agent": USER_AGENT,
            "X-Title": "roadmodel effort-token measurement",
        },
        json={
            "model": job.target,
            "messages": [{"role": "user", "content": _prompt(job.probe)}],
            **({"reasoning": {"effort": job.level}} if job.level in LEVELS else {}),
            "usage": {"include": True},
            "stream": True,
            "stream_options": {"include_usage": True},
        },
        timeout=CALL_TIMEOUT_S,
        stream=True,
    )
    content_type = (response.headers.get("content-type") or "").lower()
    if response.status_code != 200 or "event-stream" not in content_type:
        data = response.json()
        t_end = time.monotonic()
        if response.status_code != 200 or "error" in data:
            return RunResult(None, error=str(data.get("error") or response.status_code)[:200])
        usage = data.get("usage") or {}
        choice = (data.get("choices") or [{}])[0]
        toks = int(usage["completion_tokens"])
        dur_s = round(max(0.0, t_end - t_start), 3)
        return RunResult(
            toks,
            cost_usd=float(usage.get("cost") or 0.0),
            truncated=choice.get("finish_reason") == "length",
            duration_s=dur_s,
            output_tokens_per_second=_calc_tps(toks, dur_s),
        )

    t_first: float | None = None
    usage_out: dict[str, Any] = {}
    finish_reason: str | None = None
    for raw_line in response.iter_lines(decode_unicode=True):
        line_str = (
            raw_line.decode("utf-8", "replace") if isinstance(raw_line, bytes) else str(raw_line)
        )
        if not line_str or not line_str.startswith("data:"):
            continue
        payload = line_str[5:].strip()
        if not payload or payload == "[DONE]":
            continue
        try:
            chunk = json.loads(payload)
        except json.JSONDecodeError:
            continue
        if "error" in chunk:
            return RunResult(None, error=str(chunk["error"])[:200])
        if isinstance(chunk.get("usage"), dict) and "completion_tokens" in chunk["usage"]:
            usage_out = chunk["usage"]
        choices = chunk.get("choices") or []
        if choices:
            ch = choices[0] or {}
            if ch.get("finish_reason"):
                finish_reason = str(ch["finish_reason"])
            delta = ch.get("delta") or {}
            if isinstance(delta, dict) and _delta_has_output(delta) and t_first is None:
                t_first = time.monotonic()
    t_end = time.monotonic()
    if "completion_tokens" not in usage_out:
        return RunResult(None, error="stream ended without usage")
    toks = int(usage_out["completion_tokens"])
    dur_s = round(max(0.0, t_end - t_start), 3)
    ttft_s = round(max(0.0, t_first - t_start), 3) if t_first is not None else None
    # Use end-to-end duration (not t_last - t_first): usage.completion_tokens
    # includes hidden reasoning tokens generated before the first visible SSE
    # chunk, and some providers buffer completions before flushing in <0.25s.
    return RunResult(
        toks,
        cost_usd=float(usage_out.get("cost") or 0.0),
        truncated=finish_reason == "length",
        duration_s=dur_s,
        ttft_s=ttft_s,
        output_tokens_per_second=_calc_tps(toks, dur_s),
    )


# --- execution ------------------------------------------------------------------


def load_runs(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out = []
    for ln in path.read_text().splitlines():
        if ln.strip():
            out.append(json.loads(ln))
    return out


def execute(
    jobs: list[Job],
    runners: dict[str, Callable[[Job], RunResult]],
    runs_path: Path,
    *,
    sha: str,
    max_usd: float,
    spent_usd: float,
) -> float:
    """Run every job, appending one line per run to ``runs_path``. OpenRouter
    jobs stop starting once their reported cost reaches ``max_usd``. Returns
    the OpenRouter spend, the saved runs' included."""
    lock = threading.Lock()
    spent = [spent_usd]
    runs_path.parent.mkdir(parents=True, exist_ok=True)

    def one(job: Job) -> None:
        if job.lane == "openrouter":
            with lock:
                if spent[0] >= max_usd:
                    return
        try:
            res = runners[job.lane](job)
        except Exception as exc:  # noqa: BLE001 - one failed run is recorded, not fatal
            res = RunResult(None, error=repr(exc)[:200])
        record = {
            "key": job.key,
            "model_id": job.model_id,
            "level": job.level,
            "lane": job.lane,
            "target": job.target,
            "probe": job.probe,
            "sample": job.sample,
            "calibration": job.calibration,
            "output_tokens": res.output_tokens,
            "cost_usd": res.cost_usd,
            "truncated": res.truncated,
            "error": res.error,
            "probe_set_sha256": sha,
            "at": dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        if job.speed_only:
            record["speed_only"] = True
        if res.duration_s is not None:
            record["duration_s"] = res.duration_s
        if res.ttft_s is not None:
            record["ttft_s"] = res.ttft_s
        if res.output_tokens_per_second is not None:
            record["output_tokens_per_second"] = res.output_tokens_per_second
        with lock:
            spent[0] += res.cost_usd
            with runs_path.open("a") as fh:
                fh.write(json.dumps(record) + "\n")
            status = res.output_tokens if res.error is None else f"ERROR {res.error[:80]}"
            print(f"{job.key} [{job.lane}] {status}  (OpenRouter ${spent[0]:.2f})", flush=True)

    pools = {lane: ThreadPoolExecutor(max_workers=n) for lane, n in LANE_WORKERS.items()}
    futures: list[Future[None]] = []
    for job in jobs:
        futures.append(pools[job.lane].submit(one, job))
    for f in futures:
        f.result()
    for p in pools.values():
        p.shutdown()
    return spent[0]


# --- summary --------------------------------------------------------------------


def ci90(per_probe: dict[str, list[int]]) -> float | None:
    """The 90% half-width of the mean over probes (each probe's own mean,
    weighed equally), relative to it: the probe set is fixed, so only the
    spread of a probe's samples is noise. None while no probe has two."""
    noisy = [v for v in per_probe.values() if len(v) > 1]
    mean = statistics.fmean(statistics.fmean(v) for v in per_probe.values())
    if not noisy or mean <= 0:
        return None
    var = sum(statistics.variance(v) / len(v) for v in noisy) / len(per_probe) ** 2
    return Z90 * math.sqrt(var) / mean


def _model_speeds(rows: Iterable[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Per-model effective output tokens/s across successful timed runs.

    Prefers direct API lanes (``openrouter``, ``claude-code``) over the Codex
    CLI consumer backend when a model has API-lane timed runs.
    """
    by_model: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        if r.get("error") is not None:
            continue
        has_dur = (
            _is_valid_number(r.get("output_tokens"))
            and _is_valid_number(r.get("duration_s"))
            and int(r["output_tokens"]) >= MIN_SPEED_TOKENS
            and float(r["duration_s"]) >= MIN_SPEED_SECONDS
        )
        has_tps = (
            _is_valid_number(r.get("output_tokens_per_second"))
            and float(r["output_tokens_per_second"]) > 0
        )
        if has_dur or has_tps:
            by_model.setdefault(str(r["model_id"]), []).append(r)

    out: dict[str, dict[str, Any]] = {}
    for mid, mrows in sorted(by_model.items()):
        api_rows = [r for r in mrows if r.get("lane") in API_SPEED_LANES]
        chosen = api_rows if api_rows else mrows
        tps, n_runs = _effective_tps(chosen)
        if tps is None:
            continue
        ttfts = [
            float(r["ttft_s"])
            for r in chosen
            if _is_valid_number(r.get("ttft_s")) and float(r["ttft_s"]) >= 0
        ]
        lanes = sorted({str(r.get("lane") or "") for r in chosen if r.get("lane")})
        entry: dict[str, Any] = {
            "median_output_tokens_per_second": tps,
            "runs": n_runs,
        }
        if len(lanes) == 1:
            entry["lane"] = lanes[0]
        if ttfts:
            entry["median_ttft_seconds"] = round(statistics.median(ttfts), 2)
        out[mid] = entry
    return out


def _level_means(rows: Iterable[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    """Per (model, effort): the mean output tokens per probe, each probe
    weighing the same whatever its sample count, and its :func:`ci90`; an
    effort with fewer than MIN_SUCCESS_SHARE of the probes measured is left
    out."""
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        grouped.setdefault((r["model_id"], r["level"]), []).append(r)
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for key, group in sorted(grouped.items()):
        ok = [r for r in group if r.get("error") is None and r.get("output_tokens") is not None]
        per_probe: dict[str, list[int]] = {}
        for r in ok:
            per_probe.setdefault(r["probe"], []).append(int(r["output_tokens"]))
        if len(per_probe) < MIN_SUCCESS_SHARE * len(PROBES):
            continue
        tps, _ = _effective_tps(ok)
        ttft_vals = [
            float(r["ttft_s"])
            for r in ok
            if _is_valid_number(r.get("ttft_s")) and float(r["ttft_s"]) >= 0
        ]
        out[key] = {
            "mean_output_tokens": statistics.fmean(statistics.fmean(v) for v in per_probe.values()),
            "ci90": ci90(per_probe),
            "samples": max(len(v) for v in per_probe.values()),
            "runs": len(ok),
            "truncated": sum(1 for r in ok if r.get("truncated")),
            "lane": str(group[0]["lane"]),
            "target": str(group[-1].get("target") or key[0]),
            "timed_runs": [
                r
                for r in ok
                if (
                    _is_valid_number(r.get("duration_s"))
                    and float(r["duration_s"]) >= MIN_SPEED_SECONDS
                )
                or (
                    _is_valid_number(r.get("output_tokens_per_second"))
                    and float(r["output_tokens_per_second"]) > 0
                )
            ],
            "median_output_tokens_per_second": tps,
            "median_ttft_seconds": round(statistics.median(ttft_vals), 2) if ttft_vals else None,
        }
    return out


def output_share(model: dict[str, Any], multiplier: float) -> float:
    """How much of ``model``'s price at an effort its output tokens make up
    (scoring.effort_price: 3 input tokens fixed, the output scaled by
    ``multiplier``): a relative error in the token count moves the price by
    this share of it."""
    inp = float(model.get("input_price_per_1m") or 0.0)
    out = float(model.get("output_price_per_1m") or 0.0) * multiplier
    return out / (3 * inp + out) if 3 * inp + out > 0 else 1.0


def topup(
    runs: Iterable[dict[str, Any]],
    doc: dict[str, Any],
    catalog: dict[str, Any],
    *,
    sha: str,
    target: float,
    max_samples: int,
    models: set[str] | None = None,
) -> list[Job]:
    """More samples for every measured effort whose price is not yet known to
    within ``target``: its ``ci90`` times its :func:`output_share`. The
    samples per probe grow by the square of how far it is off (the half-width
    falls with the square root of the samples), up to ``max_samples``."""
    prices = {str(m.get("id")): m for m in catalog.get("models", [])}
    latest: dict[str, dict[str, Any]] = {}
    for r in runs:
        if (
            r.get("probe_set_sha256") == sha
            and not r.get("calibration")
            and not r.get("speed_only")
        ):
            latest[r["key"]] = r
    cells = _level_means(latest.values())
    jobs: list[Job] = []
    for (mid, lv), cell in sorted(cells.items()):
        if (models is not None and mid not in models) or mid not in prices:
            continue
        mult = ((doc.get("models") or {}).get(mid, {}).get("levels") or {}).get(lv, {})
        share = output_share(prices[mid], float(mult.get("multiplier") or 1.0))
        k = int(cell["samples"])
        width = None if cell["ci90"] is None else share * float(cell["ci90"])
        if k >= max_samples or (width is not None and width <= target):
            continue
        want = k + 1 if width is None else math.ceil(k * (width / target) ** 2)
        for probe, _ in PROBES:
            for s in range(k, min(max_samples, max(want, k + 1))):
                jobs.append(Job(mid, lv, str(cell["lane"]), str(cell["target"]), probe, s))
    jobs.sort(key=lambda j: j.sample)
    return jobs


def speed_plan(
    runs: Iterable[dict[str, Any]],
    bench: dict[str, Any],
    catalog: dict[str, Any],
    *,
    sha: str,
    routes: dict[str, tuple[str, list[str]]],
    estimates: dict[str, Any] | None = None,
    models: set[str] | None = None,
    probes_per_model: int = 2,
) -> list[Job]:
    """Schedule a lightweight timed sample for every ladder model that has
    fewer than ``probes_per_model`` timed runs on its preferred speed lane
    under the current probe set, picking each model's headline effort so output
    speed is measured without discarding existing token runs.

    Codex-lane models available on OpenRouter are timed on OpenRouter with
    ``speed_only=True`` so throughput reflects OpenAI's API rather than the
    Codex CLI harness without altering Codex effort-token counts.
    """
    timed_by_lane: dict[tuple[str, str], int] = {}
    timed_by_probe: dict[tuple[str, str, str], int] = {}
    max_sample: dict[tuple[str, str, str, bool], int] = {}
    for r in runs:
        if r.get("probe_set_sha256") != sha or r.get("calibration") or r.get("error"):
            continue
        mid = str(r.get("model_id") or "")
        lv = str(r.get("level") or "")
        pr = str(r.get("probe") or "")
        s = int(r.get("sample") or 0)
        so = bool(r.get("speed_only"))
        k = (mid, lv, pr, so)
        max_sample[k] = max(max_sample.get(k, -1), s)
        has_speed = (
            _is_valid_number(r.get("duration_s")) and float(r["duration_s"]) >= MIN_SPEED_SECONDS
        ) or (
            _is_valid_number(r.get("output_tokens_per_second"))
            and float(r["output_tokens_per_second"]) > 0
        )
        if has_speed:
            lane_s = str(r.get("lane") or "")
            lk = (mid, lane_s)
            timed_by_lane[lk] = timed_by_lane.get(lk, 0) + 1
            pk = (mid, lane_s, pr)
            timed_by_probe[pk] = timed_by_probe.get(pk, 0) + 1

    rows = bench.get("models") or {}
    est_rows = (estimates or {}).get("models") or {}
    jobs: list[Job] = []
    chosen_probes = [name for name, _ in PROBES[: max(1, probes_per_model)]]
    for mid in ladder_models(catalog, bench, estimates):
        if models is not None and mid not in models:
            continue
        row_m = rows.get(mid) or {}
        lane = lane_for(mid, str(row_m.get("creator") or row_m.get("aa_creator") or ""), catalog)
        target = mid
        speed_only = False
        if lane == "codex" and mid in routes:
            lane = "openrouter"
            speed_only = True
        if lane == "openrouter":
            if mid not in routes:
                continue
            target, accepted = routes[mid]
            lvls = [lv for lv in LEVELS if lv in accepted] or ["default"]
        else:
            if lane == "claude-code":
                target = claude_code_id(mid)
            lvls = dial_levels(catalog, LANE_DIALS[lane], mid)
        if not lvls:
            continue
        need = probes_per_model - timed_by_lane.get((mid, lane), 0)
        if need <= 0:
            continue
        preferred = str(
            row_m.get("effort")
            or row_m.get("aa_effort")
            or (est_rows.get(mid) or {}).get("effort")
            or REFERENCE_LEVEL
        )
        level = preferred if preferred in lvls else lvls[-1]
        # Prefer untimed (or least-timed) probes first so expanding probes_per_model
        # spreads timing across distinct tasks rather than repeating the first two.
        ranked = sorted(chosen_probes, key=lambda pr: timed_by_probe.get((mid, lane, pr), 0))
        for probe in ranked[:need]:
            next_sample = max_sample.get((mid, level, probe, speed_only), -1) + 1
            jobs.append(Job(mid, level, lane, target, probe, next_sample, speed_only=speed_only))
    return jobs


def monotone(values: list[float]) -> list[float]:
    """The closest non-decreasing sequence to ``values`` (pool-adjacent-
    violators, equal weights): a higher effort never draws fewer tokens, so an
    inversion between neighbouring efforts is noise, and the pair reads its
    average."""
    blocks: list[list[float]] = []  # [sum, count]
    for v in values:
        blocks.append([v, 1.0])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            total, n = blocks.pop()
            blocks[-1][0] += total
            blocks[-1][1] += n
    out: list[float] = []
    for total, n in blocks:
        out.extend([total / n] * int(n))
    return out


def derive(
    measured: dict[str, dict[str, float]], models: dict[str, list[str]]
) -> tuple[dict[str, dict[str, float]], dict[str, float]]:
    """A multiplier for every level of ``models`` (model -> its ladder
    levels) that is not in ``measured`` (model -> level -> multiplier), and
    the typical model's: 1.0 at high, and at each other level 1.0 times the
    median ratio to high across the models measured at both (a per-level
    median would mix populations: terse agent-lane models are the ones
    measured at xhigh, so it read below high).

    A level between two measured ones reads between them (geometrically: a
    level step multiplies the tokens). Above or below every measured level,
    the nearest measured one moves by the median ratio across the models
    measured at both. A model with no measured level reads the typical
    model's. Backtested on the measured models, the ratio is about 20% off a
    level away: a measurement is better, and the weekly run replaces these."""
    typical = {REFERENCE_LEVEL: 1.0} | {
        lv: statistics.median(ratios)
        for lv in LEVELS
        if lv != REFERENCE_LEVEL
        and (
            ratios := [
                m[lv] / m[REFERENCE_LEVEL]
                for m in measured.values()
                if lv in m and REFERENCE_LEVEL in m
            ]
        )
    }
    out: dict[str, dict[str, float]] = {}
    for mid, wanted in sorted(models.items()):
        have = measured.get(mid, {})
        base = have
        base_id = mid
        if not have:
            preds = [old for old in measured if series.is_newer(old, mid)]
            if preds:
                base_id = max(preds, key=lambda k: (series.version(k), k))
                base = measured[base_id]
        row: dict[str, float] = {}
        for lv in LEVELS:
            if lv in have or lv not in wanted:
                continue
            if not have and lv in base:
                row[lv] = base[lv]
                continue
            i = LEVELS.index(lv)
            lo = [x for x in base if LEVELS.index(x) < i]
            hi = [x for x in base if LEVELS.index(x) > i]
            if lo and hi:
                a, b = max(lo, key=LEVELS.index), min(hi, key=LEVELS.index)
                t = (i - LEVELS.index(a)) / (LEVELS.index(b) - LEVELS.index(a))
                row[lv] = base[a] * (base[b] / base[a]) ** t
            elif base:
                a = max(lo, key=LEVELS.index) if lo else min(hi, key=LEVELS.index)
                ratios = [
                    m[lv] / m[a] for n, m in measured.items() if n != base_id and lv in m and a in m
                ]
                if ratios:
                    row[lv] = base[a] * statistics.median(ratios)
                elif lv in typical and a in typical:
                    row[lv] = base[a] * typical[lv] / typical[a]
            elif lv in typical:
                row[lv] = typical[lv]
        if row:
            out[mid] = {lv: round(v, 3) for lv, v in row.items()}
    return out, {lv: round(v, 3) for lv, v in typical.items()}


def summarize(
    runs: Iterable[dict[str, Any]],
    *,
    sha: str,
    skipped: dict[str, str],
    generated_at: str,
    samples: int,
    settable: dict[str, list[str]] | None = None,
    derive_for: dict[str, list[str]] | None = None,
    reference: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """docs/effort-tokens.json from the saved runs of the current probe set:
    per model and effort, the mean output tokens per probe and that mean over
    the reference, what a typical model writes at ``high``: ``reference``
    when given (the file's own, kept while the probe set is unchanged), else
    the median across the measured models of their mean at ``high``. The
    reference is the point a model's price equals its list price, so it is a
    calibration, not a running median: measuring more models (the verbose
    budget ones measured at every level since 2026-10-30 nearly doubled the
    median) must not move every price.

    The same model draws more tokens through OpenRouter's bare API than in a
    coding agent, so an OpenRouter-measured model is scaled by the lane factor
    before it is compared: the median, over the calibration runs (a
    subscription-lane model also run on OpenRouter), of the subscription
    lane's mean over OpenRouter's. With no calibration runs the factor is 1.
    A model's multipliers never fall as its effort rises (:func:`monotone`);
    ``mean_output_tokens`` keeps the raw measurement. ``settable`` records
    the ladder levels each model's lane can set (what its own API offers,
    where a surface documents no dial: Gemini 4 Argon tops out at high);
    ``derived`` holds a multiplier for each level of ``derive_for`` (model ->
    levels) not measured (:func:`derive`), ``typical`` the median model's at
    each level."""
    current = [r for r in runs if r.get("probe_set_sha256") == sha]
    # The latest run of each key wins (a re-run replaces a failed one).
    latest: dict[str, dict[str, Any]] = {}
    for r in current:
        latest[r["key"]] = r
    primary = _level_means(
        r for r in latest.values() if not r.get("calibration") and not r.get("speed_only")
    )
    calibration = _level_means(
        r for r in latest.values() if r.get("calibration") and not r.get("speed_only")
    )
    ratios = [
        primary[key]["mean_output_tokens"] / v["mean_output_tokens"]
        for key, v in calibration.items()
        if key in primary and primary[key]["lane"] != "openrouter" and v["mean_output_tokens"] > 0
    ]
    factor = statistics.median(ratios) if ratios else 1.0

    def comparable(v: dict[str, Any]) -> float:
        mean = float(v["mean_output_tokens"])
        return mean * factor if v["lane"] == "openrouter" else mean

    by_model: dict[str, dict[str, dict[str, Any]]] = {}
    for (mid, lv), v in primary.items():
        if lv in LEVELS:
            by_model.setdefault(mid, {})[lv] = v
    # A model needs two measured efforts for a ratio across them to mean anything.
    by_model = {mid: lv for mid, lv in by_model.items() if len(lv) > 1}
    fitted: dict[str, dict[str, float]] = {}
    for mid, lvs in by_model.items():
        order = sorted(lvs, key=LEVELS.index)
        fitted[mid] = dict(zip(order, monotone([comparable(lvs[lv]) for lv in order]), strict=True))
    at_ref = [f[REFERENCE_LEVEL] for f in fitted.values() if REFERENCE_LEVEL in f]
    if reference is not None:
        ref_tokens, ref_models = float(reference["mean_output_tokens"]), int(reference["models"])
    elif at_ref:
        ref_tokens, ref_models = statistics.median(at_ref), len(at_ref)
    else:
        raise ValueError(f"no model measured at {REFERENCE_LEVEL!r}: no reference")
    models: dict[str, Any] = {}
    for mid in sorted(by_model):
        rows = sorted(by_model[mid].items(), key=lambda kv: LEVELS.index(kv[0]))
        level_rows: dict[str, Any] = {}
        all_timed: list[dict[str, Any]] = []
        for lv, v in rows:
            cell: dict[str, Any] = {
                "mean_output_tokens": round(v["mean_output_tokens"], 1),
                "runs": v["runs"],
                "truncated": v["truncated"],
                "ci90": None if v["ci90"] is None else round(v["ci90"], 3),
                "multiplier": round(fitted[mid][lv] / ref_tokens, 3),
            }
            if v.get("median_output_tokens_per_second") is not None:
                cell["median_output_tokens_per_second"] = v["median_output_tokens_per_second"]
                all_timed.extend(v.get("timed_runs") or [])
            if v.get("median_ttft_seconds") is not None:
                cell["median_ttft_seconds"] = v["median_ttft_seconds"]
            level_rows[lv] = cell
        model_entry: dict[str, Any] = {
            "lane": rows[0][1]["lane"],
            "levels": level_rows,
        }
        model_tps, model_speed_runs = _effective_tps(all_timed)
        if model_tps is not None:
            model_entry["median_output_tokens_per_second"] = model_tps
            model_entry["speed_runs"] = model_speed_runs
        models[mid] = model_entry
    derived, typical = derive(
        {
            mid: {lv: v["multiplier"] for lv, v in row["levels"].items()}
            for mid, row in models.items()
        },
        derive_for or {},
    )
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at_utc": generated_at,
        "source": (
            "Measured by update/measure_effort_tokens.py: output tokens (reasoning included) "
            "per probe on a fixed set of short tasks, at every ladder effort the model's "
            "lane can set."
        ),
        "probe_set_sha256": sha,
        "probes": len(PROBES),
        "samples_per_probe": samples,
        "reference": {
            "level": REFERENCE_LEVEL,
            "mean_output_tokens": round(ref_tokens, 1),
            "models": ref_models,
        },
        "lanes": {"openrouter": {"factor": round(factor, 3), "pairs": len(ratios)}},
        "models": models,
        "speeds": _model_speeds(latest.values()),
        "settable": dict(sorted((settable or {}).items())),
        "typical": typical,
        "derived": derived,
        "unmeasured": dict(sorted({**_failed(latest.values(), set(models)), **skipped}.items())),
    }


def _failed(runs: Iterable[dict[str, Any]], measured: set[str]) -> dict[str, str]:
    """Why each model that was run but not measured was not: its most
    common error (an account gate, a retired endpoint), else too few probes."""
    errors: dict[str, list[str]] = {}
    for r in runs:
        if r.get("calibration") or r.get("speed_only") or r["model_id"] in measured:
            continue
        errors.setdefault(r["model_id"], []).append(str(r.get("error") or ""))
    out = {}
    for mid, errs in errors.items():
        named = [e for e in errs if e]
        out[mid] = (
            f"runs failed: {max(set(named), key=named.count)[:160]}"
            if named
            else "too few probes measured"
        )
    return out


def unmeasured(
    bench: dict[str, Any],
    catalog: dict[str, Any],
    doc: dict[str, Any],
    *,
    estimates: dict[str, Any] | None = None,
) -> dict[str, list[str]]:
    """The ladder efforts of each ladder model (:func:`ladder_models`) that
    docs/effort-tokens.json has no figure for and no recorded reason to lack:
    a new model or level since the last measurement. Offline, so an
    OpenRouter model counts every ladder level its last run did not record
    as unsettable. Such a pair is derived (scoring.token_use) until it is
    measured."""
    known = doc.get("unmeasured") or {}
    measured = doc.get("models") or {}  # ``derived`` levels are not measured
    rows = bench.get("models") or {}
    out: dict[str, list[str]] = {}
    for mid in ladder_models(catalog, bench, estimates):
        reason = known.get(mid)
        if isinstance(reason, str) and not reason.startswith(("runs failed:", "too few probes")):
            continue
        row_m = rows.get(mid) or {}
        lane = lane_for(mid, str(row_m.get("creator") or row_m.get("aa_creator") or ""), catalog)
        dial = list(LEVELS) if lane == "openrouter" else dial_levels(catalog, LANE_DIALS[lane], mid)
        have = (measured.get(mid) or {}).get("levels") or {}
        missing = [lv for lv in dial if lv not in have and f"{mid}@{lv}" not in known]
        if len(dial) > 1 and missing:
            out[mid] = missing
    return out


def recent_openrouter_spend(
    runs: Iterable[dict[str, Any]],
    *,
    days: int = 7,
    now: dt.datetime | None = None,
) -> float:
    """Total OpenRouter USD spend recorded in ``runs`` within the trailing ``days`` days."""
    cutoff = (now or dt.datetime.now(dt.UTC)) - dt.timedelta(days=days)
    total = 0.0
    for r in runs:
        if r.get("lane") != "openrouter":
            continue
        at = r.get("at")
        if not isinstance(at, str) or not at:
            continue
        try:
            ts = dt.datetime.fromisoformat(at.replace("Z", "+00:00"))
        except ValueError:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=dt.UTC)
        if ts >= cutoff:
            total += float(r.get("cost_usd") or 0.0)
    return total


def write_if_changed(path: Path, doc: dict[str, Any]) -> bool:
    """Write ``doc`` unless only its timestamp differs from what is there."""
    if path.exists():
        old = json.loads(path.read_text())
        if {**old, "generated_at_utc": None} == {**doc, "generated_at_utc": None}:
            return False
    path.write_text(json.dumps(doc, indent=2) + "\n")
    return True


def _estimate_usd(job: Job, saved: list[dict[str, Any]], catalog: dict[str, Any]) -> float:
    """What one OpenRouter run of ``job`` should cost: the model's saved runs'
    mean at that effort, else at any effort, else its list price on a typical
    probe (``EST_PROMPT_TOKENS`` in, ``EST_OUTPUT_TOKENS`` out)."""
    costs = [float(r.get("cost_usd") or 0) for r in saved if r.get("model_id") == job.model_id]
    same = [
        float(r.get("cost_usd") or 0)
        for r in saved
        if r.get("model_id") == job.model_id and r.get("level") == job.level
    ]
    if same or costs:
        return statistics.fmean(same or costs)
    model: dict[str, Any] = next(
        (m for m in catalog.get("models", []) if m.get("id") == job.model_id), {}
    )
    return (
        EST_PROMPT_TOKENS * float(model.get("input_price_per_1m") or 0)
        + EST_OUTPUT_TOKENS * float(model.get("output_price_per_1m") or 0)
    ) / 1e6


def _keychain(name: str) -> str | None:
    if os.environ.get(name):
        return os.environ[name]
    proc = subprocess.run(  # noqa: S603 - fixed argv
        ["security", "find-generic-password", "-s", f"roadmodel/{name}", "-w"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.stdout.strip() or None


def catalog_dial_levels(catalog: dict[str, Any], model_id: str) -> list[str]:
    """Union of documented ladder levels across catalog access methods that
    explicitly carry a dial for ``model_id``."""
    found: set[str] = set()
    for method in catalog.get("access_methods", []):
        supported = method.get("supports_models") or []
        if model_id not in supported:
            continue
        mid = method.get("id")
        if isinstance(mid, str):
            found.update(dial_levels(catalog, mid, model_id))
    return [lv for lv in LEVELS if lv in found]


def derive_targets_for(
    catalog: dict[str, Any],
    bench: dict[str, Any],
    estimates: dict[str, Any] | None,
    settable: dict[str, list[str]],
    skipped: dict[str, str],
) -> dict[str, list[str]]:
    """Per-model ladder levels to fill in ``derived`` when not directly measured.

    Uses the measurement lane's settable levels when known. When a model's lane
    explicitly reports fewer than two settable efforts (no multi-level dial),
    only its headline effort (if any) is derived rather than fabricating all five
    levels. Otherwise falls back to documented catalog dials plus headline effort.
    """
    needed = headline_efforts(catalog, bench, estimates)
    all_ladder = ladder_models(catalog, bench, estimates)
    out: dict[str, list[str]] = {}
    for m in sorted(set(all_ladder) | set(needed)):
        levels: set[str] = set(needed.get(m, set()))
        if m in settable:
            levels.update(settable[m])
        elif not str(skipped.get(m) or "").startswith("its lane sets "):
            levels.update(catalog_dial_levels(catalog, m))
        if levels:
            out[m] = sorted(levels, key=LEVELS.index)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--plan", action="store_true", help="print the runs and exit")
    parser.add_argument("--summarize", action="store_true", help="only rewrite the file")
    parser.add_argument(
        "--unmeasured",
        action="store_true",
        help="print each model's AA-measured efforts the file lacks (offline) and exit",
    )
    parser.add_argument("--models", help="comma-separated catalog ids (default: every one)")
    parser.add_argument("--levels", help="comma-separated efforts (default: every ladder one)")
    parser.add_argument("--samples", type=int, default=2)
    parser.add_argument(
        "--max-usd", type=float, default=5.0, help="OpenRouter spend cap for this invocation"
    )
    parser.add_argument(
        "--max-weekly-usd",
        type=float,
        default=None,
        help="rolling 7-day OpenRouter spend cap across saved runs",
    )
    parser.add_argument(
        "--target",
        type=float,
        default=0.10,
        help="top up an effort until its price's 90%% half-width is within this (relative)",
    )
    parser.add_argument("--max-samples", type=int, default=12, help="samples per probe, at most")
    parser.add_argument("--rounds", type=int, default=3, help="top-up rounds (0: none)")
    parser.add_argument(
        "--measure-speed",
        action="store_true",
        help="run lightweight timed probes for ladder models lacking speed measurements",
    )
    parser.add_argument(
        "--speed-probes",
        type=int,
        default=2,
        help="timed probes per model under --measure-speed (default: 2)",
    )
    parser.add_argument("--runs", type=Path, default=RUNS_PATH)
    parser.add_argument("--out", type=Path, default=OUT_PATH)
    parser.add_argument("--claude-bin", default=shutil.which("claude") or "claude")
    parser.add_argument("--codex-bin", default=shutil.which("codex") or "codex")
    args = parser.parse_args(argv)

    bench = json.loads(BENCH_PATH.read_text())
    catalog = json.loads(CATALOG_PATH.read_text())
    estimates = json.loads(ESTIMATES_PATH.read_text()) if ESTIMATES_PATH.exists() else {}
    if args.unmeasured:
        doc = json.loads(args.out.read_text()) if args.out.exists() else {}
        for mid, lvls in unmeasured(bench, catalog, doc, estimates=estimates).items():
            print(f"{mid}: {', '.join(lvls)}")
        return 0
    sha = probe_set_sha256()
    routes = openrouter_routes()
    only = set(args.models.split(",")) if args.models else None
    jobs, skipped = plan(
        bench,
        catalog,
        samples=args.samples,
        models=only,
        levels=set(args.levels.split(",")) if args.levels else None,
        routes=routes,
        estimates=estimates,
    )
    saved = load_runs(args.runs)

    openrouter_cap = args.max_usd
    if args.max_weekly_usd is not None:
        weekly_spent = recent_openrouter_spend(saved)
        remaining_weekly = max(0.0, args.max_weekly_usd - weekly_spent)
        openrouter_cap = min(args.max_usd, remaining_weekly)
        print(
            f"measure_effort_tokens: 7-day OpenRouter spend ${weekly_spent:.2f} / "
            f"${args.max_weekly_usd:.2f} (${remaining_weekly:.2f} remaining)",
            file=sys.stderr,
        )

    def pending(candidates: list[Job]) -> list[Job]:
        runs = load_runs(args.runs)
        done = {r["key"] for r in runs if r.get("probe_set_sha256") == sha and not r.get("error")}
        seen = {r["model_id"] for r in runs if r.get("probe_set_sha256") == sha}
        # First samples first; within a sample, a model with no run yet first.
        return sorted(
            (j for j in candidates if j.key not in done),
            key=lambda j: (j.sample, j.model_id in seen),
        )

    if args.measure_speed:
        jobs = speed_plan(
            saved,
            bench,
            catalog,
            sha=sha,
            routes=routes,
            estimates=estimates,
            models=only,
            probes_per_model=args.speed_probes,
        )
        args.rounds = 0
    todo = pending(jobs)
    by_lane: dict[str, int] = {}
    for j in todo:
        by_lane[j.lane] = by_lane.get(j.lane, 0) + 1
    estimate = sum(_estimate_usd(j, saved, catalog) for j in todo if j.lane == "openrouter")
    print(
        f"measure_effort_tokens: {len(jobs)} runs planned, {len(todo)} to make {by_lane} "
        f"(OpenRouter ~${estimate:.2f}, cap ${openrouter_cap:.2f}); skipped {skipped}",
        file=sys.stderr,
    )
    if args.plan:
        for j in todo:
            print(j.key, j.lane, j.target)
        return 0

    # Every model's levels and skip reason, not only the ones this run was
    # narrowed to.
    every, reasons = plan(
        bench,
        catalog,
        samples=1,
        models=None,
        levels=None,
        routes=routes,
        estimates=estimates,
    )
    # The reference stays the file's own while the probe set is unchanged.
    previous = json.loads(args.out.read_text()) if args.out.exists() else {}
    reference = previous.get("reference") if previous.get("probe_set_sha256") == sha else None
    settable = {
        mid: [lv for lv in LEVELS if any(j.model_id == mid and j.level == lv for j in every)]
        for mid in sorted({j.model_id for j in every if not j.calibration})
    }
    all_ladder = ladder_models(catalog, bench, estimates)
    derive_for = derive_targets_for(catalog, bench, estimates, settable, reasons)

    def write_doc() -> dict[str, Any]:
        return summarize(
            load_runs(args.runs),
            sha=sha,
            skipped=reasons,
            generated_at=dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            samples=args.samples,
            settable=settable,
            derive_for=derive_for,
            reference=reference,
        )

    if not args.summarize:
        key = _keychain("OPENROUTER_API_KEY")
        runners: dict[str, Callable[[Job], RunResult]] = {
            "claude-code": lambda j: run_claude_code(j, args.claude_bin),
            "codex": lambda j: run_codex(j, args.codex_bin),
            "openrouter": lambda j: run_openrouter(j, key or ""),
        }
        spent = 0.0
        for rnd in range(args.rounds + 1):
            if rnd:
                todo = pending(
                    topup(
                        load_runs(args.runs),
                        write_doc(),
                        catalog,
                        sha=sha,
                        target=args.target,
                        max_samples=args.max_samples,
                        # A superseded model is in the saved runs but on no ladder.
                        models=only or set(all_ladder),
                    )
                )
            if not key:
                todo = [j for j in todo if j.lane != "openrouter"]
            if not todo:
                if rnd:
                    break  # every effort within the target, or at the cap
                continue  # nothing new to measure: straight to the top-ups
            print(f"measure_effort_tokens: round {rnd}: {len(todo)} runs", file=sys.stderr)
            spent = execute(
                todo, runners, args.runs, sha=sha, max_usd=openrouter_cap, spent_usd=spent
            )
        if not key:
            print(
                "measure_effort_tokens: no OPENROUTER_API_KEY; OpenRouter skipped", file=sys.stderr
            )
        print(f"measure_effort_tokens: OpenRouter spend ${spent:.2f}", file=sys.stderr)
    doc = write_doc()
    changed = write_if_changed(args.out, doc)
    print(
        f"measure_effort_tokens: {len(doc['models'])} models"
        f"{' written' if changed else ' unchanged'} to {args.out}",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
