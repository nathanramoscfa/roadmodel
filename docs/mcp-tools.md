# MCP Tool Reference

`roadmodel-mcp` exposes four tools over the
[Model Context Protocol](https://modelcontextprotocol.io/). This
document is the schema reference — signatures, parameters, return
shapes, and worked examples. For installation and per-client
registration walk-throughs, see [docs/mcp-setup.md](mcp-setup.md).

## Tools

- [`recommend_model`](#recommend_model) — recommend a model /
  platform / settings block for a single task description.
- [`generate_phase_roadmap`](#generate_phase_roadmap) — the instructions
  and template for writing a phase roadmap from a brief; no engine call.
- [`read_catalog`](#read_catalog) — return the bundled
  selector, tier-cost-scale doc, and catalog JSON verbatim.
- [`score_candidates`](#score_candidates) — rank (model, platform,
  effort) candidates in code for a classified task; no engine call.
- [`roadmap_settings`](#roadmap_settings) — a roadmap Settings table as
  the full Cost / Balanced / Quality ladder with backups; no engine call.

`recommend_model`, `score_candidates` and `roadmap_settings` read your
user-context file, found the way the CLI finds it
([docs/user-context-setup.md](user-context-setup.md)). Only
`recommend_model` calls an engine, so only it needs a provider key
([docs/byo-key-setup.md](byo-key-setup.md)).
The MCP transport adds no extra configuration surface.

## `recommend_model`

Recommend a model, platform, and settings for a single task.
Equivalent to `roadmodel recommend --json PROMPT` on the CLI side.

### Signature

```python
def recommend_model(
    task_description: str,
    context: str | None = None,
) -> dict
```

### Parameters

| Name               | Type          | Required | Description                                                                                                                                                  |
| ------------------ | ------------- | -------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `task_description` | `str`         | yes      | The prompt the recommendation is for. Free-form natural language; the selection algorithm reads task category and complexity from this string.               |
| `context`          | `str \| None` | no       | Optional project / codebase context appended to the system prompt under `Project context:` and to the user prompt. Use to disambiguate ambiguous task types. |

### Returns

`dict` with the structured-recommendation payload:

| Key                     | Type            | Description                                                                                                                                       |
| ----------------------- | --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| `model`                 | `str`           | The recommended model ID (e.g. `claude-opus-4-7`).                                                                                                |
| `platform`              | `str`           | The recommended access platform (e.g. `Claude Code`, `Cursor`, `Anthropic API direct`).                                                           |
| `settings`              | `dict[str, str]`| Per-platform settings dict, carrying **only the dials the chosen platform exposes** — a dial the surface lacks is absent from the dict, never present with `Off` or `N/A`. Claude Code → `{effort, ultracode?, thinking?}` — `ultracode: "On"` when the pick runs Ultracode (its own switch beside the effort slider since Claude Code 2.1.284), and `thinking` only on a model that can turn thinking off (Claude Opus, Sonnet and Haiku from 5.5 on and the Fable models always think, so they carry none); no Max Mode on that surface; Codex → `{intelligence}` (Codex's UI name for the effort dial); Cursor → `{effort?, thinking}` — `effort` only for a model whose Grok Build page lists effort levels, and `thinking` always `On`. The full surface-by-surface mapping is [docs/settings-display.md](settings-display.md). |
| `rationale`             | `str`           | Justification from the selection algorithm as three labelled segments — `TASK: … PICK: … EFFORT: …` — citing benchmark tiers and justifying only the setting fields the chosen platform emits. |
| `conversation`          | `str`           | Suggested conversation handling (`New`, `Continue`, etc.) per the `<output-format>` spec in `model-selector.txt`.                                 |
| `session_cost_estimate` | `null`          | Always `null` over the MCP transport — cost estimation requires token counts not exposed by the tool surface.                                     |
| `comparison_table`      | `null`          | Always `null` over the MCP transport, for the same reason.                                                                                        |

### Example

Call:

```json
{
  "task_description": "build a SQL agent that translates natural-language questions into PostgreSQL queries"
}
```

Response excerpt:

```json
{
  "model": "claude-opus-4-7",
  "platform": "Claude Code",
  "settings": {
    "effort": "High",
    "thinking": "On"
  },
  "rationale": "TASK: Agentic coding — a SQL agent translating natural language to PostgreSQL. PICK: Opus 4.7 is S-tier on coding-agent benchmarks ... EFFORT: High effort with thinking on fits multi-step query planning ...",
  "conversation": "New",
  "session_cost_estimate": null,
  "comparison_table": null
}
```

Note what the `settings` dict does **not** contain: no `max_mode` key.
Claude Code has no Max Mode control, so the dial is omitted rather than
reported as off. A Cursor recommendation carries `{"effort": …,
"thinking": "On"}` for a model whose Grok Build page lists effort levels
(Grok 4.7) and `{"thinking": "On"}` alone for one whose page lists none
(Composer 2.5); since 2026-12 Cursor offers Max Mode only on legacy
request-based plans, so there is no `max_mode` key either. Consumers should treat every settings key as optional and render
whatever is present.

## `generate_phase_roadmap`

Get what an agent needs to write a phase roadmap: short instructions, your
brief and the bundled `phase-roadmap-template.md`. The agent that calls the
tool writes the roadmap, in its own session and on its own plan. The tool
needs no provider key and calls no engine.

Up to 0.2.135 the tool asked an engine for the whole document and capped the
answer at 4,096 tokens. A finished phase roadmap runs to 70,000 tokens or more
with the model's thinking, so it came back cut off or not at all.

### Signature

```python
def generate_phase_roadmap(
    project_brief: str,
    phase_number: int,
    prior_phases: list[str] | None = None,
) -> str
```

### Parameters

| Name            | Type                | Required | Description                                                                                                                                          |
| --------------- | ------------------- | -------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| `project_brief` | `str`               | yes      | What the phase must deliver, with the facts and constraints the plan has to respect. Returned to the agent as given.                                  |
| `phase_number`  | `int`               | yes      | Which phase to write (e.g. `2` for "Phase 2"). It names the file: `docs/roadmap/phase02-roadmap.md`.                                                  |
| `prior_phases`  | `list[str] \| None` | no       | One-line summaries of the phases already shipped. Empty or whitespace-only entries are dropped.                                                       |

### Returns

`str` — the instructions, then the brief, the earlier phases and the template.
The instructions tell the agent to take each step's Settings table from
[`roadmap_settings`](#roadmap_settings) and where to save the file. The text is
about 100 KB, most of it the template; the tool asks Claude Code to show it
whole (`anthropic/maxResultSizeChars`). If your client cuts it off, run
`roadmodel export-kit .` and the agent can read
`planning/templates/phase-roadmap-template.md` instead.

In a project with the planning kit, `/roadmap-phase` does the same from the
project's own roadmap ([docs/planning-workflow.md](planning-workflow.md)).

### Example

Call:

```json
{
  "project_brief": "Open-source CLI that recommends which AI model on which platform.",
  "phase_number": 2,
  "prior_phases": [
    "Phase 1 — public PyPI release of the CLI with BYO-key support."
  ]
}
```

Response excerpt (truncated):

```text
Write the Phase 2 roadmap yourself, from the brief and the template below.
roadmodel has not written it and called no model.

1. Follow the template's structure and the rules in its comments...

<project_brief>
Open-source CLI that recommends which AI model on which platform.
</project_brief>
...
```

## `score_candidates`

Rank every (model, platform, effort) candidate for an already-classified
task using the deterministic scoring core
([docs/scoring-model.md](scoring-model.md)) — no provider key, no
engine call. Call it after classifying a task (the selector's Step 1
category and Step 2 complexity) to audit or replace a prompt-driven pick;
every term of the score is returned.

### Signature

```python
def score_candidates(
    category: str,            # coding | planning | agentic | multimodal | long-context | knowledge | speed
    complexity: str,          # low | medium | high
    novel: bool = False,      # High task that is novel problem-solving / multi-step proof
    budget: str | None = None,  # cheap | balanced | best; default = user-context's Budget priority
    top: int = 10,
) -> dict
```

### Returns

`task`, `k_points_per_decade` (the market exchange rate used), `lambda`,
`primary`, `backup` (the best *funded* other-provider candidate) or
`backup_warning` (the user-context funds only one provider), `candidates`
(top-N, each with `quality`, `quality_source`, `requirement_penalty`,
`funding`, `pool_state`, `effective_cost_usd`, `cost_penalty`, `effort`,
`score`, `notes`), and `excluded` (models dropped by a hard filter, with
the reason).

### Example

```json
{"category": "coding", "complexity": "high", "novel": true}
```

```json
{
  "primary": {"model_name": "Fable 5.1", "platform_name": "Claude Code", "effort": "xhigh", "score": 83.8},
  "backup": {"model_name": "GPT-5.6 Terra", "platform_name": "Codex", "effort": "xhigh", "score": 81.9},
  "backup_warning": null
}
```

## `roadmap_settings`

A roadmap step's (or phase's) Settings table as the full ladder: the Cost /
Balanced / Quality picks /recommend shows for the classification, each ranked
three deep (pick, runner-up, and a backup from another maker) with each
option's effort and AA Index, read with every usage pool at headroom: a
pool's state never steers it. It names no column to run; the operator picks
the option (0.2.106 on). Same output as `roadmodel ladder`. No provider key,
no engine call.

### Signature

```python
def roadmap_settings(
    category: str,            # coding | planning | agentic | multimodal | long-context | knowledge | speed
    complexity: str,          # low | medium | high
    novel: bool = False,      # High task that is novel problem-solving / multi-step proof
    phase: bool = False,      # the session that writes a phase roadmap: Quality at its deepest rung
    budget: str | None = None,  # accepted for older callers; ignored
) -> dict
```

### Returns

`task`, `phase`, `columns`, `backup_warning`, and `markdown` (the table, its
note and its Conversation line, wrapped at 80 columns and ready to paste).
Releases before 0.2.106 also returned `runs` and `rule` and closed `markdown`
with a **Runs:** line. Each of `columns`' tiers is its pick, with `runner_up` and `backup`
beside it in the same shape (`null` where the column has none): `model_id`,
`model`, `platform_id`, `platform`, `effort`, `effort_cell`, `aa_index` (the
model's AA Intelligence Index at that effort, or null where AA has not
measured it there), and `thinking_cell`.

## `read_catalog`

Return the bundled selector text, tier-cost-scale doc, and catalog
JSON verbatim — no provider call. Useful when an MCP client wants
to surface the catalog alongside a recommendation, or to pin a
recommendation against a specific catalog hash.

### Signature

```python
def read_catalog() -> dict
```

### Parameters

None.

### Returns

`dict` with the bundled-doc payload:

| Key                        | Type            | Description                                                                                                                                                                                       |
| -------------------------- | --------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `model_selector_txt`       | `str`           | Verbatim contents of the bundled `model-selector.txt` — the selection algorithm and per-model access-methods catalog.                                                                              |
| `model_tier_cost_scale_md` | `str`           | Verbatim contents of the bundled `model-tier-cost-scale.md` — per-token prices and tier ratings.                                                                                                  |
| `catalog_json`             | `dict`          | Parsed `catalog.json` payload: provider/model metadata plus benchmark scores. The full schema lives in [docs/catalog.json](catalog.json).                                                          |
| `source_doc_sha256`        | `str \| null`   | SHA-256 of the source `model-selector.txt` at catalog build time, pulled from `catalog_json["source_doc_sha256"]`. Lets callers detect drift between the catalog and the live selector text.       |

### Example

Call:

```json
{}
```

Response excerpt (truncated):

```json
{
  "model_selector_txt": "<model-selector>\n  <selection-algorithm>...",
  "model_tier_cost_scale_md": "# Model Tier and Cost Scale\n...",
  "catalog_json": {
    "version": "2026-05",
    "providers": [ ... ],
    "source_doc_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
  },
  "source_doc_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
}
```
