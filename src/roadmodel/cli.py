# src/roadmodel/cli.py
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import subprocess  # nosec B404 - only used to invoke the `claude` CLI with fixed argv
import sys
import sysconfig
import textwrap
from dataclasses import asdict
from functools import wraps
from importlib import resources
from importlib.resources.abc import Traversable
from pathlib import Path
from typing import Any, Callable, TypeVar, cast

import click

from roadmodel import __version__, cost, data_files, engines, scoring, user_context
from roadmodel import recommend as recommender
from roadmodel.config import PROVIDER_CHOICES, load_config
from roadmodel.errors import (
    AlternativeRejectedError,
    BundledDocNotFoundError,
    MalformedResponseError,
    MissingProviderKeyError,
    ProviderCallError,
    UserContextNotFoundError,
)
from roadmodel.private_files import (
    UnsafePrivatePath,
    atomic_private_write,
    protect_export,
    read_private_output,
    safe_destination,
)

F = TypeVar("F", bound=Callable[..., Any])


def _error_mapped(command: F) -> F:
    @wraps(command)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        try:
            return command(*args, **kwargs)
        except click.ClickException:
            raise
        except click.exceptions.Exit:
            raise
        except click.Abort:
            raise
        except UnsafePrivatePath as exc:
            raise click.ClickException(str(exc)) from None
        except MissingProviderKeyError as exc:
            click.echo(str(exc), err=True)
            raise click.exceptions.Exit(2) from exc
        except ProviderCallError as exc:
            click.echo(
                "Provider request failed. Check credentials, quota and configuration. "
                "Provider SDKs require: pip install 'roadmodel[recommend]'.",
                err=True,
            )
            raise click.exceptions.Exit(3) from exc
        except MalformedResponseError as exc:
            click.echo("Provider response did not match the expected format.", err=True)
            raise click.exceptions.Exit(4) from exc
        except BundledDocNotFoundError as exc:
            click.echo(str(exc), err=True)
            raise click.exceptions.Exit(5) from exc
        except UserContextNotFoundError as exc:
            click.echo(
                f"User context file not found: {exc.path}. "
                "create the file, or omit --user-context to let the CLI bootstrap one",
                err=True,
            )
            raise click.exceptions.Exit(7) from exc
        except Exception as exc:
            click.echo("Unexpected error; check configuration and input files.", err=True)
            raise click.exceptions.Exit(1) from exc

    return cast(F, wrapper)


def _catalog_doc_resource(doc: str) -> tuple[Traversable, str]:
    normalized = doc.lower()
    if normalized == "tier-cost-scale":
        return recommender.BUNDLED_TIER_COST_PATH, "model-tier-cost-scale.md"
    return recommender.BUNDLED_SELECTOR_PATH, "model-selector.txt"


def _read_catalog_doc(doc: str) -> str:
    resource, filename = _catalog_doc_resource(doc)
    try:
        return resource.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise BundledDocNotFoundError(filename) from exc


def _catalog_doc_path(doc: str) -> Path:
    resource, filename = _catalog_doc_resource(doc)
    try:
        with resources.as_file(data_files.locate(resource)) as on_disk_path:
            return on_disk_path
    except FileNotFoundError as exc:
        raise BundledDocNotFoundError(filename) from exc


def _write_bundled_text(resource: Traversable, dest: Path) -> None:
    """Write a bundled doc to ``dest`` as clean UTF-8 with LF newlines.

    Using read_text/write_text (rather than a shell redirect) keeps the kit
    byte-identical on Windows, macOS, and Linux — no UTF-16 / BOM surprises
    from PowerShell redirection.
    """
    atomic_private_write(dest, resource.read_text(encoding="utf-8").encode("utf-8"))


# The order a surface's controls read in: Claude Code's effort slider, its
# Ultracode switch, then the Thinking toggle a model may have.
_SETTINGS_ORDER = ("max_mode", "effort", "intelligence", "ultracode", "thinking")


def _settings_text_lines(settings: dict[str, str]) -> list[str]:
    """One line per control the surface has — never one it lacks: a model that
    always thinks carries no ``thinking`` key, so it prints no thinking line."""
    keys = [k for k in _SETTINGS_ORDER if k in settings]
    keys += [k for k in settings if k not in _SETTINGS_ORDER]
    return [f"  {key}: {settings[key]}" for key in keys]


def _cost_cell(row: dict[str, Any]) -> str:
    """The Total cell: a dollar figure, or the fixed local-hardware label for a
    funded ``local`` platform, which has no per-token estimate at all."""
    if row.get("funding_source") == cost.FUNDING_LOCAL:
        return cost.LOCAL_COST_LABEL
    return f"${float(row['total_usd']):.2f}"


def _session_cost_estimate_line(estimate: dict[str, Any]) -> str:
    if estimate.get("funding_source") == cost.FUNDING_LOCAL:
        return f"Session cost estimate: {cost.LOCAL_COST_LABEL} (no per-token estimate)"
    total = float(estimate["total_usd"])
    fund = str(estimate["funding_source"]).replace("-", " ")
    sub = estimate.get("subscription_label")
    if sub:
        return f"Session cost estimate: ${total:.2f} ({fund}, {sub})"
    return f"Session cost estimate: ${total:.2f} ({fund})"


def _ascii_cost_table(rows: list[dict[str, Any]]) -> str:
    header = ["Platform", "Total", "Funding"]
    body: list[list[str]] = [
        [
            str(row["platform_name"]),
            _cost_cell(row),
            str(row["funding_source"]),
        ]
        for row in rows
    ]
    table = [header] + body
    widths = [max(len(r[i]) for r in table) for i in range(3)]

    def bar(sep_char: str) -> str:
        return "+" + "+".join(sep_char * (widths[i] + 2) for i in range(3)) + "+"

    def fmt_row(cells: list[str]) -> str:
        padded = [cells[i].ljust(widths[i]) for i in range(3)]
        return "| " + " | ".join(padded) + " |"

    lines = [
        bar("-"),
        fmt_row(header),
        bar("="),
        *[fmt_row(r) for r in body],
        bar("-"),
    ]
    return "\n".join(lines)


