# User Context

User-specific state the model selector consumes when picking a **platform**
(access method) alongside a model. This file is intentionally separate from
[`model-selector.txt`](model-selector.txt) (the project-generic algorithm)
and [`model-tier-cost-scale.md`](model-tier-cost-scale.md) (the catalog of
per-token prices) so that:

1. The catalog stays generic and shareable.
2. Subscription state changes (a renewal, a downgrade, a new API key) do
   not pollute catalog diffs or trigger the weekly refresh cron.
3. A future Phase 2 `roadmodel` CLI can replace this doc with a
   `roadmodel.toml` config file without altering the algorithm.

The weekly catalog refresh in [`update/prompt.md`](../update/prompt.md)
**must not** modify this file.

**Describe access, not models.** This file says what you pay for and how you
work. Leave model versions out: the catalog decides which models qualify and
keeps up with every release, so a version written here goes stale the day its
successor ships. Name a model family (Opus, Sonnet) only to state a
preference; the selector reads it as that family's newest model the catalog
does not mark superseded.

## How the selector consumes this file

When [`model-selector.txt`](model-selector.txt) is referenced, the AI
treats this file as the user-state input to the `<access-selection>`
step: it reads the model recommendation produced by `<selection-algorithm>`,
then filters the `<access-methods>` block by what this file says the user
can actually pay for, and picks the cheapest survivor. Two access classes
are declared here and nowhere else: the *Local models (Ollama)* section
funds the `ollama` method only for the models it lists (an undeclared
local method is dropped, never merely "unfunded"), and the `OpenRouter`
row in *Active API keys* funds the `openrouter` aggregator like any other
per-token key.

If this file is absent, the AI falls back to the default platform
preference order encoded in `<access-selection>` (currently: subscription
pool → subscription-included → per-token API → pay-as-you-go).

---

## Active subscriptions

> **This file is the public template.** Copy it to `docs/user-context.md`
> (gitignored) and replace the placeholder values below with your own real
> monthly subscription amounts and API-key state. The selector reads
> `docs/user-context.md` at runtime — this `.example.md` exists only to
> show the schema and is never read by the selector. Phase 1.2 will swap
> both files for a `roadmodel.toml` config.

| Subscription      | Monthly | Provider  | What it pays for                                                            |
| ----------------- | ------- | --------- | --------------------------------------------------------------------------- |
| Cursor Ultra      | $XXX    | Cursor    | Token-pool budget across every model in Cursor's catalog; no Max Mode surcharge (token-based plan, not legacy request-based). |
| claude.ai Max     | $XXX    | Anthropic | Opus / Sonnet / Haiku usage on claude.ai web, the Claude desktop apps, and Claude Code (CLI + IDE extension) under a shared monthly Max usage budget. Funds ~90% of total token volume. |
| ChatGPT Pro       | $XXX    | OpenAI    | GPT/Codex model usage via Codex (CLI binary and Cursor IDE extension) under per-model usage caps. Funds ~9% of total token volume. |

## Active API keys

| Provider  | Key present | Notes                                                              |
| --------- | ----------- | ------------------------------------------------------------------ |
| Anthropic | Yes         | Direct API key for pay-as-you-go fallback when Max budget is spent or when a script needs programmatic access outside Claude Code. |
| OpenAI    | Yes         | Direct API key for pay-as-you-go fallback when ChatGPT Pro caps are hit or when a script needs programmatic access outside Codex. |
| Google    | No          | No paid Gemini Advanced; no Google AI Studio API key configured. Gemini accounts for ~1% of usage and runs via Cursor's pool only. |
| xAI       | No          | No direct API key. Grok usage is negligible; Cursor's pool covers it if needed. |
| DeepSeek  | No          | No direct API key (`api.deepseek.com`, OpenAI-format). Unlocks the `deepseek-api` method — the cheapest A-tier coding / reasoning option — but the models are cn-jurisdiction, so `cn` must also be in the allowed-jurisdictions list below. |
| Mistral   | No          | No direct API key (`api.mistral.ai`). Unlocks the `mistral-api` method — the EU-jurisdiction (sovereignty) picks. |
| Groq      | No          | No direct API key (`api.groq.com`, OpenAI-format). Unlocks the `groq-api` method — Groq-hosted open-weight gpt-oss models, very low cost and very high throughput, us-jurisdiction. |
| Z.ai      | No          | No direct API key (`api.z.ai`, OpenAI-format). Unlocks the `zai-api` method — the GLM coding / agentic models; cn-jurisdiction like DeepSeek. |
| OpenRouter | No         | No aggregator key (`openrouter.ai`, OpenAI-format). Unlocks the `openrouter` method — one key that reaches most of the catalog per-token at the maker's list price plus OpenRouter's platform fee, so the catalog price is a floor. Cross-jurisdiction routing: OpenRouter may serve a request from any of its upstream hosts; the model-level jurisdiction filter still governs which models are eligible. Prefer a maker's own key when you hold it. |

