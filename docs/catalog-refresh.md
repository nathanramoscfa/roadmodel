# Catalog Refresh — Manual Fallback Procedure

The catalog-refresh cron in
[`.github/workflows/update-models.yml`](../.github/workflows/update-models.yml)
opens a PR that refreshes [`docs/model-selector.txt`](model-selector.txt),
[`docs/model-tier-cost-scale.md`](model-tier-cost-scale.md), the rendered
[`docs/model-selector.md`](model-selector.md), and the machine-readable
[`docs/catalog.json`](catalog.json) in a single commit. This document covers
the manual fallback when the cron fails or when a correction is needed
between runs.

## What starts a refresh

The cron checks every hour. Each run reads every provider's own pricing page
(`update/extract_*_catalog.py`) and the Codex model list, then
`update/check_sources.py` compares them, Cursor's pricing page and the model
names the docs trackers have seen with the last run's signature:

- **A provider's own source changed** (a new model or price on Google's,
  Anthropic's or OpenAI's page, a deprecation notice from any maker, or a
  tracker naming a new model): the deterministic refresh runs within the hour
  and adds, prices or retires models by rule. No model call.
- **A model's leave day came** (its `retires_on` in `docs/catalog.json`):
  the refresh runs that hour and retires it, though no page changed.
- **Cursor's page changed:** on the daily 16:00 UTC run, the curation pass
  (Opus) runs too, for Cursor's own models and the models Cursor offers.
- **Nothing changed:** the run stops after the gate.

A price reader that fails keeps its committed snapshot and opens one
`catalog-reader-failure` issue, closed on the first run it reads again. The
deprecations reader does the same for each maker's notices.

Mistral's reader (`update/extract_mistral_catalog.py`) reads the structured
record behind each model on docs.mistral.ai/models, the page its deprecation
notices come from: display name, API ids, status, catalog group and prices per
million tokens. Models other makers built (tagged `third-party`, such as the
GLM and DeepSeek models Mistral hosts) are skipped. A new model the page
flags waits for a second source like any other: for Mistral, its reasoning
docs, where `update/extract_default_efforts.py` reads what each model uses
when `reasoning_effort` is omitted. A model those docs give no default, such
as the Ministral 3 models, keeps waiting. Until 2026-12 Mistral's
prices were kept by hand, and Mistral Small 4 sat at $0.10/$0.30 after Mistral
raised it to $0.15/$0.60.

## How a model joins or retires

A refresh PR merges itself when the gate admits it
(`update/automation_integrity.py`), and since 2026-11 that includes models:

- **A new model** a provider's own page prices joins when a second source
  (a docs tracker or a vendor's default-effort table) names it too. It is
  written from the template in `update/lifecycle_rules.py` — id, name,
  prices, its predecessor's letters (or the B placeholder for a new series),
  jurisdiction, a fixed pricing note — and its prose is written from data.
  The gate rebuilds that template and refuses anything else in the element.
- **Another name for a carried model** (Anthropic's "Claude Mythos N" for
  Fable N) is declined, not added.
- **A retirement** (`update/supersede.py`) merges with its tags, the letters
  it moves and the effort ratings.
- **A deprecation.** `update/extract_deprecations.py` reads each maker's own
  notices into a `deprecations` list in its price snapshot, with no model
  call:

  | Maker | Where it says so |
  | --- | --- |
  | Google, OpenAI, Anthropic | Deprecations page (tables) |
  | Mistral | "Deprecated & retired models" table on its models page |
  | xAI | A migration guide per retirement; a "Deprecated" mark on its models page |
  | DeepSeek | Its change log |

  Z.ai, Moonshot (Kimi), Meta (Muse) and Cursor (Composer) publish no
  notices; for them the delisting rule below stands in. Groq's page covers
  models it hosts for others, and the catalog's gpt-oss models run locally
  and on OpenRouter whatever Groq does, so it is not read.

  A deprecated model carries `shutdown-on` when the maker gives a day. The
  replacement the maker names supersedes it the same day when the catalog
  carries it (the recommender stops offering it, whatever the benchmarks
  say; /models tags it), and it retires on its shutdown day, or 14 days after
  it was superseded if sooner. With no successor in the catalog it retires
  the day the notice is read: nothing takes its place, so it leaves /models
  and the recommender at once rather than stay a pick until the shutdown.
  When the maker named a replacement the catalog lacks, the run opens a
  `catalog-deprecation` issue naming it, which closes once the catalog
  carries it.
- **A price that crosses a cost tier.** A model's tier goes by its
  effort-adjusted price, (3 × input + m × output) ÷ 4, where m is the output
  tokens it draws at its headline effort (`build_catalog.adjusted_price`; the
  Adj. price on /models). `update/merge_catalog.py --retier` moves a model
  whose price no longer fits its `<tier cost>` block to the end of the block
  it now fits (Low under $10, Medium under $15, High under $25, Very High
  above, `build_catalog.cost_tier_for_price`), and the gate admits a move into
  exactly that block. The catalog, launch-table and benchmark refreshes run it
  once the price's inputs are final, and `scripts/measure-weekly.sh` runs it
  after a token measurement. A list price change moves a model (Gemini 4 Argon
  and Carbon moved from Medium to High when Google raised them to $20 output on
  2026-12-01), and so does a new estimate or token measurement.
- **A model its maker stops pricing.** A price reader reports a mapped model
  its page no longer prices in `missing_mapped_models`, and the refresh
  retires it, as it did Gemini 2.5 Flash after its 2026-12-01 shutdown. A
  model with no successor retires this way too, provided the page still lists
  another live model of the maker's, so a page that lost every row retires
  nothing.

The price readers map every carried model by name, so a model added this way
is priced from its provider's page on every later run. What the gate still
refuses — the curation pass's own prose or decline reasons — waits in the
draft PR from `chore/catalog-review`. A later refresh that passes the gate
whole closes that draft, since nothing in it still waits.

## Refresh PRs open at the same time

Every refresh workflow rebuilds `docs/catalog.json`, so two refresh PRs open
together could each change it. A rebuild that changed only the build time
(`generated_at_utc`) keeps main's file (`update/keep_build_time.py`), so a
tracker refresh no longer touches the catalog when nothing in it changed.

When a PR falls behind main, `unstick-cron-prs.yml` rebases it. When it
conflicts, a rebase cannot help:

- a refresh that a newer one from the same workflow supersedes is closed;
- the catalog refresh is rebuilt on current main: the sweeper dispatches
  `update-models.yml` with `rebuild` (the deterministic refresh, never the
  curation pass), at most twice per PR. A rebuild that finds nothing to add
  closes the stale refresh PRs. The hourly runs cannot do this themselves:
  the run that opened the PR promoted its source hashes, so they see no
  change;
- any other conflict gets a warning in the sweeper's run.

## When to run manually

Run this procedure whenever any of the following hold:

- **Cron failure.** The weekly run on
  [Actions → Update roadmodel catalog docs](https://github.com/nathanramoscfa/roadmodel/actions/workflows/update-models.yml)
  reported a red status (fetch failure, Opus JSON parse failure, determinism
  guard tripped, etc.) and the catalog has not refreshed.
- **Urgent catalog correction between Mondays.** A provider published a
  price or model change that materially affects selection output and you
  do not want to wait for the next scheduled run.
- **`tests/test_freshness.py` is failing locally or on `main`** because
  the bot's last commit to `docs/` is older than the 14-day threshold.

Do not run this procedure for editorial-only changes (typo fixes, prose
tweaks) — those should be plain PRs that do not touch
`docs/catalog.json`.

## How to run manually

1. **Clone and branch.** From a clean working tree:

   ```bash
   git clone https://github.com/nathanramoscfa/roadmodel.git
   cd roadmodel
   git checkout -b chore/catalog-refresh-$(date -u +%Y-%m-%d)
   ```

2. **Install the update tooling.**

   ```bash
   pip install -r update/requirements.txt
   ```

3. **Refresh the prose docs.** Provide the same secrets the cron uses
   (`ANTHROPIC_API_KEY` and `AA_API_KEY`) in your environment:

   ```bash
   python update/update_models.py
   ```

   This rewrites `docs/model-selector.txt`,
   `docs/model-tier-cost-scale.md`, and `docs/model-selector.md`.

4. **Rebuild the catalog JSON.** This step is deterministic — running it
   twice against unchanged prose docs MUST produce byte-identical output.
   `--audit` first rebuilds the cost scale's classification audit table from
   the selector, so a price, tier or model change reaches it too:

   ```bash
   python update/build_catalog.py --audit
   ```

5. **Open the PR.** Stage all four artifacts together so the catalog
   commit-set stays self-consistent:

   ```bash
   git add docs/model-selector.txt docs/model-selector.md \
           docs/model-tier-cost-scale.md docs/catalog.json
   git commit -m "Manual catalog refresh: $(date -u +%Y-%m-%d)"
   git push -u origin HEAD
   gh pr create --base main --fill
   ```

## Verification

Before merging, confirm the schema and cross-reference tests pass:

```bash
pytest tests/test_doc_schema.py tests/test_freshness.py tests/test_catalog_json.py
```

All three suites MUST be green. `test_catalog_json.py` in particular
catches divergence between `catalog.json` and the prose docs (price
mismatches, missing models, missing access methods, non-deterministic
output).

## Cross-reference with the cron

When this manual PR is opened because the Monday cron failed, link the
two so future maintainers can trace the recovery path:

- In the manual PR description, add a `Resolves <cron-failure-link>` or
  `Replaces #<cron-PR>` line pointing at the failed cron run on the
  [Actions tab](https://github.com/nathanramoscfa/roadmodel/actions/workflows/update-models.yml)
  or at the abandoned cron PR.
- If the failure exposed a parser / prompt regression, file a follow-up
  issue with the failure log attached so the next cron run can succeed
  without manual intervention. The cron is the primary refresh path;
  manual runs should remain exceptional.

## How new models reach every access list

A model retires its predecessor only when it is offered on every access
method that offers the predecessor (`update/supersede.py`), so each method's
`supports-models` list has to keep up with launches. Resellers (Cursor,
Copilot, OpenRouter, Ollama) do not count when the maker offers the model
itself. Neither does Antigravity for a model Google did not make, since it
adds other makers' models on Google's schedule. The daily catalog cron keeps
the lists current in three ways:

- **Synced from the surface's own list, in code.** After the curation pass,
  `update/merge_catalog.py --sync-method` adds every catalogued model a
  surface publishes: Codex's models page (`update/extract_codex_models.py`)
  for `codex-cli` and `codex-api`; the effort table in Claude Code's docs
  (`update/claude_code_models.py`) for `claude-code` and `claude-web`;
  OpenRouter's public model list
  (`update/extract_openrouter_models.py`, matched by normalized name, with
  the exceptions in `update/openrouter-model-map.json`) for `openrouter`;
  each provider's own price list for its `<provider>-api` method. Additive
  and fail-open. `ollama` is the one hand-maintained list (a local model
  needs a licence check).
- **Searched by the curation pass.** Every other method's list is refreshed
  from its official source, under the sanity guards in `update/prompt.md`.
- **Near-misses, checked one by one.** `update/supersede.py` prints
  `NEAR-MISS <old> -> <new>: missing on <methods>` for a same-maker model
  that passes every supersession test but coverage. The curation pass gets
  those (method, model) pairs as `<near_miss_checks>` and searches each
  method's source for exactly that model. A pair that is a near-miss on main
  today and three days ago opens one issue,
  `chore(catalog): near-miss supersession "<old>" -> "<new>"`, which
  `update/close_resolved_issues.py` (daily, in `cron-health.yml`) closes once
  the pair resolves.

A dispatch of the cron on a day it already ran refreshes that day's open
catalog PR in place; the PR still awaits human review.