def _format_structured_text(payload: dict[str, Any]) -> str:
    lines: list[str] = [f"{payload['model']} — {payload['platform']}"]
    backup = payload.get("backup")
    if backup:
        lines.append(f"Backup if unavailable: {backup}")
    lines.extend(_settings_text_lines(dict(payload["settings"])))
    lines.append("")
    lines.append(textwrap.fill(str(payload["rationale"]), width=80))
    session_est = payload.get("session_cost_estimate")
    if session_est:
        lines.append("")
        lines.append(_session_cost_estimate_line(dict(session_est)))
    comparison = payload.get("comparison_table")
    if comparison:
        lines.append("")
        lines.append(_ascii_cost_table([dict(r) for r in comparison]))
    used = engines.last()
    if used:
        lines.append("")
        lines.append(textwrap.fill(used.sentence(), width=80))
    return "\n".join(lines).strip() + "\n"


def _legacy_block(result: dict[str, str]) -> str:
    """The v0.1.x MODEL/…/RATIONALE block. Since output contract v2 every
    settings line is platform-conditional (a Claude Code pick has no MAX MODE
    line), so a line the pick doesn't carry is left out rather than read (#625),
    and EFFORT, where v2 puts the level v0.1.x's THINKING held, is kept."""
    lines = [("MODEL", "model"), ("PLATFORM", "platform"), ("EFFORT", "effort")]
    lines += [("MAX MODE", "max_mode"), ("THINKING", "thinking")]
    lines += [("CONVERSATION", "conversation"), ("RATIONALE", "rationale")]
    return "\n".join(f"{label}: {result[key]}" for label, key in lines if result.get(key))


def _format_cost_command_text(est: cost.SessionCostEstimate) -> str:
    meta = [est.funding_source.replace("-", " ")]
    if est.subscription_label:
        meta.append(est.subscription_label)
    tail = "; ".join(est.notes) if est.notes else ""
    if est.funding_source == cost.FUNDING_LOCAL:
        base = f"Total {cost.LOCAL_COST_LABEL} ({', '.join(meta)})"
    else:
        base = f"Total ${est.total_usd:.2f} ({', '.join(meta)})"
    return f"{base} {tail}".strip() if tail else base


def _emit_recommend_cost_error(exc: Exception) -> None:
    click.echo(str(exc), err=True)
    raise click.exceptions.Exit(4) from exc


@click.group(help=None)
def cli() -> None:
    """Recommend AI models and access paths from the bundled roadmodel catalog."""


@cli.command()
@click.argument("prompt", required=False)
@click.option(
    "--file",
    "prompt_file",
    type=click.Path(path_type=Path, dir_okay=False, exists=True, resolve_path=False),
    help="Read the recommendation prompt from a file.",
)
@click.option(
    "--json",
    "emit_json",
    is_flag=True,
    help="(Deprecated: use --output json.) Emit JSON instead of text.",
)
@click.option(
    "--output",
    type=click.Choice(["text", "json"], case_sensitive=False),
    default="text",
    show_default=True,
    help="Text block or JSON (2-space indent).",
)
@click.option(
    "--legacy",
    is_flag=True,
    help="Emit the v0.1.x MODEL/…/RATIONALE block (settings lines the pick lacks are left out).",
)
@click.option("--input-tokens", type=int, default=None, help="Input tokens for cost fields.")
@click.option(
    "--output-tokens",
    type=int,
    default=None,
    help="Output tokens for cost fields.",
)
@click.option(
    "--max-mode",
    is_flag=True,
    default=False,
    help="Apply Max Mode pricing when both token counts are set.",
)
@click.option(
    "--thinking-budget",
    type=int,
    default=None,
    help=(
        "Engine thinking-token budget (Google/Gemini): 0 disables thinking, a "
        "small value bounds it. Mirror prod with 0 (free tier) or 512 (frontier)."
    ),
)
@click.option(
    "--max-output-tokens",
    type=int,
    default=None,
    help="Cap the engine call's output tokens (mirror prod's per-tier caps).",
)
@click.option(
    "--temperature",
    type=float,
    default=None,
    help="Engine sampling temperature (0.0 = deterministic / greedy decoding).",
)
@click.option(
    "--provider",
    type=click.Choice(list(PROVIDER_CHOICES), case_sensitive=False),
    help=(
        "Engine provider override; without it, roadmodel uses the best tested engine "
        "among the providers whose key is set. ollama and custom need --model (or "
        "ROADMODEL_MODEL); custom also needs ROADMODEL_BASE_URL + ROADMODEL_API_KEY."
    ),
)
@click.option(
    "--model", type=str, help="Optional explicit model id override for the selected provider."
)
@click.option(
    "--user-context",
    "user_context_path",
    type=click.Path(path_type=Path, dir_okay=False, resolve_path=False),
    help="Path to user-context.md override.",
)
@_error_mapped
def recommend(
    prompt: str | None,
    prompt_file: Path | None,
    emit_json: bool,
    output: str,
    legacy: bool,
    input_tokens: int | None,
    output_tokens: int | None,
    max_mode: bool,
    thinking_budget: int | None,
    max_output_tokens: int | None,
    temperature: float | None,
    provider: str | None,
    model: str | None,
    user_context_path: Path | None,
) -> None:
    """Recommend model, platform, settings, and rationale for a prompt."""

    if prompt and prompt_file:
        raise click.UsageError("Use either PROMPT or --file, not both.")
    if not prompt and not prompt_file:
        raise click.UsageError("Provide PROMPT or --file PATH.")
    if prompt is not None:
        prompt_text = prompt
    elif prompt_file is not None:
        prompt_text = prompt_file.read_text(encoding="utf-8")
    else:
        raise click.UsageError("Provide PROMPT or --file PATH.")

    if (input_tokens is None) ^ (output_tokens is None):
        raise click.UsageError(
            "Use both --input-tokens and --output-tokens together, or omit both."
        )

    config = load_config(
        cli_provider=provider,
        cli_model=model,
        cli_user_context=user_context_path,
    )

    if user_context_path is not None and not user_context_path.expanduser().exists():
        raise UserContextNotFoundError(user_context_path.expanduser())
    env_user_context = os.environ.get("ROADMODEL_USER_CONTEXT")
    if (
        user_context_path is None
        and env_user_context
        and not Path(env_user_context).expanduser().exists()
    ):
        raise UserContextNotFoundError(Path(env_user_context).expanduser())

    if not config.user_context_path.exists():
        bootstrap_target = user_context.default_user_context_home()
        user_context.bootstrap(bootstrap_target)
        click.echo(
            f"Created {bootstrap_target} from bundled template. "
            "Edit it with your real subscription state, then re-run.",
            err=True,
        )
        raise click.exceptions.Exit(6)

    if user_context.is_bootstrap_unchanged(config.user_context_path):
        click.echo(
            "Warning: user-context.md still includes placeholder values like $XXX; proceeding anyway.",
            err=True,
        )

    want_json = emit_json or output.lower() == "json"

    if legacy:
        result = recommender.recommend(
            prompt_text,
            config,
            max_output_tokens=max_output_tokens,
            thinking_budget=thinking_budget,
            temperature=temperature,
        )
        if want_json:
            click.echo(json.dumps(result, indent=2))
        else:
            click.echo(_legacy_block(result))
        return

    try:
        structured = recommender.recommend_structured(
            prompt_text,
            config,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            max_mode=max_mode,
            max_output_tokens=max_output_tokens,
            thinking_budget=thinking_budget,
            temperature=temperature,
        )
    except (ValueError, AlternativeRejectedError) as exc:
        _emit_recommend_cost_error(exc)

    if want_json:
        used = engines.last()
        structured["engine"] = used.as_dict() if used else None
        click.echo(json.dumps(structured, indent=2))
        return
    click.echo(_format_structured_text(structured), nl=False)


