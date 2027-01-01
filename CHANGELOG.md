# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

- **The Claude Code notes cover 2.1.354.** They name Claude Opus 5.6 and
  Claude Sonnet 5.6 as the default Opus and Sonnet on most plans, and add
  that a level saved for the 5.5 models does not carry over and that
  Sonnet 5.6 rejects a request body that sets thinking to `disabled` or
  `between_tools`.

## [0.2.140] — 2026-12-27

- **A question or two no longer decides a Knowledge letter.** Knowledge ranks
  models on GPQA Diamond and SimpleQA Verified, and any difference between two
  scores counted in full, though the best models stand within one or two of
  GPQA Diamond's 198 questions of each other. Scores closer than one standard
  error of their difference, given how many questions the test asks, now tie
  and count half. An accuracy estimated from a low ECI also stops at 0%.
- **A model's letters follow its results more closely.** Coding and Agentic
  letters ranked the models and gave each letter a fixed share of them, so
  scores that were all but equal could land two letters apart: GLM-5.3 at 0.20
  points on LMArena Agent was B while Kimi K3 at -0.01 was D. Both now letter
  the gap to the leader, as Planning does, in LMArena points: S within 10, A
  within 20, B within 30, C within 40, else D. One point is a point of LMArena
  Agent or ten of LMArena WebDev's rating. Knowledge still ranks, and Speed
  still reads tokens per second.
- **A missing test no longer leaves an old letter behind.** A model Epoch AI
  had measured kept whatever letter it held in a category it lacked results
  for, so Gemini 3.5 Flash-Lite showed B in Coding above Gemini 3.8 Flash's
  measured C at a higher Epoch Capabilities Index (ECI). The missing figure is
  now estimated from the model's own ECI, as what measured models at that ECI
  typically score, and lettered by the same rule. It is still marked as an
  estimate, and the letter's card shows the arithmetic.
- **An estimated ECI no longer reads the letters it sets.** The estimate for a
  model with no launch benchmarks used the model's letters, which are now
  derived from that estimate. It uses price and release date alone.
- **The /models headers say what each figure stands for:** ECI is "Overall",
  the Score is "For its price", and four of the letters are "By task".
- **Antigravity's models are current.** The catalog said it serves Claude
  Sonnet 4.6, Claude Opus 4.6 and gpt-oss-120b. It now lists what
  `agy models` and Google's models page show: Claude Opus 5.5, Claude
  Sonnet 5.5 and Gemini Helium beside the other Gemini models, with their
  reasoning levels.
