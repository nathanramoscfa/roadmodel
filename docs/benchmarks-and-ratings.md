# Benchmarks & ratings

roadmodel recommends a model by scoring each catalogued model's **per-category
capability** and grounding the choice in public benchmarks. This page explains the
rating scale the recommender uses and the benchmarks it cites in its rationale.

> The app surfaces the same content on its in-product docs page and inline in every
> recommendation's rationale (each benchmark term links to its source). The glossary
> that powers those links is the source of truth; a test keeps this doc in sync.

## Rating scale

Every model carries a rating in each of seven categories — **coding, planning,
agentic, multimodal, long-context, knowledge, speed** — on an **S → D** scale.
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
feeds plus first-party API throughput: planning as the model's gap to the category
leader on the Epoch Capabilities Index (ECI), coding as its rank on LMArena WebDev and
LMArena Agent averaged, agentic as its rank on LMArena Agent, knowledge as its rank on
Epoch AI's first-party GPQA Diamond and SimpleQA Verified runs averaged, and speed as
its first-party measured output tokens per second (S from 150, A from 100, B from 50,
C from 25, else D). Planning reads ECI, Epoch AI's continuous cross-benchmark index,
since no single benchmark tests planning alone. Until a model is measured, roadmodel
letters it by the same rules on an estimate: its launch benchmarks placed on the same
scale and, for speed, the measured speed of the version it follows. A category with
neither keeps the letter the daily catalog automation gave it, at most A. A model
an outside host serves (gpt-oss on Groq) is lettered for that host's speed.

## Vision and Long ctx on the website

**Vision** scores 24 answers about charts, tables and visual details.
**Long ctx** scores 48 answers on six baseline logs or 32 on four harder logs.
The [progressive tests](long-context.md#progressive-tests) try a harder level
when at least a quarter of ten or more tested models reach a perfect score.
Both forms must consistently distinguish models before a level can set
grades. A pilot result shown on a card has no weight in the letter.
Hover a letter for the number correct, the grade thresholds, the test settings
and the limits of the comparison. The Long ctx card also lists the maximum
context window when available. Capacity has no weight in the grade.

For models with no complete visual test, the catalog can use the model’s direct
[Arena Vision](https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset)
Elo. Its card identifies this fallback. We divide the number of higher scores
plus half the number of tied scores (including this model) by the number measured
in the full catalog. First place earns S. Otherwise the first strict cutoff wins,
S below 20%, A below 67.5%, B below 82.5%, C below 87.5%, then D. When both
sources exist, the card shows Elo separately for comparison.

Text-only routes show **N/A** for Vision. A dash indicates missing or incomplete
test evidence. Neither counts as a low score. The task selector retains its
separate, broader eligibility criteria for multimodal and long-context work.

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