def _scoring_user_context(user_context_path: Path | None) -> str:
    """The user-context text the scorer reads: ``--user-context``, else
    ROADMODEL_USER_CONTEXT, else the default path; empty when none exists. A
    path named explicitly that does not exist is an error."""
    if user_context_path is not None and not user_context_path.expanduser().exists():
        raise UserContextNotFoundError(user_context_path.expanduser())
    env_user_context = os.environ.get("ROADMODEL_USER_CONTEXT")
    if (
        user_context_path is None
        and env_user_context
        and not Path(env_user_context).expanduser().exists()
    ):
        raise UserContextNotFoundError(Path(env_user_context).expanduser())
    resolved = user_context.resolve(cli_path=user_context_path)
    return user_context.read(resolved) if resolved.exists() else ""


@cli.command("score")
@click.option(
    "--category",
    required=True,
    type=click.Choice(list(scoring.CATEGORIES), case_sensitive=False),
    help="PRIMARY task category (what the selector's Step 1 classifies).",
)
@click.option(
    "--complexity",
    required=True,
    type=click.Choice(list(scoring.COMPLEXITIES), case_sensitive=False),
    help="Overall complexity (the selector's Step 2).",
)
@click.option(
    "--novel",
    is_flag=True,
    default=False,
    help="High complexity AND novel problem-solving / multi-step proof (raises the bar to S).",
)
@click.option(
    "--budget",
    type=click.Choice(list(scoring.BUDGETS), case_sensitive=False),
    default=None,
    help="Budget posture; defaults to the user-context's declared Budget priority.",
)
@click.option("--top", type=int, default=12, show_default=True, help="Rows to print.")
@click.option(
    "--output",
    type=click.Choice(["text", "json"], case_sensitive=False),
    default="text",
    show_default=True,
)
@click.option(
    "--user-context",
    "user_context_path",
    type=click.Path(path_type=Path),
    default=None,
    help="Path to user-context.md override.",
)
def score_command(
    category: str,
    complexity: str,
    novel: bool,
    budget: str | None,
    top: int,
    output: str,
    user_context_path: Path | None,
) -> None:
    """Rank (model, platform, effort) candidates in code — no engine call.

    The deterministic scoring core behind the selector: quality from the
    Artificial Analysis evidence for the category, a penalty for missing the
    complexity's requirement, and a market-priced cost term that reads your
    funding, consumption headroom and Usage-pool status from user-context.md.
    Every term is printed so a pick can be audited line by line.
    """
    text = _scoring_user_context(user_context_path)
    posture = (budget or scoring.declared_budget(text)).lower()
    try:
        task = scoring.Task(
            category=category.lower(),
            complexity=complexity.lower(),
            novel=novel,
            budget=posture,
        )
        ranking = scoring.rank(task, text, top=None)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    if output.lower() == "json":
        payload = ranking.to_dict()
        payload["candidates"] = payload["candidates"][: max(0, top)]
        click.echo(json.dumps(payload, indent=2))
        return
    click.echo(scoring.render_text(ranking, limit=top))


