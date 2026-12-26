# The scoring model

`roadmodel.scoring` ranks *(model, platform, effort)* candidates in code. It
is the first slice of moving the selector's decision out of prose rules and
into a scoring function: the LLM classifies the task (category, complexity,
novel-or-not) and writes the rationale; the arithmetic over published data
and the operator's declared funding happens here, where it is testable,
explainable term by term, and cannot contradict itself.

Run it offline, no engine call:

```text
roadmodel score --category coding --complexity high --novel
roadmodel score --category planning --complexity medium --budget cheap --output json
```

or from an agent via the MCP tool `score_candidates(category, complexity,
novel, budget, top)` — neither needs a provider key.

Both read each model at the effort that scores best for the task's posture,
among those it may run that Artificial Analysis measured (the same settings
the Cost / Balanced / Quality ladder reads, below): its quality, requirement
penalty and cost at that effort, and a model measured only at efforts the
task does not run is left out and listed under `excluded`. A model AA names no
effort for stands on its headline row at its posture's effort.

## The formula

For every catalog model, reached through its best funded access method:

```text
score = quality − requirement_penalty − λ · K · decades(effective_cost)
```

| Term | What it is | Source |
| --- | --- | --- |
| `quality` (0–100) | The model's standing in the task's category. The Artificial Analysis evidence figure for that category, min-max scaled across the measured catalog (coding and agentic by rank instead: 0 for the lowest, 100 for the highest, ties sharing their mean rank; coding's figure is the mean of the model's percentile ranks on SciCode and Terminal-Bench 4.0, the evaluations AA's own Coding Index averaged). In five of the categories whose S→D letter update/derive_ratings.py derives from that same figure (coding, planning, agentic, long-context, knowledge), a measured model's quality is the figure alone: the letter is a staircase of it, and blending it back in only adds a cliff at each band edge (GPT-6 Astra's 52.7 on the AA Index read S and GPT-6.1 Sol's 51.8 read A, six quality points for 0.9 of index). Speed blends the figure 70/30 with its letter, which reads the same tokens/s except for a model an open-weight host serves (gpt-oss on Groq): there the letter carries the host's speed, which AA's figure does not. Unmeasured models use the letter alone, discounted by 5 points (a letter without evidence is an estimate, not a measurement) — except in a category with no evidence at all (multimodal), where every model is on its letter. A throughput of exactly 0 tokens/s is "not measured" (AA reports it for endpoints it has not throughput-tested); an evaluation's 0 is a result. | `docs/benchmarks.json` (AA) + `docs/catalog.json` letters |
| `requirement_penalty` | 1.5 points per point the model falls short of the quality the task requires: Low → 30 (C band), Medium → 50 (B), High → 70 (A), High + novel / multi-step proof → 85 (S). Soft, not a filter, so a thin candidate set still ranks. | complexity |
| `effective_cost` | The model's price at the effort (`effort_price`: the blended list price, 3 input : 1 output tokens per 1M, with only its output part scaled by the tokens the model draws at the effort, relative to a typical model at high; measured in `docs/effort-tokens.json`, else derived from the model's measured efforts, else the uniform table) × *scarcity* of the platform's funding. | catalog prices, user-context funding, effort-tokens |
| `decades` | log₁₀(effective_cost / $0.02), floored at 0 — a 10× price step costs the same points anywhere on the range, and $0 is "free", not infinitely good. | — |
| `K` | The market exchange rate between price and quality, **in the score's own quality units**: the OLS slope of this category's blended quality on log₁₀(blended price) over every measured model (≈ 33–37 points per decade for coding / planning at the time of writing). Fitting on raw AA-index units and applying it to the stretched quality would understate the market line 2× and more. A category with no positive slope (speed — faster models are cheaper) anchors on the general-intelligence (planning) fit. Recomputed from the bundled data on every call. | fitted |
| `λ` | The share of `K` this operator applies to a decade of spend. λ = 1 ranks purely by value (the market-line residual — the underlying gap behind the `/models` 0–100% Score); λ → 0 ranks purely by quality. It is a budget factor (`cheap` 0.9 / `balanced` 0.5 / `best` 0.1) times a stakes factor (Low 1.6 / Medium 1.0 / High 0.55 / High + novel 0.27 — a failed attempt at a hard task costs far more than the price gap between two models). Under `balanced` that is roughly **30 / 18 / 10 / 5 quality points per decade of spend** for Low / Medium / High / novel: a routine task is a value decision, a novel hard one is a quality decision. | budget + complexity |

