# Benchmarks & ratings

roadmodel recommends a model by scoring each catalogued model's **per-category
capability** and grounding the choice in public benchmarks. This page explains the
rating scale the recommender uses and the benchmarks it cites in its rationale.

> The app surfaces the same content on its in-product docs page and inline in every
> recommendation's rationale (each benchmark term links to its source). The glossary
> that powers those links is the source of truth; a test keeps this doc in sync.

## Rating scale

The catalog and recommendation cards show five grades on an **S → D** scale.
They cover **coding, planning, agentic work, knowledge and speed**.
**S** is the top "tier-list" rank, a step above A (the gaming convention for the
genuine best), then A, B, C, D:

| Rating | Meaning |
|:------:|---------|
| **S** | Frontier-class: at or within reach of the best in this category on the cited benchmarks — a class several models can share, so compare within it by the benchmark figures. |
| **A** | Strong, reliable, near-frontier. |
| **B** | Competent. |
| **C** | Limited — usable only for trivial work. |
| **D** | Not suited for this category. |

The selection algorithm reads the prompt's complexity to set a **minimum required
rating** (High → S, Medium → A, Low → B) in the prompt's primary category, then picks
the highest-rated *available* model that clears the bar, breaking ties by the
secondary category and finally by cost. Five ratings (coding, planning, agentic,
knowledge, speed) are measured from open-licensed (CC-BY 4.0) Epoch AI and LMArena
feeds plus first-party API throughput:

| Grade | What it measures | How it becomes a letter |
|---|---|---|
| **Coding** | LMArena WebDev and LMArena Agent, averaged | Gap to the leader in LMArena points |
| **Planning** | Epoch Capabilities Index (ECI) | Gap to the highest ECI |
| **Agentic** | LMArena Agent | Gap to the leader in LMArena points |
| **Knowledge** | Epoch AI's GPQA Diamond and SimpleQA Verified runs, averaged by rank, near-equal scores tied | Rank: of every 40 measured models, 8 S, 19 A, 6 B, 2 C, the rest D |
| **Speed** | First-party output tokens per second | S from 150, A from 100, B from 50, C from 25, else D |

| Gap to the leader | S | A | B | C | D |
|---|:-:|:-:|:-:|:-:|:-:|
| **Planning** (ECI points) | up to 5 | up to 15 | up to 25 | up to 35 | more |
| **Coding, Agentic** (LMArena points) | up to 10 | up to 20 | up to 30 | up to 40 | more |

An LMArena point is one point of LMArena Agent, or ten of LMArena WebDev's Elo rating:
the two boards spread the models about equally that way. Planning reads ECI, Epoch AI's
continuous cross-benchmark index, since no single benchmark tests planning alone.

**Why can a model with a higher ECI have a lower letter?** ECI is one overall result
across many benchmarks, the Score sets that result against the model's price, and each
letter grades one task. A model can lead overall and trail on agentic work. The gap to
the leader, rather than a fixed share of models per letter, keeps near-ties together:
two models a point apart get different letters only when a band's edge falls between them.

Knowledge ranks instead, because the best models all score close to 100% on GPQA Diamond.
There, two scores tie when the test cannot tell them apart: when they differ by no more than
one standard error of their difference, given that GPQA Diamond asks 198 questions and
SimpleQA Verified 1,000. Near 95% on GPQA Diamond that is about two points. A tied model
counts as half a win, so one or two questions cannot carry a model past several others.

A model often lacks a result that one of its letters needs. roadmodel then estimates the
missing figure and applies the same rule:

1. A model with no ECI of its own takes the figure its launch benchmarks give, placed on
   the same scale. LMArena WebDev is an Elo rating that no launch benchmark maps to, so
   coding uses the rating of the version the model follows. That rating rose in all 11
   version-to-version steps measured by December 2026. Speed likewise uses the measured
   speed of the version the model follows.
2. Any figure still missing is read from the model's ECI: what measured models at that
   ECI typically score, by a Theil-Sen line, and never above the best measured result.
   With known results hidden, this gave the exact letter in 47 of 67 cases and was at
   most one letter off in 65.

A measured figure always stands, and an estimate never moves another model's letter. A
model with no ECI, measured or estimated, keeps the letter the daily catalog automation
gave it, at most A. A model an outside host serves (gpt-oss on Groq) is lettered for that
host's speed.

LMArena picks the effort each model is tested at, and it is not always the highest.
Compared as they stand, a model tested at High would look weaker than it is beside one
tested at Max. So a score from a lower effort is first read at the model's highest
measured one, by what one effort level is worth on that board: the median difference per
level over the models it tested at two efforts. The **Benchmark scores** view keeps every
score as LMArena measured it, and the grade's card shows both figures. The recommender
reads the scores the same way.

## How much evidence supports a grade?