@cli.command("backup")
@click.option(
    "--category",
    required=True,
    type=click.Choice(list(scoring.CATEGORIES), case_sensitive=False),
    help="PRIMARY task category of the pick.",
)
@click.option(
    "--complexity",
    required=True,
    type=click.Choice(list(scoring.COMPLEXITIES), case_sensitive=False),
    help="Overall complexity of the pick's task.",
)
@click.option("--novel", is_flag=True, default=False, help="High complexity AND novel.")
@click.option("--model", required=True, help="The pick's model: catalog id or name.")
@click.option("--effort", required=True, help="The pick's effort, as its dial names it.")
@click.option(
    "--budget",
    type=click.Choice(list(scoring.BUDGETS), case_sensitive=False),
    default=None,
    help="Budget posture; defaults to the user-context's declared Budget priority.",
)
@click.option(
    "--output",
    type=click.Choice(["text", "json"], case_sensitive=False),
    default="text",
    show_default=True,
)
@click.option(
    "--user-context",
    "user_context_path",
    type=click.Path(path_type=Path),
    default=None,
    help="Path to user-context.md override.",
)
def backup_command(
    category: str,
    complexity: str,
    novel: bool,
    model: str,
    effort: str,
    budget: str | None,
    output: str,
    user_context_path: Path | None,
) -> None:
    """Name the cross-maker backup for a pick, in code — no engine call.

    The rule /recommend backs each pick up by: another maker's model that does
    the job as well, for the least; where the benchmarks cannot tell two
    substitutes apart, the cheaper. Prints the roadmap Settings Backup cell.

    When the pick's platform offers a newer version of the pick's model (same
    series: GPT-6 Sol -> GPT-6.1 Sol), it first prints that model on a MODEL
    line: a recommendation always names the latest version, so the step runs
    it instead, and the backup printed is its backup.
    """
    text = _scoring_user_context(user_context_path)
    posture = (budget or scoring.declared_budget(text)).lower()
    try:
        task = scoring.Task(category.lower(), complexity.lower(), novel, posture)
        successor = scoring.successor_for_pick(task, text, model, effort)
        runs = successor.candidate.model_id if successor is not None else model
        backup = scoring.backup_for_pick(task, text, runs, effort)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    cell = scoring.backup_cell(backup) if backup is not None else "None"
    model_cell = scoring.backup_cell(successor) if successor is not None else None
    if output.lower() == "json":
        payload: dict[str, Any] = {
            "model": None,
            "model_cell": model_cell,
            "backup": None,
            "cell": cell,
        }
        if successor is not None:
            s = successor.candidate
            payload["model"] = {
                "model_id": s.model_id,
                "model": s.model_name,
                "platform_id": s.platform_id,
                "platform": s.platform_name,
                "effort": successor.effort,
                "native_effort": successor.native,
                "replaces": successor.replaces,
            }
        if backup is not None:
            c = backup.candidate
            payload["backup"] = {
                "model_id": c.model_id,
                "model": c.model_name,
                "platform_id": c.platform_id,
                "platform": c.platform_name,
                "effort": backup.effort,
                "native_effort": backup.native,
            }
        click.echo(json.dumps(payload, indent=2, ensure_ascii=False))
        return
    if successor is not None:
        click.echo(f"MODEL    {model_cell}")
        click.echo(
            f"         replaces {successor.replaces}: the latest version of its series "
            "on this platform"
        )
    click.echo(f"BACKUP   {cell}")


@cli.command("ladder")
@click.option(
    "--category",
    required=True,
    type=click.Choice(list(scoring.CATEGORIES), case_sensitive=False),
    help="PRIMARY task category of the step (or `planning` for a phase roadmap).",
)
@click.option(
    "--complexity",
    required=True,
    type=click.Choice(list(scoring.COMPLEXITIES), case_sensitive=False),
    help="Overall complexity of the step.",
)
@click.option("--novel", is_flag=True, default=False, help="High complexity AND novel.")
@click.option(
    "--phase",
    is_flag=True,
    default=False,
    help="The session that writes a phase roadmap: its Quality column at its deepest rung.",
)
@click.option(
    "--budget",
    type=click.Choice(list(scoring.BUDGETS), case_sensitive=False),
    default=None,
    hidden=True,
    help="Ignored: the ladder names no column, so the Budget priority does not reach it.",
)
@click.option(
    "--output",
    type=click.Choice(["markdown", "json"], case_sensitive=False),
    default="markdown",
    show_default=True,
)
@click.option(
    "--user-context",
    "user_context_path",
    type=click.Path(path_type=Path),
    default=None,
    help="Path to user-context.md override.",
)
def ladder_command(
    category: str,
    complexity: str,
    novel: bool,
    phase: bool,
    budget: str | None,
    output: str,
    user_context_path: Path | None,
) -> None:
    """Print a roadmap's Settings as the full ladder — no engine call.

    The Cost / Balanced / Quality picks /recommend shows, each ranked three
    deep (pick, runner-up, and a backup from another maker) with each option's
    effort and Epoch Capabilities Index (ECI), read with every usage pool at headroom: a pool's state
    never steers it. It names no column to run; the operator picks the option.
    """
    text = _scoring_user_context(user_context_path)
    posture = (budget or scoring.declared_budget(text)).lower()
    try:
        task = scoring.Task(category.lower(), complexity.lower(), novel, posture)
        settings = scoring.settings_ladder(task, text, phase=phase)
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    if settings is None:
        raise click.ClickException("no model in this user-context's pool carries an ECI score")
    if output.lower() == "json":
        click.echo(json.dumps(settings, indent=2, ensure_ascii=False))
        return
    click.echo(settings["markdown"])
    if settings["backup_warning"]:
        click.echo(f"\n> {settings['backup_warning']}")


@cli.command("relayout")
@click.argument(
    "paths",
    nargs=-1,
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
)
@click.option(
    "--check",
    is_flag=True,
    default=False,
    help="Report the ladders without rewriting them; exit 1 if any would change.",
)
def relayout_command(paths: tuple[Path, ...], check: bool) -> None:
    """Rewrite each roadmap's Settings ladders as the ladder table.

    Every ladder roadmodel 0.2.86–0.2.94 wrote (a table with Cost / Balanced /
    Quality columns, or 0.2.94's lists) becomes the table: Cost, Balanced and
    Quality columns, with Pick, Runner-up and Backup groups of Model /
    Platform / Level / AA / Price rows. Every model, platform, level and AA
    Index is kept as written, and Price is filled in from the bundled catalog.
    A step that is Complete or In progress, and a phase whose roadmap exists,
    keep their ladder as the record of what ran or is running. Every other
    ladder loses its Runs paragraph: a ladder names no column to run.
    """
    from roadmodel import ladder_layout

    price = scoring.ladder_price_by_name(cost._load_catalog())
    found = 0
    for path in paths:
        text = path.read_text(encoding="utf-8")
        new, count, kept = ladder_layout.relayout(
            text, price=price, phase_written=_phase_written(path.parent)
        )
        if not count and not kept:
            continue
        found += count
        if count and not check:
            path.write_text(new, encoding="utf-8")
        click.echo(f"{path}: {count} converted, {kept} kept (Complete, In progress or written)")
    if check and found:
        raise SystemExit(1)