Coding-agent surfaces (Claude Code, Codex, Cursor) receive a +0.5 nudge on
coding / agentic / planning work, purely to break otherwise-tied costs toward
the surface a roadmap step actually runs on.

### Category → evidence

| Category | AA figure | Fallback |
| --- | --- | --- |
| coding | SciCode + Terminal-Bench 4.0 (mean rank), by rank | letter |
| planning | Artificial Analysis Intelligence Index | letter |
| agentic | Terminal-Bench 4.0, by rank | letter |
| long-context | AA-LCR | letter |
| knowledge | Humanity's Last Exam | letter |
| speed | median output tokens/s | letter |
| multimodal | — (letter only) | letter |

### Funding → scarcity

Funding is read from `user-context.md` the way `roadmodel.cost` reads it
(Active subscriptions, Active API keys, Local models), plus the
`Consumption headroom` line and the `Usage-pool status` table.

| Path | Scarcity (share of list price a token effectively costs) |
| --- | --- |
| local (Ollama, declared) | 0.0 |
| subscription, `uncapped` headroom | 0.0 — and effort goes to `max` |
| subscription, `capped` (default) with pool `headroom` | 0.35 |
| subscription, pool `tight` | 0.7 |
| subscription, pool `exhausted` (overflow on) | 1.0 — usage credits bill at list price |
| subscription, pool `exhausted`, `overflow off` | unfunded — unless the provider's API key is declared, in which case the surface runs on the key at list price |
| API key / per-token | 1.0 |
| no subscription and no key | unfunded — never chosen while a funded path exists |