- **Every new roadmap starts by setting its project up.** A roadmap's steps
  assumed a repository, an environment, a pre-commit gate, CI and active
  editor terminals that nothing in it created. Phase 1 now opens with
  `#### 1.1 Project setup`, and Phase 1 Step 1 builds it or, in an existing
  project, audits it. Coding agents' shells get the environment too, since
  they never read the editor's settings. In a folder with no repository, a
  one-time Stage 0 creates it first and asks whether the remote is public
  when nothing says. `/roadmap-step` holds every other step until Step 1 is
  Complete. Roadmaps written before this run as they did, and
  `/roadmap-refresh` mentions the missing setup once (#1789).
- **`roadmodel setup-check` reports what a project is missing.** It checks
  for a repository, an `origin` remote, a pre-commit hook, CI and an
  agent-instructions file, offline and without changing anything, and exits
  1 on any FAIL. A new optional user-context section, `## Project setup
  defaults`, names your editor, coding agents and other preferences for new
  projects (#1789).
- **Roadmap format, for tools that read it:** additive only. A project
  roadmap's Phase 1 gains the fixed heading `#### 1.1 Project setup` with an
  Item / What Step 1 sets up / Proved by table, §5 "Step lifecycle" gains a
  Stage 0 paragraph before its six stages, and Phase 1 Step 1's `<task>` may
  open with a `<stage_0>` block before `<lifecycle>`. Phase and step
  headings, Status, Branch and Suggested lines, and the ladder tables are
  unchanged.
- **A known model's new LMArena board no longer waits for a review.** LMArena
  adds a model to its boards over days, at whichever effort it ran, and the
  daily refresh held each new name until a maintainer admitted it. It now
  ships one that is the model's exact name in
  `update/benchmark-model-map.json`, alone or with one plain effort level.
  New models, near matches, dated names and changed labels still wait.
- **Letter grades read each LMArena score at the effort it was tested at.**
  LMArena runs some models below their top effort, and the coding and agentic
  letters compared those scores as if they were the model's best. Letters at
  single effort levels follow the same rule, and the scorer has read the
  scores this way since 0.2.139. The site's benchmark table still shows what
  LMArena measured, and a grade's card says when a score was adjusted.
- **What the letter changes above add up to.** Opus 5.6 rises from A to S in
  Knowledge, so Knowledge recommendations pick it more often; the other
  categories' recommendations do not change. Most other moves are one letter
  down in Coding or Agentic, now that near-equal scores are no longer spread
  over a fixed share of letters.
- **/recommend says when an answer was cut off.** A response that started and
  did not arrive in full read "The recommender is unavailable". It now says the
  answer did not arrive in full and to run it again (#916).

## [0.2.139] — 2026-12-26

- **Fable is no longer free on Claude Pro.** Pro pays for Fable with usage
  credits, but the scorer, the recommender service and the site all counted
  it as covered by the plan. A Pro subscriber is now offered Opus, Sonnet and
  Haiku at no extra cost, and Fable only with an Anthropic API key or another
  plan that covers it. Max and Ultra are unchanged. The refresh reads which
  plans include Fable from Anthropic's own article
  (`update/extract_claude_plans.py`), so a change there reaches the catalog
  by itself.
- **Each LMArena score is read at the effort it was measured at.** LMArena
  ran Opus 5.6 at High and GPT-6.3 Astra at Max; the scorer read both as Max
  scores and then took two effort levels off Opus 5.6, so it looked 11 to 13
  points behind on coding and agentic work. Each board's score now moves to
  the row's effort by the step that board itself measured. Quality picks
  stay as they are; the Cost pick for low-complexity coding and agentic work
  is now Haiku 5.5 (#1891).
- **Cost and Balanced meet the task's bar whenever a model can.** On
  high-complexity knowledge work and novel multimodal work no model on the
  cost/quality frontier reaches the bar, and the two picks named one that
  fell short (GPT-6.2 Sol, 62 where the task asks for 70). They now take the
  cheapest and the best-value model that reaches it, and their rationale
  says that nothing on the frontier does. Quality is unchanged (#1891).
- **A pick too small for the material is replaced wherever it stands.** The
  context-window check looked only at models on the frontier, so a pick off
  it was never checked.
- **The Claude plans' facts are current.** The $200 plan, now sold as
  Ultra, has 10x Pro's weekly usage, not 20x, and Pro pays for Fable with
  usage credits. The Claude Code notes add that fast mode always bills
  usage credits on a subscription, that it no longer runs on Opus 4.8,
  and that an organization can lock the effort level
  (`lockedEffortLevel`).
- **OpenCode gets the roadmodel tools.** `roadmodel-upgrade` wrote the MCP
  entry under `mcpServers`, a key OpenCode ignores, so the server never
  started there. It now writes `mcp.roadmodel`, which OpenCode 1.x and 2.x
  both read, and removes the entry it left behind (#951).
- **Codex's Max and Ultra are named everywhere.** The display rules, the
  phase template and the example context stopped at Extra High. A Codex pick
  the selector calls `Ultracode` now shows as Intelligence `Ultra`, Codex's
  own label, and the site no longer shows Ultra as Max. Tests hold each
  description to the levels Codex documents (#700).
- **The daily soak accepts Cursor's Thinking value.** Its B4 check wanted
  `N/A` on Cursor, where the package always shows `On`, so any Cursor pick
  would have failed it. It now requires `On` (#1023).
- **Z.ai's default effort is read again.** Its page now lists three models
  in one sentence, and the reader dropped all three (#1713, #1714).
- **Claude Ultra is recognised.** Anthropic renamed its $200 Max plan to
  Ultra on 2026-10-30, and Max is now the $100 plan. A user context that
  says `Claude Ultra` or `Claude Max` matched no plan, so Claude Code was
  priced per token for someone who pays a flat fee. Both names now match,
  beside `claude.ai Max`, and the price tells the plans apart. The site
  shows the current names; saved settings are unchanged.
- **The recommender's instructions know Opus 5.6 and Sonnet 5.6 reach
  `Max`.** The three passages that say which Claude models have a `max`
  step listed them by name and stopped at 5.5, beside a rule never to
  give `Max` to a model without one. They now say Opus from 4.7 on,
  Sonnet from 5 on, Haiku from 5.5 on and the Fable models.
- **A benchmark row waiting for review no longer blocks the daily
  refresh.** When a new model's row was held, the part that shipped kept
  the old per-effort letters and index estimates beside the new numbers,
  so its PR failed CI every day until someone admitted the row.
  `update/split_identity.py` now derives both files, and the cost tiers,
  again from the numbers that ship.

## [0.2.138] — 2026-12-23

- **Opus 5.6 and Sonnet 5.6 replace Opus 5.5 and Sonnet 5.5.**
  Recommendations now name the new versions. Both run on Claude Code,
  claude.ai, the Anthropic API, Cursor, GitHub Copilot and OpenRouter,
  at the prices of the versions they follow. Opus 5.5 and Sonnet 5.5 are
  superseded as of 2026-12-23 and leave the catalog on 2027-01-06. The
  new models' letters are estimates for now, and each one is replaced as
  its benchmark is published.
- **No Thinking setting for Opus 5.6 or Sonnet 5.6.** Claude Code's docs
  say thinking can't be turned off on either, so the catalog marks both
  `always_thinks`: a recommendation gives an effort level and no
  `THINKING` line. The selector's rules, the docs and the roadmap
  templates listed such models by name and stopped at 5.5.
- **A new version's coding letter starts from the version it follows.**
  Until a new model has a coding rating of its own, its estimate now
  carries the older version's LMArena WebDev rating. Opus 5.6 and Sonnet
  5.6 read S for coding, where both read A before.
- **The recommender's instructions no longer name models that are
  superseded.** The rule on thinking listed Opus 5.5, Sonnet 5.5 and
  others by name; it now points to the mark each model carries in the
  catalog.
- **Every recommendation now leads with one suggested model.** A line above
  each Settings table names the option its writer recommends overall:
  `**Suggested:** Opus 5.5 · XHigh on Claude Code (Quality Pick)`. The table
  is unchanged, for when you disagree. Phase and project roadmaps carry the
  line on every step and phase, and `/roadmodel-recommend` opens with it in
  place of **Best fit:**. `roadmodel rerank` adds it to steps not yet started
  and phases not yet written where the rationale already says which option
  fits best, keeps it equal to its table cell when the ranks change, and
  lists the ladders that still need one. `/roadmap-refresh` fills those in.
  `roadmodel ladder` and its JSON are unchanged.

## [0.2.137] — 2026-12-22

- Roadmap Markdown now includes **When to run:** and a **Suggested
  command** below each phase and step Settings table. The command
  includes `--worktree` for explicitly parallel steps. `/roadmap-refresh`
  adds these notes to unwritten phases and steps that have yet to start.
  The ladder table and `roadmodel ladder --output json` are unchanged.

## [0.2.136] — 2026-12-21

- **Open CC-BY 4.0 benchmark layer replaces the retired Artificial Analysis v2 snapshot.** The benchmark snapshot (`docs/benchmarks.json`, now `schema_version: 3`) now refreshes daily from Epoch AI's Epoch Capabilities Index (ECI) and first-party benchmarks (`gpqa_diamond`, `simpleqa_verified`, `frontiermath_tiers_1_3`, `frontiermath_tier_4`, `otis_mock_aime`, `mirrorcode`) plus LMArena Parquet leaderboards (`text`, `coding`, `webdev`, `agent`, `vision`), covering 26 of 28 live models including launch-day LMArena WebDev and Agent scores for Gemini Helium. Derived letters now read ECI (`planning`, 5/15/25/35 gap bands), LMArena WebDev + Agent (`coding`), LMArena Agent (`agentic`), GPQA Diamond + SimpleQA Verified (`knowledge`), and first-party API throughput measured in `docs/effort-tokens.json` (`speed`); `long-context` stays curated from context-window size and vendor launch tables alongside `multimodal`. Partial-measured rows (launch-day LMArena without ECI yet) now merge cleanly with ECI estimates in the scorer. `roadmodel ladder --output json` now emits canonical `index` and `index_estimated` fields while keeping `aa_index` and `aa_estimated` as temporary aliases for one release.
- **An engine must now read tasks correctly before it becomes the default.** The daily job moves roadmodel.ai, and the package's choice of engine, to the cheapest model that passes its test. But that test checked only that an answer was complete, not that the model had understood the task, so a cheaper model that misreads tasks could have taken over. A model about to become the default is now asked 100 labelled questions (`scripts/accuracy_questions.json`) through the live service. It takes over only if it reads at least 80 of them correctly and is no more than 5 behind the current default, and until it has a score the default stays.
- **The daily engine job can record what it tests.** Its first test of a new model, Gemini Helium on 2026-12-19, ran in full and then crashed while saving the result, because the job runs without the package's bundled data. The merge check would have refused the result anyway: it expected `healthy_ladder` as a count, while the test writes a share. Both are fixed.
- **`generate_phase_roadmap` works again: the agent that calls it writes the roadmap.** The tool asked an engine for the whole document and capped the answer at 4,096 tokens, while a finished phase roadmap takes 70,000 or more with the model's thinking, so it returned an error or a cut-off plan. It now returns writing instructions, your brief and the roadmap template, and the agent writes the roadmap in its own session, taking each step's Settings table from `roadmap_settings`. It needs no provider key.
- **The speed letter now follows measured output speed.** It was the one measurable letter still set by estimate: a new series started at B and a new version copied its predecessor, and nothing checked either against a figure. So Opus 5.5 held D at 97 tokens per second while Grok 4.7 held B at 64, and Fable 5.2 read lower overall than Gemini Carbon although nothing had measured a difference in their speed. The letter is now derived, like coding or planning, from first-party measured output tokens per second (`docs/effort-tokens.json`): S from 150, A from 100, B from 50, C from 25, else D. Until a model is measured it takes the speed of the version it follows; with neither, its letter stays an estimate of at most A. gpt-oss keeps its letters, because Groq sets its speed. Ten letters change: Mistral Small 4 rises to S, Muse Wonder to A, and Fable 5.2, Opus 5.5 and GPT-6.2 Sol to B; GPT-6 Luna, Gemini 3.8 Flash and Composer 2.5 fall to A, GLM-5.3-Flash to B and Kimi K2.7 Code to C. Only recommendations for speed work are affected.

## [0.2.135] — 2026-12-19

- **roadmodel keeps its own model up to date.** The model that writes a recommendation was typed into the code for each provider, so it fell behind: the defaults for DeepSeek, xAI and Z.ai had already left the catalog, and Anthropic's was 27 times the price of the engine roadmodel.ai uses there. The package now ships the website's tested engine list (`service/app/engines.json` and its test results), which a daily job keeps current by rule, and picks from it. With several keys set it no longer takes the first in a fixed order (Anthropic, OpenAI, Google, ...) but the model that passed every check for the least money, so a key set of all three now runs GPT-6 Luna instead of Sonnet 5.5. **Your prompt may therefore go to a different provider than before.** To keep one, pass `--provider` or set `ROADMODEL_PROVIDER`, or list the others' APIs under `platforms.excluded` in your user-context. A provider the test does not cover uses the catalog's current model, and only when no tested provider has a key. OpenRouter now has a default too.
- **A model or key that stops working no longer stops the recommendation.** If a provider drops the chosen model, or refuses the key or runs out of credit, the next choice answers. A model you name is never replaced.
- **Recommendations say which model made them.** The text output ends with it, and `--output json` and the MCP tool `recommend_model` carry a new `engine` object: `provider`, `model`, `name`, `tested` and `skipped`.
- **`generate_phase_roadmap` picks by planning rating.** Writing a roadmap is not what the recommendation test measures, so this tool runs the cheapest tested engine with the catalog's highest planning rating.

## [0.2.134] — 2026-12-18

- **Gemini Helium joins the catalog, and three Gemini models take Google's new names.** Google released Gemini Helium on 2026-12-18 at $1.50 input and $7.50 output per 1M tokens, the same price as Gemini Hydrogen, and the bundled catalog now lists it. Artificial Analysis has not measured it yet, so its scores are estimates. The same day Google dropped the "4" from Gemini 4 Carbon, Gemini 4 Neon and Gemini 4 Hydrogen; they are now Gemini Carbon, Gemini Neon and Gemini Hydrogen, with the same ids (`gemini-4-carbon` and so on), prices and scores. The old names still work: the CLI, the recommender and roadmaps written before this match a model by the name its id spells, and so do the readers of vendor pages that have not changed yet.

- **The catalog reads Google's new pricing page, and a Gemini model with no number in its name.** Google changed the layout of its pricing page in mid-December, and from 2026-12-15 the reader found no models on it (#1826), so Gemini prices went unchecked. When Gemini Helium was released on 2026-12-18, the refresh declined it as unpriced. The reader would have skipped it on the old layout too, because it took only names such as "Gemini 4 Carbon" for models. It now reads the new layout, and takes a section with no version number for a text model when its Standard table sells plain text output. Google also dropped the "4" from the names of Gemini 4 Carbon, Neon and Hydrogen that day; the reader goes by the model id under each heading, so they keep their entries instead of joining a second time.

## [0.2.133] — 2026-12-17

- **The source machine says when its default user-context path is empty.** Publishing reads the source file named at setup, so it kept working when nothing was left at `~/.config/roadmodel/user-context.md`, or only a broken link. But the CLI, the MCP server and every planning-kit refresh read that path, so they ran with no user-context, and a kit kept whatever copy it already had. The daily run now prints a warning naming the path and the source file to link it to.

## [0.2.132] — 2026-12-16

- **Projects that share an environment no longer break each other's upgrade.** The updater upgrades six projects at a time, and projects registered to one venv ran their pips in it side by side. On each new release one could win while the others failed (`WinError 183`, or a `TypeError` inside pip) and kept their old planning kit until the next day. Projects that share an environment now go one after another, and separate environments still run in parallel. `--jobs` counts environments.

## [0.2.131] — 2026-12-16

- **A near-tie for Quality goes to the cheaper model, whoever makes it.** The rule that a dearer model does not win on a lead within benchmark noise applied to Quality only between two models of one maker; backups already followed it across makers. So when GPT-6.3 Astra joined the catalog on 2026-12-12 with an estimated index, it took Quality for low-complexity planning and knowledge work from Opus 5.5 on a 0.2-point lead, at $8.89 per 1M tokens against $6.39. Opus 5.5 takes both again, and no other row of the bundled ladder changes. A roadmap's Runner-up and Backup for Quality follow the same rule, so there too a dearer model no longer outranks a cheaper one it is level with. A prepaid pick still never gives way to a per-token one.
- **The soak's judge sees the estimates the scorer ranks on.** Its fact sheet gave a model Artificial Analysis has not measured its letter score alone, so GPT-6.3 Astra read 65 for knowledge work beside Opus 5.5's 87, and the judge rejected every ladder that picked it (#1795). The sheet now carries the estimates, marked ≈, and the rubric says what the mark means.

## [0.2.130] — 2026-12-15

- **The checkout sync keeps an editable install's catalog current.** An MCP server installed with `pip install -e` runs its checkout's code but reads the catalog, selector and templates from `src/roadmodel/data/`, which only a build writes, so one on 0.2.129 still listed a retired model and lacked the X Subscription plans. Once a roadmodel checkout is current, `--sync-checkouts` now rewrites each bundled copy that differs from its `docs/` file, and says how many in the log. It reads the list of files from `hatch_build.py` without running it, and writes only where a build has already made the folder and git ignores it.

- **A retired model no longer blocks the catalog refresh through the plan lists.** When Gemini 4 Argon retired on 2026-12-15, the refresh rewrote `update/plan-models.json` for the first time, and its PR could not merge (#1824), for two reasons. The file was missing from the list of files that refresh may change (`scripts/cron_pr.py`), though its content was already checked. And `update/extract_copilot_models.py` put Argon in Copilot Pro's list although GitHub marks it "Not included", because only live models' names were matched to their marks. A retired model is now in no plan's list, and the file is on the refresh's list. A test holds every refresh's `git add` list to the files it may change. The published catalog was right throughout, since its build leaves retired models out.

- **The (i) cards on /models are laid out to scan.** Each column header's info card was one long paragraph, over 1,000 characters for AA Index and Score. A card now opens with its title and a sentence or two on what the column is, then short labelled rows: the marks drawn as the table draws them (the cost-tier dots, the filled and dashed letters, the frontier ring, the Score's colours), the Adj. price formula on its own line, one row per letter for how a category is lettered, and the page's live figures (the Artificial Analysis snapshot, today's Score fit) in a section of their own. Each benchmark column says what its figure is and which letters it sets. The copy lives in `web/lib/column-info.ts` and the layout in `web/components/InfoCard.tsx`; a web test keeps every block of text in these cards to 180 characters.

## [0.2.129] — 2026-12-15

- **Gemini 4 Argon is out of the catalog, and two models' letters moved.** Google shut Gemini 4 Argon down on 2026-12-15 and names Gemini 4 Carbon as its replacement, so the bundled catalog no longer lists Argon. Letters are placed against the models still listed, so two moved from A to S: Gemini 4 Carbon for multimodal input (an estimate, since Artificial Analysis has not measured it yet) and GLM-5.3 for agentic work, where it is now the cheapest model rated S.
- **A model's leave day no longer stalls the catalog refresh.** The refresh builds `docs/index-estimates.json` one last time after it applies the day's retirements and prunes their launch tables, and an unmeasured model's estimated multimodal letter is placed against the launch-table peers the catalog still lists. So when Gemini 4 Argon left on 2026-12-15, Gemini 4 Carbon's estimate moved from A to S after its letters were derived. The selector kept A, and the day's refresh failed its derived-ratings test and could not merge (#1820). The refresh now settles the letters, and the prose written from them, on its final estimates. It repeats while a settled letter moves a peer's estimate, and stops the run if three passes leave them unsettled. The daily benchmark refresh, which can retire a model too and moves the AA rows the estimates are anchored on, never rebuilt the estimates at all. It now rebuilds them after its retirements, settles its letters the same way (`scripts/settle-letters.sh`, which both refreshes run), and commits `docs/index-estimates.json` in its PR.

## [0.2.128] — 2026-12-14

- **Cursor picks carry an effort level, for the models whose Grok Build page lists one.** Grok Build's per-model pages state each model's effort levels and default: Grok 4.7 runs at low, medium, high or extra high, GPT-6.2 Sol from low to max, Gemini 4 Argon from minimal to high, and Composer 2.5, most Claude models and Gemini 3.1 Pro state none. `update/extract_cursor_effort.py` reads those pages every day into `update/cursor-effort.json` (21 models today), so the `cursor` method carries `effort_levels_by_model` and `default_effort_by_model` like Claude Code and Codex. A Cursor block now carries `EFFORT` at a level the model's page lists and `THINKING: On`, and a model whose page lists no levels carries `THINKING: On` alone: Cursor has no thinking toggle, and the display drops an `EFFORT` line such a model gets. A roadmap's Settings show the native level on Cursor rungs, and the Cursor table variant gains an Effort row with no Thinking or Max Mode row. On The X Subscription's Plus plan effort is fixed at medium, which the catalog records as the tier's `fixed_effort` (read from the plan list and checked against the model pages), so a Plus-funded Cursor pick runs at medium; where Artificial Analysis has not measured a model at medium, its headline row stands in. A page that stops stating levels, a count that does not match its list, or an unknown level word opens a review issue and keeps the last levels. The catalog schema stays at 5: `fixed_effort` is optional. `roadmodel score --output json` and the `score_candidates` tool give each candidate a `fixed_effort` key (null unless its plan fixes the level); `roadmodel ladder --output json` keeps its keys, and a Cursor option's `effort_cell` and `level_cell` now carry the level where the model has a dial (#1814).

## [0.2.127] — 2026-12-14

- **Grok Build's new plans are in the catalog, and Cursor picks no longer carry `MAX MODE`.** Cursor's docs are now Grok Build's, and new customers buy The X Subscription: Plus ($8), Premium ($30), Super ($100) and Ultra ($200). The subscription tiers gain all four as `X Subscription Plus` to `X Subscription Ultra` (provider Cursor, surface `cursor`). Their weekly pool covers only Grok Build's own models, so each carries `models_included` (Composer 2.5 and Grok 4.7 today): a holder runs those on Cursor at $0, and a Claude, GPT or Gemini pick there is never counted as $0, since it bills at API list price from prepaid credit. `update/extract_cursor_models.py --plans` reads the page's "Included models" sentence every hour into `update/plan-models.json`. Cursor Pro, Pro+ and Ultra stay as legacy plans with the same names and ids, still covering every model. Max Mode now exists only on Cursor's legacy request-based plans, which no catalog tier describes, so the `cursor` method's `exposes-max-mode` is `no`: a Cursor block carries no `MAX MODE` line, and the service drops one an older engine writes. The `cursor` platform keeps its id and the name Cursor (#1810).
- **The Cursor model sync reads Cursor's page again.** Cursor's Models & Pricing URL now redirects to Grok Build's page, which lists one model per bullet instead of a table, so `update/extract_cursor_models.py` found no models and the hourly sync stopped adding any. It now reads both formats and skips the page's "Older models" section. The next refresh adds the GPT-6 models the page lists (GPT-6 Luna, GPT-6.1 Terra, GPT-6.2 Astra, GPT-6.2 Sol, GPT-6.3 Astra) to the `cursor` method. The live source tests check the new format.

## [0.2.126] — 2026-12-13

- **A Copilot Pro user is no longer offered models Copilot Pro leaves out.** Copilot Pro funds the same `copilot` surface as Pro+ and Max but runs fewer of its models: no Claude Opus or Fable, none of GPT-6.2 Sol, GPT-6.2 Astra or GPT-6.3 Astra, and none of Gemini 4 Argon, Carbon or Neon. A subscription tier in `catalog.json` can now carry `models_included`, the models the plan runs when it runs fewer than its surfaces offer; a tier without it runs them all. Funding honours it everywhere: the ladder and `roadmodel score`, the service's reachable set, its access and funding-claims guards and the plan line it writes for the engine, and the site's $0 notes and cost rows. A user who holds Copilot Pro and Pro+ still gets Opus on Copilot through Pro+, and a model a plan leaves out stays reachable through an API key the user declared. The lists come from GitHub's own per-plan table, which `update/extract_copilot_models.py --plans` reads every hour into `update/plan-models.json`; a change to that table starts a catalog refresh, and the refresh boundary admits an entry only for a Copilot plan, naming models the copilot method offers. A model the table does not name yet counts as included, and a failed read keeps the last file. The catalog schema stays at 5: an older copy ignores the new key and treats Copilot Pro as before.

## [0.2.125] — 2026-12-13

- **GitHub Copilot is a platform roadmodel can recommend.** The catalog gains a `copilot` access method: Copilot Chat in VS Code and the other IDEs, the Copilot CLI and the Copilot cloud agent, which share one monthly allowance. Its paid plans (Copilot Pro $10, Pro+ $39, Max $100) join the subscription tiers, so a user who declares one gets Copilot as a $0-marginal surface for the 16 catalogued models it runs, from Claude Opus 5.5 and GPT-6.3 Astra to Gemini 4 Neon, Grok 4.7 and Kimi K3. Copilot Pro leaves out Claude Opus and the Fable models, and roadmodel does not yet tell the plans apart by model. Since 2026-06-01 Copilot bills model use in AI credits at the makers' per-token list prices, which the catalog already carries, so no price is copied. A roadmap's Settings ladder can now name Copilot as a step's Platform, and `/roadmap-step` runs such a step in Copilot instead of stopping; when the same model's maker plan (Claude Code, Codex) is also funded, that surface still comes first. `update/extract_copilot_models.py` reads GitHub's Models and pricing page every hour, so a model GitHub adds to Copilot starts a catalog refresh and joins the `copilot` method by itself. Copilot is a reseller like Cursor, so a newer model can replace an older one before Copilot offers it.
- **`roadmodel-upgrade` keeps a project map's list of projects current.** If `~/.claude/rules/projects.md` holds the two `roadmodel:project-map` markers, every full run and `--sync-only` fills the space between them with a table of this machine's projects, from the same inventory `--project-inventory` prints: each project's name, path, default branch and roadmap folders (`docs/roadmap/`, `private/`). Text outside the markers is never written, and a file without them is never touched. What each project owns and who reads it stays hand-written: each run reports a project with no `### <name>` entry under `## What each project owns and who reads it`, and an entry that names no project on this machine, without editing the file or failing the run. Entries under `## Other machines` are not checked. `--check` reports an out-of-date table as drift. Each machine fills its own map; fleet sync does not copy it (#1801).

## [0.2.124] — 2026-12-13

- **/models shows each model at every effort it offers, one click away.** The table keeps one row per model, at its headline effort. Expanding a row in the Ratings view now adds one row per other effort, in the table's own columns: the Adj. price there with the cost tier it sets, the AA Index there, the output tokens the model draws there, and the letters it earns there (filled where Artificial Analysis's run at that effort carries the benchmarks behind them, outlined where they are read from its other efforts). Opus 5.5 reads $40.08 (Very High) at Max but $8.29 at Extra high and $6.77 at High, both Low, so its rows show what the headline row cannot: below Max it costs about half what Fable 5.2 does. The Score stays on the model's row, read at the headline effort.
- **The Effort card prices every effort.** Hovering a model's Effort lists each effort it offers with its AA Index, its token draw and its Adj. price, beside the cost tier that price sets. Where Artificial Analysis has not run the model at an effort, the AA Index there is roadmodel's estimate (≈), the rule a roadmap's Settings already read an unmeasured effort by: between two measured efforts, read between them; above or below them all, the nearest one moved by the median shift between the two efforts across the models AA ran at both. A model AA has not measured starts from roadmodel's estimate at its headline effort. The site's copy of the rule and the scorer's give the same figures on a shared set of cases.

## [0.2.123] — 2026-12-11

- **`roadmodel-upgrade` finds the MCP server's real interpreter, and leaves an editable install alone.** The updater placed a `roadmodel-mcp` console script's interpreter by the folder above it. In a `bin` several Pythons share, such as Homebrew's, that is the default `python3`, not the one that runs the server, so it pip-installed into the wrong Python and, Homebrew's being externally managed, failed the run every day. It now reads the script's `#!` line (and pip's `/bin/sh` trampoline for paths with spaces), falling back to the folder when the line names no interpreter that exists. When that env holds an editable install, the updater reports the checkout it follows instead of letting pip replace it with the published wheel.

## [0.2.122] — 2026-12-11

- **Every model's cost tier goes by its effort-adjusted price, in the package as on the site.** The catalog's `<tier cost>` blocks, `tier_cost` in `docs/catalog.json`, the cost scale the recommender reads and the ladder guard all bucketed list output price, so a model that thinks at length sat a tier below what it costs to run. They now go by the Adj. price /models shows, (3 × input + m × output) ÷ 4, where m is the output tokens the model draws at its headline effort (AA's run, else roadmodel's estimate) relative to a typical model at High, on the same boundaries (Low under $10, Medium under $15, High under $25, Very High from $25). Opus 5.5 moves up to Very High ($40.08 at Max); Gemini 4 Argon, Muse Wonder and Gemini 4 Hydrogen sit in Medium; Sonnet 5.5, GPT-6.2 Sol and Kimi K3 in Low. `update/merge_catalog.py --retier` re-places every model in the catalog, launch-table and benchmark refreshes and after the weekly token measurement, so a new estimate or token measurement moves a model as a price change does, and the refresh gate admits a move into exactly the block that price sets. The cost scale's reference price tables drop their output-price Tier column, and its audit table gains each model's input and adjusted prices. A price tie still goes to the lower output price.
- **The cost-tier dot on /models agrees with the Adj. price beside it.** The site's tiers (the dot, the Cost tier filter and grouping, the per-tier Score charts and the cards) now bucket each model's Adj. price instead of its list output price, so Gemini 4 Hydrogen no longer shows a Low dot at $10.54 while GPT-6.2 Sol shows a Medium one at $6.27.
- **The cost-tier dot sits beside Adj. price.** In the /models Ratings view the tier's colored dot moved from the Output column to the Adj. price column; the Benchmark scores view, which has no Adj. price, keeps it beside Output.
- **The site renders in Inter, as intended.** Tailwind's `font-sans` overrode the Inter class on every page, so the site showed each system's own font (SF on macOS, Segoe UI on Windows). Inter now heads Tailwind's sans stack, and text widths match across systems.
- **/models shows the effort-adjusted price as a column.** A sortable Adj. price column, (3 × input + m × output) ÷ 4 at each row's headline effort, sits after Output in the Ratings view: the price the Score, the charts and the frontier ring use. Group headers give the effort-adjusted range beside the output range.
- **The cost-tier charts label each dot with the model's name only.** The Score percentage beside each name crowded the labels and read as a second figure; it stays in each dot's hover card.
- **The frontier card says why a model cheaper on list is beaten.** When the card shows a model with a lower list price beaten by one that costs less once adjusted, it names each model's output-token draw at its headline effort (Gemini 4 Hydrogen writes 5.02× a typical model's output at Extra high; Sonnet 5.5, 2.58× at Max).

## [0.2.121] — 2026-12-09

- **The cost scale's classification audit table is current, and the catalog refresh keeps it so.** `docs/model-tier-cost-scale.md`'s audit had 63 rows: 44 for retired models, none for 8 current ones (Mistral Large 4, Gemini 4 Carbon and the GPT-6.2 models among them), and three wrong prices, Gemini 4 Argon still at $10 / Medium after Google's rise to $20 / High. The curation pass was asked to rewrite it, and the gate held every rewrite for review. `update/build_catalog.py --audit` now writes it from the selector on each catalog refresh: one row per current model, with its output price, the tier that price puts it in, and the `<tier cost>` block it sits in. The gate admits that table or main's copy and nothing else, and the curation pass leaves it alone.
- **Mistral's prices are read from Mistral's own page, and its new models reach the discovery lane.** Mistral's prices were kept by hand in `update/catalog-mistral.json`, and the hourly run only checked that the model names still appeared on mistral.ai/pricing, a JavaScript page, so Mistral Small 4 stayed at $0.10/$0.30 after Mistral raised it to $0.15/$0.60, and no new Mistral model was ever flagged. `update/extract_mistral_catalog.py` is now a price reader like the others. It reads the structured record behind each model on docs.mistral.ai/models (name, API ids, status, catalog group, prices per million tokens), prices every model on the `mistral-api` method from it, retired ones included, and lists each of Mistral's own generally available text models the catalog lacks, priced, for the discovery lane. Models other makers built that Mistral hosts (GLM, DeepSeek) are skipped. Two copies of one record that disagree, or a page that prices none of the catalog's Mistral models, stop the read, and a failure opens a `catalog-reader-failure` issue like any other reader's. Small 4 now costs $0.15/$0.60 in the catalog. Ministral 3 (3B, 8B, 14B) are flagged and wait on a second source, as any maker's model does. The pricing notes on Mistral's models no longer say its prices are kept by hand.
- **A new Mistral reasoning model can now join the catalog with no human step.** A model a price page flags joins only once a second source names it too, and nothing named Mistral's models but its price page. Mistral's reasoning docs are now that source: the daily default-effort job (`update-default-efforts.yml`) reads what each model uses when `reasoning_effort` is omitted ("If you omit `reasoning_effort`, Mistral Large 4 uses `high`"), and `docs/catalog.json` publishes it as the `mistral-api` method's `default_effort_by_model`. The page's "Recommended default" is advice, not what the API does, so it is not read. A model Mistral prices but names no default for still waits on its one source.
- **Mistral Large 4 is in the catalog, and a newly added model's first letters come from its price and date.** Mistral deprecated Medium 3.5 for Large 4, which the catalog lacked, and its prices are kept by hand, so no rule could add it. It joins at $0.70/$2.10 per million tokens ($0.07 cached input), read from Mistral's models page, on the `mistral-api` method, built from the discovery lane's own template. The catalog refresh stamped a new model's `added-on` only after the AA Index estimate, so on the day it joined the estimate treated its inherited letters as curated: Large 4 took retired Large 3's D letters and an index near 10, which the next refresh would have moved. `update/stamp_added.py` now runs before the estimate, and Large 4 starts at about 47.7 (±6, price and date) with A letters except multimodal, until the next refresh reads its launch table.
- **Refresh PRs open at the same time no longer strand each other.** On 2026-12-08 the catalog refresh went green twice and conflicted twice, each time with a tracker refresh whose only catalog change was `generated_at_utc`: `update/build_catalog.py` stamps the time from the source files' modification times, which a CI checkout resets, and the hourly runs never rebuilt the conflicting PR because the run that opened it had promoted its source hashes. Every refresh workflow now runs `update/keep_build_time.py` before the gate, which keeps main's `docs/catalog.json` when a rebuild changed only the build time. `unstick-cron-prs.yml` now handles a conflicting refresh PR instead of only warning. It closes one that a newer refresh from the same workflow supersedes. It rebuilds the catalog refresh on current main by dispatching `update-models.yml` with the new `rebuild` input, which runs the deterministic refresh and never the paid curation pass, at most twice per PR; a rebuild that finds nothing to add closes the stale refresh PRs.
- **Every maker that publishes deprecation notices is read, and a deprecated model with no successor leaves at once.** The deprecations reader covered Google, OpenAI and Anthropic only, so Mistral's deprecation of Codestral (retiring 2026-12-31, no alternative) and of Mistral Medium 3.5 (retiring 2027-04-30, for Mistral Large 4) changed nothing, and both stayed picks. `update/extract_deprecations.py` now also reads Mistral's "Deprecated & retired models" table (an HTML page, matched to the catalog by display name as well as API id), xAI's migration guides (found through its docs index, each a dated "Model being retired" table) and the "Deprecated" mark on its models page, and DeepSeek's change log (a clause saying a backticked model name will be or has been discontinued, retired or deprecated). A notice may now come with no shutdown day. `update/supersede.py` retires a deprecated model with no successor in the catalog the day the notice is read, where it used to keep recommending it until the shutdown; the `catalog-deprecation` issue now names the replacement the maker gave and closes once the catalog carries it. A model its maker's price page stopped listing (`missing_mapped_models`) retires even with no successor, provided the page still lists another of the maker's live models. Z.ai, Moonshot, Meta and Cursor publish no notices, and Groq's covers only the models it hosts. The catalog refresh also built `docs/catalog.json` before pruning `update/launch-tables.json`, so a retired model's launch table stayed and failed the refresh PR's own check (Codestral has one); it now prunes after the build.
- **A model's retirement no longer turns the test suite red, and the website is past two security advisories.** Ten models retired on 2026-12-01 and 12-03 (Fable 5.1, Haiku 4.5, GPT-6.1 Sol among them) while tests and web specs still named them, and the web hides a model on its `retires_on` day, so `main` failed and no PR merged from 2026-11-30, refreshes included. The Python tests and Playwright specs that named models now read the ones the catalog and the page still carry, so the next retirement cannot break them. `npm audit` flagged Next.js 15.5.28 and ws 8.21.0; the website now runs Next.js 15.5.29 and ws 8.23.1, and nothing else in the lockfile moved.
- **A price that crosses a cost tier moves the model, and the catalog refresh merges again.** The hourly catalog refresh had not merged since 2026-11-30. Google raised Gemini 4 Argon and Carbon from $10 to $20 output on 2026-12-01 (announced, and read on the day), which puts both in the High cost tier, but the refresh only rewrote the price and left each model in its Medium `<tier cost>` block, so `tests/test_doc_schema.py` refused every refresh; GPT-5.6 Sol ($30 output) did the same in High. `update/merge_catalog.py` now moves a model whose price crossed a boundary into the block it fits, and `update/automation_integrity.py` admits a move into exactly the block `build_catalog.cost_tier_for_output_price` gives for the new price, nothing else. Two committed-data tests pinned what that day changed: the Google snapshot test required no missing models, though Google dropped Gemini 2.5 Flash after its 2026-12-01 shutdown and the catalog had already retired it (a missing model must now be a retired one), and the Argon price test required the announced schedule, which became the price itself on December 1 (it now holds before, on and after that day).
- **A maker's deprecation notice takes a model out of recommendations the day it is read.** Until now a model left the catalog only when a successor beat it on benchmarks, so Google's deprecation of Gemini 4 Argon (shut down 2026-12-15, calls routed to Gemini 4 Carbon) changed nothing: Carbon, unmeasured by Artificial Analysis, could not clear Argon's measured AA Index, and Argon stayed a pick eight days from shutdown. `update/extract_deprecations.py` now reads Google's, OpenAI's and Anthropic's deprecations pages into each maker's price snapshot (no model call), and `update/supersede.py` acts on them: the maker's named replacement supersedes the model at once when the catalog carries it, the model carries a new `shutdown-on` tag, and it retires on its shutdown day or 14 days after it was superseded, whichever comes first. A deprecated model is never anyone's successor. When the catalog lacks the replacement, the model stays a candidate until the shutdown day and the run opens a `catalog-deprecation` issue; a page the reader cannot parse keeps the committed list and opens a `catalog-reader-failure` issue. `docs/catalog.json` gains `shutdown_on` on every model; /models explains a deprecation in the superseded card and shows "Shuts down <day>" under a deprecated model with no replacement. A model's leave day now also starts the hourly refresh, so it retires that day even when no page changed.
- **The default-effort reader follows xAI's new wording and closes its own issues.** xAI stopped stating one default for every Grok model and now states one per model (`"high"` on Grok 4.7, 4.6 and 4.5, `"low"` on Grok 4.3). `update/extract_default_efforts.py` refused the page from 2026-11-27, holding the sentence to the table as it should, and now reads the per-model sentence against the same table. A GitHub rate limit on Codex's release lookup is now a blip like a timeout (the workflow's token also lifts GitHub's anonymous limit, sent to api.github.com only), and a model a vendor stops naming files a review only while it is a current catalog model, since one the catalog retired or superseded is expected to leave a vendor's docs. Each run now also closes the review issues it settles: "could not read <vendor>" once that vendor reads cleanly, and "no longer states a default for <model>" once the default is stated again or the model left the catalog. The four open since 2026-11-19 (#1608, #1609, #1643, #1676) close on the first run.
- **New recommender engines are tested automatically, within a budget.** The daily `engine-candidates.yml` run now tests every engine the deployed service runs that has no eval record yet, through that service (`scripts/eval_recommend_engines.py --auto`): the cheapest estimated battery first, at most $10 a run and $25 a calendar month (the month's spend is read back from the eval records), and an engine whose first probe fails (not deployed yet, an outage) earns no record and is tried again the next day. The engine rules then run on the new records, so an engine that passes reaches the menu the same day. `docs/engine-eval.json` and its copy beside the registry are refresh data: `update/engine_rules.py check_evals` admits a new record of typed figures, measured through the service, for an engine that had none, and nothing else; a re-test of an engine that has a record still needs review. The tracking issue lists only engines the eval could not test (over the budget, not answering).
- **Every engine's eval measures one recommendation through the service.** The engine menu's "¢ each" mixed figures from the hosted service (a ladder call plus two classification votes) with figures from the package (the ladder call alone), so Haiku 5.5 looked three times dearer than its peers. All ten engines that carried an older or package figure were re-tested through the service (about $21.76). All passed, nine with 12 of 12 and Gemini 4 Carbon with 11 of 12. A recommendation now costs 0.28¢ on GPT-6 Luna, 0.46¢ on Haiku 5.5, 3.0¢ on GPT-6.1 Terra, 5.9¢ on GPT-6.2 Sol, 6.2¢ on Gemini 3.5 Flash-Lite, 12¢ on Sonnet 5.5, 16¢ on Gemini 3.8 Flash, 26¢ on Opus 5.5 and 32 to 41¢ on the Gemini 4 models. On those figures the rules opened GPT-6.2 Sol to the invite list, made Gemini 3.8 Flash operator-only, and made Gemini 3.5 Flash-Lite the fallback chain's Google link and the Google visitor default. GPT-6 Luna stays the default.
- **An alarm when the recommender keeps answering from its backup engines.** When the engine a caller asked for fails, the next engine in the fallback chain answers, so the caller never sees the failure and nothing else showed it. `scripts/check_engine_fallbacks.py` reads the last week of answered operator calls from `audit_log` (the daily soak's included, so a quiet week still has a sample), compares the engine asked for (`cache_stats.requested_engine`) with the one that answered (`cache_stats.engine`), and fails when at least 3 answers and 25% of them came from a backup, or when one requested engine was asked at least 3 times and half its answers came from a backup (a broken menu engine the default's traffic would hide). The daily `cron-health.yml` runs it and opens, comments on or closes its own tracking issue. It prints engine hints and counts only.
- **The /recommend engine menu opens inside the screen on a phone.** It hung from the picker's left edge, and the picker sits right of the composer's other controls, so on a 375-pixel phone the menu ran 57 pixels past the right edge and cut off its prices. It now measures where it lands and moves left just enough to keep a 16-pixel gutter on both sides.
- **The engine registry merges its own changes, and moves in the same PR as the model it follows.** `service/app/engines.json` is now refresh data like the catalog: `update/engine_rules.py` holds the engine rules (candidates, stale engines, promotion) and the check the refresh boundary runs on a registry change (`update/automation_integrity.py`, `scripts/security_catalog.py`). It admits a change with no review when every difference is one the rules make, along any run of days: an added engine is exactly its provider's template for a catalog model, with a dated note in a fixed form; an engine leaves only when its model does; a kept engine changes nothing but its menu; a changed menu, default or visitor default is one the engine eval allows now; and a changed fallback chain is the one the defaults give. Anything else, a changed reasoning dial or output cap for one, still needs review and a baseline admission. The daily `engine-candidates.yml` run now applies the rules and opens a PR the validated refresh merger squash-merges once CI is green, and the catalog and benchmark refreshes apply them in their own PRs, so a refresh that supersedes or retires a menu engine no longer fails `service/tests/test_engines.py` waiting for someone to edit the registry. A leaving engine that nothing evaluated can replace now stays, off the menu, until it leaves, where the run used to stop. The tracking issue lists only what the rules cannot do: engines awaiting the paid eval, choices no engine is eligible for, and a run the check refused.

## [0.2.120] — 2026-11-29

- **A pick's rating letters move with its effort, as its AA Index and price do.** The derived letters (coding, planning, agentic, long-context, knowledge) changed with effort only where Artificial Analysis had run the model at that effort, so a model with a day-one estimate, or one run at an effort AA skipped, showed its top-effort letters at every level: /recommend's coding/high Balanced pick, Gemini 4 Carbon at Low, read S S S A S S B beside an AA Index read at Low. `update/derive_ratings.py` now letters every live model at each effort below its headline one, by the rule /recommend reads its AA Index there (`scoring.ladder_aa`): AA's run at that effort, else between two runs a figure read between them, else the nearest run moved by the median shift across the models AA ran at both; an estimated model stands on its estimate (a later version on its predecessor's runs moved to it). `docs/effort-ratings.json` grows from 17 models to 28, Carbon at Low now reads S A A A A, and the pick cards draw a letter AA did not measure at that effort dashed (estimated). Multimodal and speed stay the model's headline letters.
- **The checkout sync keeps every roadmap you read current, not only the ones on `main`.** The 15-minute `--sync-checkouts` (and the end of each daily run) fast-forwarded a checkout only when it sat on its default branch. It skipped every detached tree and every checkout an agent had left on a merged step branch, so a step's `Complete` mark merged on GitHub while the roadmap the operator opened still said "Not started". On 2026-11-29 that was a dev tree kept detached at `origin/main` and five of twelve projects parked on step branches. The sync now also moves a detached tree to `origin/<default>` when its HEAD is already in origin's history, and returns a checkout from a step branch to the default branch once the branch is gone from origin and a merged PR's head (read with `gh`) is exactly its tip, detached when another tree holds that branch. Both require no uncommitted edits to tracked files (regenerated `planning/` kit files excepted), and it never deletes a branch. A `roadmodel-pinned` file in a checkout's git dir opts it out. `--follow-checkout DIR` adds linked worktrees that are not projects of their own (`~/.config/roadmodel/checkouts.txt`), which the sync keeps current without the daily run exporting a kit into them.
- **Robust, vintage-controlled `0–100%` `Score` with narrowing `±σ` ribbon and explicit quartile colour key.** The `/models` catalog, charts, hover cards, and `/recommend` pick cards now compute **Score** on a `0–100%` cost-adjusted market-percentile scale (`50%` = on today's market line, `75%+` green = top quartile, `26–74%` neutral = near the line, `≤25%` muted = bottom quartile, explicitly keyed above the table as independent of the green frontier ring beside `AA Index`). Under the hood, `fitScoreModel` replaces pooled 1D OLS with a Huber-robust, vintage-controlled regression (`AA ~ log₁₀(effort-adjusted price) + release age`, anchored at the current generation) and a price-varying heteroskedastic `±σ(p)` spread with a `3`-point benchmark noise floor — removing Simpson's Paradox vintage inflation on the slope, drawing the narrowing `±σ` ribbon on both the frontier chart and per-tier charts, surfacing a **Highest-Score effort** callout in hover cards when a lower effort (such as `Opus 5.5 · Extra high`) scores materially higher than headline `Max`, and showing every step of the Score formula explicitly in hover cards (`AA − expected = gap`, `z = gap ÷ local σ`, and `Score = Student-t₅ CDF(z)`).
- **`/roadmap-step --worktree` brings a detached primary tree up to date, and says when it cannot.** Stage 5 fast-forwarded the primary checkout only when it sat cleanly on `main`, and otherwise left it alone without a word. A project that keeps its primary tree detached at `origin/main` on purpose, with every step in a worktree of its own, therefore merged step after step while the roadmap the operator reads in that tree still said "Not started". Stage 5 now also moves a primary tree detached at a commit `origin/main` contains (`git checkout --quiet --detach origin/main`), still only when it has no uncommitted edits to tracked files; untracked files no longer count, since git refuses rather than overwrite one. Stage 6 confirms the primary tree's roadmap shows the step's mark, and when Stage 5 had to leave the tree alone (on another branch, with uncommitted edits), the final response says so before the completion line. The phase and project roadmap templates carry the same rule.
- **The recommender engine registry keeps up with the catalog.** `scripts/engine_candidates.py` compares `service/app/engines.json` with the catalog, with no model call and no key: a current model that OpenAI, Google or Anthropic serves on its own API, either low or medium cost or the successor of a model an engine bills as, is a candidate, and `--write` adds it off the menu (it is offered only once `scripts/eval_recommend_engines.py` passes it). An engine whose model leaves the catalog is removed, and wherever the default, the fallback chain or a visitor default names it, that provider's cheapest evaluated current engine takes its place first. A daily workflow (`engine-candidates.yml`) opens one tracking issue when the registry falls behind and closes it once it catches up. The first run added GPT-6.1 Terra, GPT-6.2 Sol, Gemini 3.5 Flash-Lite, Gemini 4 Hydrogen, Argon and Carbon, and Haiku 5.5 (all unevaluated, off the menu), and removed Haiku 4.5, GPT-5.6 Luna, GPT-5.6 Terra and GPT-6.1 Sol before their catalog leave dates (2026-12-01 and 12-03), which would have failed every catalog refresh. Sonnet 5.5 replaces Haiku 4.5 as the fallback chain's Anthropic link and the Anthropic visitor default.
- **New engines are evaluated by the registry's own settings, under a dollar cap.** `scripts/eval_recommend_engines.py --registry-candidates` runs the 12-probe battery on every registry engine with no eval record yet, at exactly the provider id, reasoning dial, ladder output cap and temperature the service runs it with, and `--max-usd` stops starting probes once the run's measured cost reaches the cap (an engine the cap stops mid-battery earns no record). All seven candidates passed: GPT-6.1 Terra, GPT-6.2 Sol, Gemini 3.5 Flash-Lite, Gemini 4 Hydrogen, Argon and Carbon 12 of 12 each, and Haiku 5.5 11 of 12. They stay off the operator's menu; a visitor paying with their own key may now choose them.
- **The engine menu, default, fallback chain and visitor defaults are set by rule.** `scripts/engine_candidates.py` now also promotes: an evaluated engine whose model is current goes on the /recommend menu, open to the invite list at up to $0.025 a call and to the operator above that, and anything else comes off it (a superseded engine included); the default is the cheapest invited engine that passed every probe; each provider's visitor default is its cheapest evaluated engine; and the fallback chain is the default followed by the other providers' visitor defaults, the more reliable first. Costs are compared per engine call, since the service meters a ladder call plus two classification votes. An incumbent keeps its place unless another engine is more than 25% cheaper. The first pass opened GPT-6.1 Terra, Gemini 3.5 Flash-Lite and Haiku 5.5 to the invite list and GPT-6.2 Sol and Gemini 4 Hydrogen, Argon and Carbon to the operator, and made Haiku 5.5 the fallback chain's Anthropic link and the Anthropic visitor default in place of Sonnet 5.5. The daily workflow's issue now also lists pending promotions.

## [0.2.119] — 2026-11-25

- **The catalog page shows single models only; Platform details is gone.** The section below the Models table listed Antigravity's Orchestrator presets and Claude Code with Ultracode, which run several models together and so are not measured the way a model at one effort is. The page no longer lists them, and the table and charts no longer have a path for such rows. A /recommend pick with Ultracode on is drawn as its model at its effort again, as before `#1611`.
- **The package carries no agent configurations.** `docs/agent-configurations.json` and `roadmodel.agent_configurations` are gone, and with them the scorer's path for ranking a configuration, the hosted service's handling of one, the ladder table's Score, Task grade and Ultracode rows and its `Fixed` level, and `/roadmap-step`'s note on Orchestrator presets. None of it ever ranked anything: every entry carried no evidence. The ladder, the service and `/roadmap-step` work with single models at one effort, as the website does.
- **Score hover cards lead with Actual minus Expected and show the market-line math.** `ScoreBreakdownCard` now opens with `AA Intelligence Index − Expected at price = Score`, explains the effort-adjusted blended price cleanly, and shows how the market line reaches the expected index from the measured catalog's price range, geometric midpoint, doubling and 10× price slopes, and `log₁₀` step.
- **/recommend is rebuilt around the ladder a roadmap's Settings print.** Each of the three picks (Cost, Balanced, Quality) is now ranked three deep, with a Runner-up and a Backup from other makers, and every option names the platform to run it on, the level to set there, its AA Intelligence Index at that level and its price there. `scoring.ranked_columns` is the one ranking both surfaces read: `settings_ladder` calls it with every pool at headroom on the coding-agent surfaces, and the hosted service calls it with the pools as they stand on every platform the caller reaches (`service/app/ranks.py`; until this release is the service's floor it reads the same ranks from the same package functions). The page also says what the task was read as ("Coding · High complexity"), and Quick pick shows the same view.
- **A rank is a model the operator can run.** With the Pick's maker off the table the ladder read the whole catalog, as it does for a caller who funds nothing, so a Claude Max holder could be ranked GPT-6.2 Sol on Codex. For an operator who funds something, such a rank is now the Pick stepped down a level, as the ladder already did when the catalog held no other maker.
- **"Where the picks sit" is drawn over the frontier the picks were read from.** The chart used to draw its own frontier over every effort Artificial Analysis measured, while the recommender reads its picks over the efforts a task may run, with an estimate counted a margin below the figure it prints; a pick could read "on your frontier" and sit off the drawn line. `scoring.ladder_points` now returns every setting the ladder weighed (its AA Index, the margin an estimate is ranked below it, its price and whether it meets the task's bar), the service sends them with the answer, and the page plots each where the recommender counts it. The chart is full width, marks each pick with a letter, and draws a setting below the task's bar hollow, so Cost reads as the cheapest filled point on the line. Its key names the blue line: the selected pick's model at each effort. Each point of that line is named while its pick is selected ("Opus 5.5 · Low"), beside the frontier's names, which stay where they are.
- **Every point on a frontier chart is named, and off the frontier only the selected pick's line is.** The frontier charts on /recommend and in the catalog left a frontier point unnamed wherever its name had no room against it (`placeLabels` drops a crowded label), and /recommend named each frontier model only once. `placeEveryLabel` (web/components/chart-kit.tsx) places a name for every frontier point: against the point where a spot is clear, else a little off it, joined by a thin line, never over another name, a frontier point or a pick. /recommend names each point with its effort ("GPT-6 Luna · High"), since a model sits on the frontier at more than one. In a box too narrow for the names (a phone) the chart keeps the width they need and pans sideways inside the box, with its index axis held in place.
- **/recommend's pick cards carry no Thinking row,** as a roadmap's ladder carries none: thinking is on wherever a platform has that switch, and every AA Index and price is read with it on. An older saved answer that carried its level as `thinking` ("High") shows it as the level.
- **The Score reads one continuous market line.** The /models Score, its charts and its hover cards compare each model with a single whole-catalog fit, `AA Index = α + β · log₁₀(effort-adjusted blended price)`, in place of one intercept per cost tier, which made a model's Score jump by up to 14.7 points as its price crossed a tier boundary ($10, $15 or $25 list output). A cheaper model with an equal or higher AA Index now always scores at least as high.
- **Every catalog model has a measured or inherited token use at each effort.** `update/measure_effort_tokens.py` measures models that carry a day-one AA Index estimate and every Codex model the catalog lists, and `docs/effort-tokens.json` now covers Fable 5.2, GPT-6.1 Terra, GPT-6.2 Astra, GPT-6.2 Sol and Gemini 4 Carbon, Hydrogen and Neon (GLM-5.2's max is derived from its measured levels). A model added before its first measurement draws its same-series predecessor's multipliers, in the scorer and on the website alike, so no catalog model falls back to the uniform table. The measurement runs every two hours and costs nothing when no model is missing.
- **Roadmap ladders rank coding-agent platforms.** `settings_ladder` ranks the platforms a user-context names under `platforms.roadmap`, else the subscription-funded coding agents (Claude Code, Codex, Cursor, Antigravity); `rank()`, `score_candidates` and API-key access stay unrestricted for automated tasks. Between a model's maker's own surface and a third-party host, the maker's surface wins a tie. Gemini 4 Carbon is listed on Antigravity.

## [0.2.118] — 2026-11-19

- **`/roadmap-step --worktree` for parallel roadmap steps (`#1614`):** isolated per-conversation linked worktree execution (`--worktree` / `--worktree=PATH`), remote `origin/main` Execution Order prerequisite gating, parallel-safe Stage 3/4 rebase preserving sibling `Complete` marks and `--squash` merge omitting `--delete-branch` inside linked worktrees, Stage 5 single-worktree cleanup, aligned phase/project roadmap templates, and updated planning workflow docs.
- **Agent configurations and Antigravity model coverage (`#1604`, `#1611`, `#1613`):** added paid-plan `Gemini 4 Hydrogen` and `Gemini 4 Neon` to Antigravity; added Antigravity Orchestrator (`Neon`, `Carbon`, `Argon`) and Claude Code `Ultracode` configuration records, evidence-gated ranking/ladder settings, and grouped Platform details below the `/models` table.
- **Tiered model curation, upper-estimate supersession, and Z.AI direct sync (`#1592`, `#1600`):** shortened the superseded grace window to 14 days (`RETIRE_AFTER_DAYS = 14`); added same-series supersession with an optimistic upper-estimate bar (`index + band/2`) for unmeasured incumbents and immediate retirement for superseded SKUs absent from their maker's pricing snapshot or two or more versions behind (retiring `gpt-5.6-sol`, `gpt-6-sol`, `gpt-5.1-codex`, `gpt-5.1-codex-max`, `gemini-2.5-flash`, `glm-4.6`, `glm-4.5-air`); added Z.AI `### Latest Models` extraction (`GLM-5.3`, `GLM-5.3-Flash`) and daily `zai-api` sync (`glm-5.2` superseded by `glm-5.3`).
- **`/models` interactive cards, effort-adjusted pricing, and small-screen polish (`#1592`, `#1595`, `#1596`, `#1600`):** added a dedicated sortable `EFFORT` column and portaled rating/effort/benchmark hover cards; switched `/models` Score, frontier, and charts to effort-adjusted blended pricing (`headlinePrice`); added interactive hover-persistent `HoverCard` popups with `100dvh` viewport clamping, a sticky touch-only `×` close button, and portaled `GlossaryTerm` tooltips.

## [0.2.117] — 2026-11-18

- **Every unmeasured catalog model now gets a day-1 AA Index estimate, Score, quality band, and grounded rating letters — eliminating the "Not measured" group and `BBBBBBB` placeholders.**
  - **Six-rung estimation waterfall (`roadmodel.estimate`, `docs/index-estimates.json`):** Models whose own launch table has only one measured anchor over 3+ benchmarks now estimate via single-anchor pairwise scaling (`pairwise`, `±4.5`); thin tables also check all 5 index components (`hle`, `terminalbench_v4_0`, `scicode`, `terminalbench_v2_1`, `gpqa`), chain through already-estimated launch-table peers (`chained`, `±5.0`), fall back to their measured series predecessor (`predecessor`, `±5.0`), or fall back to measured catalog peers at the same price tier and role (`prior`, `±6.0`). When benchmark evidence does not cover `multimodal` or `speed`, `estimate_all` derives conservative fallback `letters` from peer/predecessor distributions and `update/derive_ratings.py` applies them.
  - **GPT-6.2 Astra & GPT-6.2 Sol launch tables and `/models` coverage:** Added the official OpenAI System Card comparison tables from `deploymentsafety.openai.com` for `gpt-6.2-astra` (`≈55.0`) and `gpt-6.2-sol` (`≈53.8`), which supersedes `gpt-6.1-sol` (removed from the `/recommend` operator menu). Gemini 4 Neon (`≈56.9`), Gemini 4 Hydrogen (`≈53.6`), GPT-5.1 Codex Max (`≈26.1`), Composer 2.5 (`≈33.0`), and Codestral (`≈19.0`) all carry `≈` AA Index estimates, `≈` Scores, quality bands, and differentiated rating letters; the `/models` page computes Scores for both `estimated` and `inherited` entries (while keeping fitted market lines restricted to AA-measured models).
  - **Inline launch-table estimation during catalog refreshes:** `update-models.yml` now collects launch tables and rebuilds `docs/index-estimates.json` before `update/derive_ratings.py` runs (and prunes retired tables with `--prune-only`), so newly added models ship with day-1 estimates and letters from their first commit.
- **A model replaced by its maker's newer version now leaves the catalog without waiting for a measurement.** Claude Fable 5.2 launched cheaper than Fable 5.1 on every surface, yet 5.1 stayed in the table with no leave date, for two reasons. First, the supersession rule needed an Artificial Analysis Intelligence Index for the newer model, and none can arrive while AA's measurements are frozen. A newer model AA has not measured now counts its estimate less half the estimate's band, the margin a pick ranks it by (`update/supersede.py`); the older model still needs a figure of its own, and once AA measures the newer one, the measurement decides. Fable 5.2 stands at 57.4 − 1.8 = 55.6 against 5.1's 53.4. Second, the catalog listed only the older model on Cursor and claude.ai, though both offer the newer, because nothing kept those two lists current. Cursor's list is now synced from Cursor's own Models & Pricing page (`update/extract_cursor_models.py`), and claude.ai's gains the Claude models Claude Code runs; both syncs only add, like the Codex, Claude Code and OpenRouter ones. Fable 5.1 is now tagged superseded by Fable 5.2 and Claude 4.5 Haiku by Haiku 5.5 (removing Haiku 4.5 from the `/recommend` operator engine menu while keeping it in the fallback chain and visitor default), and each leaves the catalog 30 days later. Cursor also gains Gemini 4 Carbon, Gemini 4 Hydrogen and Gemini 3.5 Flash Lite, which it already offers. The superseded card says when the successor's standing is an estimate.

## [0.2.116] — 2026-11-16

- **A new model's estimate is corrected for its own maker's record.** Every launch-table estimate took the same correction for vendor optimism (1.5 index points), as if every maker's launch benchmarks ran ahead of Artificial Analysis's later measurement by the same amount. They do not: over the 26 measured models whose launch tables place them, Google's ran 2.6 points ahead on average, DeepSeek's 6.4, Anthropic's 0.6, and OpenAI's 2.7 behind. Each maker's own record now corrects its models' index, Humanity's Last Exam and AA-LCR estimates, trusted in proportion to how much of it there is: a maker with n measured launches keeps n / (n + 3) of its own average, so one launch counts a quarter and three count half, and a maker with none takes the all-maker figure (`estimate.MAKER_OPTIMISM`, `estimate.optimism`). Leaving each model out, the index misses by 3.5 points root-mean-square against 3.8 with one correction for all, and trained only on earlier launches, 3.9 against 4.0; letters are exact 96 times in 122 instead of 94. SciCode shows no difference between makers and Terminal-Bench 4.0 none that predicts, so both keep one correction. The band narrows from ±4 to ±3.5, the measured error; the maker, the row count and the rows' spread did not predict a model's miss, so it stays one figure. A pick ranks an estimate half its band below it, now to a tenth of a point (1.8; 2.5 from later launches' tables). Today: GPT-6.1 Terra ≈44.3 → ≈46.7, Fable 5.2 ≈56.8 → ≈57.4, Gemini 4 Carbon ≈54.3 → ≈53.6; no letter changes.

## [0.2.115] — 2026-11-16

- **A new model's rating letters come from its launch benchmarks, S included.** A model Artificial Analysis has not measured kept a placeholder letter in each of the five derived categories (Gemini 4 Carbon showed B everywhere), capped at A. `update/derive_ratings.py` now letters it on roadmodel's estimate of each category's evidence, by the same rules and among the same measured models: the AA Index estimate for planning and, from its own launch table, Humanity's Last Exam, AA-LCR, SciCode and Terminal-Bench 4.0, each placed through the measured models the vendor compares it with (`estimate.figures`, written to `docs/index-estimates.json`). Tested by hiding the figures of the 35 measured models with a launch table, the estimated letter is exact 94 times in 122 and never more than one letter off in 120, where a placeholder B is exact 21 times; 22 of the 29 true S models are estimated S, and an estimated S is truly S 22 times in 29 (the rest are A). So there is no cap: an A ceiling would have shown every one of those 22 as A. Each estimate is placed alone, so no measured model's letter moves. Fable 5.2 and Gemini 4 Carbon now read S in all five; a category the launch table does not place keeps its letter, capped at A, as before. On /models the letters stay dashed (estimated) and say they come from the launch benchmarks.

- **New models' launch tables are collected automatically, within a dollar budget.** `update-launch-tables.yml` runs hourly: for each catalog model Artificial Analysis has not measured and its own table does not yet place, newest first, Opus reads the vendor's launch materials (web search with Artificial Analysis blocked, web fetch limited to vendor domains) and transcribes the comparison table, which is kept only once `update/launch_data.py` accepts it as typed data. The estimates and letters are rebuilt, and the PR merges through the validated refresh lane with no human step. Spend is capped from the API's own usage figures, recorded as each model's `spent_usd`: at most 3 tries a week apart and $4 a model, and no try starts once the last week's tries cost $10. Each try is one turn of at most 5 searches and 6 fetches. A run waits while a launch-table PR is still open, so no model is paid for twice, and a retry that finds nothing keeps the table it had. `/run-now launch-tables` runs it on demand.

- **The recommender ranks a new model on its estimated index once it runs this release.** The /models score card now says so, with the margin it is ranked below the estimate.

- **Later launches can place a model its own launch table cannot.** Gemini 4 Hydrogen's launch table compares it with one model Artificial Analysis has measured, too few to place it, so it showed no estimate. When a model's own table is too thin, `roadmodel.estimate` now reads the launch tables of models released after it that list it as a competitor: their other measured columns place it the same way, and the table's own model never does, since its column is its vendor's own figures. Tested on the 17 measured models later tables list, leaving each one's own figure out, it lands within 3.9 points on a typical model; on the 8 whose own table could not place them, within 4.3, and 5 of the 8 within 5 points. So it stands in only where a model's own table cannot, with a ±5 band, and the scorer ranks such an estimate 2.5 points below it instead of 2 (half the band, `scoring.estimate_penalty`). /models names the launches whose tables placed it. Averaging it with a model's own estimate did not help, so a model its own table places is unchanged. No committed table lists Hydrogen yet, so today's estimates are unchanged.

- **An estimated AA Index names its effort on /models.** Gemini 4 Carbon read ≈54 with no effort beside it, while every measured model names the effort Artificial Analysis ran it at. An estimate now names the top effort its dials offer, the setting its vendor's launch table reports and the one the recommender places it at: Carbon ≈54 High, Fable 5.2 ≈57 Max, GPT-6.1 Terra ≈44 Max. `docs/index-estimates.json` records it as `effort`, and `scoring.top_level` is public.

- **Picks rank a new model on its estimated AA Index.** Until Artificial Analysis measures a model, /recommend, `roadmodel score` and the roadmap Settings ladders ranked it on its previous version's figures, and could not pick a new series at all. The scorer now ranks it on roadmodel's estimate from its launch table (`scoring.with_estimates`, reading `docs/index-estimates.json`), 2 index points below the estimate for its uncertainty: a new model takes a pick only by clearing a measured one by more than that, and loses a near tie. A later version keeps its previous version's other benchmark figures, with its index moved to the estimate at every effort; a new series gets the index alone, at the top effort its effort dials offer and below that by the measured models' median shift between efforts. Ladder tables and the engine's ladder table print the estimate itself, marked ≈, and `/v1/score`'s rationale says the index is roadmodel's estimate. Every statistic read over the measured models (composites, evidence scales, the market line, effort shifts) is unchanged. On today's catalog, hard multimodal work at the quality rung moves from Fable 5.1 to Fable 5.2; Gemini 4 Carbon (≈54) does not clear Sonnet 5.5 (56) at its price. The package bundles the estimates, and the hosted recommender reads main's copy with the rest of its data files.

- **/models estimates a new model's AA Index on launch day.** A model Artificial Analysis has not measured showed its previous version's index with no Score, and a new series (Gemini 4 Carbon) sat under "Not measured". `roadmodel.estimate` now places a new model from its own launch table: the vendor compares it with models Artificial Analysis has already measured, on the same benchmarks run the same way, and each benchmark row maps its scores onto the index through those models. Tested on the launch tables of 27 measured models, leaving each model's own figure out, the estimate lands within 2.6 points on a typical model and within 5 on 23 of them; copying the previous version missed by 10.8 on average. The page shows the estimate ≈ with its ±4 band and the models it rests on, reads a Score from it against the price line of Artificial Analysis's own figures, and files the model under its quality band. Artificial Analysis's figure replaces the estimate once published. The launch tables live in `update/launch-tables.json`; `update/build_index_estimates.py` writes `docs/index-estimates.json`. Fable 5.2 reads ≈57, Gemini 4 Carbon ≈54 and GPT-6.1 Terra ≈44; Gemini 4 Hydrogen's table compares it with one measured model only, so it waits. Recommendations still rank unmeasured models as before.

## [0.2.114] — 2026-11-12

- **A pick named with its maker in front resolves to its model.** Engines often write "Claude Fable 5.1" or "OpenAI GPT-6 Sol", while the catalog names the model "Fable 5.1" or "GPT-6 Sol", so the pick matched nothing: it lost its cost table, its pricing tier and the cross-provider backup check. A leading Anthropic, Claude, OpenAI, Google or xAI is now dropped after an exact miss, everywhere a model is looked up (#623).
- **`roadmodel recommend --legacy` no longer crashes.** It read a MAX MODE line that output contract v2 leaves out for Claude Code and Codex picks, and stopped with `KeyError: 'max_mode'`. The block now prints the lines the pick carries, in the v0.1.x order, plus EFFORT, where v2 puts the level (#625).
- **Fable 5.2 runs on Claude Code, with thinking always on.** The bundled catalog lists it among Claude Code's models, read from Claude Code's own docs, and marks it `always-thinks`, so no THINKING line or Thinking toggle is offered for it.

## [0.2.113] — 2026-11-11

- **A new version is picked before Artificial Analysis measures it.** /recommend and `roadmodel score` pick only from the frontier of models with an AA Intelligence Index, and since a recommendation names the latest version of a series, the older version also drops out wherever the newer one runs. So Fable 5.2 and GPT-6.1 Terra, which AA has not measured yet, took their whole series off the picks. A catalog model AA has not measured that is a later version of one it has now stands on that version's rows (`scoring.inherit_unmeasured`) until AA measures it, the same way it already starts on that version's rating letters. Its AA Index reads ≈ in ladder tables and the engine's ladder table, and `/v1/score`'s rationale names the version measured. A new series (Gemini 4 Carbon) has no previous version and waits. The copies count only for their own model: composites, evidence scales, the market line and effort shifts are still read over the models AA measured.

## [0.2.112] — 2026-11-11

- **A review draft no refresh still needs now closes itself.** The rolling `chore/catalog-review` draft was rebuilt only by runs that held something, so after a run that passed the gate whole it stayed open asking for a review of data already superseded. `update/split_identity.py` now leaves an empty `update/.last-held.md` when nothing is held, and `scripts/open-review-pr.sh` closes the open draft then; with no report at all (the split did not run) the draft stays.
- **New and retired models reach roadmodel by rule, with no review.** The refresh gate refused any new model, retirement, access-list entry or provider snapshot, so each waited for a person: Gemini 4 Carbon and Fable 5.2 sat in the review PR, and October's retirements never landed. The gate now rebuilds a new `<model>` from the discovery lane's template (`update/lifecycle_rules.py`: an id and name in a narrow alphabet, prices, letters, a known jurisdiction, a fixed pricing note, prose written from data) and admits it, with lifecycle tags and access lists that name only catalogued ids, decline lines with a rule's reason, and provider snapshots, context windows and effort ratings as plain data. A pricing page alone no longer adds a model: a second source must name it, and Anthropic's "Claude Mythos N" row is declined as Fable N's other name. The price readers now map every carried model by name, so an added model keeps being priced from its provider's own page.
- **The OpenAI and z.ai price readers work again.** OpenAI reordered its pricing table's columns, so the reader, which read fixed positions, failed on the first row without a cache-write price; it now finds the columns by their header. z.ai delisted GLM-4.5-Air, and one missing curated model stopped every z.ai price; it is now reported in `missing_mapped_models` while the others are read.
- **Each provider's own sources start a catalog refresh, within the hour.** The refresh used to wait for Cursor to edit its pricing page, so a model Google priced on its own page went unseen. Now an hourly check compares every provider's price snapshot, the docs trackers' model lists, the Codex model list and Cursor's page with the last run; a provider change refreshes the catalog by rule, with no model call, and only a Cursor change on the daily run starts the curation pass. The trackers no longer file "docs introduced model" issues: the refresh picks the model up itself.
- **A catalog change merged to main reaches /recommend without a release.** The hosted recommender read the catalog bundled in the roadmodel it pinned, so a model added on main waited for a PyPI release and a service floor bump. The package now reads its data files from `ROADMODEL_DATA_DIR` when that directory holds them, and the service fills one with main's selector, tier-cost scale, `catalog.json`, benchmarks, context windows and effort tokens: on an instance's first authenticated request, then every 15 minutes. Each download is checked (JSON shape, size, and the selector and tier-cost scale must be the copies `catalog.json` records the hashes of), and the package uses the set only when its catalog's schema and output contract are ones it reads; otherwise every file comes from the bundle, so newer data never meets older code. A failed download keeps the last good set, or the bundled one, and never fails a request. The check runs once a request's token checks out (`app/auth.py`), so an unauthenticated request never starts a download; `ROADMODEL_LIVE_DATA=0` turns it off. It takes effect once the service runs a roadmodel release that has `ROADMODEL_DATA_DIR`.
- **Google's prices are read again, and a broken price reader now says so.** Google's pricing page dropped its HTML tables on 2026-11-10, so the reader found no prices, kept the old snapshot and let the refresh finish green; Gemini 4 Carbon and Gemini 3.6 Flash went undiscovered. The reader now parses the Markdown copy Google publishes, and each provider's reader that fails opens one issue (closed on the first run it works again) instead of a buried warning.
- **Every default effort now comes from its vendor, with nothing written by hand.** `docs/catalog.json` (schema 5) gives each access method a `default_effort_by_model`, read from the vendor's own docs or catalog, and a vendor's change lands with the next refresh and no human step. A default can differ by surface for one model, so each surface reads its own source: Sonnet 5.5 starts at `medium` in Claude Code and `high` on the API. A new daily job, `update-default-efforts.yml`, covers the Anthropic and OpenAI APIs, Codex, xAI, Groq and z.ai; the existing trackers cover Claude Code, Gemini and DeepSeek. A vendor that publishes no default has no entry. The selector no longer states any default, and check G now refuses one written there.
- **The Gemini tracker runs again.** Google moved its thinking docs to client-side rendering on 2026-11-02, which left the page with no table to parse, and the daily refresh had failed since. It now reads the Markdown copy Google publishes at the same address.
- **Claude Code's defaults are read correctly again.** When the docs began listing two defaults in one sentence, the parser gave Opus 5.5 and Sonnet 5.5 the `xhigh` that belongs to Opus 4.7, and refresh PRs stalled from 2026-10-30. Anthropic never changed them. The sentence is now checked against the page's level table, and a mismatch stops the run.

## [0.2.111] — 2026-11-01

- **`roadmodel` prints UTF-8 on Windows.** An agent's shell reads a command's output through a pipe, and on Windows Python encodes a pipe in the ANSI code page (cp1252), which has neither the ladder's `≈` nor the non-breaking hyphen its Runner-up row is labelled with. So `roadmodel ladder` run by an agent there ended in a UnicodeEncodeError, and with it `/roadmodel-recommend`'s fallback for an agent without the `roadmap_settings` MCP tool. The CLI now writes UTF-8 to stdout and stderr whatever the pipe defaults to. The MCP tools, which always spoke UTF-8, are unchanged.

## [0.2.110] — 2026-11-01

- **`/roadmodel-recommend`: a model for any prompt, before you start it.** A roadmap step carries its own Settings; other work had none. Open a new chat, put `/roadmodel-recommend` on the first line and the prompt on the lines below it. The agent classifies the prompt the way a roadmap classifies a step (PRIMARY category, complexity, novel or not) and takes the ladder a step with that classification would carry from `roadmodel ladder` or the `roadmap_settings` MCP tool, computed in code with no model call. It replies with:
  - the best fit on the prompt's merits;
  - the Cost / Balanced / Quality table;
  - why: the classification, and what the other columns trade;
  - the options that run in the agent you are in, and how to switch to them. In Claude Code that is the `/model` picker, with what the switch saves: in the terminal `s` keeps it to the session while Enter, `/model <alias>` and `/effort <level>` save your defaults, and in VS Code a level other than Max is saved as that model's default;
  - the prompt again, in a block to copy.

  It starts nothing. Reply `go` to run the prompt in that chat, or paste it into a new chat on the settings you chose. `/roadmodel-upgrade` installs it for every agent it finds, like the other five commands: `$roadmodel-recommend` (or `/prompts:roadmodel-recommend`) in Codex, and `/roadmodel-recommend` in Claude Code, Antigravity, OpenCode and VS Code's chat.
- Antigravity's copy of each command no longer gives `/<command> 1` as the example of its arguments, which fit only `/roadmap-phase`.

## [0.2.109] — 2026-11-01

- **Windows schedules no longer open a window.** Both Task Scheduler tasks (the 15-minute checkout sync and the daily update) started console `python.exe` in the logged-on session, so Windows opened a console window every run. It took focus and knocked full-screen games out to the desktop every 15 minutes. The tasks now start `pythonw.exe`, which opens no window. The updater then reruns itself under `python.exe` with `CREATE_NO_WINDOW`: a console with no window, which every git, gh, claude and pip child shares, so none of them opens one either. The task still runs as the logged-on user, so git keeps reaching Windows Credential Manager, and its Last Run Result is still the run's own exit code. (Launching through `conhost.exe --headless` was rejected because, tested on the PC, it reports 0 when the run exits 7.) macOS launchd and Linux cron are unchanged. A task installed by an earlier release keeps its window until you reinstall it: `--install-sync-schedule` and `--install-schedule HH:MM` (with the flags it was installed with).

## [0.2.108] — 2026-10-30

- **`roadmodel rerank` says what changed, not why.** The `> Settings updated` line under a re-ranked ladder gave the 0.2.97 reason whatever moved it ("each column's Runner-up and Backup now come from makers other than its Pick"), which would have written a false cause into every roadmap 0.2.107's measured prices re-rank. It now names each changed rank and what it was (`Quality Backup was GPT-6 Astra`; `Cost Pick was Sonnet 5.5 · High`) and the release that re-ranked it.

## [0.2.107] — 2026-10-30

- **A level's Price no longer scales what the model reads.** Price (and the frontier's price axis behind every pick) was the blended list price (3 input : 1 output tokens) times how many output tokens the model writes at that level. That scaled the input too, though an effort changes only what a model writes. Opus 5.5 at Max read **$67.58/1M**; holding the input fixed it is **$45.23/1M**. The same error had given terse models a discount on their input: GPT-6.1 Sol at Medium was $1.61 and is $2.50. Price is now `(3 × input + multiplier × output) / 4`, in roadmap ladders, `/recommend`'s picks and chart, and the Score breakdown. Picks change in some low- and medium-complexity classifications, where a terse model's discount had decided the rank.
- **No more `not measured` in a ladder's AA row.** A ladder can show a model at a level Artificial Analysis never measured (a lower rung steps one level down; a phase session's Quality runs at the top). That cell now reads an estimate from the model's measured levels, marked **≈** (`≈49.8`): between two measured levels it reads between them, beyond them the nearest one moves by the median shift across the models AA measured at both. Backtested against AA's own rows it is about 1.4 points off a level away, where a model's adjacent levels sit about 3 apart. Estimated prices are marked ≈ too, replacing the old `*`.
- **Every ladder level's token use is measured, and the noisy ones more often.** `update/measure_effort_tokens.py` now measures every level a model's lane can set, not only the levels AA measured, then reruns only the levels whose price is not yet known to within ±10% (90% interval), up to 12 samples per task. With 2 samples a task, one runaway answer had made Opus 5.5 at Max anywhere from $39 to $105. A level no lane can set is derived from the model's measured ones (`derived` in `docs/effort-tokens.json`), and its `ci90` records each level's precision. `scripts/measure-weekly.sh --install` runs it every Sunday on the operator's Mac (OpenRouter spend capped at $3 a run; the Claude Code and Codex lanes cost nothing) and lands the result as a PR.
- **A model stops at the levels its own API offers.** Antigravity documents no effort dial, so a phase session's Quality column ran Gemini 4 Argon at Max, a level Google does not offer (it tops out at High). Where a surface documents no dial, the ladder now uses the levels the model's own API takes (`settable` in `docs/effort-tokens.json`).
- **The Google price extractor reads a dated price.** Google prices Gemini 4 Argon at $2/$10 through November 30, 2026 and $4/$20 from December 1, both in one cell. The extractor now takes the price in effect on the day it runs and records the later one in its snapshot (`price_schedule`), so the daily catalog refresh moves Argon to $4/$20 on December 1 even if the page still quotes both. An installed roadmodel picks it up with the release after that.

## [0.2.106] — 2026-10-29

- **Roadmap Settings recommend on merit, and you pick the option.** A step's ladder (Cost / Balanced / Quality, each ranked Pick, Runner-up, Backup) is still chosen from the step's classification and your access alone, with every usage pool read at headroom. It no longer closes with a **Runs:** paragraph naming a column from your Budget priority, plus a rule for `tight` or `exhausted` pools. You read your own headroom and pick the option to run:
  - `/roadmap-step` runs whichever option you opened. It never chooses a column for you or reads the Usage-pool status table, and no longer overrides a top rung under `Consumption headroom: capped`. Its `> Ran` line records the option you ran, with no reason given.
  - Each step's Model rationale gives the classification and, on the step's merits alone, the option that fits it best. It never says which column runs, and never cites a pool's state, which subscription has slack, or the Budget priority. The Summary Table and the selection block show that best fit.
  - Phase roadmap settings work the same way. Their Quality column still runs at its deepest rung, because a phase roadmap fixes every step after it.
  - `roadmodel relayout` deletes the Runs paragraph beneath every ladder of a step not yet run or a phase not yet written; Complete and In progress steps keep theirs as the record. `/roadmap-refresh` does the same and rewrites rationales that cited the Runs column or a pool. `roadmodel rerank` names each column whose Pick changed.
  - `roadmodel ladder` and the `roadmap_settings` MCP tool no longer return `runs` or `rule`; `--budget` and `budget` are accepted and ignored.

## [0.2.105] — 2026-10-29

- **VS Code gets its commands as Copilot skills.** The updater wrote the five commands as VS Code prompt files (`<VS Code user dir>/prompts/<name>.prompt.md`). VS Code's Copilot sessions do not load prompt files, so VS Code began offering to convert them to skills. The conversion would have written copies no release updates, kept `${input:arguments}` that skills do not substitute, and left the prompt files for the next upgrade to rewrite. The updater now writes `~/.copilot/skills/<name>/SKILL.md` (under `$COPILOT_HOME` when set), which VS Code's Copilot and Local sessions and the Copilot CLI read:
  - the text typed after `/name` is the command's ARGUMENTS, defined at the top of each skill;
  - `argument-hint` shows the usage in the input box;
  - `disable-model-invocation: true` keeps each command manual.

  It removes its own prompt files, recognised by the header every version wrote, and leaves any other prompt file alone. A copy VS Code converted is replaced by the released one. Claude Code, Codex, Cursor, OpenCode and Antigravity are unchanged.

## [0.2.104] — 2026-10-29

- **`/roadmap-project` asks for your brief.** Run with no argument, it used the kit prompt's default brief, `README.md`, without saying so, which left the obvious question unanswered: how does it know what roadmap to write? It now settles the brief first. Files you name (Markdown, text, PDF or Word) and/or a description you type are the brief; with neither, it asks what the project is for, what done looks like, your hard constraints, and whether a document already describes it, then waits. It never assumes the README. Hard constraints you state now reach the prompt's `{{CONSTRAINTS}}`.
- **New: [docs/getting-started.md](docs/getting-started.md)**, from install to a first roadmap on one machine or two, with when to run two machines independently and when to make one the coordinator.
- **Docs brought in line with what ships.** The README and `planning-workflow.md` no longer say `/roadmodel-upgrade` fetches the updater from GitHub (it runs the copy from the latest PyPI release). `user-context-setup.md` gives one answer for keeping the file the same on every machine, not two that contradict each other. `agent-parity.md` says the coordinator refreshes peers' roadmaps (0.2.101) and that a peer's schedule carries `--keep-pins --skip-roadmap-refresh`.

## [0.2.103] — 2026-10-29

- **The checkout sync no longer stalls on regenerated kit files.** A merged roadmap refresh commits its own export of `planning/`, roadmodel's kit, and a checkout holding the daily run's newer export would refuse the fast-forward: on 2026-10-29 two PC checkouts missed the morning's roadmap refresh over one catalog line. When the only uncommitted edits standing in the way are regenerated `planning/` files, they now take the merged copy and the checkout fast-forwards; the next daily run re-exports the kit. Any other clashing edit still blocks, as does the personal `planning/user-context.md` copy, and untracked files are never touched.

## [0.2.102] — 2026-10-29

- **A schedule installed with `--skip-roadmap-refresh` keeps it.** `--install-schedule` already recorded `--keep-pins` in the daily task; it now records `--skip-roadmap-refresh` too, on launchd, Task Scheduler and cron. A fleet peer installs its schedule with both: its coordinator refreshes its roadmaps (0.2.101), and its own run upgrades the environments an SSH session cannot start.

## [0.2.101] — 2026-10-29

- **`/roadmodel-upgrade --refresh-roadmaps` refreshes fleet peers' roadmaps too.** It refreshed only the coordinator's own projects: peers ran with `--skip-roadmap-refresh`, since a peer's unattended session may not be allowed to push, so a PC's projects never had their roadmaps refreshed, on demand or daily. The coordinator now refreshes each peer project itself, in a clone of its remote, under the same rules as its own projects. After the peers upgrade, each peer reports what is in flight in its checkouts with the new read-only `--refresh-plan` (another branch, uncommitted edits, an unwritten roadmap, the step branches its roadmaps name). The coordinator checks open PRs with its own gh and skips a peer project whose roadmaps are git-excluded, naming it. The daily run covers peers' projects the same way when the roadmap rules change.

## [0.2.100] — 2026-10-28

- **Superseded models leave the catalog 30 days after their successor arrived.** The benchmark refresh had failed since 2026-10-24: retiring a model narrows the field that coding and agentic letters are ranked over, so two surviving models' letters moved, and the refresh's drift check caught letters derived before the retirement. `update/supersede.py` now re-derives the letters and the per-effort ratings in the same write that retires, and the typed refresh part derives its letters over the models it keeps. The drift check is unchanged. The 18 models superseded on or before 2026-09-28 are retired: the catalog lists 44 models.
- **roadmodel.ai hides a row past its leave date** even before the catalog that drops it is published, using the `retires_on` date the catalog already carries.
- **Every page works on a phone.** The nav folds behind a Menu button below the `md` breakpoint, form fields use 16px text so iPhone Safari does not zoom into them, tap targets are at least 44px, the models table scrolls sideways inside its box with the model column pinned, chart axis titles fit narrow charts, and the layout respects the notch and home-indicator safe areas. Desktop layouts are pixel-identical. A WebKit iPhone project runs the mobile specs in CI.
- The recommender drops its `gpt-5-mini` rollback engine, whose model retired; GPT-5.6 Luna stays on the menu as the rollback.

## [0.2.99] — 2026-10-27

- **A ladder no longer marks the column that runs by default.** The ✓ beside a column name and the `✓ runs by default.` line under the table are gone. `roadmodel relayout` removes them from 0.2.98 tables and keeps every cell, so Complete steps are converted too.
- **A cheaper near-tied model takes a maker's rank.** When another model from the same maker is indistinguishable from the top one (near-tied in the category, within AA noise on the Index, same prepaid status) and costs less, it takes the rank. GPT-6.1 Sol · XHigh ($4.00/1M, AA 51.0) again ranks over GPT-6 Astra · XHigh ($16.36/1M, AA 52.4) in OpenAI's Quality slot. Primary picks are unchanged.
- **roadmodel.ai opens on the benchmark dashboard.** `/` is the models page with a link to `/recommend`, `/models` redirects to `/`, and the nav lists Models first.

## [0.2.98] — 2026-10-25

- **A ladder's ranks sit in a column of their own.** 0.2.95–0.2.97 indented each field under its rank with four `&nbsp;`. Some Markdown viewers draw a non-breaking space as a highlighted blob, so the first column showed grey boxes and broke the field names onto a second line. Each rank (**Pick**, **Runner‑up**, **Backup**) now names the first of its rows from its own column, the cells below it are left blank, and the field names stand beside it. Only ordinary table cells are used, so the table reads the same in VS Code, Cursor, GitHub and any other viewer, and it is three rows shorter.
- **`roadmodel relayout` converts the indented tables wherever they stand.** Every cell is kept, including the ↓ and `*` marks, along with the note's classification and the Conversation value. Because no value changes, it reaches Complete steps too, unlike the older-layout conversions. `roadmodel rerank` reads both table layouts.

## [0.2.97] — 2026-10-25

- **Each column of a Settings ladder ranks three makers.** The Runner-up was the column's next model with only the Pick's series removed, so Quality could rank Opus 5.5 then Fable 5.1. Both draw the same Claude Max pool, so on a tight pool the Runner-up was no fallback. Now:
  - the Runner-up is the column's recommendation with the Pick's whole maker left out;
  - the Backup leaves out both makers above it.

  With Claude, ChatGPT and Google AI funded, Quality reads Opus 5.5 XHigh → Gemini 4 Argon High → GPT-6 Astra XHigh.
- **Too few makers: the Pick one level lower.** Where the user-context funds fewer than three makers, a missing rank is the Pick's own model one level lower on its dial, marked ↓, because a lower level uses less of a tight pool. With one maker, the Runner-up and Backup step down one and two levels. Below the dial's lowest level a rank reads `none`. The run rule lets a ↓ option run on a `tight` pool, but not an `exhausted` one, which it shares.
- **The note names the classification the ladder was ranked for** (`Ranked for coding, high complexity, novel.`). A later change to the ranking can then reach the ladder without anyone re-reading the step.
- **`roadmodel rerank <files>` re-ranks existing ladder tables.** It covers steps not started and phases not written, using the classification the note names, else the only one whose ladder has the same Picks, or `--hint FILE:SECTION=category/complexity[/novel]`. A changed rank gains a `> Settings updated` line. A ladder whose classification stays unclear is reported and left. `/roadmap-refresh` runs it after `relayout`.

## [0.2.96] — 2026-10-25

- **Project checkouts keep themselves current.** A roadmap change merged on GitHub, such as a fleet `roadmodel relayout` or a refresh, used to reach a project's checkout only after someone ran `git pull` there, so the editor kept showing the old version. The updater now fast-forwards every registered checkout that sits on its default branch:
  - every 15 minutes, on its own schedule (`--install-sync-schedule [MINUTES]`, using launchd, Task Scheduler or cron);
  - after every full run's roadmap refresh;
  - on demand with `--sync-checkouts`.

  It only fast-forwards (`git merge --ff-only`). It never merges, rebases, stashes, resets or cleans, and it never touches untracked files. It leaves alone, and reports in the log, any checkout that is on a feature branch (an agent's step, which gets main when it rebases), has commits of its own, has a merge or rebase in progress, or has uncommitted changes to a file the update changes. It is part of the standalone updater, so every machine's scheduled updater carries it.

## [0.2.95] — 2026-10-25

- **A roadmap's Settings ladder is one table again, the layout the maintainer chose.** Cost, Balanced and Quality are the columns, and the column that runs by default is marked ✓. Each rank is a bold group row (**Pick**, **Runner‑up**, **Backup**) over indented Model, Platform, Level, AA and Price rows. The candidates were compared in a Markdown preview 400–520px wide: the 0.2.94 lists dropped the table, and 0.2.93's table had nothing marking where one option ended. Two fields changed:
  - **Level** is the bare level (`High`, `XHigh`). The platform names its own dial: Intelligence on Codex, Effort on Claude Code and Antigravity.
  - **Thinking has no row.** A ladder only ever recommended it On, and every AA Index and price already assumes it. `/roadmap-step` now states the rule once: Thinking is always On wherever the platform has the toggle.
- **Each option shows its price at its level.** `$2.18/1M` is the model's blended list price per 1M tokens (3 in : 1 out) times the output tokens it draws at that level. This is the price axis the frontier already ranks on, so GPT-6.1 Sol reads $2.18 at High and $4.00 at XHigh. A `*` marks a level whose token use is not yet measured, where a typical model's use is assumed. The MCP `roadmap_settings` columns carry `level_cell`, `price_usd_per_1m` and `price_measured`.
- **`roadmodel relayout` converts only what has not run.** It rewrites the ladders 0.2.86–0.2.94 wrote, in tables or lists, as the new table. Every model, platform, level and AA Index is kept as written, and Price is filled in from the bundled catalog. It reaches only steps that read `Not started` and phases whose roadmap does not exist yet. A Complete step's ladder is the record of what ran, an In progress step's is what an agent is running, and a written phase's records what wrote its roadmap, so those keep their layout. `/roadmap-refresh` runs it as a layout fix.

## [0.2.94] — 2026-10-24

- **A roadmap's Settings ladder is a list per column, one option a line.** In an editor's Markdown preview 400–520px wide, 0.2.93's table spread each option over five rows: a rank row with the model, then Platform, Effort, Thinking and AA Index rows. With three columns side by side, nothing marked where one option ended and the next began. Each column is now a bold heading over three lines:

  ```markdown
  **Balanced** — runs by default

  - Pick: **Gemini 4 Argon** · Antigravity · Effort High · Thinking On · AA 52.6
  - Runner-up: **Opus 5.5** · Claude Code · Effort High · AA 53.6
  - Backup: **GPT-6.1 Sol** · Codex · Intelligence XHigh · AA 51
  ```

  A dial or toggle the surface lacks gets no field rather than a `—`, as in a selection block. The column the **Runs:** line names reads `runs by default`, and a `**Conversation:**` line closes the ladder. A line past 80 columns wraps before a field, so the source still fits a roadmap's prose. `roadmodel ladder` and the MCP `roadmap_settings` print it; the JSON columns are unchanged.
- **`roadmodel relayout <files>` converts the ladder tables older releases wrote.** It handles 0.2.93's ranked tables and the single-pick tables from 0.2.86–0.2.92, whose backup is in one cell or split into rows. Every model, platform, dial and AA Index is kept as written, so `/roadmap-refresh` runs it on every roadmap as a layout fix: it reaches Complete steps and written phases and takes no `Settings updated` line. It leaves alone any table with a row it does not know. `--check` reports without writing. `/roadmap-step` and `/roadmap-phase` read all three layouts, and the templates and writing prompts show the lists.
- **An AA Index is shown only for the effort AA measured.** Where AA publishes one figure for a model without naming its effort, the ladder used that figure at any level. Gemini 3 Flash, 2.5 Flash, 3.1 Pro and 3.5 Flash-Lite have such a figure, and the Google API offers each of them a dial. On a surface where the operator sets the level, the figure may come from another effort, so the option now reads `AA not measured`. The figure still stands on a surface with no dial for the model. No existing ladder carried such a figure: every AA Index in the maintainer's ladders (21 model, platform and effort combinations) matches AA's row at that effort.

## [0.2.93] — 2026-10-23

- **Each column of a roadmap's Settings table ranks three options, each with its AA Index.** The table had one pick and one backup per column, and only the pick showed an AA Index. Each column of Cost, Balanced and Quality now has three ranked rows, and every option shows its model, platform, effort and AA Index:
  - **1 · Pick:** the column's pick, as before.
  - **2 · Runner-up:** what the column would pick with the Pick's whole series removed, from any maker. Removing only the model let an older version take the place, such as GPT-6 Sol under GPT-6.1 Sol.
  - **3 · Backup:** another maker's model that is not the Runner-up's series. It comes from a third maker when one meets the bar, so with Claude, ChatGPT and Google AI funded a column usually spans all three subscriptions. A Runner-up from the Pick's own maker leaves the Backup as it was. The Backup reads `None` when the Runner-up already holds the only other maker's models.

  Each rank's row names the option's model, and four rows under it give one field each: Platform, Effort (the dial and level), Thinking, and AA Index. With one field a cell the table fits in the 80 columns a roadmap's prose wraps at: a medium- or high-complexity ladder is at most 80 wide, where the one-cell backups made it about 145. The **Runs:** line comes wrapped at 80 too. The ranks follow each column's own rule, so the AA Index can rise down the Cost column, which ranks the cheapest first.
- **A tight or exhausted pool moves the run down the ranks.** The rule is now: if the column's pool reads `tight` or `exhausted`, run the first of its Runner-up and Backup whose pool has headroom; with neither, a `tight` column runs the Cost column and an `exhausted` one its Backup. `/roadmap-step` and `/roadmap-phase` apply it, and accept any option in the table on its own platform.
- **The MCP `roadmap_settings` columns carry `runner_up` and `backup` in the pick's shape.** Each column has the same fields for all three options (`model_id`, `model`, `platform`, `effort`, `effort_cell`, `aa_index`, `thinking_cell`), with `null` where a column has none. `backup` was a single string.
- **`/roadmap-refresh` converts existing ladders to the ranked layout.** It converts them even where every pick still matches, as a layout fix that takes no `Settings updated` line. The roadmap templates and writing prompts show the new layout. A phase-roadmap prompt from an older kit now stops when its ladder tables lack the `2 · Runner-up` row. A Complete step keeps its ladder's values, so refresh only splits its one-cell backup (`GPT-6.1 Sol — Codex · Intelligence Medium`) into `Backup`, `Backup on` and `Backup effort` rows to fit 80 columns.
- **The Summary Table fits in 80 columns.** The phase template's Summary Table has four columns: Step / Scope / Model / Status, where it had eight. A Scope is at most 30 characters, and a verification row's Model reads `CI`. Model is the Pick of the column the **Runs:** line names. The step's own Settings table carries the platform, the dials and the other options. `/roadmap-refresh` narrows existing Summary Tables as a layout fix in every row, Complete steps included.

## [0.2.92] — 2026-10-22

- **`/roadmap-refresh` adds the AA Index row to tables whose picks still match.** The procedure rewrote a Settings table only when its picks changed, so the first fleet refresh after 0.2.91 left every unchanged table without the new row (reversi's refresh changed one line). Every ladder table, a step's Settings and a phase's Phase roadmap settings alike, now gains the row as a layout fix, the way a missing Backup row already did. It takes no `Settings updated` line.

## [0.2.91] — 2026-10-22

- **A roadmap's Settings table shows each pick's AA Index.** A new **AA Index** row under Effort gives each column's model's Artificial Analysis Intelligence Index at that column's effort, the figure the pick was read from. For example, GPT-6.1 Sol reads 47.8 at Medium and Opus 5.5 reads 56 at XHigh. It reads `not measured` where AA has no row for the model at that effort. `roadmodel ladder` and the MCP `roadmap_settings` print it, the MCP columns carry it as `aa_index`, and both roadmap templates show the row. Existing roadmaps pick it up on their next `/roadmap-refresh`.
- **The default engines are current, and fast.** With only a provider key and no model named, `roadmodel recommend` and the MCP `recommend_model` now run an engine that passed all 12 engine-eval probes, at the settings it was measured with:
  - Anthropic: Claude Sonnet 5.5 at low effort. It was Claude Sonnet 4.6 at the model's default effort.
  - OpenAI: GPT-6 Luna at its reasoning floor. It was gpt-5.4.
  - Google: Gemini 3.8 Flash at thinking level low and temperature 0. Unset, it thought at its default level and a recommendation took about 30 s; the eval measured a 2.5 s median at low.

  A model named with `--model` or `ROADMODEL_MODEL` still runs with only the settings the caller passes. A test holds every default to a registry engine and its evaluated settings.
- **The release script no longer dies on a check it already passed** (#1193). It probed PyPI's index once more after the wait loop had seen the new version. A stale CDN copy could then fail that probe and stop the release with a false "after 15 minutes".

## [0.2.90] — 2026-10-22

- **A new Google key works with the recommender.** With only a Google key, `roadmodel recommend` and the MCP `recommend_model` ran `gemini-2.5-pro` unless a model was named. Google answers 404 to a project that never used that model, so a key created recently failed every call, while an older key kept working. The default is now `gemini-3.8-flash`, the engine the service already runs on a visitor's own Google key. It passed all 12 engine-eval probes through this package at about $0.016 and 2.5 s a call. A test holds the package default to that engine from now on.

## [0.2.89] — 2026-10-21

- **`roadmap_settings` works over MCP.** The server refuses unknown tool names before dispatch, and its list still named the four tools it shipped with. `roadmap_settings`, added in 0.2.86, was refused on every call with the generic error. The list now comes from the tools the server registers.
- **`GEMINI_API_KEY` is read as the Google key.** It is the name Google's docs and the Gemini CLI use, and `GOOGLE_API_KEY` still wins when both are set. A Windows machine kept its Gemini key under that name, so the recommender could not see it. It fell through to `OPENROUTER_API_KEY` and stopped, because OpenRouter has no default model.
- **MCP tools name a setup fix.** A missing key or model now reaches the agent in roadmodel's own words, such as `Provider 'openrouter' (detected from OPENROUTER_API_KEY) has no default model: …`. Before, it got the generic "Tool call failed" and reported only that the recommender had failed. Those messages carry provider and variable names only. Every other failure still returns the generic text.

## [0.2.88] — 2026-10-21

- **No Thinking setting for a model that always thinks.** Claude Code dropped its Thinking switch for Opus 5.5, Sonnet 5.5, Haiku 5.5, Fable 5 and Fable 5.1. In 2.1.281 the terminal shows "Thinking can't be turned off" in its place, and since 2.1.300 the VS Code panel hides it. A saved `alwaysThinkingEnabled: false` or `MAX_THINKING_TOKENS=0` has no effect on them, and effort alone sets how much they think. roadmodel still told users to set `Thinking: On`, and could suggest `Off`.
  - The selector marks these models `always-thinks="yes"`, and the catalog carries `always_thinks`. The engines are told to emit no `THINKING` line for them, on any surface.
  - /recommend, the CLI and the MCP tools show their effort with no Thinking setting, even when an engine still emits one. That holds wherever the model is served: Claude Code, the Anthropic API, OpenRouter, Antigravity.
  - A roadmap's Settings table keeps its Thinking row and puts `—` in these models' columns, as it already does for Codex.
  - The Thinking toggle stays on Opus 5, Sonnet 5 and the 4.x models, which can still turn thinking off.
- **Ultracode is its own setting.** Since Claude Code 2.1.284 Ultracode is an on/off switch beside the effort slider and works at any effort level. It is no longer a stop above Max. `EFFORT: Ultracode` (ultracode on at xhigh, what `claude --effort ultracode` sets) now shows as Effort `XHigh` plus `Ultracode: On`. A frontier-ladder pick the scorer puts at max runs at Effort `Max` with Ultracode on. The selector's vocabulary is unchanged, so the effort-conformance tracker keeps its meaning.
- **The Claude Code tracker sees a control that disappears.** It missed this change three ways:
  - The docs began writing "You can't turn thinking off on…". The extractor only matched "cannot be turned off on", so from 2026-09-10 it silently recorded no such models.
  - The changelog check exempted every "Fixed…" bullet.
  - The model called 2.1.300 a no-op.

  The tracker now:
  - **Reads both wordings.** The extractor expands "the Fable models" from the effort table. It fails loudly when the docs say thinking can't be turned off but no models parse. The snapshot lists the five models again.
  - **Warns when a snapshot shrinks.** A regenerated snapshot that drops a model from the cannot-disable list, an on/off control or an effort level opens a review issue.
  - **Checks the selector.** Advisory check H warns when the docs' always-thinking models and the selector's `always-thinks="yes"` disagree.
  - **Catches removed controls.** The changelog check watches the thinking-toggle and Ultracode words. A "Fixed…" bullet that removes or hides a control no longer gets the exemption, and the prompt rules that such a change is never a no-op.
  - **Stops failing on #1149.** The automated pass may not edit prose, so a bullet it cannot cite is now routed to a review issue instead of failing the run. The daily refresh can go green again.

## [0.2.87] — 2026-10-20

- **Three new models.** Gemini 4 Argon ($2/$10; Google raises it to $4/$20 on 2026-12-01), Claude Haiku 5.5 ($0.10/$0.50 for prompts up to 100k tokens, 5x above) and Meta's Muse Wonder ($4/$20) join the catalog with Artificial Analysis measurements. Argon ranks 5th of 59 measured models on the AA Intelligence Index, Muse Wonder 6th, and Haiku 5.5 17th, the highest of any model at its price or lower. Adding two frontier models moves some rank-based letters down a step (Opus 5 and Muse Spark 1.3 coding S→A, GLM-5.3 and GPT-5.6 Sol agentic S→A).
- **A new model no longer stalls the catalog refresh.** The automated lane may merge only typed edits to the catalog data: prices, rating letters and regenerated prose. Anything else used to fail the whole run. From 2026-10-14 one decline line for Gemini 4 Argon did exactly that, so for six days no price or letter shipped and Argon never reached the site (#1120).
  - `update/split_identity.py` now keeps the typed part, which the integrity gate admits by construction, and holds the rest for review: new models, access-list entries, decline lines, provider snapshots and AA rows for new ids. The catalog and benchmark refreshes run it before the gate.
  - What it holds goes to one rolling draft PR per lane (`chore/catalog-review`, `chore/catalog-review-benchmarks`), rebuilt from each run, for a maintainer to admit. The PR body lists what waits and why the gate refused it.
  - The discovery lane adds a priced model of a new series with the rating guard's B placeholder instead of declining it. The curation pass may not add rows, and this lane used to decline every new series back to it, so neither ever added one.
  - The Anthropic extractor reads a model priced by prompt length. The comma in "100,000" made it skip both of Haiku 5.5's rows as a footnote, so Haiku 5.5 was never flagged.

## [0.2.86] — 2026-10-14

- **A recommendation names the latest version of a series.** The operator's rule is GPT-6.1 Sol, never GPT-6 Sol where both run, and Opus 5.5, never Opus 5. It is not a benchmark judgment, so it holds even where the older version scores higher or costs less. It is enforced in code at every surface that recommends:
  - The scorer drops an older version from every platform that offers a newer one, so /recommend, `roadmodel score` and the ladder never pick it.
  - The selector the engines read lists only the latest version per access method: the /recommend prompt, the planning kit's `model-selector.txt` and the MCP catalog.
  - A parameter count (`20b`, `120b`) names a different model, not a version. `roadmodel backup`'s `MODEL` line now names the newest version unconditionally.
- **Roadmap Settings carry the full ladder.** `roadmodel ladder --category C --complexity X [--novel] [--phase]` (MCP: `roadmap_settings`) prints a step's or phase's Settings table as /recommend shows it. The three columns are Cost, Balanced and Quality, each with its effort and a backup from another maker, read with every usage pool at headroom. A **Runs:** line names the column the step runs: the Budget priority's, or Quality for a phase-roadmap session.
  - `/roadmap-step` picks the column from the pools on the day. A `tight` pool moves the run to the column's Backup (or the Cost column), and an `exhausted` one to its Backup. A change in pool state no longer means refreshing roadmaps.
  - `/roadmap-phase`, `/roadmap-project` and `/roadmap-refresh` write the ladder wherever roadmodel is installed. The refresh converts single-column tables.
- **The `roadmodel` on PATH is upgraded too.** A pipx or `uv tool` install is the one agent sessions call, and neither a project env nor the MCP env reaches it. One sat at 0.2.83 while the fleet ran 0.2.85, so roadmap writers there fell back to the selector's letters. `roadmodel-upgrade` now upgrades it and reports a `PATH roadmodel:` line.

## [0.2.85] — 2026-10-14

- **A roadmap step runs the newer version of its model.** `roadmodel backup` now checks the step's own model first. A newer release in the same series (GPT-6 Sol → GPT-6.1 Sol) replaces it when that release is from the same maker, on the same platform and no dearer, and, at the step's effort, is level in the step's category and no lower on the AA Intelligence Index. The command prints the replacement on a `MODEL` line, then that model's backup. `/roadmap-phase` and `/roadmap-refresh` write the `MODEL` cell into the step's Settings.
  - Why: the selector's letters are measured at each model's top effort. At max, a 3-point SciCode gap letters GPT-6 Sol S in coding and GPT-6.1 Sol A. So a phase roadmap put GPT-6 Sol on its Medium Codex steps, though at Medium GPT-6.1 Sol leads it on Terminal-Bench 4.0 (48.0% vs 18.7%), HLE and the AA Index at the same price.

## [0.2.84] — 2026-10-14

- **Measured models are scored on the measurement.** In coding, planning, agentic, long-context and knowledge, a model's S→D letter is derived from the very benchmark the scorer reads, so blending it in (30%) only added a cliff at each band edge: GPT-6 Astra's 52.7 on the AA Index read S and GPT-6.1 Sol's 51.8 read A, six quality points for 0.9 of index. A measured model's quality there is now its evidence alone; letters stand in only where AA has not measured. Speed keeps its blend (its letter is an estimate, not a reading of tokens/s). On the maintainer's context 12 of 84 picks move, each to the model the benchmarks favour at the effort it runs.
- **Near-tied backups go to the cheaper model.** Where the benchmarks cannot tell two cross-maker substitutes apart (level both ways in the category and within the AA Index's noise band), the backup is the cheaper, at any budget posture, on /recommend and in `roadmodel score`. GPT-6 Astra backs up 5 of 84 rungs instead of 30, all where it leads beyond the noise; GPT-6.1 Sol takes the rest at a quarter of the price.
- **`roadmodel backup`.** Names the backup for a pick made outside the ladder (a roadmap step's model and effort) by the same rule, and prints the Settings Backup cell. `/roadmap-phase` and `/roadmap-refresh` copy it into each step's Backup row where roadmodel is installed, instead of the selector prose's letter-first choice.

## [0.2.83] — 2026-10-12

- **Private automation boundaries.** Bundled context synchronization verifies its private destination before transferring saved context. Local credentials, job logs and diagnostic outputs use protected transport and file handling; authenticated maintenance clients reject redirects.

## [0.2.82] — 2026-10-12

### Security

- **Private Windows files and bounded context parsing.** Private writes use
  protected Windows ACLs and validated directory handles. Atomic replacement,
  appending and lock access preserve the private-file boundary. Existing
  broader log and lock permissions require explicit repair while their old
  processes are stopped; existing memory migration repairs selected files
  with exclusive access. Global rule adapters and backups use the same helper.
- Context tier and jurisdiction parsing use linear scans. Concurrent updater
  startup acquires the file lock before writing its initial marker.

## [0.2.81] — 2026-10-12

### Security

- **Private exports and released updater resources.** Planning-kit exports
  validate destinations and Git protection before writing private context.
  Private files use atomic writes and owner-only POSIX modes. Upgrades install
  commands and companions from the published wheel, with isolated Python
  execution. The shell wrapper uses a released CLI by default; reviewed
  checkout mode remains available through `--local`, and `--ref` is retired.
- Provider errors and SDK diagnostics keep credentials and request content out
  of CLI/MCP error output. Hosted requests make one attempt with finite
  timeouts. MCP tools bound input, context and output sizes, including errors
  from malformed protocol messages. Builds use an explicit file inventory
  and reject symlinked inputs.

### Added

- Authenticated usage-pool sync from the Mac into the saved web profile.
  Only normalized observations are uploaded using a rotating per-user session
  in Keychain. Settings saves preserve pool states, and both recommendation
  lanes apply them to scoring and funding annotations. Stale or missing
  observations preserve saved states; known subscription resets clear them.

## [0.2.80] — 2026-10-10

### Fixed

- **Metered pools affect their funded platforms and empty reserves stop funding.**
  Generic Claude subscription, Codex weekly/five-hour and Antigravity rows map
  to their funded surfaces. Split windows use the worst live state, while
  Claude's cap never consumes the independent Antigravity allowance. An
  exhausted OpenRouter prepaid reserve makes its key unfunded until credits
  are restored; a reset date cannot refill a fixed reserve. The CLI, MCP and
  recommender scoring share these checks. Hourly stdlib collectors and a
  preserved Claude status line supply private usage observations; stale or
  mismatched-account data retains the declared state.

- **`/roadmap-step` and `/roadmap-phase` no longer stop a Codex session on a
  correctly picked model.** Codex's instructions tell the agent only that it is
  "based on GPT-6", so the settings gate could not tell GPT-6 Sol from any
  other GPT-6 and stopped with "cannot verify the required Sol model" even
  with Sol selected (pyeconomics Step 2, 2026-10-09). The gate now has the
  agent read its exact model and effort from the session's rollout file
  (`turn_context.model` / `.effort`), asks the operator when no source names
  the model instead of stopping, and lists GPT-6 Sol → GPT-6.1 Sol as a newer
  version in the same line, as it already did for Opus and Fable.

- **The Codex rollout lookup works from PowerShell on Windows.** There the
  rollout records the repo as `e:\Code\…` while the shell prints `E:\Code\…`
  or `E:/Code/…`, so a literal path match found no rollout and the gate fell
  back to asking. The live session also holds its rollout open, so .NET's
  `ReadAllText` fails on it. The gate now names the Windows Codex home,
  compares the paths case- and slash-insensitively, says which readers can
  share the open file, and never falls back to a rollout from another
  directory, because sessions in other repos write there too.

- **A pick's Score charges it for the tokens it draws at its effort.** The
  /recommend matrix read a pick's AA Index at its effort but compared it with
  the bare list price, so a higher effort was credited its higher index for
  free. The Score now prices the pick as the frontier chart places it: the
  blended price times its measured token use there. The breakdown card shows
  that price and why. For the agentic/high picks: GPT-6.1 Sol · Medium
  +12.1 → +16.9, Sonnet 5.5 · Extra high +16.2 → +16.8, Opus 5.5 · Extra
  high +11.6 → +11.3. /models still scores each model at list price and its
  labelled top effort. Web only.

## [0.2.79] — 2026-10-09

### Changed

- **Every AA figure names the effort it was measured at.**
  - /models shows the headline AA Index with its effort ("57.6 Max"), in the
    cell, the hover card and the screen-reader label. The headline is each
    model's top measured effort.
  - The /recommend matrix rates each pick at the effort it runs.
    `update/derive_ratings.py --write` now also writes
    `docs/effort-ratings.json`: the letters a model's run at each of its other
    measured efforts earns. That run takes its headline row's place among the
    live models, and `derive()` is unchanged. Both crons commit the file, and
    `--check` fails when it is stale.
  - For example, Sonnet 5.5 at Medium reads A in coding, planning, agentic and
    long-context and B in knowledge, where its headline (Max) reads S, S, S,
    A and A. A category AA did not measure at that effort keeps its headline
    letter.
  - Display only: the scorer already reads evidence at the pick's effort.

### Fixed

- **A model's headline benchmark row is its top measured effort.** That was
  true of 55 of 56 models; AA's default row for Grok 4.6 is High although it
  measured XHigh. `update/fetch_aa_benchmarks.py` now re-bases any such model
  on its top effort, and the default row becomes one of its levels. Grok 4.6
  reads 44.2 at XHigh (was 44.3 at High). By rank, Opus 5 moves up to an S
  in coding, and the generated prose follows. No ladder row changes.
- **Muse Spark 1.3 is token-measured** (#1028): 2.449 at XHigh and at Max,
  replacing the uniform 1.6 and 2.5. No ladder row changes.

## [0.2.78] — 2026-10-09

### Changed

- **Each model's efforts are priced by the tokens it was measured drawing
  there.** The frontier placed a model at an effort at its blended price
  times one table for every model (low 0.6 … max 2.5). A per-token price is
  the same at every effort, so what an effort costs is the tokens it draws,
  and measured, models differ in that more than efforts do:
  - Sonnet 5.5 draws about the same tokens from low to xhigh, then 3x at max.
  - At medium it draws 1.7x what GPT-6.1 Sol does.
  - GPT-6 Luna draws the same at low and medium.

  `update/measure_effort_tokens.py` runs every model AA measured at several
  efforts through eight short tasks, twice, at each of those efforts: Claude
  models on Claude Code, the GPT models a ChatGPT sign-in runs on Codex, the
  rest on OpenRouter. OpenRouter's figures are scaled by a measured lane
  factor (0.78: the same model draws about 1.3x the tokens through the bare
  API). Each model's figures are fitted to rise with its effort.
  `docs/effort-tokens.json` (bundled) holds the result for 29 models;
  `scoring.token_multiplier` reads it, and the uniform table remains the
  fallback. AA's own token counts are not in its API, and its terms forbid
  scraping them. The first run cost $9.24 on OpenRouter.

  For the operator's context, 7 of 28 ladder rows change:
  - COST on the low rows runs GPT-6 Luna at medium.
  - BALANCED on low coding, planning and knowledge work is GPT-6.1 Sol at
    medium.

  For an anonymous visitor, 11 rows change. Among them, Grok 4.7 (3.6x a
  typical model's tokens) leaves COST on high coding, planning and
  long-context work. The agentic/high row stands: GPT-6.1 Sol · Medium,
  Sonnet 5.5 · Extra high, Opus 5.5 · Extra high.
- **QUALITY may run its model at a higher effort that left the frontier.**
  Where a category rates a model's efforts alike (multimodal), measured
  token use pushed Gemini 3.8 Flash's medium and high off the AA-Index
  frontier, which would have left QUALITY at Flash · Low. QUALITY now also
  reads the top point's own model at each higher effort that meets the bar
  (`_higher_efforts`); speed work keeps the lower, faster effort. Under the
  uniform table this changes no row.
- The daily benchmark refresh keeps one issue open, "chore(effort-tokens):
  model efforts not yet token-measured", while AA measures a model or effort
  that the file lacks. It closes the issue when there are none.

## [0.2.77] — 2026-10-07

### Fixed

- **A ladder table is built once per user-context.** The hosted service
  rebuilt the 28-row table on every request, and the scorer re-parsed the
  catalog JSON about a thousand times while doing it (`cost.model_provider`
  loaded it per candidate). For a well-funded signed-in user that cost about
  a second a request, enough to push signed-in latency over the Phase 4.5
  bar. `model_provider` now takes the caller's catalog, and
  `recommend_structured_ladder` keeps each context's table for the life of
  the process (a cold build 0.34 s -> 0.14 s locally; a warm one free).

## [0.2.76] — 2026-10-07

### Changed

- **The same task lands on the same ladder row.** The picks come from the
  ladder table; the engine's one judgement is the task's classification (the
  row), and at its reasoning floor it varied between identical calls: 6 of
  the soak's 33 probes landed on a different row across three calls.
  `recommend_structured_ladder` now takes `classification`, a row an earlier
  answer to the same task landed on, which it holds, and
  `classification_votes`: for a new task, that many short calls on the same
  cached prompt return the CLASSIFICATION line alone, in parallel with the
  ladder call, and the majority row wins. The votes' tokens are folded into
  the call's usage (`usage.add`), and the guard reports
  `classification_source` (pinned / vote / declared) and
  `classification_votes`. Measured on the 33 probes, three calls each: rows
  stable 27 → 30 with two votes; the hosted service pins each task's row for
  seven days, so a repeated task is stable by construction.

## [0.2.75] — 2026-10-07

### Fixed

- **The speed ladder keeps its order.** Breaking speed ties toward the lower
  effort (0.2.72) put Quality at a model's lowest effort; when one model
  filled the row, the ladder then held Balanced and Cost below it and all
  three read Gemini 3.8 Flash · Low. Quality now breaks the tie on the AA
  Index as in every category: medium speed work reads Gemini 3.8 Flash · Low,
  Medium, High. Speed still reads the endpoint's throughput at every effort.
- **A model runs where its effort dial is documented.** With Antigravity now
  serving Sonnet 5.5, Claude Code and Antigravity tied for it and the tie
  fell to alphabetical order, moving Sonnet picks to Antigravity. On a tie
  the surface whose effort dial the catalog documents now wins.

## [0.2.74] — 2026-10-07

### Fixed

- **`roadmodel score` reads each model at the effort it would run.** The
  command and the `score_candidates` MCP tool ranked every model on its
  headline (usually max-effort) figures at its posture's effort, as /recommend
  did before 0.2.71. Each model now stands at the effort that scores best for
  the task's posture among those AA measured and the task may run, with the
  general-capability bar applied, and a model measured only at other efforts
  is listed under `excluded`. Planning/high at the best budget reads Opus 5.5
  · XHigh, backed up by GPT-6 Astra · XHigh.
- **High-volume routine work is classified as speed.** The ladder header
  now says that classifying, tagging, extracting or summarizing many similar
  items is `speed` whatever accuracy it needs, with its complexity read per
  item, and that building an agent or app is `coding` while running one is
  `agentic`. The engine had read "Classify 10,000 support tickets ...
  accuracy still matters" as knowledge, putting Opus 5.5 on the Quality pick
  for 10,000 calls; it now reads speed/low (Quality: Gemini 3.8 Flash · Low).

## [0.2.73] — 2026-10-07

### Fixed

- **Material larger than every context window fits nothing.** A model
  whose window is unknown stays in when the task's material is sized, so an
  input beyond every known window (2M tokens) left only such a model and it
  took every pick (Gemini 3 Pro, which OpenRouter lists only as an image
  endpoint). Now no model is picked for it: the recommender keeps the row
  and reports `fits: false`, and the keyless `/v1/score` answers 422
  `input_exceeds_every_context_window`.

## [0.2.72] — 2026-10-07

### Added

- **A model must be able to hold the task's material.** The catalog cron
  now records each model's context window (`docs/context-windows.json`, from
  OpenRouter's listing; 54 of 57 models). When a task says how much it gives
  the model to read ("a 400-page contract"), the engine states the size on an
  `INPUT:` line and the picks leave out every model whose window cannot hold
  it with 10% to spare (a 300k-token contract rules out Haiku 4.5, the
  gpt-oss models, Kimi K2.7, Codestral and the smaller Mistral and GLM
  models). The keyless `/v1/score` takes the size as `input_tokens`.

### Fixed

- **Speed work runs the least effort that clears the bar.** Throughput is
  the endpoint's at every effort, so a model's efforts now read its headline
  tokens per second and tie on speed, and between tied points the lower
  effort comes first: more reasoning only delays the answer. Low- and
  medium-complexity speed work now reads Gemini 3.8 Flash · Low for Quality,
  where it climbed to Medium and High.

- **A backup does the job its pick does.** A rung's backup was the other
  maker's adequate model with the highest list price at or below the
  pick's, so it often stood well below the pick: multimodal Gemini 3.8 Flash
  picks backed up to GPT-6 Luna, Opus 5.5 picks to GPT-6.1 Sol, and several
  GPT-6.1 Sol and Gemini picks to Grok 4.7 billed per token through
  OpenRouter. The backup is now the cheapest substitute that stands level
  with the pick in the task's category and in general capability (within
  the same noise bands), at its measured effort, a prepaid one ahead of a
  per-token one; with none, the substitute the Quality rule would pick.
  Opus 5.5 picks now mostly back up to GPT-6 Astra and Gemini picks to Opus
  5.5 or GPT-6.1 Sol, on the subscriptions already held.
- **A gap within a benchmark's noise does not decide a pick.** Two
  candidates whose category evidence differs by less than its run-to-run
  noise now stand level there, and the AA Intelligence Index decides between
  them, for the Quality pick, for Balanced's test against Cost, and for a
  category specialist. The bands are measured from the cases where AA scores
  a model lower at a higher effort: 6 points of the scorer's 0–100 scale on
  the long-context test (about 3 points of LCR), 4 elsewhere. Medium
  long-context work now reads Opus 5.5 · High for Quality, where a 0.016 LCR
  edge at Medium used to win.

## [0.2.71] — 2026-10-07

### Fixed

- **A pick is credited with what it scores at the effort it runs.**
  Artificial Analysis measures a reasoning model at several efforts, and its
  figures move with the effort: GPT-6 Luna reads 21.5 on the AA Index at low
  and 38.1 at max. The picks used each model's headline (usually max-effort)
  figures, then ran it at a lower effort. `docs/benchmarks.json` now keeps
  each model's rows at its other efforts (schema 2: `aa_effort`,
  `effort_variants`), and the Cost / Balanced / Quality picks are read off a
  frontier of each model at every effort it may run that AA measured. The
  cheapest pick that clears the bar now runs a weaker model higher, and a
  model AA measured only at efforts the task does not run is left out.
- **A hard task needs a capable model, not just one that does its kind of
  work.** A pick now meets the complexity's bar both in the task's category
  and in general capability (the AA Intelligence Index), each at its effort.
  AA's long-context test barely separates current models (most score
  74–85%), so a 400-page contract review read GPT-6 Luna at Medium and High
  for Cost and Balanced; it now reads GPT-6.1 Sol · Medium, Opus 5.5 · High,
  Opus 5.5 · XHigh. A category specialist must meet the bar too, and with
  nothing adequate the pick nearest the bar stands, not the category's
  strongest.

## [0.2.70] — 2026-10-07

### Fixed

- **The Balanced pick is already paid for, too.** Like Cost, Balanced now
  takes a model on a subscription with headroom or local weights ahead of a
  per-token one; a per-token model is Balanced only when no prepaid model
  between Cost and Quality out-scores Cost in the category. Medium agentic
  work had read Muse Spark 1.3 on OpenRouter for Balanced; it now reads
  Gemini 3.8 Flash on Antigravity.

## [0.2.69] — 2026-10-07

### Fixed

- **The Balanced pick beats the Cost pick at the task's own work.** The
  Cost / Balanced / Quality ladder draws its frontier on the AA Intelligence
  Index but ranks each task by its category, so a model priced between Cost
  and Quality could still score below Cost for that category. On
  long-context work Balanced read Gemini 3.8 Flash, which scores below GPT-6
  Luna on LCR at seven times the list price. Balanced now takes only a point
  that out-scores Cost in the category; with none, it runs the Cost or
  Quality model at the balanced effort (long-context, high: GPT-6 Luna ·
  High).
- **The Cost pick is already paid for.** Cost is now the cheapest adequate
  model on a subscription with headroom or local weights; a per-token model
  (an OpenRouter key, say) takes Cost only when no prepaid model is adequate.
  High-complexity coding and planning had read Muse Spark 1.3 on OpenRouter
  for Cost over Sonnet 5.5 on Claude Code.
- **Speed tasks rank hosted models only.** Speed evidence is hosted
  throughput, which says nothing about the operator's own machine, so the
  local Ollama method no longer competes in the `speed` category.

## [0.2.68] — 2026-10-06

### Fixed

- **Windows unattended upgrades survive the virtual-environment handover.**
  Python's Windows venv launcher inserts an intermediate process. The updater
  now recognizes that process chain when transferring its existing lock to
  the released updater, while still rejecting unrelated concurrent runs.

## [0.2.67] — 2026-10-06

### Added

- **Switch coding agents with shared rules, complete memory, and a handoff.**
  `roadmodel-upgrade` installs private agent adapters and a writable live memory
  store for each project, preserves Claude's old stores with verified backups
  and redirects, imports memories from registered worktrees, and checks context
  freshness at session entry. Existing project instructions and work in progress
  stay intact. Windows memory paths now use Claude's actual directory naming.
- **Upgrade a configured fleet from one command.** Private SSH peer settings
  extend the updater to other machines, with conflict-protected global rules,
  explicit failure reporting, and recursion prevention. `--sync-only` repairs
  context without package upgrades or model calls; `--check` verifies it without
  writing; `--local-only` limits a run to the current machine.

## [0.2.66] — 2026-10-06

### Fixed

- **A textbook proof no longer reads as novel work.** The recommender's
  ladder defined "novel" as research-grade work including "a multi-step
  proof", so a known proof written out step by step matched by the letter
  and put the top model on every rung. Novel now means a proof of a result
  with no known proof; writing out a known result is routine however many
  steps it takes (#917).

## [0.2.65] — 2026-10-02

### Changed

- **New models reach every access list on their own.** OpenRouter's list
  is synced daily from its public model list instead of a hand-kept
  snapshot, and the catalog refresh names each near-miss supersession (a
  newer same-maker model missing from a method that offers the older one),
  checks that method's source for the model, and, when a near-miss lasts
  three days, files an issue that closes itself once it resolves. The
  bundled selector's OpenRouter description says the list is synced
  daily.

### Fixed

- **`/roadmodel-upgrade` keeps the MCP server current.** After the
  registered projects, each run upgrades `roadmodel[mcp]` in the env behind
  Claude Code's `roadmodel` MCP registration, reading through a launcher
  script when the registration points at one, and reports it on an
  `MCP server env:` line. That env is usually none of the projects', so
  nothing had upgraded it: one machine served a 0.2.36 catalog to every
  session while 0.2.64 was current. A registration whose interpreter cannot
  be found makes the run report it as needing attention.

## [0.2.64] — 2026-10-02

### Changed

- **A category specialist may take the Quality pick.** In every category
  whose evidence is not the AA Intelligence Index (all but planning), a model
  off the frontier now takes Quality when both its letter and its quality for
  the task's category are strictly above the strongest frontier model's. Cost
  and Balanced stay on the frontier. The pick carries `specialist: true` and
  `specialist_category`, the guard names it, and /recommend shows "Top for
  <category> work" under its name. With Claude Max and ChatGPT Pro, Fable 5.1
  is the multimodal Quality pick over Opus 5.5.

## [0.2.63] — 2026-10-02

### Changed

- **Each pick's backup comes from the frontier of the other makers' models.**
  The engine used to choose the backup, and named models off the frontier
  (GPT-6 Astra beside a Sonnet 5.5 pick). Now the scorer draws the frontier
  over the models the user can run from every other maker and takes the
  strongest one that meets the task's bar at no higher list price than the
  pick (else the cheapest above it), run at the pick's posture on its own
  surface. The ladder table names each pick's backup and code replaces one
  the engine writes differently (guard `backup_set`). Such a pick carries a
  `backup_plan` with the backup's platform and effort, so the backup shows
  on the user's subscription surface where one reaches it. On Claude Max,
  ChatGPT Pro and Google AI Pro, Sonnet 5.5 and Opus 5.5 back up to
  GPT-6.1 Sol on Codex.

## [0.2.62] — 2026-10-02

### Changed

- **Every pick runs at its row's effort on every surface whose dial is
  documented.** `docs/catalog.json` now records each access method's
  `effort_levels` (native level names, lowest first, with per-model lists
  where the docs distinguish models), built only from the snapshots the
  daily trackers take of Claude Code's, Codex's, the Gemini API's and
  DeepSeek's docs. The ladder table prints each rung's level in its
  platform's own words (the scorer's xhigh reads high on Gemini 3.8 Flash),
  the distinct-picks rule compares those native levels, and code sets each
  pick's EFFORT to its row's on Codex, the Gemini API and DeepSeek as well as
  Claude Code. A surface no tracker documents keeps the engine's mapping.
  The catalog's `schema_version` is now `4`.
- New `scoring.native_level(platform, model, scorer_level)` and
  `scoring.native_levels(platform, model)`.

## [0.2.61] — 2026-10-02

### Changed

- **The three picks stay distinct.** When two adjacent picks land on the same
  model and platform, the lower one now runs at least one effort level below
  the one above, so the Cost, Balanced and Quality columns always offer a
  choice. A novel high-complexity planning task used to read Sonnet 5.5 ·
  XHigh twice; it now reads Sonnet 5.5 · High, Sonnet 5.5 · XHigh,
  Opus 5.5 · XHigh, and a row with one adequate model runs it at three
  efforts. Picks still converge at the dial's lowest level, and on an
  `uncapped` plan, where a lower effort saves nothing.
- **`novel` means research-grade work.** The ladder prompt now defines a
  novel task as an open problem, a new algorithm or a multi-step proof, and
  classes planning, architecture, security hardening, design and refactors as
  routine at any difficulty. The engine had flipped an ordinary planning task
  between the two run to run.

## [0.2.60] — 2026-10-02

### Fixed

- **A Claude Code pick runs at its row's effort.** Two picks on one model
  differ only by effort, and in production the engine copied Sonnet 5.5 onto
  the Cost pick at Balanced's XHigh instead of its row's High, so the two
  picks read the same. On Claude Code, whose dial reads the scorer's levels,
  code now sets each pick's effort to its row's and rewrites the EFFORT
  rationale to match (Ultracode stands where the row says Max). Other
  surfaces name their levels differently and keep the engine's mapping. The
  guard lists the picks it set as `effort_set`.

## [0.2.59] — 2026-10-02

### Changed

- **/recommend's three picks are read off your own cost/quality frontier, in
  code.** The engine used to choose the Cost, Balanced and Quality models
  from written rules, and could name a model that a stronger one beats at
  the same price: it put Sonnet 5 in the Cost column beside Sonnet 5.5, both
  $2/$10 per 1M tokens. Now the scorer draws the frontier /models draws
  (blended list price against the AA Intelligence Index) over only the
  models the user's plans and API keys reach. It keeps the points that meet
  the task's bar: Quality is the strongest of them for the task's category,
  Cost the cheapest, and Balanced the best value between. When only two
  models clear the bar, Balanced runs one of them at the balanced effort.
  The engine classifies the task and copies its row from a table of every
  classification's picks (28 rows), and code rewrites any pick that differs
  from the row. A planning task of high complexity on Claude Max, ChatGPT Pro
  and Google AI Pro now reads Sonnet 5.5 · High, Sonnet 5.5 · XHigh,
  Opus 5.5 · XHigh. `docs/scoring-model.md` has the rules.
- `recommend_structured_ladder` takes `scoring_context_text`: the caller's
  user-context in the `user-context.md` table format, for a caller whose
  prompt context is prose (the service's is).

## [0.2.58] — 2026-10-02

### Fixed

- **Sonnet 5 is superseded by Sonnet 5.5.** The two cost the same ($2/$10)
  and Sonnet 5.5 scores higher everywhere, but the lifecycle rule only
  retires a model when its successor is offered on every surface that offers
  it. Sonnet 5.5 was missing from claude.ai (where Anthropic launched it on
  2026-09-28) and from the hand-kept OpenRouter snapshot, so Sonnet 5 stayed
  a candidate and /recommend could name it as the Cost pick beside Sonnet 5.5.
  Both lists now include Sonnet 5.5. The OpenRouter snapshot is refreshed
  against openrouter.ai/models as of 2026-10-02, which also adds GPT-6 Astra,
  GPT-6.1 Sol, GPT-6 Sol, GPT-6 Luna, GLM-5.3 and GLM-5.3 Flash.

## [0.2.57] — 2026-10-02

### Fixed

- **Claude engines work again on anthropic 1.x.** 0.2.56 sent `temperature`
  to Claude models that accept sampling, and the anthropic SDK removed that
  argument from `messages.create` in 1.0: every call raised a TypeError
  before any request, so each Claude engine fell through to the next engine
  in the chain. `temperature` is no longer sent to Anthropic (Sonnet 5, Opus
  4.7+ and Fable reject sampling anyway). A new test checks every argument
  each adapter sends against the installed SDK's own signature, so a dropped
  argument fails CI instead of production.
- **The frontier anchor names a family, not a version.** Both recommender
  headers told the engine that "Opus 4.8 is the frontier anchor; use Fable 5
  only when the task favors it". Both models are superseded, so the selector
  the engine reads no longer lists either, and the cheaper engines resolved
  the rule to Fable 5.1, the dearest model in the catalog: GPT-5.6 Luna made
  it the Quality pick on 7 of 12 probe tasks, "help" included. The rule now
  names the newest Opus in the catalog, and the same engine anchors Quality
  on Opus 5.5 for 10 of 12 (Fable 5.1 only for the vision task, Sonnet 5.5
  for "help"). A test fails if a header names any superseded model.

## [0.2.56] — 2026-10-02

### Added

- **Every engine call reports what it cost.** `roadmodel.usage` records the
  token counts each provider returned for the last call: input, the part of
  it served from the prompt cache (and, on Anthropic, written to it), output,
  and reasoning. The hosted recommender meters a call from these instead of a
  fixed estimate. The estimate had drifted: the prompt is ~61k tokens now,
  not the 39.5k it assumed, and a warm prompt cache bills most of it at a
  tenth of the input price.

### Fixed

- **The gpt-6 line gets the reasoning cap.** The OpenAI adapter capped
  `reasoning.effort` on `gpt-5*` models only, so GPT-6 Luna, Sol and Astra
  ran at their default effort: slower, dearer, and free to spend the whole
  output budget thinking. Every gpt-5+ model now gets the cap, at `low`
  where the model has no `minimal` rung.
- **Gemini 3 gets a thinking level.** Gemini 3 and later document discrete
  thinking levels, not the 2.5 token budget. `thinking_budget` now maps to a
  level on those models (`0` → `low`, the floor every Gemini 3 model
  accepts); the 2.5 models keep the numeric budget.
- **Claude engines cache the prompt and run at low effort.** The Anthropic
  adapter sent the ~61k-token system prompt uncached on every call and could
  not lower reasoning. It now caches the system prompt, so a warm call reads
  it at a tenth of the input price, and maps `thinking_budget` to
  `output_config.effort: low` on the models that take effort (Sonnet 4.6+,
  Opus 4.5+, Fable). `temperature` is forwarded only to the models that
  still accept sampling (Haiku 4.5, Sonnet 4.6, Opus 4.6 and earlier);
  Sonnet 5 and Opus 4.7+ reject it with a 400.

## [0.2.55] — 2026-10-01

### Added

- **Antigravity is a catalog surface.** Google's agent-first coding surface
  (the desktop IDE, its VS Code panel and the `agy` CLI) is the `antigravity`
  access method. Google AI Pro and Ultra fund it, and it serves Gemini 3.1
  Pro, Gemini 3.8, 3.7 and 3.6 Flash, Claude Sonnet 4.6 and gpt-oss-120b, per
  antigravity.google/docs/models. It also serves Claude Opus 4.6, which the
  catalog does not track. The catalog cron refreshes its model list like
  every other surface's, from that page, so no user-context has to carry it.

### Changed

- **The Gemini CLI takes a Gemini API key only.** Since 2026-06-18 it no
  longer serves Google AI Pro, Ultra or free personal accounts; Google moved
  them to Antigravity. No subscription funds it now. Google AI Pro and Ultra
  fund the Gemini app and Antigravity, and Google AI Plus funds the Gemini
  app alone (it gets Antigravity's free tier, which needs no plan). The
  cron's provider-to-surface mapping says so per tier.
- **Sonnet 4.6 is no longer superseded.** Antigravity serves it and not
  Sonnet 5, so Sonnet 5 cannot take its place everywhere it runs.

- **The user-context describes access, not models.** The example and the
  setup guide now say so, and the example pins no model version: a version
  written there goes stale the day its successor ships (the operator's own
  copy still sent Gemini work to Gemini 3.1 Pro a day after Gemini 3.8 Flash
  superseded it). A family name (Opus, Sonnet) states a preference and means
  that family's newest model the catalog does not mark superseded. A test
  keeps the example free of pinned versions; the Local models section, which
  records pulled models by catalog id, is exempt.

### Fixed

- **A rounded price in the user-context matches its subscription.** The
  matcher compared monthly prices exactly, so a user-context listing Google
  AI Pro at "$20" (the catalog has $19.99) funded nothing: the Gemini app and
  Antigravity both read as unfunded, and Gemini work fell to the Gemini CLI on
  a pay-per-token key. Prices now match within a dollar; same-name tiers
  ($100 and $200) still differ.
- **A maker's surface that hosts other makers' models decides no maker.**
  Antigravity is Google's and also serves Claude Sonnet 4.6 and gpt-oss-120b;
  the cross-provider backup guard resolves their makers through their own
  makers' methods.
- **`roadmodel score` leaves out superseded models,** as the recommender
  does, while their successor is available; a benched successor keeps the
  older model in play. It had named Fable 5 as the multimodal backup after
  Fable 5.1 superseded it.

## [0.2.54] — 2026-10-01

### Added

- **Each phase in a project roadmap names the model that writes its
  roadmap.** Every `### Phase` carries a **Phase roadmap settings** table
  after its Complexity/Risk badge: model, backup, platform and dials for the
  session that runs `/roadmap-phase N`. The selector picks it quality first,
  because a phase roadmap fixes every step's scope, task prompt, acceptance
  criteria and Settings, and it is written once. It takes the strongest
  planning model your subscriptions reach at that model's deepest reasoning
  rung (`Max` in Claude Code), never `Ultracode`. A rule for roadmap-writing
  sessions in the user-context overrides that default.
- **The phase prompt checks the session against those settings** before it
  writes anything. It prints the phase's settings beside the session's own
  model. The table's model, a newer version in the same line, or its backup
  continues; any other model or surface stops and says how to switch. A
  project roadmap from before this release has no tables: the prompt picks
  the settings on the spot and leaves `ROADMAP.md` alone.
- **`/roadmap-refresh` keeps those tables current** for every phase not yet
  written: it adds a missing table and re-picks a stale one with a
  `Settings updated` line. It never touches the table of a phase whose
  roadmap exists.

### Changed

- **`/roadmap-phase` runs at `max` in Claude Code**, up from `xhigh`. A
  command's `effort:` overrides `/effort` for the turn and cannot vary by
  phase, so at `xhigh` no phase roadmap could be written at `Max`.
- **Phase roadmap settings take their models from the scoring core.** Where
  roadmodel is installed, the model and backup come from `roadmodel score
  --category planning --complexity high --budget best`, which ranks on
  measured benchmarks; the effort stays the deepest rung. The selector's
  prose ranks on catalog letters, so one stale letter had sent every backup
  to GPT-5.6 Sol, while the scoring core named GPT-6.1 Sol on the same
  catalog. A model the user-context names for these sessions still wins.
- **Planning letters are measured: the gap to the leader on the AA
  Intelligence Index.** No benchmark tests planning alone, and the index is
  Artificial Analysis's composite of its whole suite, the reasoning a plan or
  a design draws on; the scoring core already ranked planning on it. The
  letter had been an editorial estimate that only an AI pass citing LMArena
  could move, and it disagreed with the index on 19 of 33 measured models.
  Planning now bands like knowledge and long context (S within 5 points of
  the leader, A within 20, B within 35, C within 50), and 31 letters move:
  Sonnet 5.5 and GPT-6 Astra to S; GPT-6.1 Sol, GPT-6 Sol, GPT-5.6 Sol,
  Opus 5, Fable 5 and Muse Spark 1.3 to A; Gemini 3.1 Pro, Gemini 3 Pro and
  GPT-5.6 Luna to B; Haiku 4.5 to C. A model Artificial Analysis has not
  measured keeps an estimate, at most A. Multimodal and speed stay estimates:
  AA runs no multimodal evaluation, and its tokens/s comes from the maker's
  own endpoint at max effort. With planning measured, DeepSeek-V4.1-Flash
  supersedes DeepSeek-V4-Pro. The roadmap builder's free engine follows:
  Gemini 2.5 Flash (index 13.1) letters C, so planning-B work goes to Gemini
  3 Flash, and a superseded model no longer wins a price tie, so planning-A
  goes to Gemini 3.8 Flash rather than the 3.7 Flash it supersedes.

### Fixed

- **GPT-6 Sol is the backup for planning work again, not GPT-5.6 Sol.** The
  GPT-6 models joined the catalog on 2026-09-25 with every estimated letter
  (planning, multimodal, speed) at the B placeholder. That was five days
  before a new model started inheriting its same-series predecessor's
  letters, and the editorial review the refresh asked for never happened.
  GPT-6.1 Sol then inherited GPT-6 Sol's B. With planning at B, every
  cross-provider backup for a planning task went to GPT-5.6 Sol, the model
  GPT-6 Sol succeeds at half the price. The letters are now what the rule
  gives: GPT-6 Sol and GPT-6.1 Sol take GPT-5.6 Sol's (planning S,
  multimodal A, speed D), and GPT-6 Luna takes GPT-5.6 Luna's (planning A,
  speed S). GPT-6 Astra has no predecessor and stays at B. A test now fails
  any model that keeps the bare B default while a same-series predecessor
  exists.
- **The Gemini Flash line is multimodal S, as Gemini 3 Flash is.** Gemini 3.5
  Flash entered on 2026-05-24 at multimodal B, a conservative default
  "pending editorial review", and 3.6, 3.7 and 3.8 Flash copied it, so the
  multimodal guardrail never offered the current Flash. They now carry
  Gemini 3 Flash's S, as the predecessor rule gives. Gemini 3.8 Flash then
  supersedes Gemini 3 Pro and Gemini 3.1 Pro: it costs under a third as much,
  scores 40.9 on the AA Index against 29.7 and 28.0, and rates at least as
  high in every category. The guard test now follows a stale letter down
  every successor that copied it.

## [0.2.53] — 2026-10-01

### Added

- **GPT-6.1 Sol is in the catalog.** OpenAI's own price list has it at $2/$10,
  the same as GPT-6 Sol, on the OpenAI API and in Codex. It carries GPT-6
  Sol's letters until Artificial Analysis measures it, with coding, agentic
  and long context held at A until then, so GPT-6 Sol still ranks above it.
  The catalog's discovery lane added it with no hand edit.

### Changed

- **Every model's best-for and headline benchmarks come from its data.**
  About 30 of the 56 models described the catalog's own bookkeeping
  ("pending editorial review") instead of the model. Those fields are now
  written from the model's letters, price and Artificial Analysis figures and
  rewritten on every refresh, so the recommender and the MCP catalog read
  what each model does best and how it measures. Curated text stays as
  written.
- **Sonnet 5.5 can run at Max effort in Claude Code,** as its docs row
  allows; the recommender's ceiling rule now lists it beside Opus 5.5. The
  selector also names every documented default effort: `medium` on Opus 5.5
  and Sonnet 5.5, `xhigh` on Opus 4.7, `high` elsewhere.

## [0.2.52] — 2026-09-30

### Changed

- **Coding letters follow the evaluations Artificial Analysis runs today.**
  AA publishes no Coding Index for new models, so Opus 5.5, Sonnet 5.5, GPT-6
  Sol and the other recent models could only carry estimated coding letters.
  Coding is now the model's rank on SciCode and Terminal-Bench 4.0 averaged —
  the pair AA's own Coding Index combined, on today's releases; it orders the
  models that carry the old index with a Spearman ρ of 0.94 against it — with
  the spread held fixed: of every 40 measured models, 8 S, 19 A, 6 B, 2 C, the
  rest D. Fifteen letters move: Sonnet 5.5, Fable 5, GLM-5.3, GPT-6 Sol and
  Muse Spark 1.3 to S; Opus 5, GPT-5.6 Sol, GPT-5.6 Terra, Grok 4.7 and Grok
  4.6 from S to A; GPT-6 Luna from B to A; Sonnet 4.6 and GLM-5.2 from A to B;
  Grok 4.3 from C to B; Mistral Medium 3.5 from B to C.
- **S takes a measurement in coding, agentic, long-context and knowledge.**
  An estimated letter there stops at A until Artificial Analysis measures the
  model: GPT-5.1 Codex, GPT-5.1 Codex Max, GPT-5.2 Codex and GPT-5.3 Codex
  move from S to A in coding, GPT-5.2 Codex and GPT-5.3 Codex in agentic.
  The coding S-tier candidates are now exactly the eight measured S models,
  and the cost tie-breaker among them favors Muse Spark 1.3 (it favored the
  superseded Grok 4.6).
- **GPT-5.3 Codex and GPT-5.1 Codex are superseded** by GPT-5.6 Terra and
  GPT-5.6 Luna: with their estimated S letters held at A, the newer models
  beat them on every count, so they leave the catalog in 30 days. GPT-5.2
  Codex's successor moves from GPT-5.3 Codex to GPT-5.6 Terra.
- **The multimodal guardrail list is regenerated from the letters.** It had
  drifted: it listed Fable 5 and 5.1 at A (they are S) and five B-rated
  models at A.
- **`roadmodel score` reads coding the same way**, scaled by rank.

## [0.2.51] — 2026-09-29

### Changed

- **Agentic letters follow Terminal-Bench 4.0, by rank.** Artificial Analysis
  runs Terminal-Bench 4.0 on new models in place of 2.1, so no model released
  since mid-September could earn a measured agentic letter. 4.0 is far harder
  (leader 63.6%, field 0–64%), and the gap bands would have dropped 30 of the
  40 measured models, most to D. The letter is now the model's rank on 4.0,
  with the spread the recommender was tuned on held fixed: of every 40
  measured models, 9 S, 16 A, 7 B, 2 C, the rest D. Fifteen letters move:
  Sonnet 5.5, GPT-6 Sol, Fable 5 and GLM-5.3 to S; GPT-5.6 Terra, Grok 4.7,
  Grok 4.6 and Gemini 3.8 Flash from S to A; DeepSeek-V4.1-Flash and GPT-6
  Luna from B to A; Gemini 3.5 Flash, Gemini 3.1 Pro and GLM-5.2 from A to B;
  Haiku 4.5 and Mistral Medium 3.5 from C to D (both score 0%).
- **`roadmodel score` reads agentic the same way.** The scoring core's agentic
  evidence is Terminal-Bench 4.0, scaled by rank (0 for the lowest, 100 for
  the highest), and an evaluation's 0% counts as a measured result; only
  0 tokens/s still means "not measured". The bundled benchmark layer carries
  Terminal-Bench 4.0.

## [0.2.50] — 2026-09-29

### Added

- **Claude Sonnet 5.5, GLM-5.3 and GLM-5.3 Flash are in the catalog.**
  Sonnet 5.5 ($2/$10) is on the Anthropic API, Claude Code and Cursor.
  GLM-5.3 ($1.40/$4.40) and GLM-5.3 Flash ($0.15/$0.50) are on Cursor until
  z.ai's own price list shows them.
- **Claude Code notes run through 2.1.285.** Sonnet 5.5 is in the effort
  table. Ultracode is now a toggle that keeps the session's effort, and the
  Ultracode rung is reached with `claude --effort ultracode` or
  `/effort xhigh` then `/effort ultracode`.

### Fixed

- **Opus 5.5 and Sonnet 5.5 default to Medium again in the selector.** The
  docs say "Opus 5.5 and Sonnet 5.5 default to `medium`". The Claude Code
  tracker only read the singular "defaults to", so it saw Opus 4.7 as the
  only exception, and its 2026-09-29 run struck Opus 5.5's true default. It
  now reads both forms. A new gate check refuses a selector that drops a
  documented per-model default.

- **The Claude Code tracker reads 2.1.284's ultracode.** Claude Code 2.1.284
  made ultracode a toggle that keeps the session's current effort; only the
  `claude --effort ultracode` launch flag also sets `xhigh`. The tracker's
  one-phrase anchor ("sends `xhigh`") no longer matched, so it failed on
  2026-09-29. It now anchors on the fact in any of the docs' wordings,
  records `keeps_session_effort` and `xhigh_via`, and knows Fable 5.1, Opus
  5.5 and Sonnet 5.5. The roadmap template says how to reach the Ultracode
  rung today (`claude --effort ultracode`, or `/effort xhigh` then
  `/effort ultracode`), and the tracker is told never to write that
  `/effort ultracode` alone sets `xhigh`.
- **New models on a provider's own price list reach its API.** Anthropic
  lists a new model as a discovery under its display name ("Claude Sonnet
  5.5"), which the method sync compared against catalog ids and missed. It
  now resolves display names to ids, so Sonnet 5.5 reached the Anthropic API
  (#773).

## [0.2.49] — 2026-09-29

### Fixed

- **The updater's output never crashes on a character the console cannot
  show.** A scheduled run on Windows can write to a cp1252 console or pipe,
  and a refresh's result line is written by the model, so it may carry ✅ or
  →. Those now print as `?` instead of ending the run with a
  `UnicodeEncodeError`. A test on the PC found this before any real refresh
  ran there.

## [0.2.48] — 2026-09-29

### Added

- **`/roadmodel-upgrade --refresh-roadmaps` refreshes every project's
  roadmaps at once.** After the upgrade it runs `/roadmap-refresh` in each
  registered project, three at a time. Each runs as Claude Code headless
  (`claude -p`) in a fresh clone, so your own checkout is never touched. The
  session is told it is unattended: it asks nothing and settles unverified
  steps from cited evidence. It runs static checks only, leaves other PRs
  alone, and uses Claude Code's `auto` permission mode. It takes its PR
  through CI to a merge. Git-excluded roadmaps (`private/`) are edited in
  place.
- **Refreshes are skipped while work may be in flight.** A project checked
  out on another branch, with uncommitted edits outside `planning/`, a
  roadmap written but not committed, or an open PR from a branch its
  roadmaps name is skipped and named in the report.
- **The daily run refreshes every project by itself when the roadmap rules
  change.** That means the refresh or step command, or the kit's roadmap
  templates and prompts. A catalog-only release triggers nothing, because
  `/roadmap-step` re-checks a step's Settings when it runs. A project
  skipped one day is tried again the next. `--auto-refresh off` turns this
  off on a machine. Logs go to `~/.config/roadmodel/refresh-logs/`.

## [0.2.47] — 2026-09-28

### Fixed

- **Another file named `ROADMAP.md` no longer blocks roadmap writing.** A
  project can keep a different document under that name, such as a brief's
  status page or an OSS port's plan. The writing commands now stop only
  while phase roadmaps sit outside `docs/roadmap/`, or while the project
  roadmap itself has not moved there. A project roadmap written before the
  convention under another name is the one its phase roadmaps name as their
  parent.
- **`/roadmap-refresh` keeps a step that is plainly underway `In
  progress`.** An operate step with no PR, such as a beta soak whose builds
  are shipping, stays `In progress` with its evidence cited, instead of
  dropping to `Not started`.

## [0.2.46] — 2026-09-26

### Changed

- **Every roadmap lives in `docs/roadmap/`.** `ROADMAP.md` and each
  `phaseNN-roadmap.md` now sit together in one folder, none at the repo
  root. Before, `ROADMAP.md` went to the root and phase roadmaps to `docs/`
  beside QA findings and runbooks, and projects drifted (one kept all six
  at the root, another used `roadmaps/`). `/roadmap-project` and
  `/roadmap-phase` write there by default, and stop in a project whose
  roadmaps sit anywhere else. `/roadmap-refresh` moves a project's roadmaps
  into the folder with `git mv`, fixes the relative links inside them, and
  updates every link, verify script, test and workflow that names their
  old paths, in the same PR. Git-excluded roadmaps (`private/`) stay where
  they are.

## [0.2.45] — 2026-09-25

### Changed

- **`/roadmodel-update` is now `/roadmodel-upgrade`.** It upgrades the tool
  (every registered project's roadmodel, its `planning/` kit and the slash
  commands), and read too much like `/roadmap-refresh`, which updates a
  project's roadmaps. The next run under either name installs
  `/roadmodel-upgrade` for every agent and removes the updater's own copies
  of `/roadmodel-update`; a hand-written command of that name is left alone.
  The daily schedule keeps running unchanged.

### Fixed

- **A release's service build no longer reads a stale package index.** PyPI
  serves its index with `max-age=600`, and `uv` keeps it in the Vercel build
  cache. The release PR's own build read the index just before the upload,
  so the floor-bump build that followed replayed the old version list and
  failed (0.2.43, 0.2.44). `scripts/release.sh` now opens the floor-bump PR
  11 minutes after the upload, and checks the index with the header `uv`
  sends.

## [0.2.44] — 2026-09-25

### Changed

- **A finished phase gets a ✅ on its heading, like a finished step.** In
  the project roadmap, each `### Phase` now carries its `**Status:**` line
  directly under the heading, before the Goal, and a Complete phase's heading
  ends in ✅. So does a Complete phase roadmap's title. The phase's final step
  adds both marks in its own PR. `/roadmap-refresh` moves existing Status
  lines, adds the marks and fixes links to headings whose anchors changed.
  `/roadmap-step` makes the same migration if it meets the old layout.
- **/models opens grouped by Quality, highest Score first in every group.**
  The Group by switch lists Quality first and opens on it; Cost tier is the
  second option. Inside every group the rows sort by Score, highest first,
  and the Score header flips that order while keeping the groups. A saved
  view from before opens on Quality once, with its filters kept.
- **Bundled Claude Code notes refreshed through 2.1.282.** 2.1.281 extends
  the AGENTS.md fallback to Bedrock, Vertex, Foundry, LLM gateways and
  telemetry-off sessions. Neither release changes the `/effort` vocabulary
  or the thinking controls.

### Fixed

- **The Codex refresh maps OpenAI's full effort scale.** Its instructions
  said OpenAI tops out at `xhigh`, while the documented set now adds `max`
  and `ultra` above it. The prompt maps `max` to Max and `ultra` to
  Ultracode, and takes the documented set as authoritative, so a later run
  cannot "correct" the selector back.
- **`scripts/release.sh` waits for PyPI's package index before the service
  floor bump.** 0.2.43's first service build ran while the index `uv`
  resolves still ended at 0.2.42. The script now waits until that index
  lists the new version.

## [0.2.43] — 2026-09-25

### Added

- **GPT-6 Astra, Sol and Luna are in the catalog.** They carry OpenAI's own
  prices: $10/$50, $2/$10 and $0.10/$0.50 per million input/output tokens.
  All three are listed on the OpenAI API and Codex, and Astra also on
  ChatGPT. Their coding, agentic, long-context and knowledge ratings are
  derived from Artificial Analysis benchmarks.
- **Any scheduled job runs on demand.** `scripts/run-now.sh <target>` runs a
  curation cron, the benchmark refresh, the availability probe or the soak.
  So do the **Run now (on demand)** workflow (GitHub app or web) and `/run-now`
  in Claude Code. Each run waits for the job, prints its API cost and the PR
  it opened, and with `--merge` merges that PR once its checks pass.
  `scripts/release.sh` runs a whole release: the PyPI publish, the service
  version floor, and a check that production reports the new version. See
  `docs/on-demand-operations.md`.

### Changed

- **A model family launch reaches its access methods.** The curation prompt
  halted when three or more new models arrived for one method in one run, so
  two of the three GPT-6 models landed with no method and the refresh failed.
  The catalog step now adds, in code, every catalogued model on a provider's
  own price list to that provider's API method, and Codex's recommended models
  to both Codex methods. It only ever adds.
- **The curation crons cost about a seventh as much per run.** They return
  edits instead of rewriting the 180 KB selector, run on Opus 5.5, send the
  Claude Code tracker only the new changelog sections, and log each API call's
  cost. A Codex run went from about $2.30 to $0.32.

- **A step commits the AGENTS.md the updater created.** `roadmodel-update`
  writes `AGENTS.md` once in every project and never commits it, so each
  project's next `/roadmap-step` stopped on a dirty tree and asked what to
  do. `/roadmap-step` and `/roadmap-refresh` now commit it first, on its
  own, in their own PR, recognising it by the updater's marker comment. An
  `AGENTS.md` without the marker is the operator's own and stays untracked.

- **The recommender soak fails loudly when production stops answering.**
  From 2026-09-21 to 2026-09-24 every production recommendation failed while
  `recommend-soak.yml` stayed green. Its quality bar is report-only, and its
  tracking issue already fails daily on known residuals.
  - `scripts/soak-health.ts` marks the service DOWN when half or more of the
    soak's requests fail, and the script exits 3.
  - The workflow then fails the run and opens an `incident` issue. The issue
    gets a comment on every failing run and closes itself when requests
    succeed again.
  - `cron-health.yml` now posts its alarm with the workflow's own token. The
    cron bot's App token had every comment refused, so the alarm never
    posted.

## [0.2.42] — 2026-09-24

### Added

- **The catalog retires models that a newer sibling beats on every count.**
  A model is superseded when another model from the same maker meets all of
  these:
  - it costs the same or less (blended price);
  - it scores higher on the AA Intelligence Index;
  - it rates at least as high in all seven categories;
  - it runs on every platform that offers the older model.

  What happens:
  - `update/supersede.py` tags a superseded model with `superseded-by` and
    `superseded-on`. The benchmarks cron and the catalog cron run it daily.
  - The recommender leaves the model out of its candidates while its
    successor is available.
  - /models shows "Superseded by X · leaves <date>".
  - 30 days on it is retired. It leaves `docs/catalog.json`, and with it the
    website and the MCP catalog, but stays in `model-selector.txt` as the
    record.

  Today 21 of 50 models are superseded, including Opus 4.7, 4.8 and 5 (by
  Opus 5.5), and ten GPT-5.x models (by GPT-5.6 Sol, Terra and Luna). The
  scenario tests that name specific models run against a frozen catalog
  (`tests/fixtures/catalog-frozen.json`), so retirements cannot strand the
  cron's PR.

- **/models draws the cost/quality frontier across every model.** A new
  chart sits below the per-tier Score charts. It plots every model with an
  AA Index at its blended price and score. The frontier models are green and
  joined by a dotted green line that steps up at each one, so the line's
  height at any price is the top AA Index that price buys. Behind it, the
  Score's four tier lines appear in grey for comparison. Hovering a dot
  shows the top score at that model's price; hovering the line shows the
  top score at that price.
- **Every explanation of the frontier says what it is.** A green ring marks
  a model that scores higher on the AA Index than every other model at its
  price or less. The cards name the top score at a model's price, and group
  headers name the top score at the group's prices.

- **/models can group by quality as well as by cost tier.** A new Group by
  switch sits beside the filters. Cost tier stays the default and answers
  "what's the best buy at my budget?". Quality groups the table into
  ten-point AA Index bands, cheapest first, and answers "what's the
  cheapest way to reach this level?". Either way, a group with nothing on
  the cost/quality frontier says so in its header, and a cost tier says it
  in its chart too, naming the model that beats it. For example: "None on
  the frontier: all 6 are beaten by Opus 5.5 (High cost)". Every tier's
  Scores average zero however overpriced the whole tier is, so the page now
  states outright what the Score cannot show.

### Changed

- **The roadmap-writing commands set their own effort.** `/roadmap-phase`
  runs at `xhigh` and `/roadmap-project` at `max` in Claude Code, from an
  `effort:` line in each command's frontmatter, so writing a roadmap no
  longer depends on the operator typing `/effort` first. A roadmap is
  written once per phase and shapes every step in it; the extra rung costs
  little. The ports for Codex, Gemini, Antigravity, Cursor and OpenCode
  carry only the description, as before.

- **/models leads with the catalog, and says what its frontier mark and its
  prices mean.** The table now comes first, then the per-tier Score charts,
  then the full key, which the table links to. The cost/quality frontier is
  now priced on the blended price, like the Score and the charts. It is drawn
  as a green ring beside the AA Index instead of a dot on the within-tier
  Score, and every AA Index, Score and chart card names the model from any
  tier that beats it. Each cost-tier header gives both its output and its
  blended price range, and a key above the table defines the frontier and
  the blended price, (3 × input + 1 × output) ÷ 4.

### Fixed

- **The catalog cron adds the models it discovers on providers' own pricing
  pages.** The extractors have flagged models that Cursor never lists
  (`unexpected_slugs`) since #650, and the curation prompt told the model to
  add or decline each one. But the model's input never included the snapshots,
  so GPT-6 Astra, Sol and Luna, Claude Mythos 5 and 5.1, and seven others
  stayed flagged while every run reported the catalog complete. Now:
  - `update/discovery.py` hands the curation model a `<provider_discovery>`
    block with each such model and its provider-page price.
  - A decline is a line in the new "Declined Models (discovery lane)" section
    of `docs/model-tier-cost-scale.md`, which the cron restores if the
    regenerated file drops it.
  - A model the run neither adds nor declines gets a tracking issue.
  - The OpenAI and Anthropic extractors record each flagged model's price
    (`discovered`), and the conformance gate checks it.

## [0.2.41] — 2026-09-23

### Changed

- **Every Settings table names its backup.** A phase roadmap step's
  Settings table gains a `Backup` row directly under `Model`: the model to
  run when the primary is unavailable, from a different provider family,
  with its own platform and dial in one cell (`GPT-5.6 Terra — Codex ·
  Intelligence Medium`). The backup used to appear only at the end of the
  Model rationale and in the Model selection blocks at the foot of the
  file. `/roadmap-refresh` adds the row to existing roadmaps from the backup
  each step already names, as a layout fix rather than a new pick, and
  `/roadmap-step` lets a step run on its backup when the operator has
  switched to it.

## [0.2.40] — 2026-09-23

### Changed

- **Step completion shows at the step heading (#699).** In a phase roadmap,
  each step's `**Status:**` line now sits directly under its `## Step N — …`
  heading, before the Goal, instead of below Goal, Branch and Deploys. A
  step's own PR appends ` ✅` to its heading when it marks the step
  `Complete`, so progress shows in the rendered preview, the outline and the
  table of contents. The phase roadmap gains its own `**Status:**` line
  under the title (`Not started` → `In progress` → `Complete`, set by the
  first and final steps' PRs) and a Status column in its Summary Table.
  `/roadmap-refresh` migrates existing roadmaps to this layout without
  changing any status; `/roadmap-step` does the same in its own PR if it
  meets the old layout first. The template's Step 2 skeleton, which had no
  Status line at all, now has one.
- **Codex's six effort levels (#693).** Codex's config reference now lists
  `low`, `medium`, `high`, `xhigh`, `max` and `ultra` (`minimal` is gone);
  the selector's OpenAI/Codex vocabulary and its effort mapping follow it.
  The Codex tracker now commits the exact docs span it parsed beside its
  snapshot and re-derives the snapshot from it, so a Codex docs change no
  longer strands its refresh PR on a hand-cut fixture.
- **Claude Code 2.1.280 (#692).** Opus 5.5 joins the models that reach
  `Max` effort, with `medium` as its default.
- **Opus 5.5 and Grok 4.7 carry Artificial Analysis data (#694, #695).**
  Both were added to the catalog unmapped; mapped to AA's own entries
  (Opus 5.5: AA Index 57.6, HLE 61.4%, AA-LCR 84.7%), their measurable
  letters are now derived instead of inherited. Opus 5.5's HLE is the new
  Knowledge leader, so 13 models moved down one Knowledge band (Fable 5
  and Opus 5 S→A), and Opus 5.5's Long-context letter is S.
- **Catalog (#691):** Claude Opus 5 is hidden by default in Cursor now
  that Opus 5.5 is its default Opus.

### Fixed

- **LLM-written attribute values can no longer truncate themselves
  (#697).** The daily trackers escape a raw quote inside a one-attribute
  line before saving the selector, so prose like `configurable under
  "Project instructions"` no longer cuts a value off mid-sentence (#663,
  #692).
- **A new catalog model links itself to Artificial Analysis (#698).** The
  nightly benchmark job maps an unmapped catalog id to the AA entry whose
  slug matches it exactly, and lists each one in its PR.

## [0.2.39] — 2026-09-23

### Changed

- **The updater keeps itself current (#689).** `scripts/update_projects.py` now
  also ships in the package as `roadmodel.update_projects`. The copy each
  machine's schedule runs (`~/.config/roadmodel/update_projects.py`)
  upgrades roadmodel in a venv of its own (`~/.config/roadmodel/venv`),
  replaces itself with the copy in that release, and hands the run over to
  it. An updater fix now reaches every machine with the next release, with
  no re-fetch. It only runs published releases, never `main`, and falls
  back to the local copy (saying why) if any step fails. This replaces the
  stale-copy warning from 0.2.38.

### Fixed

- **The first run after a release picks it up (#689).** The per-project upgrade
  bypasses pip's HTTP cache, which could serve an index page from before
  the release and report `0.2.37 -> 0.2.37 ok`.
- **The Windows task catches up (#689)** after a start it missed because the PC
  was off, and on macOS each run is recorded once in `update.log`, not
  twice.

## [0.2.38] — 2026-09-23

### Added

- **`/roadmap-refresh` — bring roadmaps current without running a step
  (#686).** Marks every step whose own Branch has a merged PR as `Complete`,
  then re-runs the model selector for the current step and every step after
  it. Completed steps are never touched, no task block runs, and it delivers
  one docs-only PR. `/roadmap-step` executes a step; this one does none.
- **One user-context across machines (#685).** A source machine publishes
  its file to a PRIVATE repo and every other machine pulls it before
  refreshing its planning kits: `--context-sync OWNER/REPO` (replica), plus
  `--context-source PATH` (source). Markdown data, written never executed; a
  replica keeps the copy it replaced as `user-context.md.prev`.
- **Antigravity is a first-class agent (#670, #678).** It shares `~/.gemini`
  with the retired Gemini CLI but reads its own layout: the `/roadmap-*`
  commands install as skills under `~/.gemini/config/skills/` (a skill there
  IS a `/name` command), the roadmodel MCP server into
  `~/.gemini/config/mcp_config.json`, and every registered project is trusted
  in `trustedWorkspaces`.
- **The updater says when it is stale (#681).** It is deliberately not
  self-updating; it now compares itself to `main` after a run and prints the
  exact re-fetch command. The fetched copy is compared, never written or run.

### Changed

- **Every agent runs on its provider's own default model and effort (#679).**
  The runtime sync removes pinned defaults instead of writing roadmodel's
  opinion, so each client resolves its provider's live default — Codex
  documents none as a value, only its client knows it. Ceilings
  (`maxEffortLevel`) are kept. `--keep-pins` opts out (`--no-calibrate` still
  works).
- **`/roadmap-step` reads a Settings table as intent (#684).** A newer version
  in the same line (Opus 5 → Opus 5.5) passes the gate, a top-rung effort
  written before a `capped` posture is treated as stale, and the step's own PR
  records what actually ran. A different line still stops.
- **Catalog: Claude Opus 5.5 (#687) and Grok 4.7 (#658).** Opus 5.5 is
  Anthropic's Opus 5 successor at $4 / $20 (20% cheaper), in the High cost
  tier, and the default Opus in Claude Code from 2.1.280; it tops the
  Artificial Analysis Intelligence Index at 57.6 (max effort). Its price is
  verified against Anthropic's own pricing page. Its letter ratings are
  placeholders inherited from Opus 5 until measured.
- **A declined model stays declined (#687).** xAI's page moved from display
  names to slug-form rows, which silently disarmed every entry in the xAI
  extractor's DECLINED map; the lookup now compares slugs.

### Fixed

- **A Usage-pool row now expires at its own reset time (#683).** A stale
  `exhausted` row was routing coding work off a pool that had already reset.
  Only a certainly-past DATED reset expires a row: wrongly unlocking a live
  exhausted pool bills overflow at list price.
- **A raw quote inside a selector attribute truncated it (#663, #672).** The
  claude-code `best_for` shipped cut at "configurable under ", losing its
  Ultracode tail; a general structural test now catches any such attribute.
- **grok-4.6 had no access method after a refresh (#658).** The refresh
  replaced the grok list instead of inserting into it.
- **LMArena's WebDev leaderboard shipped empty (#673).** One latest date per
  subset discarded every `overall` row when a narrower board published later;
  each board now keeps its own date.
- **The Groq price check read a page with no models on it (#675).** It now
  reads `console.groq.com/docs/models`, and reports gpt-oss models the catalog
  lacks.
- **The Codex reasoning tracker wrote `["string"]` as the vocabulary (#680).**
  OpenAI moved the values into the description; the extractor now reads them
  (`low` … `ultra`).
- **An invalid escape in the updater (#682).** A SyntaxWarning on every run
  and a future SyntaxError; `W605` is now linted.
- **A local Playwright run now matches CI (#676).** One committed placeholder
  env (`web/.env.ci`), and the test server is never adopted from a stranger on
  the port.

### Changed

- **The recommender engine moves to GPT-5.6 Luna.** A 12-probe differential
  eval (`scripts/eval_recommend_engines.py`, anon path) against the incumbent
  gpt-5-mini and the tier above it: all three parse 12/12 with every
  structured field and rationale section present and no task leak, but
  gpt-5-mini demotes the Quality pick on cost grounds on the `cost-bulk` probe
  (no-demote 0.92) where Luna and Terra do not (1.00) — and Luna is ~40%
  cheaper per output token ($0.20/$1.20 vs $0.25/$2.00 per Mtok) while Terra
  costs 1.8× the latency for no adherence gain. Anon and signed-in frontier
  both cut to `gpt-5.6-luna`; the gpt-5-mini provider hint stays registered so
  rollback is a one-line change. The OpenAI adapter now picks each model's
  reasoning FLOOR rather than assuming `minimal`: the GPT-5.6 generation
  rejects `minimal` outright, which is what the first eval run discovered.
- **`/models` Score: a cost-adjusted number for every model, grouped by cost
  tier.** The column (formerly "Value") used to mark five rows "Best value"
  (the cost/quality Pareto frontier) and leave the rest blank. It is now a
  score for every AA-measured model: the AA Intelligence Index minus the index
  its price predicts *among its own cost tier*. The prediction is one
  least-squares fit of index against log10(blended price, 3 input : 1 output)
  over all measured models with a single pooled price slope (a slope per tier
  would rest on a handful of points) and a separate baseline per cost tier —
  so the cost weight is estimated from the market (today ≈ 16 index points per
  10× price) rather than picked, and residuals sum to zero within every tier.
  Positive means more intelligence than a same-tier model at that price
  usually delivers. Sorting by Score groups the table under one header row per
  tier (count, measured, blended price range); the header tooltip and legend
  carry the fit's n, R² and residual σ, and a gap under σ is a tie (cells
  beyond ±σ are tinted). The frontier survives as a dot beside the score.
  Also fixed: a glossary tooltip inside a table header inherited the header's
  `whitespace-nowrap` / `uppercase`, so its text ran off the right edge of the
  box in one line.
- **Effort and tier now calibrate to the task when a usage cap can bind
  (quota-aware effort).** The selector's FLAT-FUNDING GATE — which holds the
  frontier tier and defaults EFFORT to the top rung on every posture — used to
  open whenever a subscription was "not reported exhausted", and the service
  derived the `uncapped` consumption-headroom posture from any funded tier at
  or above $200/mo. Both rested on the premise that a top-tier plan's cap
  never binds. It does: a claude.ai Max ($200) operator running eight
  projects concurrently with Fable 5.1 / Opus 5 at `Max` effort exhausted the
  weekly pool with a day and a half left and fell onto pay-per-token usage
  credits (2026-09-21), and Anthropic meters plan usage by model **and** by
  effort level. Now:
  - Gate condition (c) is the declared `Consumption headroom`: only
    `uncapped` ("I never hit my limits") opens the gate; `capped`, no
    declaration (the default), or a `Usage-pool status` of `tight` /
    `exhausted` closes it. The `<thinking-context>` complexity ladder is then
    the **final** EFFORT value, not a floor — the "raise to the top useful
    rung" override fires only under `uncapped`. The `<objective>` worked
    examples no longer anchor Claude Code at `EFFORT: Max`.
  - The service's `auto` headroom resolves to `capped` on every tier;
    `uncapped` is an explicit opt-in. Settings / docs copy describes the
    control as task calibration, and the "Always maximum effort" hint says
    it burns a weekly limit fastest.
  - The front-loaded gate rules in `roadmodel.recommend` (single and ladder
    modes) and the MCP roadmap header carry the `uncapped` condition inline,
    and the roadmap header gains a CAPPED HEADROOM bullet so a phase roadmap
    written for a capped operator no longer lands every step at `Max`.
  - The four daily tracker crons' anti-revert clauses protect the new wording
    (and would otherwise have reverted it).
- **`Usage-pool status` — a new user-context section.** One row per
  subscription pool (e.g. the claude.ai weekly pool, its 5-hour session pool,
  the Fable 50% sub-cap, Codex) with `headroom` / `tight` / `exhausted` and
  the reset time. `<access-selection>` Step C reads it: a `tight` pool is
  kept for High-complexity work and routine tasks go to another funded pool
  that reaches an adequate model; an `exhausted` pool's platforms rank as
  pay-per-token (usage credits bill at list price) until the reset, or as
  unfunded when the row says `overflow off`. This is the hook that turns a
  second coding-agent subscription (Codex on ChatGPT, Antigravity on Google
  AI) into an automatic fallback when the primary pool runs dry. The bundled
  `user-context.example.md` and `docs/user-context-setup.md` document both
  the posture and the table; `docs/model-selector.md` is regenerated.

### Fixed

- **The catalog offered Codex models a ChatGPT subscription cannot run.** The
  single `codex-cli` method listed the `-codex` variants (`gpt-5.3-codex`, the
  `gpt-5.1-codex` family) among its supported models, but a ChatGPT-account
  sign-in answers `400 … "not supported when using Codex with a ChatGPT
  account"` for every one of them — they need an OpenAI API key. The method is
  now split: `codex-cli` (subscription-included, ChatGPT sign-in, GPT-5.x /
  5.6 line only) and `codex-api` (per-token, API key, the `-codex` variants
  included), so the selector can no longer recommend a model the operator's
  funding cannot reach. The Codex tracker cron's anti-revert list protects the
  split.
- **Google joins the model-discovery lane (#652).** `extract_google_catalog`
  now reports Gemini TEXT models the pricing page prices that the catalog
  neither maps nor declines, filtering page furniture ("Gemini Developer API
  pricing") and non-text models (image / video / transcribe / embedding) so the
  flag stays signal. Today it surfaces `Gemini 3.1 Flash-Lite`,
  `Gemini 3.5 Flash-Lite` and `Gemini 2.5 Computer Use`. Groq is now the only
  lane without discovery — its snapshot is a static model list rather than a
  scrape, so it needs its own pass; #652 stays open for that alone.

- **A Codex config pinned to a `*-codex` model is dead on a ChatGPT account.**
  Codex answers `400 … "The 'gpt-5.3-codex' model is not supported when using
  Codex with a ChatGPT account"`, which nothing surfaces until someone actually
  runs it. `roadmodel-update` now repairs that pin to a model the account can
  run (`gpt-5.6-terra`) when `~/.codex/auth.json` exists and no
  `OPENAI_API_KEY` is set, and leaves an API-key setup — where the variants
  still work — alone.

- **The `/recommend` jurisdiction filter had stopped filtering.** The edge's
  cn-jurisdiction guard was a hardcoded pair naming `kimi-k2.5` — a model
  retired in favour of K2.7 / K3 — so for a user who excludes `cn`, every
  current Chinese-jurisdiction model (DeepSeek, GLM, Kimi) passed the edge
  untouched. It is now derived from the catalog (`modelsInJurisdiction`), ids
  and display names both, and the E2E mock and its tests derive the model they
  assert on the same way, so a catalog refresh can never strand them again.
- **xAI joins the model-discovery lane.** `extract_xai_catalog` reports priced
  rows the catalog neither maps nor declines, skipping any whose slug the
  catalog already carries (grok-4.5 rides the aggregator mirror without being
  in the name map, and flagging it every run would train the reader to ignore
  the flag). Today it surfaces `grok-4.7` and the grok-4.20 / grok-build rows.

- **A new OpenAI model could not reach the catalog (`gpt-6-astra`).** Model
  DISCOVERY had exactly one lane — the Cursor pricing page — and the
  provider-direct snapshots were price-only overlays keyed by a hand-written
  name map that dropped every unmapped row in silence. OpenAI has priced
  `gpt-6-astra` ($10/$50) and the GPT-5.6 family on its own page since early
  September; Cursor never listed Astra, so roadmodel never learned it exists.
  Two fixes: (a) the OpenAI and Anthropic extractors now report every priced
  row they neither map nor explicitly decline in `unexpected_slugs` (the field
  the G1 conformance contract already required), each extractor carrying a
  documented `DECLINED` map so the flag list stays signal — today that
  surfaces `gpt-6-astra` on the OpenAI page and `Claude Mythos 5 / 5.1` on
  Anthropic's; (b) `update/prompt.md` makes those flags a first-class
  discovery lane for the daily catalog cron, which must now add each flagged
  model or record why it declines.
- **The OpenAI price lane was silently broken by a docs migration.**
  `platform.openai.com/docs/pricing.md` now redirects to
  `developers.openai.com/api/docs/pricing.md`, which replaced the JS
  `rows={[…]}` arrays with Markdown tables; the extractor's anchors no longer
  matched, so OpenAI prices had frozen at whatever the last successful run
  wrote. The parser reads the `### Standard pricing data` table (short-context
  columns, `$`-formatted, `-` for "not offered"), and the GPT-5.6 family is
  now price-federated from OpenAI instead of riding on Cursor's mirror.
- **`update/render_md.py` matched inline tag mentions.** `_section()` took
  the first `<tag>…</tag>` match anywhere in the file, so a backticked
  reference such as `` `<access-selection>` `` in the `<usage>` prose started
  a section thousands of lines early; the committed `docs/model-selector.md`
  had a "Selection Algorithm" section that began mid-sentence and was ~4x the
  size of the real content. Tags are now anchored to the start of their own
  line (as `validate_effort_conformance.py` already did); the regenerated
  Markdown carries the same 49 model and 17 method cards in a quarter of the
  lines.

### Added

- **`/models` explains its own Score.** A new collapsible panel draws the fit:
  for one cost tier at a time, every measured model as a point (blended price
  on a log axis against the AA Intelligence Index), the tier's fitted price
  line, and each model's Score as the vertical distance from its point to that
  line — so "+6.7" reads as "6.7 index points more than this price usually
  buys" rather than as a rank. The shaded band is ±1 residual σ and the caption
  says how many of the tier's models sit inside it (today: all six Very High
  models — those scores are a tie, not a ranking), which is the honest answer
  to "why is Fable 5.1 +4.6 and Opus 5 +6.7?". The frontier ● is explained in
  the same place as a catalog-wide statement, not a within-tier one. Everything
  is computed from the same rows and fit the table uses.
  `scripts/plot_score_model.py` renders the same figure offline with matplotlib
  for docs and review.
- **The same slash commands on every agent, and runtime parity with them.**
  `roadmodel-update` already generated the four roadmap commands for Claude
  Code, Gemini CLI, Cursor and OpenCode; it now also writes **Codex prompt
  files** (`~/.codex/prompts/<name>.md`, invoked `/prompts:roadmap-phase 1`,
  keeping the `$ARGUMENTS` placeholder Codex expands) and **VS Code prompt
  files** (`<user profile>/prompts/<name>.prompt.md`, invoked
  `/roadmap-phase 1` in the native chat panel). Beyond commands it now syncs
  the **runtime**: the roadmodel MCP server is mirrored from the Claude
  registration into Codex's `config.toml`, Gemini's `settings.json` and
  OpenCode's config — launched exactly as Claude launches it, wrapper script
  and all — and a **reasoning-effort default pinned to the top rung**
  (`effortLevel: max`, `model_reasoning_effort: xhigh`) is stepped down to the
  calibrated default, because that pin is a standing cost on every provider
  that meters a usage pool. Ceilings and deliberate lower values are left
  alone; `--no-calibrate` opts out.
- **`docs/agent-parity.md`** replaces `docs/codex-parity.md` and covers every
  direction, not just Claude → Codex: a symmetric surface map across Claude,
  Codex, Gemini (Antigravity) and open-source clients, and one parameterised
  prompt ("You are TARGET, bring yourself to parity with SOURCE") instead of
  one file per pair.
- **A scoring core in code: `roadmodel score` and the `score_candidates` MCP
  tool.** `roadmodel.scoring` ranks every (model, platform, effort) candidate
  deterministically — no engine call — as
  `quality − requirement_penalty − λ · K · decades(effective cost)`: quality
  from the Artificial Analysis evidence for the task's category (blended with
  the editorial letter; unmeasured letters discounted), a soft penalty for
  missing the complexity's requirement, and a cost term whose exchange rate
  `K` is fitted from the market in the score's own quality units (category
  quality vs. log price) and scaled by budget posture and by the stakes
  (under `balanced` ≈ 30 / 18 / 10 / 5 points per decade of spend for Low /
  Medium / High / novel tasks). Funding,
  `Consumption headroom` and the `Usage-pool status` table are read from the
  user-context, so a subscription pool with headroom, a tight pool, an
  exhausted pool (list price) and a pay-per-token key all price into one
  formula; unfunded paths never win while a funded one exists. The BACKUP is
  the best *funded* other-provider candidate, and a single-provider
  user-context yields an explicit `backup_warning` instead of an unreachable
  name (#642). Every term is returned so a pick can be audited line by line;
  every constant is a named prior for a future usage ledger to calibrate.
  `docs/benchmarks.json` is now bundled in the wheel. Design and integration
  path: `docs/scoring-model.md`. Tier-name matching in `roadmodel.cost` now
  ignores any trailing parenthetical (`(5x)` as well as `($100)`).
- **Numbers next to the letters on `/models`.** The catalog table gains an
  **AA Index** column (the Artificial Analysis Intelligence Index — the one
  published composite number, sortable, `—` where AA has not measured the
  model) and shows each category's headline benchmark figure under its S→D
  letter, labelled as cited (`89.1 TB 2.1` vs `62.9 TB Hard`, `1465 Elo`,
  `~500 tok/s`) because versions and subsets differ. Figures are read from the
  curated `headline_benchmarks` text by `web/lib/benchmark-scores.ts` (pure,
  tested against every prose shape the cron writes; `%` only where the prose
  has it) using the same benchmark→category mapping the cron's tier-update
  rule uses. Sorting a category now orders by letter, then by like-for-like
  figure, then by AA Index, so the eleven S-tier coders no longer sit in
  catalog order.

### Changed

- **DeepSeek V4.1-Flash succeeds V4-Flash (#583, #606).** DeepSeek retired
  `deepseek-v4-flash` (and `-vision-exp`) from its pricing page on
  2026-09-17; the legacy API names are still accepted but served by
  DeepSeek-V4.1-Flash under the new name `deepseek-flash`. The catalog now
  carries `deepseek-flash` in V4-Flash's place — $0.15/$0.60 off-peak, 1M
  context, native image input, AA Intelligence Index 39.5 (v4.3) — with tier
  ratings inherited from V4-Flash except multimodal D→C (image input is now
  native; MMMU-Pro 56.5 is DeepSeek-reported). `deepseek-api`, `ollama` and
  `openrouter` list it; the DeepSeek extractors know the new slug, so the
  successor is federated provider-direct instead of flagged.
- **DeepSeek price basis is explicit.** DeepSeek's page now splits every
  rate into OFF-PEAK / PEAK (peak = 2×, only 01:00–04:00 and 06:00–10:00 UTC
  Mon–Fri). The catalog lists the OFF-PEAK rate — ~79% of the week and all
  US/EU working hours — chosen by its tag in `extract_deepseek_catalog.py`
  rather than by table-row order, recorded in the snapshot as `price_basis`
  with the peak figures kept in `peak_*` fields, and stated in both DeepSeek
  models' pricing notes. Aggregators such as OpenRouter list the PEAK rate,
  so the two are not directly comparable. V4-Pro's stale `$0.87/M` and
  cache-hit figures are refreshed to the current $1.98/M and $0.022/M.
- **S is defined honestly.** The rating scale's single source
  (`web/lib/glossary.ts`, mirrored in `docs/model-selector.txt`,
  `docs/benchmarks-and-ratings.md` and `update/prompt.md`) defined S as
  "top-1 or top-2 globally" while 11 coding, 12 agentic and 13 speed models
  carried it. S now reads "frontier-class: at or within reach of the best in
  this category on the cited benchmarks — a class several models can share";
  the selector's S-tier floors and the letters themselves are unchanged. The
  catalog cron gains a tier-inflation guard: a promotion into S needs a result
  within 5 points of the category's current best on the same benchmark, and a
  category with more than 8 S-tier models emits a
  `tier inflation` warning for editorial review (never an automated demotion).

- **`ollama` and `openrouter` access methods.** The catalog can now
  recommend two access classes it could not express: `Ollama (local)` —
  open-weight models pulled onto the operator's own hardware — and the
  `OpenRouter` per-token aggregator. `docs/model-selector.txt` gains a fifth
  billing type, `local` ($0 per token, throughput bounded by the hardware,
  quality bounded by the quantization pulled, which the tier ratings do not
  describe) and a `local` provider-jurisdiction valid on methods only. The
  `ollama` method lists only catalogued models whose weights are downloadable
  under a licence that permits local use (Apache-2.0 gpt-oss / Mistral; MIT
  DeepSeek V4 / GLM; Modified-MIT Kimi K2.7 Code; Kimi K3 License), verified
  per model; the `openrouter` method lists the catalogued models OpenRouter
  served on 2026-09-20 as a point-in-time snapshot, with its fee-inclusive
  price floor and cross-host routing disclosed. `<access-selection>` changes:
  Step A0 passes a `local` method under every allowed-jurisdictions list;
  Step B **drops** an unfunded `local` method outright (hardware the operator
  does not have is not money they might spend — same precedence and
  disclosure as the Step A00 operator list) while still keeping an unfunded
  `openrouter`; Step C ranks a funded `local` method in the $0 tier; and every
  local pick's RATIONALE must carry the verbatim caveat "local quantized
  weights run below the catalog tier ratings; treat coding and reasoning as
  one tier lower than listed". The `<objective>` FLAT-FUNDING GATE treats a
  funded local candidate as a separate funding class (no usage pool behind
  it), so a Cost-priority prompt can reach a local pick. `cost.py`:
  `_AGGREGATOR_PROVIDERS` gains `openrouter` and `ollama` (neither is ever a
  model's maker; aggregator-only models keep resolving to `cursor`),
  `_resolve_funding` returns `local` / `unfunded-local` from the new
  `_local_runtime_present` / `_parse_local_models` user-context parsers, the
  cost panel renders a funded local platform as `$0 — local hardware` with no
  per-token estimate and omits an unfunded one, and the cross-provider backup
  substitution skips local-only candidates. `docs/user-context.example.md`
  gains an `OpenRouter` key row and a "Local models (Ollama)" section
  (presence row + pulled-models table, shipped empty); the catalog cron treats
  both methods' `supports-models` as hand-maintained; `tests/test_doc_schema.py`
  admits `local` for methods only. Hosted service behaviour is unchanged by
  design (its funding context never funds `local`; `openrouter` becomes a
  valid API-provider declaration automatically).

- **OpenAI-compatible recommender engines.** `roadmodel recommend` / the MCP
  server / `recommend_structured*` can now run on DeepSeek, xAI, Groq,
  Mistral, Z.ai, OpenRouter, Together, a local Ollama server, or any
  `custom` OpenAI-compatible endpoint — one Chat-Completions adapter
  (`providers/openai_compatible.py`, reusing the `openai` SDK from the
  `recommend` extra; no new dependency) bound to a provider table
  (`providers/registry.py`: base URL, key env, default model, and which
  reasoning dial the provider documents). `--provider` / `ROADMODEL_PROVIDER`
  accept the new names; each hosted provider auto-selects from its
  `<PROVIDER>_API_KEY` after the native three; `ollama` (no key) and
  `custom` (`ROADMODEL_BASE_URL` + `ROADMODEL_API_KEY`) are explicit-only.
  `ROADMODEL_MODEL` is the env form of `--model` for every provider and is
  required where there is no default (ollama, custom, aggregators).
  `--thinking-budget` maps onto DeepSeek/Z.ai `thinking` + `reasoning_effort`,
  Groq/Mistral/Ollama `reasoning_effort`, and nothing where undocumented; a
  thinking model that spends its whole output budget reasoning is reported by
  name, and `ollama` / `custom` calls get a 30-minute no-retry timeout instead
  of the SDK's 10 minutes + 2 silent retries. The three native adapters are
  untouched. `docs/byo-key-setup.md`
  gains per-provider setup, the doc-cited base-URL table, and a "Verified
  engines" table from `scripts/eval_recommend_engines.py` (which now takes
  any provider plus `--extra provider:model[:budget]`); the README key table
  lists every env var.

- **`/roadmap-*` for Cursor and OpenCode.** Cursor reads `~/.agents/skills/`
  directly, so the skills the updater already installs for Codex are Cursor's
  `/roadmap-step` etc. — the updater now detects `~/.cursor/` and labels the
  install for both. OpenCode gets generated Markdown commands
  (`~/.config/opencode/commands/<name>.md`, `$ARGUMENTS` native; its
  `` !`cmd` `` and `@path` syntaxes refused). Five agents total: Claude
  Code, Gemini CLI, Codex, Cursor, OpenCode.
- **User-context template lists every federated provider.** The "Active API
  keys" table in `user-context.example.md` (what `roadmodel context init`
  bootstraps) now carries DeepSeek, Mistral, Groq and Z.ai rows alongside
  Anthropic / OpenAI / Google / xAI, each `No` by default with the method it
  unlocks and the jurisdiction it needs — so the `deepseek-api`, `mistral-api`,
  `groq-api` and `zai-api` methods the selector already knows are reachable
  without reading the selector source. `docs/user-context-setup.md` says the
  same in prose.

- **`/roadmap-*` and `/roadmodel-update` for Gemini CLI and Codex.** The
  updater now generates the four commands from `docs/claude-commands/*.md`
  at refresh time — Gemini CLI custom commands (`~/.gemini/commands/
  <name>.toml`, `$ARGUMENTS` → `{{args}}`, literal TOML string so Windows
  paths survive, injection syntax refused) and Codex skills
  (`~/.agents/skills/<name>/SKILL.md`, invoked as `$roadmap-step 1 3`; Codex
  custom prompts are deprecated upstream) — and installs them wherever the
  tool's config dir exists (`--agents` to force, `--commands-only` to refresh
  commands without a project registry). `/roadmap-step`'s settings gate is
  now surface-agnostic: it compares the step's Platform to the surface it is
  running on and names that surface's model/effort controls.
  `docs/planning-workflow.md` "Other agents" documents it. Codex skills go to
  `~/.agents/skills/` only: current Codex (verified on 0.155) reads that AND
  `~/.codex/skills/` as skill roots, so a second copy lists every skill
  twice — the updater removes its own legacy copies (content-checked; a
  hand-written skill of the same name is left alone).

- **`/roadmodel-update` + `scripts/update_projects.py` — upgrade roadmodel in
  every project at once.** The script (stdlib only, Python 3.9+, fetched fresh
  from the repo by the command) reads `~/.config/roadmodel/projects.txt`,
  detects each project's conda env or venv (venv dir → `environment.yml`
  name → conda env named like the folder → conda env inside the project, with
  `| conda:<name>` / `| venv:<dir>` overrides), upgrades `roadmodel` in all of
  them concurrently, re-exports `planning/` where a kit exists, and
  re-downloads the four user-scope command files (mirroring any skills
  copies). Undetectable envs are reported, never guessed into `base`.
  `docs/planning-workflow.md` §5 documents it; `tests/test_update_projects.py`
  covers registry parsing, detection, and the `--dry-run` CLI. Not part of the
  PyPI package — no release needed.
- **`/roadmodel-update --install-schedule [HH:MM]`** registers a daily
  unattended run of the updater for the current user — a launchd agent on
  macOS, a Task Scheduler task on Windows, a crontab entry on Linux — logging
  to `~/.config/roadmodel/update.log` (`--log`, auto-rotated), so every
  registered project follows each release within a day. `--uninstall-schedule`
  removes it. Flags after the command name pass straight through to the script.
- **README** rewritten to the current state: the three surfaces (CLI, MCP
  server, planning kit), a "Staying current" section that leads with
  `/roadmodel-update` for multi-project machines, a plain-language MCP
  paragraph, the `/roadmap-step` + Status-rule workflow, and a Phase 1–3
  shipped / Phase 4 in progress status (was still "Phase 1").

### Fixed

- **`update_projects.py` on Windows conda envs.** Only `Scripts\python.exe`
  (the venv layout) was probed, so every conda project on Windows — where the
  interpreter sits at the env root as `python.exe` — was reported as "not
  created" and skipped, and a `| conda:<name>` override failed the same way.
  `_python_path()` now tries both layouts (and `bin/python3` on POSIX).
  Regression test `test_windows_conda_env_root_python`.
- **Phase template no longer plants a PEM-looking token.** The final QA step's
  secret-scan requirement listed the private-key header pattern literally, so
  every `export-kit` re-introduced a string that projects' own secret scanners
  flag. It now describes the pattern ("the five-dash BEGIN line") instead.

## [0.2.37] — 2026-09-20

### Added

- **Roadmap templates: the roadmap on `main` is the ledger (Status rule).**
  Both templates now give every step (phase template) and every phase
  (project template) a `**Status:**` line — `Not started` when the roadmap
  is written — and Stage 3 of the step lifecycle becomes "Open the PR, then
  mark the step": right after `gh pr create` returns the number, the agent
  flips the line to `Complete — PR #n (date)`, commits it on the step branch,
  and pushes, so the roadmap on `main` marks a step complete exactly when its
  PR merges — never before, and never by a later chat reconstructing history
  from `git log`. A phase's final QA step marks the phase the same way in the
  parent roadmap (its `**Status:**` line, a new Status column in the §8
  summary table, the header status line). Stage 6's completion line now
  presupposes the mark. This retires the "update ROADMAP.md and the phase
  roadmaps so completed steps are marked complete" reconciliation ask.
- **`/roadmap-step` Status gate + legacy backfill.** The command refuses to
  start a step that already reads `Complete`, and refuses to start Step M
  while Step M-1 does not (unless the Execution Order draws them in
  parallel) — reporting whether the previous PR is unmerged or its mark was
  skipped via `gh pr list --state merged --head <branch>`. Roadmaps written
  before this release (no Status lines) are backfilled once, in the current
  step's PR, from the same deterministic lookup. `docs/planning-workflow.md`
  documents the gate, the mark, and the backfill.

### Changed

- **Paste-prompts' kit-currency check** (Step 0) now also requires the
  template's Stage 3 to read "OPEN THE PR, THEN MARK THE STEP", so a
  pre-0.2.37 kit fails loudly instead of producing roadmaps without Status
  lines. `tests/test_roadmap_templates.py` guards the new wording across both
  templates, both prompts, and the command.

## [0.2.36] — 2026-09-20

### Fixed

- **`export-kit --force` could replace a real kit `user-context.md` with the
  blank template.** On a machine without the curated
  `~/.config/roadmodel/user-context.md` (a second PC, CI), `--force` fell
  through to "seed the template" and clobbered the project's real file. Now
  `--force` means "refresh from my curated file" only: with nothing to copy
  from, the kit's existing user-context is kept and the output says so. The
  kit prompts' Step 0 runs `export-kit . --force` on every machine, so this
  path is hit routinely. Regression test
  `test_export_kit_force_never_clobbers_with_template`.

### Added

- **`/roadmap-step P M`** (`docs/claude-commands/roadmap-step.md`): executes
  step M of phase P straight from the phase roadmap — finds `## Step M`, reads
  its Branch line, Settings table, `<task>` block and acceptance criteria,
  gates on the session model / platform (prints the required Effort and
  Thinking as the operator's cue), applies the current Stage 6 even to
  pre-0.2.34 roadmaps, then runs the task from Stage 1. No more copying the
  XML block by hand. `docs/planning-workflow.md` §4 documents it.

## [0.2.35] — 2026-09-17

### Added

- **Planning kit: fill-in paste-prompts.** `roadmodel export-kit` and
  `scripts/export-planning-kit.sh` now ship `planning/prompts/project-roadmap.md`
  and `planning/prompts/phase-roadmap.md` — copy one, fill the `{{placeholders}}`
  table, paste into a new chat, submit — instead of retyping "use roadmodel to
  write the Phase N roadmap" each phase. Each prompt opens with a Step 0 that
  refreshes the kit (`pip install -U roadmodel && roadmodel export-kit .
  --force`) and checks the template's Stage 6 is current before writing, so a
  stale kit fails loudly rather than baking an old step lifecycle into every
  step. HOW-TO-USE.md and both exporters' "Next:" hints point at the prompts.
- **`docs/planning-workflow.md` + `docs/claude-commands/`.** The reference for
  the whole planning workflow, and the two user-scope Claude Code commands
  (`/roadmap-project`, `/roadmap-phase N`) that execute the kit's prompts —
  copy them to `~/.claude/commands/` once per machine.

## [0.2.34] — 2026-09-17

### Changed

- **Bundled Claude Code notes refreshed through 2.1.273** (#594, #595,
  #596): version notes only; the `/effort` vocabulary and extended-thinking
  controls are unchanged.

### Fixed

- **Roadmap templates: "done" means done — no more "Follow-ups" trailer.**
  0.2.32's step-completion signal told the agent to put caveats and newly
  found issues in a "Follow-ups (non-blocking)" note *after* the "Step N is
  complete" line. In practice every completion arrived with a paragraph of
  undisposed findings, which reads as "not actually done". Stage 6 in both
  templates (STYLE RULES, the Overview lifecycle, and the per-step XML
  `<lifecycle>` block) is now dispose-before-declare: every finding reaches
  its Triage destination first — a note for a later step is edited into
  that step's `<task>` block, a judgement call goes in the PR body, a bug is
  fixed or is an issue number — and a finding that is only described counts
  as an unmet criterion. The completion line is the last line of the
  response; nothing follows it. The final QA step gains a "Phase closed,
  nothing carried" criterion and the phase-level line "Phase N is complete.
  You can now move on to Phase N+1." `tests/test_roadmap_templates.py`
  guards the wording in both templates.

## [0.2.33] — 2026-09-12

### Fixed

- **The cost scale still priced Claude Sonnet 5 at $3/$15 (High).** 0.2.31
  corrected the selector to Anthropic's $2/$10, but the bundled
  `model-tier-cost-scale.md` — which the recommender prompt also carries —
  kept the stale row and a "launch promotion through August 31, 2026" note,
  so the engine was reading two contradictory prices for the same model. The
  row now reads $2/$10 (Medium), the promotion clause is retired, and the
  selector's `pricing-notes` are re-synced byte-for-byte with the Notes
  column.

### Added

- **Muse Spark 1.3 and GPT-5.1 Codex Mini enter the catalog** (49 models).
  Muse Spark 1.3 is the first Meta model — a new "API Pool — Meta"
  cost-scale section and a `us` row in the provider-jurisdiction table come
  with it — at $1.25/$4.25 (low tier) with placeholder B ratings pending
  editorial review. GPT-5.1 Codex Mini lands at $0.25/$2.00 (low tier, hidden by
  default on the aggregator) with placeholder ratings set one tier below
  `gpt-5.1-codex` on coding and two below on planning/agentic per the
  catalog's Mini-variant convention, speed S. It is deliberately NOT an
  S-tier coder: the refresh had inherited the parent's S rating and made the
  Mini the cost tie-breaker favourite for S-tier coding picks, which the
  audit reverted until a head-to-head says otherwise.

### Changed

- **Subscription-tier descriptions refreshed (reviewed 2026-09-10):** Claude
  Pro names Opus 5 / Sonnet 5 / Fable 5.1; ChatGPT Plus and Pro name the
  GPT-5.6 family. The classification audit adds Fable 5.1, Grok 4.6, and
  Gemini 3.7/3.8 Flash and marks the GPT-5.6 Sol/Terra tier moves resolved.
- **Held back:** DeepSeek's page replaced `deepseek-v4-flash` with a new
  `deepseek-flash` (V4.1-Flash, $0.15/$0.60) slug. The provider snapshot is
  kept at its previous state until the successor is added and V4 Flash is
  retired together (#583); `deepseek-v4-flash` stays priced from the
  aggregator mirror meanwhile.

## [0.2.32] — 2026-09-12

### Added

- **The roadmap templates gain worktree, release & deployment, defect-triage,
  and operations strategies.** The bundled project template's §5
  Cross-Cutting Concerns previously carried a branch strategy and a per-step
  security gate but stopped at squash-merge. It now adds a "Worktree
  strategy" (one working tree by default; `git worktree add` is sanctioned
  for exactly three cases — a hotfix interrupting a step, steps the
  sequencing diagram draws in parallel, and worktree-isolated subagents —
  with location, bootstrap, and retirement rules; `git branch -D` refuses a
  branch still checked out in a worktree, so Stage 5 removes the worktree
  first), a "Release & deployment strategy" (merged is not deployed and
  deployed is not released: a deployable-surfaces table, staged rollout, a
  readiness gate before irreversible cutovers, secrets proven by an
  authenticated round-trip, migrations on the deploy path, post-deploy
  verification, rollback, and version floors), a "Defect handling & triage"
  section (spec rot, upstream gap, implementation bug, architectural
  question, process improvement, security finding — one destination each,
  plus scope discipline, track-before-defer, verify-the-close, and
  prevent-the-class), and an "Operations & observability strategy" (health
  signals, a heartbeat for scheduled automation, a ledger and cap for metered
  dependencies, runbooks, and an alarm-must-fire acceptance rule). The
  per-step security gate gains rule 5: the CI/CD pipeline is a trust
  boundary (SHA-pinned actions, least-privilege permissions, OIDC publish,
  protected environments, no secrets on untrusted triggers). The phase
  template mirrors all of it: "Worktree rule", "Deploy-and-verify rule", and
  "Triage rule" paragraphs in the Overview, a `**Deploys:**` line on every
  step, Stage 1/4/5 hooks in both the prose lifecycle and the per-step XML
  `<lifecycle>` block, a "Deployed & verified" acceptance bullet whenever a
  step's merge reaches a deployed surface, and an operations bullet on the
  final QA step.
- **Phase template: an explicit step-completion signal.** Stage 6 of the
  step lifecycle now requires the agent to end its final response with the
  verbatim line "Step N is complete. You can now move on to Step N+1." — and
  only once the PR is merged and every acceptance criterion is affirmatively
  met. Caveats and newly found issues go in a "Follow-ups (non-blocking)"
  note after that line, never around it; an unmet criterion means the agent
  says the step is NOT complete and withholds the line. Operators running a
  roadmap one step per conversation get a clean stopping point instead of
  an "are we done?" round-trip.

### Changed

- **Claude Code surface parameters catch up through 2.1.269.** 2.1.263 to
  2.1.266 change nothing on the effort/thinking surface. 2.1.267 adds a
  `maxEffortLevel` setting (top-level or per model under `modelSettings`)
  that caps the reachable effort level on every provider, including Bedrock,
  Vertex, and Foundry; the selector documents it as an admin upper bound on
  the existing `/effort` vocabulary, not a new dial. It also fixes `effort:`
  frontmatter on custom commands, skills, and subagents being ignored on
  models whose default effort is still pinned. 2.1.269 adds
  `CLAUDE_CODE_WORKFLOW_MAX_CONCURRENT_AGENTS` (1–256) to raise the Workflow
  tool's per-run concurrent-agent cap; it does not change the `/effort`
  vocabulary or the `ORCHESTRATION` mapping.
- **Fable 5 and Fable 5.1 may now map to `THINKING: Off`.** The selector
  previously said both models could not disable extended thinking and
  forbade emitting `Off` for them; Anthropic's model-config docs list no
  model under `cannot_disable_on`, so the tracker reconciled the rule to
  match the docs. Flagged for editorial confirmation against Anthropic's own
  model pages.
- **Gemini 3.7 Flash and 3.8 Flash thinking levels** are recorded as
  low/medium/high without `minimal`, and the Flash-line models that do expose
  `minimal` are now listed by name.
- **DeepSeek `reasoning_effort` gains `low`** alongside `high` and `max` on
  the deepseek-api method.
- **Catalog refresh retires superseded models automatically.** The removal
  rule the catalog cron follows moved from MAY to MUST: when a same-series
  successor is available at equal or lower output price, the predecessor is
  retired in the same refresh, with `flash` and `fable` added to the
  variant-tier list so those lines stop reading as ambiguous series. Two
  guards land with it: retirement is deferred when the successor is benched
  in `infra/model-availability.json`, and a new gate check (G6) makes it
  fatal to retire a model that is itself benched, since the runtime override
  references ids by name and would silently become a no-op. No model left
  the catalog between 0.2.31 and 0.2.32.

## [0.2.31] — 2026-09-05

### Fixed

- **Claude Sonnet 5 was priced 50% too high.** The catalog carried $3/$15 per
  Mtok from the aggregator mirror; Anthropic's own pricing page lists $2/$10,
  and has since the launch promotion became the standard rate. The model moves
  from the high cost tier to medium as a result. Two silent failures hid it:
  `update/extract_anthropic_catalog.py` had been raising on every run since
  Anthropic restyled a table header (`Base Input Tokens` -> `Base input
  tokens`) against a case-sensitive anchor check, and the catalog cron's
  per-provider fail-open swallowed the error; and `claude-opus-5`,
  `claude-sonnet-5` and `claude-fable-5.1` were never added to that
  extractor's name map, so no Anthropic price the selector quotes for them was
  ever reconciled against Anthropic's own page.
- **The refresh crons were failing daily and nothing said so.** The catalog
  cron had failed 15 days running and the Claude Code cron 24, both because
  their shared output ceiling (`max_tokens = 64000`) had grown too small for
  the payloads they emit — measured at 66,690 and 64,099 output tokens. The
  staleness guard that should have caught it ran as a per-PR test, so it
  turned every pull request red, including the ones that would fix the crons.
- **A `>` in provider prose deleted catalog entries.** Six modules each
  carried their own element regex that could not span a `>`. Cursor's
  "long context (>272k)" note dropped `gpt-5.6-sol`, `gpt-5.6-terra` and
  `gpt-5.6-luna` from `catalog.json`; Anthropic's `/advisor <model>` dropped
  the entire Claude Code platform. Element matching is now shared, quote-aware,
  and fatal when a parse loses an entry.

### Added

- **Claude Fable 5.1, Grok 4.6, Gemini 3.7 Flash and Gemini 3.8 Flash enter the
  catalog**, which now carries 47 models across
  15 access methods. Tier ratings are inherited from
  each model's series predecessor and flagged for editorial review.
- **`.github/workflows/cron-health.yml`**: a daily alarm that checks every
  scheduled cron's last completed run *and* whether an automated refresh has
  landed recently, files one deduplicated tracking issue, and closes it on
  recovery.

### Changed

- **GPT-5.6 price cuts flow through to tiers**: Sol $5/$30 -> $4/$20 (very
  high -> high), Terra $2.50/$15 -> $2/$12 (high -> medium), Luna $1/$6 ->
  $0.20/$1.20.
- **Claude Code surface parameters catch up on 24 days of releases**
  (2.1.235 - 2.1.261), including Fable 5.1 as the new default Fable.

## [0.2.30] — 2026-08-11

### Added

- **Claude Opus 5, Gemini 3.6 Flash, and Kimi K3 enter the catalog.** Opus 5
  lands in the very-high cost tier ($5/$25 per Mtok) rated S for coding,
  planning, agentic, long-context, and knowledge, grounded in AA Intelligence
  Index 60.7 (max), HLE 52.6%, and Terminal-Bench 2.1 89.1; it is reachable via
  `anthropic-api`, `claude-code`, `claude-web`, and `cursor`. Gemini 3.6 Flash
  joins the low-cost tier ($1.50/$7.50) and Kimi K3 the high-cost tier ($3/$15).
  The catalog now carries 43 models.

### Changed

- **Output contract version 2: every setting field is now PLATFORM-CONDITIONAL,
  and the reasoning LEVEL moved out of `THINKING` into a new `EFFORT` field.**
  `<output-format>` in the bundled selector now opens with
  `OUTPUT CONTRACT VERSION: 2`. A block always emits `MODEL`, `BACKUP`,
  `PLATFORM`, `CONVERSATION`, and `RATIONALE`; the runtime dials are emitted
  only where the chosen platform actually has them:
  - `MAX MODE` iff the access method's `exposes-max-mode="yes"` — today Cursor
    alone. v1 emitted the line on every block and pinned it `Off` off-Cursor,
    which is how the README's own front-page example ended up advertising
    "MAX MODE: On" under "PLATFORM: Claude Code" — a setting no Claude Code user
    can apply.
  - `EFFORT` and `THINKING` iff `exposes-thinking="yes"`. `EFFORT` carries the
    level (`Low/Medium/High/XHigh/Max/Ultracode`); `THINKING` is now a
    two-position toggle (`On`/`Off`) and never carries an effort word. v1's
    single `THINKING` field carried both meanings.
  - `ORCHESTRATION` iff `exposes-orchestration="yes"` — today Claude Code alone
    — and its value set narrows to `None`/`PerPrompt`.
  A dial the surface lacks means **the line is absent**: never `Off`, never
  `N/A`, never an em-dash. Every line a block emits must be a control the
  operator can literally set on the named platform.
- **Supersedes the 0.2.14–0.2.17 settings narrative.** Those entries describe the
  v1 axes as the intended design and now read as contradictory, so read them as
  history:
  - 0.2.15 introduced `ORCHESTRATION` with `Ultracode` among its values and
    `N/A` off Claude Code. In v2 `Ultracode` is not an orchestration value at
    all (it is the top rung of `EFFORT`), and a platform without orchestration
    omits the line instead of emitting `N/A`.
  - 0.2.16 folded `ORCHESTRATION: Ultracode` into the effort value **at the
    display layer only**, explicitly leaving the selector's vocabulary
    unchanged. v2 promotes that fold into the contract itself: `Ultracode` is an
    `EFFORT` value emitted by the selector, not a presentation-time rewrite.
  - 0.2.17 reframed a Cursor pick as `thinking: "On"` so it would not render as
    "Thinking: N/A". v2 removes the question: Cursor exposes no reasoning dial,
    so a Cursor block emits `MAX MODE` and carries no `EFFORT` or `THINKING`
    line to reframe.
  - 0.2.26's "OpenAI API renders Intelligence, not a spurious Max Mode" fix is
    now the general rule rather than a per-surface patch — no non-Cursor surface
    emits `MAX MODE` under v2.
- **Downstream parsers keyed on field names must dual-accept.** Cached engine
  responses, older `roadmodel` releases running in production, and previously
  exported offline planning kits all still emit v1 blocks. A v1-only consumer
  will not find `MAX MODE` on most v2 blocks and will mis-read a v2 `THINKING`
  value as an effort level. Treat every setting field as optional, and when
  `EFFORT` is absent but `THINKING` carries an effort word, read that as the v1
  level.
- **Platform allowlist / denylist (`<access-selection>` Step A00).**
  `user-context.md` may declare `platforms.allowed` / `platforms.excluded` —
  access-method ids applied as HARD filters before scoring, outranking the
  "never hard-exclude an unfunded access method" guardrail (an operator opting
  out of a surface is not the same as that surface being unfunded). Both keys
  are optional and an absent or empty section means "no opt-out declared", never
  "allow nothing", so existing hand-edited context files are unaffected. See
  `docs/user-context.example.md`.
- **Flat-funding gate (`<objective>`).** When the platform is
  subscription-funded, the family is covered, and the budget is not exhausted,
  the selector HOLDS the capability tier and defaults `EFFORT` to the top useful
  rung on every posture including Cost, differentiating Cost/Balanced/Quality on
  latency, context, and blast radius instead — and saying so in the RATIONALE
  when they converge rather than manufacturing a spread. Per-token paths keep
  the previous tier-down behavior.
- **User-facing docs, templates, and the planning kit follow the contract.** The
  README example, `docs/mcp-tools.md`, `docs/byo-key-setup.md`, and the roadmap
  templates now describe "`MODEL` / `BACKUP` / `PLATFORM` / `CONVERSATION` /
  `RATIONALE` plus the setting fields the chosen platform exposes" instead of a
  fixed six-field list; the phase-roadmap template's Settings-table variants
  drop Max Mode everywhere except Cursor. `scripts/export-planning-kit.sh` also
  now ships `settings-display.md`, which `roadmodel export-kit` already
  included — shell-exported kits previously carried the selector without its
  display contract.

## [0.2.29] — 2026-07-22

### Fixed

- **Rationale no longer calls the recommended model "unavailable / outside your
  access."** The `<availability-context>` substitution example literally used
  "Fable 5" as its unavailable-model example, so when the engine picked Fable 5
  it parroted the example verbatim — producing a self-contradictory rationale
  ("Fable 5 is the strongest fit … Fable 5 was outside your access and was not
  recommendable"). The example is now model-neutral, and both SAAS headers +
  the selector carry a hard guard: the RATIONALE must NEVER describe the model
  it is RETURNING (MODEL or BACKUP) as unavailable, outside access, or not
  recommendable — an availability/jurisdiction/access disclosure may name only a
  DIFFERENT, dropped model. Verified with gpt-5-mini (3/3 clean rationales on the
  Fable-5 trigger prompt).

## [0.2.28] — 2026-07-21

### Changed

- **Rationale's third segment is now `EFFORT:` (was `RUN:`).** The recommender
  answers WHAT to run and with which settings, not HOW to run it. The third
  labelled RATIONALE segment now justifies the chosen **effort/thinking level**
  for the task ("Why this effort") instead of narrating funding/how-to-invoke.
  The parser accepts the legacy `RUN:` label (mapping it to the `effort` key) so
  responses cached across the rename still parse; the web "Why {model}?" panel
  renders **The task / Why this pick / Why this effort**.

### Fixed

- **Frontier anchor: the flagship is no longer skipped for a tied sibling.** When
  the top capability tier holds two same-provider peers tied for the task (e.g.
  Anthropic's Opus 4.8 and Fable 5), the ladder now anchors QUALITY on the
  established flagship (for Anthropic, Opus 4.8) and never drops it from the
  result for a tied sibling; Fable 5 is used only when the task specifically
  favors its strengths. Fixes the case where a Quality-default hard task
  collapsed the Cost rung to a low tier and pushed Opus 4.8 out of the ladder
  entirely.

## [0.2.27] — 2026-07-19

### Fixed

- **OpenAI reasoning models (`gpt-5*`) now return output.** These models count
  reasoning tokens against `max_output_tokens`, so without a reasoning cap the
  reasoning consumed the entire budget and the recommend call returned NO visible
  text (observed: `gpt-5-mini` ~32s, empty). The OpenAI provider now forwards
  `thinking_budget` as `reasoning.effort` for `gpt-5*` models (0 → minimal, else
  low), so `gpt-5-mini` runs in ~7s and emits a valid recommendation — enabling
  GPT-5 mini as a recommender engine (best instruction-adherence + ~3× cheaper
  with OpenAI automatic prefix caching, per the differential engine eval).

## [0.2.26] — 2026-07-19

### Fixed

- **Backup resilience: a cross-provider fallback that is benched or outside the
  user's jurisdiction is now deterministically rejected** (substituted, else
  dropped) in `_base_to_payload`, closing the gap where an anonymous caller — with
  no service-side access guard — could be handed a benched or region-blocked
  backup. Adds the fail-safe `cost.model_jurisdiction` and `cost.model_id_of`
  catalog primitives.
- **A model reached via the direct OpenAI API renders its reasoning-effort dial
  (Intelligence), not a spurious "Max Mode".** OpenAI's reasoning surfaces (Codex
  and the OpenAI API) share the effort dial and expose no Max Mode, so the settings
  display no longer falls through to the Cursor-only Max Mode mapping.

### Changed

- **Consumption-headroom effort axis reaches the offline CLI + planning kit.** The
  bundled selector's objective gains a CONSUMPTION-HEADROOM override so reasoning
  effort is an axis SEPARATE from capability tier: a user whose flat subscription
  has ample usage headroom keeps effort maxed across all picks, which then differ
  by model tier alone. (The recommender service already applies this per user; this
  release carries the rule to offline consumers.)

## [0.2.25] — 2026-07-16

### Changed

- **Bundled catalog refreshed to 40 models.** The 2026-07-15 Cursor pricing-page
  refresh (the first to land after a week-long cron outage) adds Claude Sonnet 5,
  GPT-5.6 Sol / Terra / Luna, GPT-5.2 Codex, GPT-5.1 Codex Max, Kimi K2.7 Code,
  and Grok 4.5; and drops Composer 2, Composer 1.5, Grok 4.20, Grok Build 0.1,
  and Kimi K2.5, which Cursor delisted. Because the selector and `catalog.json`
  ship inside the wheel, this release is what carries those models to the CLI,
  the MCP `read_catalog`, and the recommender service.

### Fixed

- **A Cursor delisting no longer discontinues a still-available provider-direct
  model.** Cursor removed its xAI section on 2026-07-14, so the refresh applied
  the "discontinued by Cursor" rule and dropped **grok-4.3** entirely — even
  though xAI still serves it on its own API ($1.25/$2.50), i.e. it had merely
  become provider-direct-only, exactly like DeepSeek. grok-4.3 is restored and
  reachable via the `xai-api` method.

  The root cause was `catalog-xai.json` carrying `overlay_mode: price-only`
  (correct only while Grok was *on* Cursor's page), which excluded it from the
  federation overlay that re-adds DeepSeek/Mistral when the Cursor-driven
  rewrite drops them. xAI is now `overlay_mode: whole-element`, so the overlay
  owns its `<model>` element, and the refresh prompt gained an explicit
  provider-direct **exception** to the removal rule — so this cannot recur for
  any federated provider Cursor drops.

## [0.2.24] — 2026-07-16

### Added

- **`settings-display.md` — the per-surface settings contract, now shipped to
  offline consumers.** The selector emits platform-neutral axes (`MAX MODE` /
  `THINKING` / `ORCHESTRATION`); turning those into a surface's real controls
  lives in `recommend._structured_settings` and is deliberately NOT in the
  selector (the daily effort/thinking conformance tracker pins the selector's
  vocabulary and would revert it). So anything reasoning from the selector alone
  — `read_catalog` via MCP, or an exported planning kit — had no way to know the
  rules, and emitted raw selector vocabulary: e.g. `Effort: Extra High /
  Thinking: XHigh` for Claude Code, which actually folds `ORCHESTRATION:
  Ultracode` into `Effort: Ultracode` and has a Thinking **toggle** (`On`/`Off`).

  The rules are now a bundled doc:
  - `read_catalog` returns it as `settings_display_md`.
  - `roadmodel export-kit` writes `planning/settings-display.md`.
  - A conformance table in the doc is **machine-checked against
    `_structured_settings`** every test run, so the doc cannot rot.

  Covers Claude Code (Effort + Thinking, Ultracode fold, no Max Mode), Codex
  (Intelligence), Cursor (Max Mode + Thinking `On`), and every other surface
  (Max Mode + Thinking).

## [0.2.23] — 2026-07-16

### Added

- **`roadmodel setup-mcp` — one command to make roadmodel available in every
  project on a machine.** Registers this environment's `roadmodel-mcp` with
  Claude Code at `user` scope, resolving the launcher's **absolute path** from
  the interpreter's own scripts dir. That is the fix for the "term not
  recognized" failure: inside a conda env / venv the launcher is not on PATH, so
  a bare-name registration resolves to nothing from other projects.

  ```bash
  pip install -U "roadmodel[mcp]"
  roadmodel setup-mcp
  ```

  Afterwards every project — current and future — can call `read_catalog` (the
  whole selector + tier-cost scale + catalog, **offline and keyless**) with no
  per-project install and no `planning/` folder to export or refresh.
  `pip install -U "roadmodel[mcp]"` becomes the entire update story.

  Options: `--scope user|project|local` (default `user`), `--name`, `--force`
  (re-point an existing registration here), `--dry-run` (print the command).
  If the `claude` CLI isn't on PATH, it prints the exact command to run.

## [0.2.22] — 2026-07-16

### Changed

- **Provider SDKs are now an opt-in `recommend` extra, not hard dependencies.**
  `anthropic`, `openai`, and `google-genai` moved from `dependencies` to
  `optional-dependencies.recommend`; the only hard runtime dependency is now
  `click`. The offline planning-kit workflow (`export-kit`, `catalog`,
  `context`, `version`) imports none of the SDKs, so `pip install roadmodel`
  is now lightweight and does not conflict with other packages in a shared
  environment (e.g. a project pinning an older `openai`).
  - **Action required for `roadmodel recommend` users:** install the engine
    extra — `pip install "roadmodel[recommend]"`. Running `recommend` without
    it now fails with a message telling you exactly that. The `mcp` extra and
    the FastAPI service pull `recommend` in automatically.
  - Each provider already imported its SDK lazily at call time, so this is a
    packaging change only — no import-time behavior changed for offline use.

## [0.2.21] — 2026-07-16

### Fixed

- **Fable 5 is no longer benched in the bundled static availability fallback.**
  The runtime availability layer autonomously un-benched Fable 5 on 2026-07-02
  (its 2026-06-12 export-control restriction was lifted, confirmed by grounded
  AI web-search verification), so the production recommender already offers it.
  But the offline paths — the `roadmodel recommend` CLI and the exported
  planning kit (`export-kit`) — read the bundled `<availability-context>`
  cold-start fallback, which still hardcoded the bench. That fallback list is
  now empty, matching the confirmed-live runtime state, so offline
  recommendations can select Fable 5 again. (Selector data change only; the
  runtime/authoritative path was already correct.)

## [0.2.20] — 2026-07-05

### Changed

- **The same-provider BACKUP guard now SUBSTITUTES a cross-provider fallback
  instead of dropping it (0.2.17 "option A").** 0.2.19 dropped a same-maker backup
  (e.g. Fable 5 → Opus 4.8, both Anthropic) because the package couldn't see the
  user's jurisdiction. `recommend_structured` / `recommend_structured_ladder` now
  take an optional `allowed_jurisdictions`; when supplied, a flagged backup is
  replaced by `cost.suggest_cross_provider_backup(...)` — the highest pricing tier
  at or below the primary's, from a DIFFERENT maker, valid in the user's region,
  and not benched (Fable 5 → GPT-5.5; an EU-only user → a EU cross-provider model;
  a CN-only user → a CN one). It still DROPS (as in 0.2.19) when no jurisdiction is
  supplied (a region-invalid substitute is worse than none) or when no
  cross-provider candidate qualifies. The `backup_guard` payload records the
  action (`substituted` / `dropped`) + the original backup for observability.
- New `cost.suggest_cross_provider_backup(primary, *, allowed_jurisdictions,
  unavailable_models=None)`.

## [0.2.19] — 2026-07-04

### Added

- **Deterministic same-provider BACKUP guard.** 0.2.17 made the Step 7 backup a
  HARD cross-provider requirement, but only in prompt prose — and the recommender
  model's instruction-adherence isn't perfect, so it could still emit a backup
  from the SAME maker as the primary (observed: Fable 5 primary → Opus 4.8 backup,
  both Anthropic), which provides zero resilience since one provider outage takes
  out both. New `cost.model_provider(model)` resolves a model's maker from the
  catalog access methods (excluding the Cursor pool aggregator, so an Anthropic
  model reachable via Cursor still resolves to `anthropic`); `cost.same_provider`
  compares two makers, failing safe on unknowns. `recommend_structured` /
  `recommend_structured_ladder` now DROP a same-maker backup (recording the
  decision under `backup_guard`) rather than surface a misleading fallback —
  deterministic enforcement of what the prompt can only ask for. Unknown makers
  fail safe (backup kept). Mirrors the tier-ladder tier-distinctness guard.

## [0.2.18] — 2026-07-04

### Added

- **Single-call tier-ladder recommender (`recommend_ladder` /
  `recommend_structured_ladder`).** A new selector "ladder mode" emits the whole
  Cost/Balanced/Quality ladder in ONE response — the Quality pick is chosen first
  with no budget cap, then Balanced and Cost are derived as strictly-lower rungs
  (a lower pricing tier and/or effort) — instead of three independent calls that
  could collapse onto the same model. `parse_ladder_response` splits the three
  `TIER:`-labelled blocks (each parsed by the existing single-block parser, so it
  can't reintroduce parser drift), and a deterministic tier-distinctness guard
  (`_ladder_tier_guard`, backed by the new `cost.pricing_tier`) reports whether
  the ladder is healthy (no duplicate models, no rank inversion) so an embedding
  caller can fall back to the per-priority path on a collapse. Additive: the
  single-prompt and roadmap-annotation modes are unchanged.
- **`cost.pricing_tier` / `cost.pricing_tier_rank`** — resolve a model to its
  pricing tier (low / medium / high / very-high) by bucketing its catalog output
  price per `docs/model-tier-cost-scale.md`.

## [0.2.17] — 2026-07-04

### Changed

- **The BACKUP model is now a HARD cross-provider requirement.** Step 7 of the
  selection algorithm previously only *preferred* a backup from a different
  provider/family, which let same-family backups through (e.g. a Fable 5 primary
  with an Opus 4.8 backup — both Anthropic, so a single Anthropic outage takes out
  both picks). The rule is now mandatory: the BACKUP must be from a different
  provider/family than the primary, and if no different-provider model meets the
  primary's required tier the selector DROPS the tier floor to keep the backup
  cross-provider (a slightly weaker cross-provider fallback still preserves the
  resilience guarantee). `None` is emitted only when the candidate set has no
  other-provider model at all. A doc-schema prose-check guards the hard language.
- **Cursor picks now read Thinking = On with Max Mode as the dial, not
  Thinking = N/A.** Cursor's frontier models always reason, but the IDE exposes no
  thinking-level dial, so the selector emits `THINKING: N/A` for Cursor — which
  surfaced as a confusing "Thinking: N/A" beside an em-dash Effort, implying Cursor
  had no controllable settings. `_structured_settings` now reframes a Cursor pick
  as `thinking: "On"` (reasoning happens, just not user-dialable) and keeps Max
  Mode (On/Off) as its real dial. Done at the display layer, not the selector
  vocabulary, so the daily effort/thinking conformance cron can't revert it.

## [0.2.16] — 2026-07-04

### Changed

- **Ultracode is now presented as the top of Claude Code's single Effort ladder,
  not a separate "Orchestration" row.** Claude Code's UI exposes ONE effort dial —
  `Low / Medium / High / XHigh / Max / Ultracode` (Ultracode = xhigh + Dynamic
  Workflows) — plus a separate Thinking toggle; it has no standalone orchestration
  control. The 0.2.15 change surfaced `ORCHESTRATION` as its own settings row,
  which didn't match that UI and produced incoherent combos like
  "Effort: High + Orchestration: Ultracode". `_structured_settings` now FOLDS an
  `ORCHESTRATION: Ultracode` into the Claude Code **effort** value (`Effort:
  Ultracode`) and no longer emits a separate `orchestration` settings key. The
  selector's internal THINKING+ORCHESTRATION model is unchanged (it still drives
  the effort-conformance tracker, which requires Ultracode to read as a session
  setting = xhigh + workflows), so this is purely a presentation reconciliation.
- **The orchestration decision rule is budget-aware.** The selector now never
  recommends Ultracode under a Cost posture, reserves it for genuinely
  orchestration-requiring work under Balanced, and prefers it for the Quality
  posture on the most demanding tasks — so the Cost/Balanced/Quality effort tiers
  stay distinct once Ultracode is folded into the effort ladder.

## [0.2.15] — 2026-07-04

### Changed

- **The recommender now surfaces the Claude Code `ORCHESTRATION` dial as a
  settings dimension.** `ORCHESTRATION` (the Dynamic-Workflows lever —
  `None` / `PerPrompt` / `Ultracode`) was captured by the parser but silently
  dropped; it is now an optional key on the parsed response and, on the Claude
  Code path, `_structured_settings` emits an `orchestration` value (an absent /
  `None` value renders as `Standard`) so a consuming UI can show an
  Orchestration row in the comparison matrix — matching the approved
  `/recommend` mockup. It stays `N/A` (and is omitted) on non-Claude-Code
  surfaces, and remains an OPTIONAL key kept out of `_REQUIRED_KEYS`, so a
  provider that omits the line still parses.

## [0.2.14] — 2026-07-03

### Changed

- **Budget priority now steers the Cost pick by capability tier + effort, not
  just out-of-pocket price.** When a user funds a whole model family at $0 (e.g.
  claude.ai Max), list price is flat across every candidate, so the old
  "keep the $0 model, lower effort" rule let the selector hold the *frontier*
  model for all three priorities — Cost, Balanced, and Quality collapsed onto
  the same top model at max effort. The `<objective>` BUDGET-PRIORITY OVERRIDE
  and the SaaS header now instruct the `cheap` posture to pick the smallest /
  lowest-tier model that is still adequate at the lowest effort that clears the
  task — landing clearly below the Quality pick in both tier and effort — while
  Quality holds the frontier and Balanced sits between. The three picks are once
  again distinct and sensibly ordered.
- **The `RATIONALE` segments are terser.** Each of `TASK:` / `PICK:` / `RUN:`
  is now capped at one crisp sentence (~15–25 words) in the `<output-format>`
  template and the SaaS header, so the "Why this model?" panel renders compactly
  instead of a 12–15 line wall of text. The three-segment labelled format,
  `parse_response` regex, `_REQUIRED_KEYS`, and the drift guard are unchanged.

## [0.2.13] — 2026-07-03

### Changed

- **The selector emits its `RATIONALE` as three labelled segments** — `TASK:` /
  `PICK:` / `RUN:` — so a consuming UI can render sub-headed sections ("The task
  / Why this pick / How to run it") instead of one prose blob. `recommend_structured`
  parses them best-effort into a new `rationale_sections` payload field. The
  single `RATIONALE` field stays required and its `parse_response` regex,
  `_REQUIRED_KEYS`, and the parser-drift guard are unchanged, so a model that
  ignores the labelled format still returns a valid recommendation — purely
  additive, with no new failure path (the Gemini instruction-adherence safety
  net). The FastAPI wrapper carries `rationale_sections` across the service
  boundary on `RecommendResponse` (absent → `None`).

## [0.2.12] — 2026-07-02

### Changed

- **Runtime model availability can now be authoritative.** `build_prompt`,
  `recommend`, and `recommend_structured` gain an `availability_authoritative`
  keyword. When an embedding caller (the SaaS service) passes it `True` — meaning
  it read the live availability source successfully — the supplied
  `unavailable_models` list is treated as the COMPLETE current unavailable set and
  SUPERSEDES the bundled `<availability-context>` defaults: a catalogued model
  absent from the list is available even if the static block names it. This lets a
  model whose provider access is RESTORED become recommendable again without a
  package release. The default (`False`) preserves the prior additive behavior —
  the runtime list can only ADD exclusions on top of the static defaults — so
  every CLI/MCP/direct caller is unchanged, and a caller whose availability read
  fails stays fail-closed on the static defaults.
- **`<availability-context>` reworded as a fail-closed cold-start fallback.** The
  bundled unavailable list (e.g. an export-controlled model) is now documented as
  the default that applies only when no authoritative runtime override is supplied,
  rather than a hardcode that must be hand-edited to lift. When the runtime override
  is authoritative it wins; the static list is the safety net for when the
  availability service is unreachable.

## [0.2.11] — 2026-06-29

### Changed

- **The recommender can now recommend `Max` reasoning effort.** The selector's
  structured `THINKING` output field gains a `Max` state above `XHigh`
  (`Off / Low / Medium / High / XHigh / Max / N/A`), so it can surface Claude
  Code's top `/effort` level on models that expose a `max` step above `xhigh`
  (Opus 4.7, Opus 4.8, Fable 5). The selection algorithm reaches `Max` on those
  models for the most demanding tasks or under a Quality budget posture, and
  never under a Cost posture (where effort is held to the lowest level that
  clears the task). Faithful normalization: a model whose top is `max` with no
  `xhigh` step (Opus 4.6, Sonnet 4.6) and DeepSeek (no `xhigh` step) keep
  `max → XHigh`; providers that top out at `xhigh` (OpenAI) or `high` (Gemini,
  Mistral) are unchanged. Tracker prompts were updated so a daily refresh does
  not revert the new state. (Ultracode remains a separate `ORCHESTRATION` axis —
  a follow-up.)

## [0.2.10] — 2026-06-28

### Added

- **`roadmodel export-kit`.** New CLI command that exports the bundled planning
  kit — phase/project roadmap templates and the how-to — to a target directory
  for cross-platform use (`--force` to overwrite, optional user-context
  override) (#295).

### Changed

- **Budget-priority steering in the selector prompt.** The `<objective>` now
  honors a per-request "Budget priority and speed posture" declared in the
  appended user-context — `cheap` (Cost), `balanced` (Balanced), `best`
  (Quality) — each applying a distinct quality-vs-cost rule that overrides the
  default quality-first posture. **Cost is funding-aware:** when the
  user-context's held subscriptions fund a capable model at $0, Cost keeps that
  model and lowers reasoning effort/thinking rather than switching to a
  cheaper-tier model the user pays per-token for (the one scoped exception to
  "funding changes only the platform, never the model"); reasoning effort
  becomes the cost-vs-quality axis when the model is held. No-op when no posture
  is declared, so every CLI/MCP call is unchanged.
- **BACKUP model in the `recommend` text output.** The CLI now renders the
  fallback model when the selector emits one (#293).
- Refreshed the bundled catalog (models, pricing, availability).

## [0.2.9] — 2026-06-15

### Added

- **Runtime availability hook.** `recommend`, `recommend_structured`, and
  `build_prompt` gain an optional `unavailable_models: list[str] | None` keyword.
  When supplied, the listed model ids are injected as a **runtime Step 0a
  override** layered on top of the bundled `<availability-context>` defaults —
  the recommender never returns them as MODEL or BACKUP. This lets an embedding
  caller (the roadmodel.ai service) bench or un-bench a model from a runtime
  source — e.g. a provider-availability probe — **without a package release**.
  `None`/empty (the default, and every CLI/MCP call) is a no-op, so behavior is
  unchanged unless a caller opts in.

## [0.2.8] — 2026-06-14

### Changed

- **The recommender no longer recommends unavailable models.** The bundled
  `model-selector.txt` gains an editorial `<availability-context>` block and a
  `<selection-algorithm>` **Step 0a** pre-filter (mirroring the jurisdiction
  filter) that drops listed model ids from the candidate set before quality
  ranking. **`claude-fable-5` (Claude Fable 5) is marked unavailable** —
  Anthropic suspended access on 2026-06-12 under a US export-control directive —
  so the recommender returns the next-best available model instead. The model's
  catalog entry and tier ratings are retained for reference; it is excluded only
  at selection time, so re-enabling is a one-line edit (#276).

### Added

- **Optional `BACKUP` recommendation field.** The bundled selector's
  `<output-format>` now emits a `BACKUP` line (**Step 7** of the selection
  algorithm) naming the next-best *available* model — preferably a different
  provider/family — to fall back to when the primary is unavailable to the user.
  `parse_response` captures it as an OPTIONAL field (kept out of
  `_REQUIRED_KEYS`, mirroring `ORCHESTRATION`), so a provider that omits it or
  emits `None` still parses with no error; `recommend_structured` surfaces it
  when present (#277).

  Like all bundled-selector changes, both of the above reach the recommendation
  LLM only via this release.

## [0.2.7] — 2026-06-13

### Changed

- The bundled `model-selector.txt` now carries the **bias-not-gate**
  funding-aware `<access-selection>` prose (Phase 4.8 T2b). The recommender
  builds its prompt from the package-bundled selector, so this prose only
  reaches the recommendation LLM via a release — `0.2.6` still shipped the
  prior hard-gating prose. The softened algorithm:
  - **Step B** tags each access method funded/unfunded and **never drops**
    an unfunded one (it is a valid platform that simply costs real money);
    funding never changes the chosen MODEL.
  - **Step C** picks the cheapest path and, when no funded method reaches
    the chosen model, **still recommends that model** via its cheapest
    access method and discloses the pay-per-token spend in the rationale.
  - **Guardrails** prefer a funded surface only to break an exact quality
    tie and never downgrade the model to avoid spend. Jurisdiction remains
    the one hard filter (a compliance constraint, not a cost one).

  No engine, model, cost, or API change — only the bundled selector text
  (and the regenerated `model-selector.md` / `catalog.json`, whose diff is
  limited to the source hash). Pairs with the service-side per-user funding
  context (`user_context_text`, added in `0.2.6`) so model SELECTION honors
  each user's declared funding without excluding the best model (#163).

## [0.2.6] — 2026-06-13

### Added

- Optional `user_context_text: str | None` keyword on
  `roadmodel.recommend.recommend` and
  `roadmodel.recommend.recommend_structured`. When provided, the supplied
  text is used verbatim as the user-context section of the system prompt and
  the `config.user_context_path` file read is **skipped**; when `None` (the
  default, and every CLI/MCP call) behavior is unchanged — the on-disk
  user-context file is read exactly as before. This lets an embedding caller
  (the roadmodel.ai SaaS service) inject a **per-request, per-user** funding
  context — the user's held subscriptions and enabled API providers — so the
  selector can prefer a model the user already funds at $0 on a quality tie,
  instead of always seeing one static bundled user-context. No engine, model,
  cost, or prompt-template change; purely an additive, backward-compatible
  API surface.

## [0.2.5] — 2026-06-06

### Changed

- `roadmodel.recommend.build_prompt` hardens the SaaS recommender system
  prompt so the recommender follows the selector spec instead of performing
  the user's task:
  - **Strips the bundled `model-selector.txt` `<instruction>`/`<usage>`
    blocks** from the assembled system prompt. Those blocks frame the file's
    IDE roadmap-*annotation* mode ("Execute the requested task in full … the
    AI performs the task"), which pushed the recommender to write the user's
    study plan / poem / proof inside the `RATIONALE`. The bundled file is left
    untouched, so the IDE / Claude Code path keeps the full framing (#187).
  - **Front-loads a hardened header** restating the rules the recommender
    model most often violates against the deep spec: quality-over-cost (no
    cost-demotion below the top reachable tier, #185), the funded-platform
    preference order (#186), `THINKING: N/A` on surfaces that expose no
    thinking dial (#188), and strict PRIMARY-category classification (#189).
  - **Wraps the user prompt** in `<task-to-classify>` so the model reads it
    as delimited input rather than an instruction to execute.

  No engine, model, or cost change — the free-tier recommender still runs the
  same provider; only the prompt text changes. Validated against Gemini 2.5
  Flash (prod params, repeated runs): task-execution leak eliminated,
  quality-undershoots corrected to the top reachable tier, platform routing
  moved to the $0-funded surfaces, and run-to-run pick determinism improved.

## [0.2.4] — 2026-06-04

### Added

- Optional `temperature: float | None` keyword on
  `roadmodel.recommend.recommend` and
  `roadmodel.recommend.recommend_structured`, plumbed through the
  `ProviderAdapter` Protocol (mirrors the `0.2.3` `thinking_budget`
  work). When set, `providers.google` forwards it to the Gemini SDK as
  `config.temperature`; the guard uses `is not None`, so `temperature=0.0`
  (greedy/deterministic) is honored rather than dropped.
  `providers.anthropic` and `providers.openai` accept the keyword for
  Protocol parity but do not forward it. When unset, every provider keeps
  its prior behavior exactly, so this is a no-op until a caller opts in.

  Motivation: the free-tier recommender ran Gemini at its default sampling
  temperature (~1.0), so the same `task_description` returned different
  model picks run-to-run (a production dogfooding sweep saw ~25% of
  identical requests flip to a different model). Callers can now pin a low
  or zero temperature for consistent recommendations (#176).

- `roadmodel.cost.canonical_model_name` and
  `roadmodel.cost.canonical_platform_name`: resolve a model or
  access-method **id-or-name** to its catalog display name, returning the
  input unchanged on any catalog miss (never raise) (#174).

### Changed

- `recommend_structured` now canonicalizes the recommended model and
  platform to their catalog display names before building the payload (and
  reuses them for the cost estimate + comparison-table calls). The selector
  LLM emits either the catalog id/slug or the display name freely, which
  made the response header (raw) disagree with the cost/comparison table
  (catalog-canonical) within one response and risked silently dropping the
  cost panel on an unrecognized label. Falls back to the raw value on a
  catalog miss (#174).

## [0.2.3] — 2026-06-01

### Added

- Optional `thinking_budget: int | None` keyword on
  `roadmodel.recommend.recommend` and
  `roadmodel.recommend.recommend_structured`, plumbed through the
  `ProviderAdapter` Protocol. When set, `providers.google` forwards it
  to the Gemini SDK as `config.thinking_config.thinking_budget`
  (`0` disables Gemini's default reasoning entirely; a small value
  bounds it). The guard uses `is not None`, so `thinking_budget=0` is
  honored rather than dropped. `providers.anthropic` and
  `providers.openai` accept the keyword for Protocol parity but do not
  forward it — Anthropic extended-thinking has different semantics
  (and the recommender response shape does not tolerate small caps on
  Anthropic), and OpenAI uses `reasoning.effort`; wiring those is
  out of scope here. When unset, every provider keeps its prior
  behavior exactly, so this release is a no-op until a caller opts in.

  Motivation: Gemini 2.5 Flash reasons by default, and those reasoning
  tokens are decoded before — and counted against the budget of — the
  visible answer. That is the dominant term in the recommender's
  warm-path latency (a clean production baseline measured a P50 of
  ~13 s, with the Gemini call accounting for ~99.7 % of total time).
  `thinking_budget` is the lever to bring that down; it also explains
  why the 0.2.1 `max_output_tokens` cap alone could not fix the
  latency without truncating the response.

## [0.2.2] — 2026-05-31

### Fixed

- **Production hotfix:** `roadmodel.recommend.parse_response` now
  accepts responses that include the optional `ORCHESTRATION` row
  introduced by the selector's Ultracode dimension (added to the
  bundled `model-selector.txt` via the SaaS-facing PR that
  documents Claude Code's Ultracode effort level). Without this
  fix, both Gemini 2.5 Flash and Anthropic Haiku 4.5 emit
  responses matching the new schema (a six-field block plus an
  ORCHESTRATION line between THINKING and CONVERSATION), and the
  parser rejected every one as `MalformedResponseError`. Every
  `/api/recommend` call from `roadmodel-service` returned 500.
  The fix wraps the new line in a non-capturing optional regex
  group so both old (no ORCHESTRATION) and new (with
  ORCHESTRATION) responses parse. The captured value is consumed
  silently — surfacing it via `recommend_structured` is a
  separate change.

## [0.2.1] — 2026-05-31

### Added

- Optional `max_output_tokens: int | None` keyword on
  `roadmodel.recommend.recommend` and
  `roadmodel.recommend.recommend_structured`, threaded through every
  bundled provider adapter (`providers.google`,
  `providers.anthropic`, `providers.openai`) and the
  `ProviderAdapter` Protocol. When unset, each provider keeps its
  prior default (Google: SDK default 8192, Anthropic: 4096, OpenAI:
  SDK default). When set, it is forwarded as
  `config.max_output_tokens` to Gemini, `max_tokens` to Anthropic,
  and `max_output_tokens` to the OpenAI Responses API. Caller
  motivation: Phase 4 Step 7 warm-path latency profiling against
  `/api/recommend` showed `service_provider_ms` P50 = 17,014 ms
  (5.7× over the ≤ 3000 ms budget); capping the Gemini Flash output
  at 1,024 tokens cuts decode-time without truncating the
  recommender's six-field response. The service-side uptake (passing
  `max_output_tokens=1024` from `roadmodel-service` plus bumping the
  package pin) ships in a follow-up PR after this 0.2.1 PyPI publish
  lands (chicken-and-egg: Vercel deploys can't install a pre-PyPI
  version). See `docs/phase04-latency-findings.md`.

## [0.2.0] — 2026-05-17

### Added

- Structured output schema on `roadmodel recommend` (model, platform,
  per-surface `settings`, rationale, conversation, and optional cost
  fields). Use `--legacy` to keep the v0.1.x six-field block; use
  `--output json` (or `--json`) for JSON with 2-space indent.
- `roadmodel cost` subcommand for ad-hoc session cost estimates from
  the bundled catalog (`--model`, `--platform`, token counts,
  optional `--max-mode`, `--output text|json`).
- Bundled `catalog.json` with machine-readable per-model pricing,
  tier ratings, access methods, Max Mode rules, and subscription tiers
  (see Step 1 of the phase roadmap).
- `roadmodel-mcp` MCP server entry point and `roadmodel[mcp]` install
  extra (see Step 4 of the phase roadmap).
- `docs/mcp-setup.md`, `docs/mcp-tools.md`, and `docs/catalog-refresh.md`
  (see Steps 1 and 5 of the phase roadmap).

## [0.1.2] — 2026-05-15

### Fixed

- `roadmodel recommend --file <path>` now validates that the file
  exists at argument-parse time and exits 2 with
  `Invalid value for '--file': File '<path>' does not exist.` —
  consistent with the other Click-validated usage errors. Previously
  a missing path surfaced the raw `FileNotFoundError` as
  `Unexpected error: [Errno 2] No such file or directory: '<path>'`
  with exit 1.
- `roadmodel recommend --provider <X>` with no matching
  `<X>_API_KEY` now reports the specific provider and env var:
  `Provider '<X>' selected but <X>_API_KEY is not set. Try: export <X>_API_KEY=...`.
  Previously the CLI emitted the generic three-key message even when
  the user had explicitly selected a single provider, which obscured
  the actual problem. The implicit-fallback path (no `--provider`
  and no `ROADMODEL_PROVIDER`) still emits the original three-key
  message.

## [0.1.1] — 2026-05-15

### Security

- Drop the implicit repo-walk fallback in `user_context.resolve()`. The
  prior behavior walked up to the nearest `.git` and treated
  `docs/user-context.md` from that repo as a fallback candidate, which
  meant a user running `roadmodel` inside an attacker-controlled repo
  before bootstrapping their own user-context could have had that
  repo's file sent to their provider. The supported overrides
  (`--user-context`, `ROADMODEL_USER_CONTEXT`, the XDG default path)
  are unchanged.
- Mask `api_key` in `Config.__repr__` so traceback formatters that
  render local variables cannot inadvertently expose the key.
- Bootstrap `user-context.md` atomically with `0o600` via `os.open`
  (no write-then-chmod race window) and tighten the parent directory
  to `0o700` when newly created.
- Replace `f"... failed: {exc}"` with `f"... failed ({type(exc).__name__})."`
  in the provider bare-`except` fallbacks so future SDK exception
  messages cannot accidentally leak request metadata via error
  strings.

## [0.1.0] — 2026-05-15

### Added

- Initial open-source release of the roadmodel CLI.
- `roadmodel recommend` with `--file`, `--json`, `--provider`,
  `--model`, and `--user-context` flags.
- `roadmodel catalog show` and `roadmodel catalog path` (with
  `--doc tier-cost-scale` to target the per-token price doc instead
  of the default `model-selector.txt`).
- `roadmodel context show`, `roadmodel context path`, and
  `roadmodel context init` for managing the user-specific
  `user-context.md`.
- Six-field response parser (`MODEL` / `PLATFORM` / `MAX MODE` /
  `THINKING` / `CONVERSATION` / `RATIONALE`) matching the
  `model-selector.txt` `<output-format>` specification.
- First-run bootstrap of `~/.config/roadmodel/user-context.md` (or
  `$XDG_CONFIG_HOME/roadmodel/user-context.md` when `XDG_CONFIG_HOME`
  is set) from a bundled template.
- Provider adapters for Anthropic, OpenAI, and Google.
- Bundled `model-selector.txt`, `model-tier-cost-scale.md`, and
  `user-context.example.md` as package data.

### Changed

- Project renamed from `model-selector` to `roadmodel`.

[0.1.0]: https://github.com/nathanramoscfa/roadmodel/releases/tag/v0.1.0