@cli.command("rerank")
@click.argument(
    "paths",
    nargs=-1,
    required=True,
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
)
@click.option(
    "--check",
    is_flag=True,
    default=False,
    help="Report the ladders without rewriting them; exit 1 if any would change.",
)
@click.option(
    "--hint",
    "hints",
    multiple=True,
    metavar="FILE:SECTION=CATEGORY/COMPLEXITY[/novel]",
    help="Classification for a ladder whose note names none and whose Picks match "
    "several (e.g. 'phase31.6-roadmap.md:Step 5=coding/high').",
)
@click.option(
    "--user-context",
    "user_context_path",
    type=click.Path(path_type=Path),
    default=None,
    help="Path to user-context.md override.",
)
def rerank_command(
    paths: tuple[Path, ...], check: bool, hints: tuple[str, ...], user_context_path: Path | None
) -> None:
    """Re-rank each roadmap's ladder tables by this release's rules.

    For every ladder table under a step that has not started, or a phase whose
    roadmap does not exist, prints the ladder this release ranks for the same
    classification: the one its note names, else the one a --hint gives, else
    the only one whose Picks match the table's. A ladder whose Runner-up or
    Backup changes gains a `> Settings updated` line beneath it. Complete and
    In progress steps, and written phases, keep their ladder; a ladder whose
    classification stays unclear is reported and left as it is.

    The Suggested line above each of those tables is kept equal to the column
    and rank it names. A ladder without one gets it from the option its
    rationale says fits best; one whose rationale names none is reported, for
    whoever reads the step to choose.
    """
    import datetime as _dt
    from collections import Counter

    from roadmodel import ladder_layout

    text_ctx = _scoring_user_context(user_context_path)
    budget = scoring.declared_budget(text_ctx).lower()
    cache: dict[tuple[tuple[str, str, bool], bool], dict[str, Any] | None] = {}

    def ladder_for(key: tuple[str, str, bool], phase: bool) -> dict[str, Any] | None:
        if (key, phase) not in cache:
            task = scoring.Task(key[0], key[1], key[2], budget)
            cache[(key, phase)] = scoring.settings_ladder(task, text_ctx, phase=phase)
        return cache[(key, phase)]

    def picks(got: dict[str, Any]) -> tuple[tuple[str, str], ...]:
        return tuple(
            (str(got["columns"][t]["model"]), str(got["columns"][t]["level_cell"]))
            for t in scoring.LADDER_TIERS
        )

    def ranks(got: dict[str, Any]) -> tuple[tuple[str, ...], ...]:
        cols = [got["columns"][t] for t in scoring.LADDER_TIERS]
        return tuple(
            tuple("none" if o is None else str(o["model"]) for o in opts)
            for opts in (cols, [c["runner_up"] for c in cols], [c["backup"] for c in cols])
        )

    hinted: dict[tuple[str, str], tuple[str, str, bool]] = {}
    for hint in hints:
        where, _, what = hint.partition("=")
        name, _, section = where.partition(":")
        parts = what.strip().lower().split("/")
        if len(parts) not in (2, 3) or not name or not section:
            raise click.ClickException(f"--hint {hint!r}: use FILE:SECTION=CATEGORY/COMPLEXITY")
        hinted[(name.strip(), section.strip())] = (parts[0], parts[1], parts[2:] == ["novel"])
    keys = scoring.table_keys()
    today = _dt.date.today().isoformat()
    pending = 0
    unresolved: list[str] = []
    unsuggested: list[str] = []
    for path in paths:
        text = path.read_text(encoding="utf-8")
        lines = text.split("\n")
        counts: Counter[str] = Counter()
        replacements: dict[int, tuple[int, str]] = {}
        for block in ladder_layout.table_ladders(text, phase_written=_phase_written(path.parent)):
            if block.done:
                counts["kept"] += 1
                continue
            key = block.ranked_for or hinted.get((path.name, block.section))
            if key is None:
                matches = [
                    k for k in keys if (g := ladder_for(k, block.phase)) and picks(g) == block.picks
                ]
                tables = {
                    str((ladder_for(k, block.phase) or {})["markdown"]).split("\n\n")[0]
                    for k in matches
                }
                if len(tables) != 1:
                    counts["unresolved"] += 1
                    found = ", ".join(
                        "/".join(map(str, k[:2])) + ("/novel" if k[2] else "") for k in matches
                    )
                    unresolved.append(
                        f"{path}: {block.section or 'ladder'} — "
                        + (
                            f"Picks match {found}"
                            if matches
                            else "no classification reproduces its Picks"
                        )
                    )
                    continue
                key = matches[0]
                guessed = len(matches) > 1
            else:
                guessed = False
            got = ladder_for(key, block.phase)
            if got is None:
                counts["unresolved"] += 1
                unresolved.append(f"{path}: {block.section or 'ladder'} — no ladder for {key}")
                continue
            md = str(got["markdown"])
            if guessed:
                # Several classifications rank this ladder alike: the table is
                # right, but naming one of them in the note would be a guess.
                md = _drop_ranked_for(md)
            if block.conversation and block.conversation != "New":
                md = md.replace(
                    "**Conversation:** New", f"**Conversation:** {block.conversation}", 1
                )
            now = "\n".join(lines[block.start : block.end])
            # The Suggested line above the table names a column and a rank:
            # it moves with the cell it names, never to another one.
            start, above = block.start, ""
            if block.suggested is None:
                unsuggested.append(f"{path}: {block.section or 'ladder'}")
            else:
                line = scoring.suggested_line(got, *block.suggested)
                if block.suggested_at is None or lines[block.suggested_at] != line:
                    counts["suggested"] += 1
                    above = f"{line}\n\n"
                    if block.suggested_at is not None:
                        start = block.suggested_at
            if md == now:
                counts["unchanged"] += 1
                if above:
                    replacements[start] = (block.end, above + now)
                continue
            # The line says what changed, never why: a release can move a
            # ladder for any reason (0.2.97 makers, 0.2.107 measured prices).
            was = [
                f"{tier.capitalize()} Pick was "
                + (" · ".join(block.picks[n]) if n < len(block.picks) else "—")
                for n, (tier, now) in enumerate(zip(scoring.LADDER_TIERS, picks(got), strict=True))
                if n >= len(block.picks) or block.picks[n] != now
            ]
            for r, label in ((1, "Runner-up"), (2, "Backup")):
                old = block.ranks[r] if r < len(block.ranks) else ()
                for n, tier in enumerate(scoring.LADDER_TIERS):
                    before = old[n].strip("*") if n < len(old) else "—"
                    if before != ranks(got)[r][n]:
                        was.append(f"{tier.capitalize()} {label} was {before}")
            if was:
                md += (
                    f"\n\n> Settings updated {today} (rerank, roadmodel "
                    f"{__version__}): {'; '.join(was)}."
                )
            replacements[start] = (block.end, above + md)
            counts["reranked"] += 1
        if replacements and not check:
            path.write_text(ladder_layout.replace_ladders(text, replacements), encoding="utf-8")
        pending += len(replacements)
        if counts:
            click.echo(
                f"{path}: {counts['reranked']} re-ranked, {counts['unchanged']} unchanged, "
                f"{counts['kept']} kept, {counts['unresolved']} unresolved"
                + (f", {counts['suggested']} Suggested written" if counts["suggested"] else "")
            )
    for line in unresolved:
        click.echo(f"  unresolved {line}; pass --hint or run /roadmap-refresh")
    for line in unsuggested:
        click.echo(f"  no suggestion {line}; choose its best fit and write **Suggested:** above it")
    if check and pending:
        raise SystemExit(1)