A subscription funds a model on a surface only when its plan runs that
model there. A catalog tier with `models_included` (Copilot Pro: no Claude
Opus, Fable or larger GPT and Gemini 4 models; Claude Pro: no Fable, which it
pays for with usage credits; The X Subscription's plans on Cursor: Grok
Build's own models only) runs only those; the scorer's note names
the plan (`Copilot Pro does not include it`) when the held plan leaves the
model out and nothing else funds it.

A pool row matches a subscription when the row's name contains the tier's
name minus its price tag (`claude.ai Max — weekly` or `Claude Ultra — weekly` ↔ `claude.ai Max ($200)`),
or names the provider together with a plan word (`Anthropic Max weekly`); a
bare provider mention (an "Anthropic API budget" row) does not attach. A row
that names a model family (`… Fable 50% sub-cap`) applies only to that
family. The worst state among matching rows wins.

### Effort

The selector's `<thinking-context>` ladder, in code: Low → `low`,
Medium → `medium`, High → `high`, High + novel → `xhigh`; cross-cutting
planning / knowledge +1 rung; `best` +1; `cheap` on a path that costs
something −1; `uncapped` headroom on a free path → `max`. Under `capped`
the ladder tops out at `xhigh`. The tokens the model draws at the effort feed
the cost term, so a higher effort on a metered pool is priced, not free.

A per-token price is the same at every effort (Artificial Analysis lists one
price for every effort row); a higher effort costs more only through the
output tokens it draws, and models differ in that more than efforts do. An
effort changes what a model writes, not what it is sent, so only the output
part of the blended price scales (`effort_price`: `(3 × input + multiplier ×
output) / 4`). Scaling the whole blended price had priced Opus 5.5 at max
at $67.58 per 1M where its output alone accounts for $45.23 (2026-10-30). So the
multiplier is measured: `update/measure_effort_tokens.py` runs every ladder
model through a fixed set of eight short tasks, twice, at every level its
lane can set (Claude models on Claude Code, the GPT models a ChatGPT sign-in
runs on Codex, the rest on OpenRouter), then tops up only the noisy levels:
one whose price's 90% interval is wider than ±10% gets more samples per task,
up to 12. `docs/effort-tokens.json` keeps the mean output tokens per task
(reasoning included), its `ci90`, and that mean over the median model's mean
at `high`. A typical model at high reads 1.0. Two corrections make the figures comparable. The same model draws
about 1.3x the tokens through OpenRouter's bare API that it draws inside a
coding agent, so four subscription-lane models also run on OpenRouter, and
the OpenRouter-only models are scaled by the median ratio (the file's
`lanes.openrouter.factor`, 0.78 on the first run). And a higher effort never
draws fewer tokens, so a model's figures are fitted to rise with its effort
(neighbouring efforts that measure inverted read their average; the raw
means stay in `mean_output_tokens`). A ladder level a lane cannot measure is
derived (`derived` in the file, `token_use`): between two measured levels it
reads between them, beyond them the nearest one moves by the median ratio
across the models measured at both, and a model never measured reads the
median model's. A model newer than the last measurement reads the uniform
table (low 0.6, medium 0.8, high 1.0, xhigh 1.6, max 2.5) until
`scripts/measure-weekly.sh`, a weekly job on the operator's Mac, measures it.
The file's `settable` lists the levels each model's own API offers, which
caps a surface that documents no dial (Gemini 4 Argon tops out at high on
Antigravity). AA's own token counts are not in its API, and its terms forbid
scraping the site that shows them.

### Hard filters (before scoring)

Availability (`unavailable_models`), allowed jurisdictions (user-context, or
the `us, eu, uk, ca, au, jp, kr` baseline; a `local` access method passes
every list), the operator's `platforms.allowed` / `platforms.excluded` lists
(plus `platforms.roadmap` for `settings_ladder`, which defaults to
subscription-funded interactive coding-agent surfaces when omitted so
roadmap ladders do not spill onto web chat boxes or API keys while
`/recommend` and `score_candidates` keep full API access; both the
template's fenced form and the bold form are accepted, tokens that are not
access-method ids such as `(none declared)` are dropped, and an unknown id
is reported and ignored rather than read as "allow nothing"), and the access
method's own provider jurisdiction. Excluded models are reported with the
reason. For the `speed` category a local access method (`billing: local`)
drops out: speed evidence is the hosted providers' measured throughput, and a
model on the operator's own hardware runs at that hardware's pace.

### Backup

The best-scoring candidate from a **different provider that the operator can
reach** (funded), giving way to the cheapest one the evidence cannot tell
from it: level with it both ways in the category and within the AA Index's
noise band (see *Near ties*). At budget `best` the score barely prices a
model, so without this a fraction of an AA point would buy a backup at four
times the price. `roadmodel backup` names the backup for a pick made outside
the ladder (a roadmap step's Settings) by the ladder's own rule (item 9). When the user-context funds only one provider the result
carries `backup_warning` instead of an unreachable model name — an outage
or an exhausted pool needs somewhere to go, and naming a model the operator
cannot run is worse than saying so.

## Why these shapes

- **Log price, not a ratio.** Quality ÷ price is dominated by the two orders
  of magnitude in price and crowns the cheapest weak model. Points per
  decade treats a 10× step the same everywhere.
- **Market-fitted `K`, operator-scaled `λ`.** The one number that is
  genuinely arguable — how many quality points a decade of spend is worth —
  is anchored to what the market charges, and the operator's posture scales
  it rather than invents it.
- **Soft requirement.** A hard "adequate" filter returns nothing when the
  set is thin and hides *how* short a model falls. A steep penalty ranks
  everything and shows the shortfall.
- **Funding classes, not dollars alone.** On a flat subscription the thing
  being spent is a pool that is metered by model *and* effort; `scarcity`
  turns pool state into a comparable cost so the same formula ranks a
  subscription path against a pay-per-token one.

## What is a prior (and how it gets calibrated)

Every constant in `scoring.py` under "Priors" — the letter points, the
70/30 blend, the unmeasured discount, the requirement bands and slope, the
λ table, the complexity weights, the scarcity factors, the effort token
multipliers, the cost floor — is a named guess. The calibration path is a
**usage ledger**: per step, record model, effort, tokens in/out, pool draw,
pass/fail, retries, and review findings; then fit the multipliers and the
requirement bands to outcomes and replace the priors with measured values.
Until then the formula is transparent about which term drove a pick, which
is the property the prose rules could not offer.

## The Cost / Balanced / Quality ladder

The ladder ranks single models, each at one effort, the same points the
website's table and charts show.

/recommend's three picks are read off the operator's own cost/quality
frontier, in code (`scoring.ladder`):

1. **Pool.** `rank`'s candidates, every hard filter applied, one per model on
   its best platform: the funded ones, or every candidate when the
   user-context funds nothing (an anonymous caller).
2. **Frontier.** Among the pool, every model that scores higher on the AA
   Intelligence Index than every pool model at its blended list price or
   less: the rule /models draws, over the models this operator can run.
   List price, not the price they pay: on a subscription every covered model
   costs them $0, which would collapse the frontier to its top model, while
   list price is what a pick draws from a capped pool. A model the frontier
   leaves out (the same price as a stronger one, or dearer and weaker) is
   never a pick. A new version AA has not measured yet stands on its
   previous version's rows (`inherit_unmeasured`: Fable 5.2 on Fable 5.1's),
   shown ≈, as it starts on that version's rating letters; without them the
   series would leave the frontier, since `rank` drops the older version
   wherever the newer one runs. A new series has no previous version and
   waits for AA. The copies are figures for their own model only: every
   scale and fit over the measured models leaves them out. Where the model's
   launch table supports one, a day-one estimate replaces the copy
   (`with_estimates`): its launch benchmarks placed against the measured
   models the vendor compares it with (`roadmodel.estimate`, written to
   `docs/index-estimates.json` by `update/build_index_estimates.py`), within
   about 4 index points. Where its own table names too few measured models,
   later launch tables that list it as a competitor place it the same way
   (`estimate.from_other_tables`, within about 5 points); the table's own
   model never anchors it. The scorer ranks it half the estimate's band
   below the estimate (`estimate_penalty`: 2 points, or 2.5 from other
   launches' tables), so it takes a pick only by clearing a measured model
   by more than that, and prints the estimate itself, ≈. A later version
   keeps its previous version's other figures with its index moved to the
   estimate at every effort; a new series gets the index alone, at the top
   effort its dials offer, and below it by the measured models' median effort
   shift. A new series without an estimate still waits for AA.
3. **Efforts as points.** AA measures a reasoning model at several efforts,
   one row each, and its figures move with the effort: GPT-6 Luna reads
   21.5 on the AA Index at low and 38.1 at max. `docs/benchmarks.json` keeps
   the headline row with its level (`aa_effort`) and the model's other rows
   (`effort_variants`), and the picks are read off the same frontier drawn
   over each pool model at every effort it may run that AA measured
   (`effort_settings`): up to the effort the best posture would run
   (`effort_for`, so a capped pool stays below max), only the top one on an
   `uncapped` free path. Each such point carries its AA Index, quality and
   score at that effort, and sits at its list price times the effort's token
   multiplier. A model AA names no effort for keeps its headline row and runs
   at its posture's effort; one AA measured only at efforts the task does
   not run is left out, since nothing says how it does at the ones it would.

   A row holds one figure per LMArena board under one `effort`, the highest
   any source measured, and lower efforts are worked out from there. Each
   board picks its own effort to test a model at, which the run's name states
   (`lmarena_names`: "Claude Opus 5.6 (High)" on WebDev and Agent), so every
   board's figure is first moved from the effort it was measured at to the
   row's (`at_row_effort`). One level is worth what that board itself shows:
   the median difference per level over the models it measured at two efforts
   (`board_effort_steps`). A name that states no effort leaves its figure as
   it is, and `docs/benchmarks.json` keeps what was measured.
4. **Adequate.** Points that meet the complexity's requirement both in the
   task's category and in general capability (the AA Index, the measure
   planning reads), each at the point's effort. A hard task needs a capable
   model as well as one that does its kind of work: a category benchmark can
   saturate (on AA's long-context test most current models score 74–85%,
   and an A-rated model clears the high-complexity bar from about 72%), and
   only the general figure then says a low-effort small model is not up to
   it. When
   no point is adequate, the one that falls shortest of the bar stands alone,
   unless a category specialist reaches it from off the frontier (step 8).
5. **Rungs.** QUALITY is the adequate point that scores highest in the
   category; points within run-to-run noise of the leader there stand level
   with it, and the highest AA Index of them takes the rung, giving way to a
   cheaper model level with it in both, whoever makes it (see *Near ties*
   below). QUALITY also reads that point's own model at each higher
   effort that meets the bar, on or off the frontier: where the category
   rates a model's efforts alike (multimodal), a higher effort is only
   dearer, so another model's cheaper point can push it off the frontier
   while it is still the strongest run of the strongest model. Speed work
   does not climb: there the lower effort is the faster one. With QUALITY
   off the frontier, BALANCED may take the frontier's strongest point, as
   beside a specialist. COST is the cheapest adequate point the operator has already
   paid for: a subscription pool with headroom, or local weights (scarcity
   below list price). A per-token point takes COST only when no prepaid point
   is adequate, because a per-token call is fresh spend while the prepaid
   pool's marginal cost is the pool itself. BALANCED is the point between
   them that stands at least level with COST in the task's category, with
   the best score at the
   balanced posture, a prepaid point ahead of any per-token one (a per-token
   point stands between only when no prepaid one out-scores COST there).
   The frontier is drawn on the AA Index, so a point above COST on that axis
   can still trail it in the category the task needs; a BALANCED pick earns
   its higher price only when it gives up none of the task's own quality
   beyond noise. With no such
   point, BALANCED is the COST or QUALITY model run at the balanced
   posture's effort, whichever differs from both other rungs; a model run at
   its measured efforts moves instead to its next one that still meets the
   bar (COST's up, QUALITY's down), so COST is never pushed below the bar to
   stay distinct. A rung runs at
   its point's measured effort, so the cheapest pick that clears the bar runs
   a weaker model higher; a model with no measured efforts runs at
   `effort_for` its posture (cheap / balanced / best). On Claude Max, ChatGPT
   Pro and Google AI Pro, high-complexity long-context work reads GPT-6.1
   Sol · Medium, Opus 5.5 · High, Opus 5.5 · XHigh.
6. **Distinct picks.** When two adjacent rungs name the same model on the
   same platform, the lower one runs at least one effort level below the one
   above: BALANCED at most one level under QUALITY, then COST at most one
   level under BALANCED. Three columns that read the same offer no choice,
   and on a capped pool a lower effort is a real, cheaper option. Two rungs
   converge in two cases: at the dial's lowest level, and on an `uncapped`
   free path, where a lower effort saves the operator nothing (their declared
   flat-funding posture). A rung moved to another effort reads AA's row at
   that effort. A row with one adequate model (knowledge, high, novel) runs
   it at three efforts.
7. **Native levels.** Each rung's level is set on its platform's own dial.
   `docs/catalog.json` records each access method's `effort_levels` (native
   names, lowest first) and, where the surface's docs distinguish models,
   `effort_levels_by_model`; `update/build_catalog.py` reads them only from
   the snapshots the daily trackers take of each surface's docs (Claude
   Code's effort table, Codex's `model_reasoning_effort`, the Gemini API's
   thinking levels for the Google AI Studio API, DeepSeek's
   `reasoning_effort`, the effort levels on each model's Grok Build page
   for Cursor). `native_level` maps a scorer level to the native
   level of the same name, else the highest native level below it, else the
   dial's lowest: on Gemini 3.8 Flash (low / medium / high) the scorer's
   xhigh and max both read high. Step 5 compares levels on the native dial,
   so two scorer levels that land on one native level still give distinct
   picks. The efforts a model may run (step 3) are its dial's levels, each
   read as the scorer level at or below it. A method no tracker documents (Antigravity, GitHub Copilot, the chat apps)
   carries no levels, and its rows keep the scorer's word for the engine to
   map. On Cursor a model whose Grok Build page lists no levels (Composer
   2.5) shows no effort at all. A plan that fixes effort (The X
   Subscription's Plus plan fixes Cursor at medium) runs each model with a
   dial at that one level; where AA has not measured it there, the
   model's headline row stands in for it.
8. **Category specialist.** In every category whose evidence is something
   other than the AA Intelligence Index (all but planning), a pool model off
   the frontier takes QUALITY when its letter in the task's category is
   strictly above that of the strongest adequate frontier point, its
   category quality is strictly higher too, and it meets the task's bar
   itself. Of its efforts the strongest overall takes the rung (multimodal,
   with no AA evidence, rates them alike); COST and BALANCED stay on the
   frontier, BALANCED then spanning
   every adequate point above COST. Where no frontier point meets the bar
   while the specialist does, those two leave the frontier as well: they are
   read off the frontier of the settings that do meet it, up to the
   specialist's price (`bar_off_frontier`), so no pick names a model too weak
   for the task while a stronger one is there to run. QUALITY is the
   specialist either way, and a pick's rationale says that nothing on the
   frontier reaches the bar. The rung, the guard (`specialist`) and the
   pick (`specialist: true`, `specialist_category`) say so, and /recommend
   shows "Top for <category> work" under its name. The AA Index is a broad
   measure; a clearly stronger specialist earns the top pick for its
   category, while the frontier still anchors Cost and Balanced. With Claude
   Max and ChatGPT Pro alone, Fable 5.1 (S for multimodal) takes multimodal
   QUALITY over Opus 5.5 (A); with Google AI Pro added, Gemini 3.8 Flash (S)
   tops the multimodal frontier and no specialist arises.
9. **Backups.** Each rung carries a backup from another maker
   (`Candidate.provider` differs from the rung model's), chosen to do the
   rung's job: over the pool's models from other makers, each at its
   measured efforts (step 3), draw the frontier and keep its adequate
   points, those already paid for ahead of per-token ones. A point matches
   the rung when it stands level with it in the task's category and in
   general capability (an AA Index within the same noise band, see *Near
   ties*). The reference is the cheapest match; with none, the substitute
   the QUALITY rule would pick among them (strongest in the category, a near
   tie going to the higher AA Index); with no adequate point, the one that
   falls shortest of the bar. The backup is the cheapest of the points within
   both noise bands of the reference, either way: where the evidence cannot
   tell two substitutes apart, paying more buys nothing it can show, so
   GPT-6.1 Sol (AA 50.2 at high) backs up Opus 5.5 ahead of GPT-6 Astra
   (50.9) at a quarter of the price. A peer may fall short of the bar where
   the reference clears it, by less than the noise. It runs at its point's
   measured effort, else at the rung's posture's effort, on its own
   platform's dial. With no other maker in the pool a rung has no backup and
   `backup_warning` says why. On Claude Max, ChatGPT Pro and Google AI Pro,
   Opus 5.5 rungs back up to GPT-6.1 Sol except where GPT-6 Astra leads
   beyond the noise (hard agentic work, on Terminal-Bench 4.0), GPT-6.1 Sol
   rungs to Sonnet 5.5 or Opus 5.5, and GPT-6 Luna rungs to Gemini 3.8
   Flash. `roadmodel backup --model <m> --effort <e>` applies this rule to a
   pick made elsewhere, and the roadmap prompts copy its cell into each
   step's Backup row. First it checks the pick itself
   (`successor_for_pick`): when the pick's platform offers a newer version
   of its series (`roadmodel.series`), the command prints that version on a
   `MODEL` line and backs it up instead.

**The latest version of a series.** A recommendation never names an older
version of a series where a newer one runs: GPT-6.1 Sol, never GPT-6 Sol;
Opus 5.5, never Opus 5. It is the operator's rule, not a benchmark judgment,
so it holds where the older version scores higher (GPT-6 Sol's 3-point SciCode
lead at max) or costs less. A series is a model id's name words, its version
numbers and the vendor prefix aside (`claude-opus-5-5`, `claude-opus-5` and
`opus-4.8` are one; a size such as `20b` / `120b` names a different model). It
is applied in code, at two places:
- `rank` drops a model from any platform that also offers a newer version,
  unless that version is benched.
- The selector every engine reads (the /recommend prompt, the planning kit,
  the MCP catalog; `recommend.selector_for_engine`) lists only the latest
  version on each access method.

**A roadmap's Settings carry the ladder.** `roadmodel ladder --category
<c> --complexity <x> [--novel] [--phase]` (`scoring.settings_ladder`, MCP
`roadmap_settings`) prints a step's Settings as /recommend's three columns,
each ranked three deep. Each option carries its effort and the model's AA
Intelligence Index at that effort (where AA has no row there, estimated from
its rows at other efforts and marked ≈, `ladder_aa`: between two measured
efforts it reads between them, beyond them the nearest one moves by the median
shift across the models AA measured at both, about 1.4 points off a level
away in a backtest; where AA publishes one row naming no effort, it stands
only on a surface with no dial for the model, since the level the operator
sets elsewhere may not be the one AA ran) and its price there (`ladder_price`,
the frontier's price axis; ≈ where the token use is derived).
The ladder prints one table (`roadmodel.ladder_layout`): Cost / Balanced /
Quality columns, each rank in a column of its own beside its Model / Platform /
Level / AA / Price rows, chosen by the operator for a Markdown preview
400–520px wide. `roadmodel relayout` rewrites the ladders 0.2.86–0.2.94 wrote
under steps not started and phases not written, every value kept and Price
filled in:
Each rank comes from its own maker (0.2.97), so the options span
subscriptions: an option from the Pick's maker would offer no other
subscription to run on (Quality had ranked Opus 5.5, then Fable 5.1).
- **Pick:** the column's rung.
- **Runner-up:** the column's rung with every model of the pick's maker off
  the table (`unavailable_models`), so it never shares the pick's pool (and
  never names an older version of the pick).
- **Backup:** the column's rung with both makers above off the table.
- **Too few makers:** a missing rank is the pick's own model one level lower
  on its dial (`_step_down`; ↓ in the table), a cheaper run of the same
  model; with one maker the runner-up and backup step down one and two levels,
  and a rank below the dial's lowest level is `None`.

The ranks follow the column's own rule, not the AA Index: Cost ranks each
maker's cheapest adequate option, so its AA Index may rise down the column.
The note line names the classification the ladder was ranked for. The ladder reads
every usage pool as `headroom` (`rank(neutral_pools=True)`): a pool's state is
informational and never steers a roadmap's Settings. For a phase-roadmap
session (`--phase`), the Quality column runs at the deepest rung its dial lets
a roadmap pin (`max`, never `ultra`). The ladder names no column to run
(0.2.106 on; it used to close with a **Runs:** line taken from the Budget
priority, and `/roadmap-step` moved off a `tight` or `exhausted` pool by
rule): the operator picks the option, and `/roadmap-step` runs the one they
opened.

**/recommend shows the same ranks.** `scoring.ranked_columns` is the ranking
both surfaces read: a roadmap's Settings call it with every pool at `headroom`
on the coding-agent surfaces (`settings_ladder`), and the hosted service calls
it with the pools as they stand on every platform the caller reaches
(`service/app/ranks.py`), so each of /recommend's three picks carries the
Runner-up and the Backup a roadmap would print beside it, with the same level,
AA Index and price. Two rules hold for both:
- **A rank is a model the operator can run.** With the Pick's maker off the
  table `ladder` reads the whole catalog, as it does for a caller who funds
  nothing; for an operator who funds something that is no rank of theirs, so
  the rank is the Pick stepped down instead (a Claude Max holder is not ranked
  GPT-6.2 Sol on Codex).
- **The page draws the ladder's own frontier.** `ranked_columns` also returns
  every setting the ladder weighed (`ladder_points`: each pool model at each
  effort the task may run, with its AA Index as a ladder prints it, the
  `margin` the scorer ranks an estimate below that figure, its price there and
  whether it meets the task's bar). /recommend's chart plots each point at
  `aa_index - margin`, where the scorer counts it, so the frontier it draws is
  the one the picks were read from: every pick sits on the line, and Cost is
  the cheapest point on it that meets the bar.

**Near ties.** A benchmark separates models only as finely as its own
run-to-run noise. Each candidate carries its category evidence on the
scorer's 0–100 scale (`evidence_points`), and two within the band
(`TIE_BAND`: 6 points for long-context, 4 elsewhere) stand level in the
category (`_level_with`); between level points the AA Index decides
(`_tie_break`). QUALITY goes one step further: where a cheaper model is within
both noise bands of the strongest, category and AA Index, the cheaper one takes
the rung, whoever makes it (`_near_tied`), as for backups. A prepaid pick never
gives way to a per-token one. This is also what makes an estimated model lose a
near tie to a measured one that costs less: GPT-6.3 Astra's estimate led Opus
5.5's measured index by 0.2 points at medium, at $8.89 against $6.39, and Opus
5.5 takes low-complexity planning and knowledge. The bands are measured: where AA scores a model lower at a
higher effort, the drop on its long-context test is within 5.6 points in 90%
of the 32 cases (about 3 points of LCR), and within about 4 on the other
benchmarks. On Claude Max, ChatGPT Pro and Google AI Pro, medium long-context
work reads Opus 5.5 · High for QUALITY, where the 0.016 LCR edge Opus has at
medium effort used to put it at Medium.

**Speed work.** Speed's evidence is the endpoint's throughput, the same at
every effort, so a model's efforts read its headline figure and tie there.
QUALITY breaks the tie on the AA Index as in every category, so the ladder
keeps its order; COST and BALANCED take the lower efforts on price. On Claude
Max, ChatGPT Pro and Google AI Pro, medium and high speed work reads Gemini
3.8 Flash · Low, Medium, High.

**Platforms.** Of the surfaces that reach a model, the best-scoring funded one
runs it; on a tie, a subscription beats a key, an agent surface beats a chat
app, the model maker's own surface beats a third-party host (`_platform_key`
keeps Claude models on Claude Code over Antigravity), and then a surface
whose effort dial the catalog documents beats one whose dial it does not,
since only there can a pick's effort be set exactly (Sonnet 5.5 runs on
Claude Code, not Antigravity).

**Context windows.** `docs/context-windows.json` holds each catalogued
model's context window in tokens, OpenRouter's `context_length` (the largest
of its routes), refreshed by the catalog cron
(`update/extract_openrouter_models.py --context-windows`). When the task says
how much material the model must read, the engine adds an `INPUT: <n> tokens`
line after its classification (about 600 tokens a page, 1.3 a word, 10 a line
of code); `scoring.too_small_for` names the models whose window cannot hold it
with 10% to spare (`CONTEXT_HEADROOM`), and the row is recomputed without them
(`_fit_row_to_input`; the guard's `context` reports the size and the models
left out). A model with no known window stays in. The keyless `/v1/score`
takes the same size as `input_tokens`. A surface may cap a model below its
API window; the file records the model's own.

`ladder_table` computes the ladder for every classification (seven
categories × three complexities, plus novel high-complexity work: 28 rows,
about 0.4 s). In ladder mode the recommender appends the table to the prompt;
the engine classifies the task on a `CLASSIFICATION:` line and copies its
row's model, platform and effort into the three blocks, then writes the
settings and rationale. `novel` covers research-grade work only (an open
problem, a new algorithm, a multi-step proof); planning, architecture,
security hardening, design and refactors are `routine` at any difficulty. `recommend_structured_ladder` checks every rung
against the row and rewrites any that names another model or platform, so
the picks are the table's whatever the engine writes, and text injected
into a task can at most change its classification. On every platform with
documented levels it also sets each rung's EFFORT to the row's native level
(on Claude Code, Ultracode stands where the row says max), and it sets each
rung's BACKUP to the row's; such a pick carries a `backup_plan` (the
backup's platform and effort), which the service uses to show the backup on
the scorer's surface. The guard reports `mode: "frontier"`, the row, how it
was found (`declared`, or `matched` from the picks), the tiers rewritten,
the tiers whose effort was set (`effort_set`) and the tiers whose backup was
set (`backup_set`). The Step 7 backup guard, `suggest_cross_provider_backup`
and the service's AccessGuard stay in place as safety nets. A response the table cannot place keeps
the engine's own picks under the old tier-distinctness guard.

The table needs a user-context the scorer can read (the `user-context.md`
tables). The service writes its per-user context as prose for the engine, so
it renders a table-format twin from the same request
(`scoring_context_from_request`) and passes it as `scoring_context_text`.

## Keyless picks

The service's `POST /v1/score` (bearer-authed, `service/app/score.py`) returns
the ladder for a task that is already classified: `category`, `complexity`,
`novel` and `budget_priority`, plus the same structured funding fields the
ladder endpoint reads (`subscriptions`, `api_providers`,
`consumption_headroom`, `allowed_jurisdictions`, the platform lists,
`unavailable_models`). It runs `scoring.ladder` and nothing else, so it reads
no provider key and answers at `cost_usd: 0` with `engine: "scoring-core"`.
Each rung carries its three score terms (`quality`, `requirement_shortfall`,
`cost`) and one plain sentence per term. An empty profile ranks the whole
catalog: the endpoint hands the scorer a context that declares only the
visitor's jurisdictions and platform lists, or `""`.

`scripts/eval_keyless_agreement.py` measures how closely those picks follow
the engine's. Per probe of the 12-probe battery it runs the engine ladder three
times through the deployed service, takes each rung's modal model, and scores
the probe once with its hand labels (`scripts/keyless_probe_labels.json`),
both sides on one funding profile: an API key at every pay-per-token provider,
which puts the whole catalog in the pool exactly as an empty profile does. The
record, `docs/keyless-eval.json`, has to show at least 27 of 36 rungs agreeing
and no Quality rung below the selector's Step 3 minimum for the probe's
complexity; `tests/test_keyless_eval_shape.py` pins it. Since the engine copies
the scorer's row for the classification it declares, a disagreement is a
classification the engine and the labels read differently, and the record
lists the engine's classification per run beside each label.

## Integration path

1. **Done** — `roadmodel score` and the `score_candidates` MCP tool rank
   candidates for a classified task.
2. **Done** — /recommend's ladder: the engine classifies, the scorer's
   frontier ladder picks, the engine writes the rationale for the picks it
   is given, and code holds it to them.
3. **Done** — keyless picks: `POST /v1/score` runs the ladder for a classified
   task with no engine at all, measured against the engine's picks.
4. **Then** — the ledger; priors → measured values; the selector prose
   shrinks to classification guidance and rationale style.
