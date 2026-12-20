#!/usr/bin/env python3
"""Whether a recommender engine reads a task correctly, before it is the default.

The engine eval (scripts/eval_recommend_engines.py) checks that an engine
answers in full. This checks the judgement behind the answer: the task's
classification, which picks the row the three picks come from. Each question in
scripts/accuracy_questions.json goes through the deployed service the way a
visitor's does (the engine's answer and two classification votes, the majority
wins), and is right when the classification is one a reader of the questions
gave. update/engine_rules.py (Accuracy) says which engines need a score and
what it decides; the daily run (.github/workflows/engine-candidates.yml) passes
them here as ``--engines``.

A score is recorded only from a whole run. A question the engine did not answer
is asked once more at the end, on its own, so a rate limit is not read as a
mistake; still unanswered, it counts as wrong. An engine whose first question
fails, or more than MAX_FAILURES of the first pass, or that the service itself
cannot answer for, gets no score, and the next run tries again.

The calls are real spend on the service's keys: 300 for each engine, about
$0.30 for GPT-6 Luna. --max-usd is the day's budget and --month-max-usd the
month's, each less what the summary's records already spent.

    ROADMODEL_INTERNAL_TOKEN=... python scripts/eval_engine_accuracy.py \\
        --engines openai-gpt-6-luna --via-service https://roadmodel-api.vercel.app \\
        --max-usd 1 [--summary-json docs/engine-eval.json]
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import pathlib
import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

REPO = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "scripts"))
import eval_recommend_engines as battery  # noqa: E402

QUESTIONS_FILE = REPO / "scripts" / "accuracy_questions.json"
# Each question is three calls on a prompt of 60k tokens or more, so a few at a
# time keep clear of a provider's rate limit.
WORKERS = 4
MAX_FAILURES = 10
# An engine's own measured cost per recommendation, with room for a dearer run.
COST_MARGIN = 1.25


def load_questions(path: pathlib.Path = QUESTIONS_FILE) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))["questions"]
    return questions


def question_set(questions: list[dict[str, Any]]) -> str:
    """The digest a score names its questions by: scores compare only on the
    same ones."""
    text = json.dumps(questions, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def accepted(question: dict[str, Any]) -> list[str]:
    return [question["label"], *question.get("also", [])]


def measure(
    questions: list[dict[str, Any]],
    ask: Callable[[str], dict[str, Any]],
    cost_of: Callable[[dict[str, Any]], float | None],
    room: float,
) -> dict[str, Any]:
    """One engine over the questions: ``{"right", "usd", "misread"}``, or
    ``{"why"}`` when the run earns no score."""
    answers: list[dict[str, Any]] = [ask(questions[0]["task"])]
    if answers[0].get("error"):
        return {"why": f"NOT ANSWERING, first question failed ({answers[0]['error']})"}

    def spent() -> float:
        return sum(cost_of(a) or 0.0 for a in answers)

    def failed() -> list[int]:
        return [i for i, a in enumerate(answers) if a.get("error")]

    with ThreadPoolExecutor(WORKERS) as pool:
        while len(answers) < len(questions):
            if spent() >= room:
                return {"why": f"Not recorded: ${spent():.2f} reached the ${room:.2f} left"}
            batch = questions[len(answers) : len(answers) + WORKERS]
            answers.extend(pool.map(lambda q: ask(q["task"]), batch))
            if len(failed()) > MAX_FAILURES:
                return {
                    "why": f"NOT ANSWERING, {len(failed())} of the first {len(answers)} "
                    "questions failed"
                }
    for i in failed():
        answers[i] = ask(questions[i]["task"])
    # "unexpected_engine": the service answered, with another engine, because
    # this one could not. Anything else is the service not answering at all.
    down = [i for i in failed() if answers[i]["error"] != "unexpected_engine"]
    if down:
        return {"why": f"NOT ANSWERING, the service failed on {len(down)} questions twice"}
    misread = {
        q["id"]: a.get("classification") or "no answer"
        for q, a in zip(questions, answers, strict=True)
        if a.get("classification") not in accepted(q)
    }
    return {"right": len(questions) - len(misread), "usd": spent(), "misread": misread}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--engines", required=True, help="comma list of registry hints, in order")
    ap.add_argument("--via-service", required=True, help="the deployed service's https:// URL")
    ap.add_argument("--max-usd", type=float, required=True, help="the day's budget")
    ap.add_argument("--month-max-usd", type=float, default=float("inf"))
    ap.add_argument("--summary-json", type=pathlib.Path, help="record the scores in this summary")
    args = ap.parse_args(argv)
    token = os.environ.get("ROADMODEL_INTERNAL_TOKEN", "")
    if not token:
        raise SystemExit("--via-service needs ROADMODEL_INTERNAL_TOKEN")

    summary_path = args.summary_json or battery.EVAL_PATH
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    engines = {e.key: e for e in battery.registry_candidates(include_evaluated=True)}
    catalog = json.loads((REPO / "docs" / "catalog.json").read_text(encoding="utf-8"))
    models = {m["id"]: m for m in catalog["models"]}
    questions = load_questions()
    by_id = {q["id"]: q for q in questions}
    today = datetime.date.today().isoformat()
    room = max(
        0.0,
        min(
            args.max_usd - battery.spend_on(summary_path, today),
            args.month_max_usd - battery.spend_on(summary_path, today[:7]),
        ),
    )
    print(f"Accuracy budget: ${room:.2f} left")
    recorded = 0
    for hint in dict.fromkeys(h for h in args.engines.split(",") if h):
        eng = engines.get(hint)
        model = models.get(str(eng.catalog_id)) if eng else None
        per_call = ((summary.get("engines") or {}).get(hint) or {}).get("mean_cost_usd")
        if eng is None or model is None or not isinstance(per_call, (int, float)):
            print(f"  {hint}: SKIPPED, no registry engine with a measured cost")
            continue
        estimate = per_call * len(questions) * COST_MARGIN
        if estimate > room:
            print(f"  {hint}: SKIPPED, it may cost ${estimate:.2f}, ${room:.2f} is left")
            continue
        got = measure(
            questions,
            lambda task, eng=eng: battery._run_via_service(eng, task, args.via_service, token),
            lambda answer, model=model: battery.usage_cost(answer.get("usage"), model),
            room,
        )
        if "why" in got:
            print(f"  {hint}: {got['why']}; no score")
            continue
        room -= got["usd"]
        print(
            f"  {hint}: READ {got['right']} of {len(questions)} tasks correctly, ${got['usd']:.2f}"
        )
        for qid, read in got["misread"].items():
            print(f"    {qid}: {read}, not {' or '.join(accepted(by_id[qid]))}")
        summary.setdefault("accuracy", {})[hint] = {
            "evaluated_on": today,
            "mean_cost_usd": round(got["usd"] / len(questions), 5),
            "question_set": question_set(questions),
            "questions": len(questions),
            "right": got["right"],
        }
        recorded += 1
    if recorded and args.summary_json:
        battery.write_summary(args.summary_json, summary, today)
    return 0


if __name__ == "__main__":
    sys.exit(main())