def _drop_ranked_for(markdown: str) -> str:
    """``markdown`` with its note's "Ranked for …" sentence removed and the
    note re-wrapped at 80 columns."""
    parts = markdown.split("\n\n")
    for i, part in enumerate(parts):
        flat = " ".join(part.split())
        if flat.startswith("Ranked for "):
            rest = re.sub(r"^Ranked for [^.]*\.\s*", "", flat)
            parts[i] = textwrap.fill(rest, width=80, break_long_words=False)
    return "\n\n".join(p for p in parts if p)


def _phase_written(directory: Path) -> Callable[[str], bool]:
    """Whether a phase's roadmap exists beside the project roadmap:
    ``phase<id>-roadmap.md`` or ``phase<id>-<slug>-roadmap.md``, the id as the
    heading writes it or with its number zero-padded (`4.10` → `04.10`)."""
    names = [p.name.lower() for p in directory.glob("phase*-roadmap.md")]

    def written(phase: str) -> bool:
        pid = phase.lower()
        number = re.match(r"(\d+)(.*)", pid)
        ids = {pid} | ({number.group(1).zfill(2) + number.group(2)} if number else set())
        return any(
            re.fullmatch(rf"phase{re.escape(i)}(-[a-z0-9.-]+)?-roadmap\.md", n)
            for i in ids
            for n in names
        )

    return written


@cli.command("cost")
@click.option("--model", required=True, help="Catalog model id or display name.")
@click.option("--platform", required=True, help="Access method id or display name.")
@click.option("--input-tokens", type=int, required=True)
@click.option("--output-tokens", type=int, required=True)
@click.option("--max-mode", is_flag=True, default=False)
@click.option(
    "--output",
    type=click.Choice(["text", "json"], case_sensitive=False),
    default="text",
    show_default=True,
)
def cost_command(
    model: str,
    platform: str,
    input_tokens: int,
    output_tokens: int,
    max_mode: bool,
    output: str,
) -> None:
    """Estimate session cost for a model and access method."""

    try:
        estimate = cost.estimate_session_cost(
            model,
            platform,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            max_mode=max_mode,
        )
    except (ValueError, AlternativeRejectedError) as exc:
        click.echo(str(exc), err=True)
        raise click.exceptions.Exit(4) from exc

    if output.lower() == "json":
        click.echo(json.dumps(asdict(estimate), indent=2))
        return
    click.echo(_format_cost_command_text(estimate))


@cli.group()
def catalog() -> None:
    """Read bundled catalog documents shipped with roadmodel."""


@catalog.command("show")
@click.option(
    "--doc",
    type=click.Choice(["selector", "tier-cost-scale"], case_sensitive=False),
    default="selector",
    show_default=True,
    help="Catalog document to print.",
)
@_error_mapped
def catalog_show(doc: str) -> None:
    """Print a bundled catalog document to stdout."""

    click.echo(_read_catalog_doc(doc), nl=False)


@catalog.command("path")
@click.option(
    "--doc",
    type=click.Choice(["selector", "tier-cost-scale"], case_sensitive=False),
    default="selector",
    show_default=True,
    help="Catalog document path to print.",
)
@_error_mapped
def catalog_path(doc: str) -> None:
    """Print the on-disk path for a bundled catalog document."""

    click.echo(str(_catalog_doc_path(doc)))


@cli.group()
def context() -> None:
    """Inspect or initialize the user-context.md file used at recommendation time."""


@context.command("show")
@click.option(
    "--user-context",
    "user_context_path",
    type=click.Path(path_type=Path, dir_okay=False, resolve_path=False),
    help="Path override for user-context.md.",
)
@_error_mapped
def context_show(user_context_path: Path | None) -> None:
    """Print the resolved user-context.md file."""

    resolved = user_context.resolve(cli_path=user_context_path)
    if user_context_path is not None and not user_context_path.expanduser().exists():
        raise UserContextNotFoundError(user_context_path.expanduser())
    if not resolved.exists():
        raise UserContextNotFoundError(resolved)
    click.echo(user_context.read(resolved), nl=False)


@context.command("path")
@click.option(
    "--user-context",
    "user_context_path",
    type=click.Path(path_type=Path, dir_okay=False, resolve_path=False),
    help="Path override for user-context.md.",
)
@_error_mapped
def context_path(user_context_path: Path | None) -> None:
    """Print the resolved user-context.md path (or bootstrap target when missing)."""

    click.echo(str(user_context.resolve(cli_path=user_context_path)))