## Local models (Ollama)

Weights you have pulled onto THIS machine through a local
[Ollama](https://ollama.com) runtime. The selector funds the `ollama`
access method (`PLATFORM: Ollama (local)`, $0 per token, no data leaves
the machine) **only** for the models listed in the pulled-models table
below, and only when the presence row says `Yes` — an undeclared local
method is dropped outright, not merely marked unfunded (`<access-
selection>` Step B). Every local pick carries the quantization caveat:
the catalog's tier ratings describe the provider-hosted weights, and a
quantized local pull runs about one tier below them for coding and
reasoning.

This table is about being RECOMMENDED to run a model locally. Using a
local model as the recommender's own engine (`roadmodel recommend
--provider ollama`) is a separate matter with its own constraints — the
~55k-token prompt needs a model loaded at ≥64k context — see
[`byo-key-setup.md`](byo-key-setup.md) "Local Ollama".

| Runtime          | Present |
| ---------------- | ------- |
| Ollama installed | No      |

| Catalog model id | Tag pulled | Quantization | Notes |
| ---------------- | ---------- | ------------ | ----- |
<!-- | gpt-oss-20b | gpt-oss:20b | MXFP4 (default tag, ~13 GB) | Apache-2.0; fits 16 GB unified memory; reasoning_effort forwarded. | -->

The first column is the **catalog model id** from `<model-options>`
(`gpt-oss-20b`, `glm-4.6`, …), not the Ollama tag; the second is the
exact tag you pulled (`ollama list`). Only models the `ollama` method's
`supports-models` lists — open weights under a licence that permits
local use — are ever recommended here; listing anything else has no
effect. Uncomment the example row and edit it, or add rows beneath it.

## Inactive / not subscribed

- **ChatGPT Team / Enterprise.** Pro is active; Team and Enterprise
  are not — team-collab and enterprise admin features aren't relevant
  for solo work.
- **Gemini Advanced.** Not subscribed; Google models reachable only via
  Cursor's pool at Cursor's per-token rates. Usage volume (~1%) doesn't
  justify a dedicated subscription.
- **Gemini CLI.** Not configured; would require a Google AI Studio API
  key. Same usage-volume rationale as Gemini Advanced.
- **xAI subscription / API key.** Not configured. Grok usage is
  negligible.

---

## Platform preference order

When multiple access methods can run the chosen model, prefer them in this
order (overrides the generic order in `<access-selection>`). The order
reflects the actual cost picture given the active subscriptions: ~90%
of token volume is Claude, ~9% is GPT (mostly Codex-style coding),
~1% is everything else — so dedicated subscription paths exist for the
two heavy-use providers and Cursor's pool absorbs the rest.

1. **Claude Code (CLI / IDE extension)** for any Claude model — funded
   by the $XXX/mo claude.ai Max subscription. Marginal cost per call is
   $0 until the Max usage budget is exhausted. This is the primary
   surface for ~90% of total work; via Cursor's pool the same Claude
   usage would cost multiples of the Max plan.
2. **Codex** for any GPT or Codex model — funded by the $XXX/mo
   ChatGPT Pro subscription. Marginal cost per call is $0 until
   per-model caps are hit. Available as a CLI binary (pip-installed,
   terminal-driven) and as a Cursor IDE extension (chat panel inside
   Cursor with inline diff accept/reject); operator picks whichever
   surface fits the task — same engine, same dials, same funding.
   Exposes Intelligence as the only reasoning dial (Low / Medium /
   High / Extra High / Max / Ultra); no Max Mode or Thinking field on this
   surface. Primary GPT surface, accounting for ~9% of total token
   volume.
3. **Cursor** for any model in Cursor's catalog (frontier models
   for IDE-interactive use; composer-2 / auto for routine multi-
   file editing; Google / xAI models since no other paid path is
   active) — funded by the $XXX/mo Cursor Ultra token pool, flat
   $0 marginal until the pool is exhausted. Single Platform
   covering both Cursor UI modes: Composer mode is implied when
   the chosen model is composer-2 / auto / premium (multi-file
   autonomous editing); Chat mode is implied for frontier-model
   picks (interactive sidebar with inline file refs).
   Prefer Codex (#2) over Cursor for GPT/Codex calls when ChatGPT
   Pro capacity remains, since Cursor's pool spends tokens while
   ChatGPT Pro is flat-fee sunk cost.
4. **claude.ai web / desktop** for Claude chat-driven tasks (non-
   coding) — same Max budget as Claude Code.
5. **Anthropic API direct** as pay-as-you-go fallback for Claude when
   (a) the call is programmatic / scripted outside Claude Code, (b)
   Max budget is exhausted, or (c) the workflow requires headers or
   features not exposed by Claude Code.
6. **OpenAI API direct** as pay-as-you-go fallback for GPT when (a)
   the call is programmatic / scripted outside Codex, (b) ChatGPT
   Pro caps are hit and Cursor is also unavailable, or (c) the
   workflow requires headers or features not exposed by either
   Codex or Cursor.
7. **Google / xAI direct API.** Not applicable — no key present. The
   selector should not recommend these access methods while this
   section says no.

## Default effort, thinking, and Max Mode

Output contract v2 emits these as SEPARATE fields, and only on a platform
that exposes them: `EFFORT` carries the reasoning LEVEL, `THINKING` is a
two-position `On`/`Off` toggle, and `MAX MODE` appears on no platform today
(Cursor offers Max Mode only on legacy request-based plans since 2026-12).
Cursor sets effort per model, so its `EFFORT` line appears only for a model
whose Grok Build page lists effort levels, and The X Subscription's Plus plan
fixes it at Medium. A
dial the chosen platform lacks gets NO line at all — never `Off`, never
`N/A`. State defaults below in those terms.

- **Effort** — default to the level `<thinking-context>`'s decision rule
  derives from complexity (Low → `Low`, Medium → `Medium`, High →
  `High`, High plus novel problem-solving / multi-step proof /
  cross-file chain-of-thought → `XHigh`, ceiling-class tasks → `Max`).
  `Ultracode` is the top rung and is Claude Code only. NOTE: this ladder
  is the FINAL value under the default `capped` consumption headroom
  below. Only a declared `uncapped` headroom (you never hit your plan's
  limits) opens the `<objective>` FLAT-FUNDING GATE and raises effort to
  the top useful rung on every budget posture — on a plan whose weekly
  or session cap you can reach, usage is metered by effort level as
  well as by model, so holding effort at the ladder value is what keeps
  the pool from running out mid-week.
- **Thinking** — default `On` wherever extended reasoning helps; `Off`
  only for purely mechanical steps where latency matters. It never
  carries an effort word or a number; `THINKING: Max` is not a setting
  any surface can apply. Some models cannot disable extended
  thinking (the catalog marks them `always_thinks`), so they carry
  no Thinking setting at all; never declare `Off` for those.
- **Codex / OpenAI** — the surface labels its dial "Intelligence" in its
  own UI, but the emitted field is still `EFFORT` (same value, different
  name). It exposes no separate thinking toggle and no Max Mode.
- **Gemini / DeepSeek** — Google retired the numeric `thinkingBudget` in
  favour of discrete levels; DeepSeek exposes a thinking toggle plus a
  `high`/`max` effort enum. Both map onto `EFFORT` + `THINKING` the same
  way. Declare defaults as levels, never as token budgets.
- **Max Mode** — no platform emits it today. Cursor, the only surface
  that had it, offers it only on legacy request-based plans since it
  became Grok Build (2026-12).
- **Roadmap-writing sessions** — the session that runs
  `/roadmap-project` or `/roadmap-phase`, which writes a roadmap rather
  than a step inside one. By default each phase's **Phase roadmap
  settings** are picked quality first: the strongest planning model you
  can reach, at its deepest reasoning rung (`Max` in Claude Code). State
  a rule here to override that, for example "Phase roadmaps: one rung below
  the deepest" to keep more of a weekly pool.

## Budget priority and speed posture

**Budget priority:** `balanced` — quality wins per `<objective>`, but
never burn pay-as-you-go spend when a subscription that is already
paid can serve the call. The selector should treat Cursor Ultra,
claude.ai Max, and ChatGPT Pro as sunk cost when ranking access
methods.

**Consumption headroom:** `capped` — the default, and the right value
for almost everyone. It means the subscriptions above have usage caps
(session and weekly pools) that can bind, so reasoning EFFORT and the
capability TIER both follow the ordinary Cost / Balanced / Quality
ladder and the `<thinking-context>` complexity ladder: routine steps on
a mid-tier model at a moderate effort, the frontier model at `XHigh` /
`Max` only where the task warrants it. Declare `uncapped` ONLY if you
have never hit a weekly or session limit on the plan in question — a
top-price tier is not evidence of that (a $200/mo operator running
several projects concurrently at `Max` effort exhausted the weekly pool
in a single week). `uncapped` makes the selector emit the top useful
effort on every pick and opens the FLAT-FUNDING GATE, which also holds
the frontier tier on every posture.

**Speed posture:** speed is NOT a valued dimension — workflows are
batch / asynchronous, not latency-sensitive. Apply these rules:

- **Never recommend a "Fast" variant** of a model (e.g., an Opus Fast
  or a GPT Fast mode) when a standard non-fast variant of the same base
  model is available. Fast variants typically charge 2x or more on
  output for a marginal speed gain — the speed-for-cost trade is never
  worth it here.
- **In `<selection-algorithm>` Step 5** (cost tie-breaker), when the
  tied set contains both a standard and a Fast variant of the same
  base model, the standard variant always wins regardless of any
  other factor — they are tied in quality by construction (same
  base model), so cost decides.
- **In `<access-selection>` Step C**, do not prefer faster-but-more-
  expensive access methods on speed grounds. Subscription-funded
  paths win on cost even when a pay-per-token path would deliver
  the response faster.
- **PRIMARY task category `speed`** should be assigned only when the
  user's prompt explicitly states a latency requirement ("needs to be
  fast", "low-latency", "autocomplete-style", "real-time"). Tasks
  that merely feel "small and routine" should be classified as
  `coding` or `knowledge` at Low complexity — that still lets the
  algorithm pick a cheap fast-by-default model like composer-2 when
  it fits, without elevating speed itself to a goal.

---

## Usage-pool status

Optional. One row per metered pool tells the selector which funded paths
have capacity. The CLI, MCP and local planning kit consume these rows through
`<access-selection>` Step C and the FLAT-FUNDING GATE. Web Settings is a
separate saved profile; a local edit alone does not update the web app.
Roadmaps do not read these rows: a roadmap's Settings ladder reads every pool
as `headroom`, and you pick the option to run from it.

**Automatic meter rules.** The hourly `scripts/roll_pool_status.py` job
refreshes Codex, OpenRouter and supported Antigravity meters; Claude Code's
status-line wrapper supplies account-wide weekly and five-hour observations.
The Fable sub-cap is still set manually. Maker pay-as-you-go keys and local
inference have no pool.

- `exhausted`: usage ≥97%, an explicit rate-limit-reached flag, or a quota
  error. Claude overflow then bills usage credits at list price.
- `tight`: usage percentage divided by the elapsed fraction of its window
  projects ≥100% at reset; weekly windows need at least 12 hours elapsed.
  Also tight: usage ≥85% with more than 24 hours remaining.
- `headroom`: other fresh observations. OpenRouter's fixed reserve is
  `exhausted` below $1 remaining and `tight` below 20% of the key's limit;
  it has no automatic reset.
- Observations older than six hours for a weekly window or one hour for a
  five-hour window never change state; OpenRouter expires after six hours.
  Missing or malformed data retains the row. Clearing a live exhausted pool
  requires fresh data or a known passed reset. Grouped pools need fresh data
  for every group before lowering state.
- Resets come from the meter, displayed in `America/New_York` with EDT/EST
  as appropriate, rounding up to the next minute. Antigravity uses its supported `/usage` model-group
  windows; if unavailable, an actual quota error marks it exhausted for
  five hours after the original error. No error means unknown.

Changed rows carry `[auto: source used% at time]` in Notes. Expired dated
states still return to `headroom`, and weekly reset dates roll forward.
Use `--dry-run` for a diff that leaves the context file untouched.

| Pool                                  | Window  | State      | Resets (local time)        | Notes                                                                 |
| ------------------------------------- | ------- | ---------- | -------------------------- | --------------------------------------------------------------------- |
| claude.ai Max — weekly (all models)   | 7 days  | `headroom` | —                          | Shared by Claude Code + claude.ai; Fable draws from it under a 50% sub-cap. |
| claude.ai Max — 5-hour session        | 5 hours | `headroom` | —                          | Rolling; rarely the binding constraint.                               |
| ChatGPT subscription — Codex weekly | 7 days | `headroom` | — | Updated from the weekly window when exposed. |
| ChatGPT subscription — Codex 5h | 5 hours | `headroom` | — | Independent window when exposed; slot order is not assumed. |
| Google AI Pro — Antigravity | metered | `headroom` | — | Supported quota groups determine window length. |
| OpenRouter credits | fixed reserve | `headroom` | — | Fixed prepaid reserve; no automatic top-up/reset. |

States:

- `headroom` — pool is fine; rank the pool's platforms as $0 per Step C.
- `tight` — you expect to hit the cap before it resets. The pool stays
  $0 for High-complexity work, but Low- / Medium-complexity tasks should
  go to another funded pool that reaches an adequate model, so this one
  is kept for the steps that need it.
- `exhausted` — the cap is hit until the reset time. Overflow (usage
  credits / extra usage) bills at provider list price per token, so the
  pool's platforms rank as pay-per-token for the window; if you have
  overflow turned OFF, add `overflow off` to Notes and the selector
  treats those platforms as unfunded until the reset.

Fresh meters update the State and Resets cells automatically. Unsupported
sub-caps remain manual; a known dated reset can clear an expired state. The `Consumption headroom` line above is one global
declaration; this table is the per-pool override for the current window,
and any `tight` or `exhausted` row closes the FLAT-FUNDING GATE for every
candidate that pool funds, whatever the line above says.

---

## Allowed jurisdictions

The `<jurisdiction-context>` block in
[`model-selector.txt`](model-selector.txt) drives this filter — read
its preamble first for the full rationale and the list of valid
codes. Selector Step 0 (`<selection-algorithm>`) drops every model
whose `jurisdiction` attribute is not in this allowed list before
quality scoring; `<access-selection>` Step A0 mirrors the same
filter on `<method>` `provider-jurisdiction` values.

**Allowed jurisdictions (in this file's user, today):**

`us, eu, uk, ca, au, jp, kr`

This is the default "five eyes plus close-aligned democracies"
baseline. Adjust by:

- **Widening** — add additional region codes to allow more
  providers (e.g., append `cn` to allow Moonshot's Kimi K2.5;
  append `ru` if Russian-HQ providers ever appear on Cursor's
  pricing page).
- **Narrowing** — remove codes to restrict further (e.g., drop
  `eu` if your compliance posture only allows US providers).

Note: `unknown` is treated as forbidden under the default allowed
list — newly-auto-added models receive `jurisdiction="unknown"`
until the maintainer fills them in. If you explicitly want to
allow unverified models, add `unknown` to the list above.

When the filter eliminates the otherwise-best model, the selector's
output MUST disclose the substitution in its RATIONALE — silent
filters are worse than transparent ones.

---

## Allowed / excluded platforms

Step A00 of `<access-selection>` in
[`model-selector.txt`](model-selector.txt) drives this filter — read
that step first for the full rule. Three optional keys declare which
access methods (platforms) the selector may recommend at all:

- **`platforms.allowed`** — access-method ids the operator will
  actually use. When present and non-empty, Step A00 drops every
  access method whose id is **not** on the list.
- **`platforms.excluded`** — access-method ids the operator has opted
  out of. Step A00 drops every listed method.
- **`platforms.roadmap`** — optional access-method ids eligible for
  interactive roadmap Settings ladders (`settings_ladder` /
  `roadmodel ladder`). When omitted, roadmap ladders default to your
  subscription-funded interactive coding-agent surfaces (`claude-code`,
  `codex-cli`, `cursor`, `copilot`, `antigravity`), falling back to the full pool
  when none are funded, while API keys remain available for
  automated / programmatic tasks outside roadmaps.

These are **HARD filters applied before any scoring**, exactly like the
jurisdiction filter above — and unlike *Platform preference order*,
which is a **soft** ranking that only reorders methods that already
survived filtering. A soft preference can be overridden by a better
fit; these two cannot.

**Declared for this file's user, today:**

```text
platforms.allowed:   (none declared)
platforms.roadmap:   (none declared)
platforms.excluded:  (none declared)
```

Values are **access-method ids** from the `<access-methods>` block in
`model-selector.txt` — e.g. `claude-code`, `cursor`, `codex-cli`,
`chatgpt-app`, `claude-web`, `anthropic-api`, `openai-api`,
`google-api`, `gemini-cli`, `antigravity`, `deepseek-api`, `mistral-api` — not
display names ("Claude Code") and not provider names ("Anthropic").
An operator who works only in the terminal might declare:

```text
platforms.allowed:   claude-code, codex-cli, anthropic-api
platforms.excluded:  cursor
```

An operator who uses coding agents for interactive roadmaps, keeps API
keys for automated tasks, and never wants consumer web chat boxes
recommended would set `platforms.roadmap: claude-code, codex-cli, antigravity`
and `platforms.excluded: chatgpt-app, gemini-app, claude-web` in the block above.

**An absent or empty section means "no opt-out declared" — never
"allow nothing."** This section is optional. A `user-context.md`
hand-edited from an older template will not have it, and that is fine:
Step A00 becomes a no-op, every access method stays in the running,
and the selector behaves exactly as it did before these keys existed.
Only an explicitly declared, non-empty list narrows the field, so the
feature degrades safely to the previous behavior when it is missing.

**This filter outranks the "never hard-exclude an unfunded access
method" guardrail** in `<access-selection>`. Those two rules are about
different things. The guardrail exists so a lack of MONEY never
suppresses a better pick — an unfunded method still gets recommended,
with the pay-per-token spend disclosed, because the operator might
choose to spend it. An excluded method is not unfunded; it is a
surface the operator has said they do not operate. Recommending it
would produce a model, a platform, and a set of dials the operator
cannot apply at all — a recommendation that costs money is useful,
one that cannot be executed is not. When the two rules conflict, this
list wins, and an excluded platform is never re-admitted on the
grounds that it is merely unfunded.

**Disclosure.** As with jurisdictions, the filter must not be silent:
when an excluded (or non-allowlisted) method would otherwise have won
platform selection, the selector's RATIONALE MUST name the dropped
platform and say the operator's list excluded it (e.g. "Cursor would
rank first on pool economics but is not in the declared platform
allowlist").

---

## Project setup defaults

Optional. What `/roadmap-project` and `/roadmap-step 1 1` use when they set
a new project up (Phase 1's "Project setup"), so no roadmap has to ask. The
model selector does not read this section. Replace a `—` to set a default. A
row left at `—` is decided per project, and the roadmap records the choice
and why. Repository visibility is never guessed: where it is not set here or
in the project's brief, the setup step asks first.

| Setting               | Default | What to write                                                        |
| --------------------- | ------- | -------------------------------------------------------------------- |
| Environment manager   | —       | What builds a worktree-local environment (`venv`, `uv`, `conda`, `npm`). |
| Repository visibility | —       | `private` or `public`.                                               |
| Editor                | —       | Whose workspace settings to track (`VS Code`, `Cursor`, `PyCharm`).  |
| Coding agents         | —       | Whose shells must open with the environment active (`Claude Code`).  |
| Operating systems     | —       | Where the bootstrap must work (`macOS, Windows, Linux`).             |
| CI runners            | —       | Any rule for `runs-on` (`GitHub-hosted`, `self-hosted for private repositories`). |

`roadmodel setup-check` reads the Editor and Coding agents rows: it checks an
editor's settings, or Claude Code's activation hook, only when named here.

---

## How to update this file

Hand-edit this file when a subscription is added, renewed at a different
tier, cancelled, or when an API key is rotated in or out. Commit the
change separately from any catalog refresh so the diff is readable.
Update the *Local models (Ollama)* section when you install or remove
Ollama and whenever you `ollama pull` or `ollama rm` a catalogued model —
the recommender does not probe the runtime, so the table is the only
thing that makes a local pick actionable.

Do **not** add or remove the schema sections above; the selector relies
on their presence. To add a new field (e.g. a per-provider monthly cap
ceiling), update [`model-selector.txt`](model-selector.txt) `<access-selection>`
first so the algorithm knows how to consume it.