A **filled** letter is measured on every required input. A **solid outline**
means partially measured. A **dashed outline** means estimated with no direct
result for this category. Both outlined grades still rely on an estimate.
Hover or focus the letter to see the available results, the missing inputs
and how the catalog chose the letter.

For example, GPQA Diamond alone cannot give a measured Knowledge rank: the card shows
that result and estimates SimpleQA Verified from the model's ECI. A model with
only [Arena Text Factuality](https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset)
has related evidence and zero of the two required results. That test includes
user preference and fact checks. Likewise, Arena Coding compares coding
answers and cannot replace WebDev or Agent. Both supplemental scores carry
zero weight. The Speed card distinguishes a timing on another route from
a measurement on the catalog host. A run at another effort never counts
as a direct measurement at the selected effort. A headline grade counts every
required test as measured, and its card says so where LMArena ran one at a lower
effort.

The daily benchmark refresh reports coverage for the default catalog,
lists gaps for each model and flags lost evidence. Only complete results
enter the measured comparison group. A new complete pair automatically
replaces the estimate on refresh.

## Input requirements

Expand a model to see its image input support and largest reported context
window in tokens. [OpenRouter](https://openrouter.ai/api/v1/models) lists
these by route. One image-capable route establishes support. We mark a model
unsupported only when all its listed routes explicitly exclude images or
the provider documents that restriction, as
[Cursor does for Composer 2.5](https://forum.cursor.com/t/composer-2-5-forcing-me-to-use-a-higher-paying-model-due-to-an-error/164684/5).
Missing information reads “Not listed”. The platform you use may set lower
limits. A window size describes capacity. It cannot tell you how accurately a
model uses a long document.

The selector retains its separate task types and eligibility rules for media
and long inputs. Input facts do not affect the catalog Score or the frontier.
We retired the [Vision and Long ctx tests](archive/capability-tests/long-context.md)
when many models tied at the ceiling. Their results have no weight in the grades.

## Requirements for a new graded category

Before adding a column, document all six checks in the change that adds it.

1. Identify an independent publisher and a maintained feed of model results.
2. Verify commercial use and redistribution of the **results** and record the
   license, attribution and any transformations. A code license alone is insufficient.
3. Match exact versions for at least 90% of applicable current models. Report
   the numerator, denominator and exclusions across the full catalog. Estimates
   do not count as coverage.
4. Show the score distribution, ties and uncertainty among leading models.
   Results must meaningfully distinguish them before grading.
5. Demonstrate automated refreshes for newly released models without maintaining
   a separate evaluation suite or paying to run the benchmark ourselves.
6. Publish the inputs, comparison group, thresholds and tie rules so readers
   can reproduce each grade from its card.

## Benchmarks

The recommender grounds its rationale in these leaderboards.

| Benchmark | What it measures | Source |
|-----------|------------------|--------|
| Epoch Capabilities Index | Epoch AI's continuous cross-benchmark capability index linking evaluations onto one scale (CC-BY 4.0) | <https://epoch.ai/benchmarks> |
| LMArena | Blind human-preference Elo and agent leaderboards across Text, WebDev, Agent, and Vision (CC-BY 4.0) | <https://lmarena.ai/> |
| SimpleQA Verified | Short factual recall questions testing calibrated knowledge without web access | <https://epoch.ai/benchmarks> |
| FrontierMath | Research-grade unpublished mathematics benchmark run first-party by Epoch AI | <https://epoch.ai/benchmarks> |
| Aider polyglot | Coding across C++, Go, Java, JavaScript, Python, Rust | <https://aider.chat/docs/leaderboards/> |
| SWE-bench Verified | Real GitHub issues (500-instance human-filtered subset) — the gold standard for software-engineering capability | <https://www.swebench.com/> |
| LiveCodeBench | Contamination-free coding with rolling problems from LeetCode / AtCoder / Codeforces | <https://livecodebench.github.io/> |
| τ²-bench | Agentic / tool-use benchmark with a real tool–agent–user loop (airline, retail, banking) | <https://github.com/sierra-research/tau2-bench> |
| LiveBench | Contamination-resistant multi-domain benchmark | <https://livebench.ai/> |
| Terminal-Bench | Terminal and agent task-execution benchmark | <https://www.tbench.ai/> |
| GPQA Diamond | Graduate-level science-reasoning benchmark | <https://github.com/idavidrein/gpqa> |
| AIME | Advanced math-olympiad problems (LLM leaderboard via MathArena) | <https://matharena.ai/> |
| MMMU | Multimodal university-level understanding benchmark | <https://mmmu-benchmark.github.io/> |
| Humanity's Last Exam | Frontier-difficulty general-intelligence exam (HLE) | <https://agi.safe.ai/> |
| CursorBench | Cursor's benchmark from real coding sessions (terse prompts, multi-file solutions) | <https://cursor.com/blog/cursorbench> |