@context.command("init")
@click.option("--force", is_flag=True, help="Overwrite the existing file if present.")
@_error_mapped
def context_init(force: bool) -> None:
    """Bootstrap user-context.md from the bundled template at the default config location."""

    target = user_context.default_user_context_home()
    if target.exists() and not force:
        raise click.ClickException(f"{target} already exists; re-run with --force to overwrite.")
    user_context.bootstrap(target)
    click.echo(str(target))


@cli.command("export-kit")
@click.argument(
    "target",
    type=click.Path(path_type=Path, file_okay=False, exists=True, resolve_path=True),
    default=".",
)
@click.option(
    "--dest",
    default="planning",
    show_default=True,
    help="Subdirectory created inside TARGET to hold the kit.",
)
@click.option(
    "--force",
    is_flag=True,
    help="Overwrite an existing user-context.md in the kit from your resolved "
    "user-context (the catalog docs, templates, and prompts are always "
    "refreshed; a kit user-context is never replaced by the blank template).",
)
@click.option(
    "--user-context",
    "user_context_path",
    type=click.Path(path_type=Path, dir_okay=False, resolve_path=False),
    help="user-context.md to copy into the kit "
    "(default: the resolved user-context, else the bundled template).",
)
@_error_mapped
def export_kit(target: Path, dest: str, force: bool, user_context_path: Path | None) -> None:
    """Export the planning kit into TARGET/<dest>/ for in-editor roadmap authoring.

    Writes the model selector, the tier-cost scale, the project- and
    phase-roadmap templates, and a HOW-TO-USE guide from the bundled catalog,
    plus your user-context.md. An AI in your editor can then author roadmaps
    with per-step model recommendations by running the selector in its own
    context — no per-call API spend, no shell or network required, identical
    on every OS. Re-run after `pip install -U roadmodel` to refresh the catalog.
    """
    target = target.resolve(strict=True)
    planning = target / dest
    templates = planning / "templates"
    prompts = planning / "prompts"

    bundled: list[tuple[Traversable, Path]] = [
        (recommender.BUNDLED_SELECTOR_PATH, planning / "model-selector.txt"),
        (recommender.BUNDLED_TIER_COST_PATH, planning / "model-tier-cost-scale.md"),
        (recommender.BUNDLED_SETTINGS_DISPLAY_PATH, planning / "settings-display.md"),
        (
            recommender.BUNDLED_PROJECT_ROADMAP_TEMPLATE_PATH,
            templates / "project-roadmap-template.md",
        ),
        (recommender.BUNDLED_PHASE_ROADMAP_TEMPLATE_PATH, templates / "phase-roadmap-template.md"),
        (recommender.BUNDLED_PLANNING_KIT_HOWTO_PATH, planning / "HOW-TO-USE.md"),
        (recommender.BUNDLED_PROMPT_PROJECT_ROADMAP_PATH, prompts / "project-roadmap.md"),
        (recommender.BUNDLED_PROMPT_PHASE_ROADMAP_PATH, prompts / "phase-roadmap.md"),
    ]
    # Validate EVERY destination before writing even public documents. Ignore
    # protection must exist before any private context or staging bytes do.
    for _, out in bundled:
        safe_destination(target, out.relative_to(target))
    uc_out = protect_export(target, Path(dest) / "user-context.md")

    # Resolve all public resources before starting to replace the kit.
    def kit_text(resource: Traversable) -> str:
        text = resource.read_text(encoding="utf-8")
        # The roadmap engine reads the selector as /recommend's engine does:
        # no superseded model, and only the latest version of each series.
        if resource == recommender.BUNDLED_SELECTOR_PATH:
            text = recommender.selector_for_engine(text)
        return text

    contents = [(kit_text(resource).encode("utf-8"), out) for resource, out in bundled]
    written: list[Path] = []
    for data, out in contents:
        atomic_private_write(out, data)
        written.append(out)

    # user-context: copy the operator's real file when present; otherwise seed
    # the bundled template so platform selection still has a schema to fill in.
    resolved = user_context.resolve(cli_path=user_context_path)
    if uc_out.exists() and not force:
        atomic_private_write(uc_out, read_private_output(uc_out))
        uc_note = f"  = {uc_out.relative_to(target)} (kept; --force to overwrite)"
    elif uc_out.exists() and not resolved.exists():
        atomic_private_write(uc_out, read_private_output(uc_out))
        # --force means "refresh from my curated user-context", never "replace
        # a real file with the blank template". A machine without the curated
        # file (a second PC, CI) keeps the kit's existing one.
        uc_note = (
            f"  = {uc_out.relative_to(target)} (kept; --force had nothing to copy "
            f"from — no user-context at {resolved})"
        )
    elif resolved.exists():
        atomic_private_write(uc_out, user_context.read(resolved).encode("utf-8"))
        uc_note = f"  + {uc_out.relative_to(target)} (from {resolved})"
    else:
        _write_bundled_text(recommender.BUNDLED_USER_CONTEXT_TEMPLATE_PATH, uc_out)
        uc_note = (
            f"  ! {uc_out.relative_to(target)} (bundled TEMPLATE — fill in your subscriptions)"
        )

    click.echo(f"Exported roadmodel planning kit -> {planning}")
    for out in written:
        click.echo(f"  + {out.relative_to(target)}")
    click.echo(uc_note)
    click.echo("")
    click.echo(
        f"Next: open {dest}/prompts/phase-roadmap.md (or project-roadmap.md), fill "
        f"the placeholders, and paste it into a new AI chat in this project. The "
        f"AI runs @{dest}/model-selector.txt against @{dest}/user-context.md as the "
        f"engine — no external API. See @{dest}/HOW-TO-USE.md."
    )


def _mcp_server_executable() -> Path:
    """Absolute path to THIS interpreter's ``roadmodel-mcp`` launcher.

    Resolved from the interpreter's own scripts dir rather than PATH. Inside a
    conda env / venv the launcher usually is NOT on PATH, which is exactly what
    makes a bare ``roadmodel-mcp`` registration resolve to nothing ("term not
    recognized") from other projects. Registering the absolute path means the
    client can launch it from anywhere without activating this environment.
    """
    name = "roadmodel-mcp.exe" if os.name == "nt" else "roadmodel-mcp"
    candidate = Path(sysconfig.get_path("scripts")) / name
    if candidate.is_file():
        return candidate
    found = shutil.which("roadmodel-mcp")
    if found:
        return Path(found)
    raise click.ClickException(
        f"Could not find the {name} launcher for this interpreter "
        f"(looked in {sysconfig.get_path('scripts')}). Install the MCP extra "
        'into this environment:\n  pip install -U "roadmodel[mcp]"'
    )


def _render_command(argv: list[str]) -> str:
    """Copy-pasteable rendering of ``argv`` for the current platform."""
    if os.name == "nt":
        return subprocess.list2cmdline(argv)
    return shlex.join(argv)


@cli.command("setup-mcp")
@click.option(
    "--scope",
    type=click.Choice(["user", "project", "local"]),
    default="user",
    show_default=True,
    help="Claude Code scope. 'user' makes roadmodel available in EVERY project on this machine.",
)
@click.option(
    "--name", default="roadmodel", show_default=True, help="Name to register the server as."
)
@click.option(
    "--force", is_flag=True, help="Re-register if NAME already exists (re-points it here)."
)
@click.option("--dry-run", is_flag=True, help="Print the command that would run; change nothing.")
@_error_mapped
def setup_mcp(scope: str, name: str, force: bool, dry_run: bool) -> None:
    """Register roadmodel's MCP server with Claude Code — one command, every project.

    Registers this environment's `roadmodel-mcp` by ABSOLUTE path, so it works
    from any project without activating this env or editing PATH. Afterwards
    every project can call `read_catalog` (the whole selector + catalog, offline
    and keyless) with no per-project install and no `planning/` folder to export
    or refresh — `pip install -U "roadmodel[mcp]"` becomes the entire update story.
    """
    if importlib.util.find_spec("mcp") is None:
        raise click.ClickException(
            "The MCP SDK is not installed in this environment. Install the extra:\n"
            '  pip install -U "roadmodel[mcp]"'
        )
    server = _mcp_server_executable()
    add_argv = ["claude", "mcp", "add", "--scope", scope, name, "--", str(server)]

    if dry_run:
        click.echo(_render_command(add_argv))
        return

    claude = shutil.which("claude")
    if claude is None:
        raise click.ClickException(
            "The `claude` CLI is not on PATH, so the server could not be registered "
            "automatically. Run this yourself:\n\n  " + _render_command(add_argv)
        )
    add_argv[0] = claude

    if force:
        subprocess.run(  # noqa: S603  # nosec B603 - fixed argv, resolved path, never shell=True
            [claude, "mcp", "remove", "--scope", scope, name],
            capture_output=True,
            text=True,
            check=False,
        )

    result = subprocess.run(  # noqa: S603  # nosec B603 - fixed argv, never shell=True
        add_argv, capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        if "already exists" in detail.lower() and not force:
            raise click.ClickException(
                f"An MCP server named '{name}' is already registered at {scope} scope.\n"
                "Re-run with --force to re-point it at this environment."
            )
        raise click.ClickException(f"`claude mcp add` failed:\n{detail}")

    click.echo(f"Registered MCP server '{name}' ({scope} scope) -> {server}")
    click.echo("")
    click.echo("Every project on this machine can now use roadmodel — no per-project setup.")
    click.echo("  Verify:  claude mcp list")
    click.echo('  Use:     ask an AI in any project to "call roadmodel\'s read_catalog"')
    click.echo('  Update:  pip install -U "roadmodel[mcp]"   (all projects, instantly)')


@cli.command("setup-check")
@click.argument(
    "path",
    type=click.Path(path_type=Path, file_okay=False, exists=True, resolve_path=True),
    default=".",
)
@click.option(
    "--output",
    type=click.Choice(["text", "json"], case_sensitive=False),
    default="text",
    show_default=True,
)
@click.option(
    "--user-context",
    "user_context_path",
    type=click.Path(path_type=Path, dir_okay=False),
    default=None,
    help="Path to user-context.md override.",
)
@_error_mapped
def setup_check_command(path: Path, output: str, user_context_path: Path | None) -> None:
    """Report whether PATH is set up the way a roadmap's steps assume.

    Prints PASS, FAIL or SKIP for a git repository, an `origin` remote, an
    installed pre-commit hook, a CI workflow and an agent-instructions file,
    plus the editor and agent-shell settings your user-context's `Project
    setup defaults` name. Offline and read-only: it changes nothing and makes
    no model call. Exits 1 on any FAIL.
    """
    from roadmodel import setup_check

    try:
        report = setup_check.run(path, _scoring_user_context(user_context_path))
    except setup_check.GitUnavailableError as exc:
        raise click.ClickException(str(exc)) from exc
    if output.lower() == "json":
        click.echo(json.dumps(report.as_json(), indent=2, ensure_ascii=False))
    else:
        click.echo(f"Project setup: {report.path}")
        for check in report.checks:
            click.echo(f"  {check.status}  {check.label:<18}  {check.detail}")
    if report.status == "FAIL":
        raise click.exceptions.Exit(1)


@cli.command()
@_error_mapped
def version() -> None:
    """Print the installed roadmodel version."""

    click.echo(__version__)


def _utf8_output() -> None:
    """Write UTF-8 whatever the console or pipe defaults to. A Windows pipe
    is cp1252, which has no ≈ or non-breaking hyphen, so `roadmodel ladder`
    run from an agent's shell there ended in a UnicodeEncodeError. Agents
    copy the table as printed, so a "?" for each will not do."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            with contextlib.suppress(ValueError, OSError):
                stream.reconfigure(encoding="utf-8", errors=stream.errors)


def main() -> None:
    _utf8_output()
    cli()
