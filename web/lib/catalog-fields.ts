// web/lib/catalog-fields.ts
//
// Presentation metadata for the /models reference page: the model row type, the
// per-column field definitions (full name + plain-English meaning + source) that
// drive the header tooltips and the "How to read this" legend, the per-category
// and cost-tier and jurisdiction definitions, the S→D rating colors, and the
// provider → documentation map that makes each model name a link.
//
// PURE DATA — this module must NOT import data/catalog.json, so it is safe to
// import from the client `ModelCatalog` component. The server page reads the
// catalog, maps it to ModelRow[], and passes the rows down as props.

import type { BenchKey, BenchRow } from "@/lib/benchmark-grid";

export type Category =
  | "coding"
  | "planning"
  | "agentic"
  | "multimodal"
  | "long-context"
  | "knowledge"
  | "speed";

export type Rating = "S" | "A" | "B" | "C" | "D";
export type CostTier = "low" | "medium" | "high" | "very-high";

export interface ModelRow {
  id: string;
  name: string;
  // Provider display label ("Anthropic", "OpenAI", …) inferred from the id, or
  // null when no provider matches — the Provider column and filter read this.
  provider: string | null;
  input_price_per_1m: number;
  output_price_per_1m: number;
  cache_read_per_1m: number | null;
  tier_cost: CostTier;
  tiers: Record<Category, Rating>;
  // The derived letters the model earns at each effort below its headline one
  // (docs/effort-ratings.json, update/derive_ratings.py), keyed by level: at
  // AA's run there, else its figures read from its other efforts as its AA
  // Index there is. A category with no figure keeps its headline letter.
  tiers_by_effort?: Record<string, Partial<Record<Category, Rating>>>;
  // The categories whose letter at each level stands on AA's own run there;
  // every other letter in `tiers_by_effort` is estimated.
  tiers_by_effort_measured?: Record<string, Category[]>;
  jurisdiction: string;
  // The maker publishes the weights for download under a licence that permits
  // running them yourself: the catalog's local (Ollama) method lists the model.
  open_weights: boolean;
  headline_benchmarks: string;
  pricing_notes: string;
  best_for: string;
  // Artificial Analysis Intelligence Index, or null when AA has not measured it.
  // Read from the structured benchmark layer when the model is mapped there,
  // else from the catalog prose (the cron's citation) as a fallback.
  aa_index: number | null;
  // Where aa_index came from: the structured Artificial Analysis snapshot, the
  // figure the catalog cites for a model not yet mapped into it, roadmodel's
  // estimate from the model's launch table (docs/index-estimates.json, shown ≈
  // with its band), or, for a later version AA has not measured and no
  // estimate covers, its newest measured earlier version's index (shown ≈;
  // lib/catalog-models.ts inheritedSource).
  aa_index_source: "snapshot" | "cited" | "estimated" | "inherited" | null;
  // The earlier version an unmeasured model stands on in the recommender
  // (src/roadmodel/scoring.py inherit_unmeasured), by display name: the
  // source of an inherited index, and named beside an estimate too.
  aa_inherited_from?: string | null;
  // An estimated index's error band, in index points (± this).
  aa_index_band?: number | null;
  // The estimator rung that produced the estimate (anchors, pairwise, other-tables, chained, predecessor, prior, etc.).
  aa_estimate_method?: string | null;
  // The measured models an estimate is placed against, by display name.
  aa_estimate_anchors?: string[] | null;
  // The models whose launch tables placed an estimate, by display name, when
  // the model's own launch table is too thin; null for its own table.
  aa_estimate_via?: string[] | null;
  // The derived categories whose letter roadmodel's launch-table estimate sets
  // (S included), until Artificial Analysis measures the model.
  aa_estimated_categories?: Category[] | null;
  // Component figures from a launch-table estimate, keyed by benchmark column.
  aa_estimated_figures?: Partial<Record<BenchKey, number>> | null;
  // The effort AA ran the headline figure at: the model's top measured effort
  // ("max", "xhigh", …); for an estimate, the top effort its dials offer, the
  // setting its launch table reports; null when AA names none or the figure
  // is cited or copied.
  aa_index_effort?: string | null;
  // Set on a row read at one effort for /recommend (lib/pick-effort.ts): the
  // index there is roadmodel's estimate from the efforts AA measured the
  // model at, since AA did not measure that one (shown ≈).
  aa_index_level_estimated?: boolean;
  // Set on a row /recommend reads off an answer's frontier
  // (lib/frontier-points.ts): the index points the recommender counts this
  // row's estimate below it, for the estimate's uncertainty. The frontier
  // stands on the counted figure, so the cards compare with it.
  aa_index_margin?: number;
  // The AA Intelligence Index at each effort AA measured the model at (its
  // headline row's level included), keyed by level ("low" … "max"). A pick
  // that runs at one of them reads its figure (lib/pick-effort.ts). Absent
  // when AA names no effort for the model.
  aa_index_by_effort?: Record<string, number>;
  // roadmodel's estimate of the AA Index at each other effort the model offers,
  // read from the efforts it stands at (lib/effort-index.ts, as a roadmap's
  // Settings read it); shown ≈. Absent when nothing says how it does there.
  aa_index_by_effort_estimated?: Record<string, number>;
  // The output tokens the model draws at each effort we measured, relative to
  // a typical model at high (docs/effort-tokens.json). An effort missing here
  // reads the uniform table (lib/pick-effort.ts EFFORT_TOKEN_MULTIPLIER).
  token_multiplier_by_effort?: Record<string, number>;
  // Per-surface vendor default effort levels (from catalog access_methods).
  default_efforts?: { surface: string; effort: string }[];
  // The uniform Artificial Analysis figures (lib/benchmark-grid.ts), or null
  // when AA has not measured the model at all.
  bench: BenchRow | null;
  // Cost-adjusted score: AA Index minus the index predicted by the market's
  // continuous price line over every AA-measured model, in index points; null
  // when AA has not measured it. See fitScoreModel().
  value_score: number | null;
  // On the cost/quality Pareto frontier: no catalog model, in any cost tier,
  // is both cheaper (blended price) and higher on the AA Index. See
  // frontierLeaders().
  value_frontier: boolean;
  // Off the frontier: the id of the model that beats this one outright, the
  // highest AA Index at this model's blended price or less. Null on the
  // frontier and for an unmeasured model.
  value_beaten_by: string | null;
  // The catalog's lifecycle tags (update/supersede.py): the model that
  // replaces this one (a newer model from the same maker that beats it on
  // every count, or the replacement its maker names when it deprecates it),
  // the day that began, the day its maker shuts it down, and the day this
  // model leaves the catalog. Null when not superseded or deprecated.
  superseded_by: string | null;
  superseded_on: string | null;
  shutdown_on: string | null;
  retires_on: string | null;
  // The day the model joined the catalog (update/stamp_added.py), for a model
  // added since the stamp began; null otherwise.
  added_on: string | null;
  // The day the "New" tag clears (14 days after the release on Artificial
  // Analysis, or after added_on until AA dates it; lib/benchmark-grid
  // newUntil) while the model is inside that window; null otherwise.
  new_until: string | null;
}

export interface FieldDef {
  // Short visible column label.
  label: string;
  // Even shorter form for a narrow, centered table header (defaults to label).
  short?: string;
  // Full name spelled out for the tooltip heading.
  fullName: string;
  // Plain-English definition.
  definition: string;
  // Optional canonical source the tooltip links to.
  url?: string;
}

// The seven quality categories, in display order. Each is rated S→D per model.
export const CATEGORY_ORDER: Category[] = [
  "coding",
  "planning",
  "agentic",
  "multimodal",
  "long-context",
  "knowledge",
  "speed",
];

export const CATEGORY_DEFS: Record<Category, FieldDef> = {
  coding: {
    label: "Coding",
    fullName: "Coding",
    definition: "Writing, refactoring, and debugging code across languages.",
    url: "/docs#ratings",
  },
  planning: {
    label: "Planning",
    fullName: "Planning",
    definition: "Decomposing a goal into an ordered, well-scoped plan.",
    url: "/docs#ratings",
  },
  agentic: {
    label: "Agentic",
    fullName: "Agentic",
    definition: "Multi-step autonomous tool use and long task execution.",
    url: "/docs#ratings",
  },
  multimodal: {
    label: "Multimodal",
    short: "Multi-modal",
    fullName: "Multimodal",
    definition: "Understanding non-text input such as images and diagrams.",
    url: "/docs#ratings",
  },
  "long-context": {
    label: "Long-context",
    short: "Long ctx",
    fullName: "Long-context",
    definition: "Working accurately over very large inputs (long files, big repos).",
    url: "/docs#ratings",
  },
  knowledge: {
    label: "Knowledge",
    fullName: "Knowledge",
    definition: "Breadth and accuracy of world knowledge and reasoning.",
    url: "/docs#ratings",
  },
  speed: {
    label: "Speed",
    fullName: "Speed",
    definition: "Output throughput and latency (tokens per second).",
    url: "/docs#ratings",
  },
};

// Non-category columns.
export type FieldKey =
  | "name"
  | "provider"
  | "jurisdiction"
  | "input_price_per_1m"
  | "output_price_per_1m"
  | "effort_price"
  | "cache_read_per_1m"
  | "tier_cost"
  | "aa_index"
  | "effort"
  | "value"
  | "benchmarks";

export const FIELD_DEFS: Record<FieldKey, FieldDef> = {
  name: {
    label: "Model",
    fullName: "Model",
    definition:
      "The model name as the provider brands it, without the family prefix (Opus 4.8, not Claude Opus 4.8). Links to the provider's documentation; expand the row for what it is best for, full pricing, and the benchmarks cited.",
  },
  provider: {
    label: "Provider",
    fullName: "Provider",
    definition:
      "The company that trains and serves the model (Anthropic, OpenAI, Google, …). Open-weight models list the host that serves them here (gpt-oss → Groq).",
  },
  jurisdiction: {
    label: "Juris.",
    fullName: "Jurisdiction",
    definition:
      "The operator's HQ jurisdiction — whose terms govern the data path when a call is placed. The recommender can filter models outside your allowed regions.",
    url: "/docs",
  },
  input_price_per_1m: {
    label: "Input",
    fullName: "Input price (USD per 1M tokens)",
    definition:
      "Cost to send 1M tokens of input (your prompt + context) to the model. Sourced from each provider's own pricing page (federated) or Cursor's pool.",
  },
  output_price_per_1m: {
    label: "Output",
    fullName: "Output price (USD per 1M tokens)",
    definition:
      "Cost of 1M generated tokens — the dominant cost driver for code, plans, and long answers. The cost tier, the Score, the charts, and the frontier use the Adj. price column instead, which also counts how many output tokens the model draws.",
  },
  effort_price: {
    label: "Adj. price",
    fullName: "Effort-adjusted blended price (USD per 1M tokens)",
    definition:
      "What 1M tokens cost in a typical mix at the row's Effort: (3 × input + m × output) ÷ 4, where m is the output tokens the model draws at that Effort relative to a standard answer. A model that thinks at length pays for its extra output here, so two models with the same list prices can differ. The Score, the charts, and the frontier ring all use this price. The dot beside it is the cost tier this price sets: Low < $10, Medium $10–14.99, High $15–24.99, Very High ≥ $25. Expand a row for the multiplier.",
  },
  cache_read_per_1m: {
    label: "Cache",
    fullName: "Cache-read price (USD per 1M tokens)",
    definition:
      "Cost of reading 1M cached input tokens — relevant for sustained sessions reusing a system prompt or persistent context. '—' means not published.",
  },
  tier_cost: {
    label: "Cost tier",
    fullName: "Cost tier",
    definition:
      "Bucket by effort-adjusted price (Adj. price): Low < $10, Medium $10–14.99, High $15–24.99, Very High ≥ $25 per 1M tokens.",
    url: "/docs",
  },
  aa_index: {
    label: "AA Index",
    fullName: "Artificial Analysis Intelligence Index",
    definition:
      "The one published composite number: Artificial Analysis's index over its evaluation suite, independently measured on a 0–100 scale. The closest thing to a single numeric rating — use it to separate models that share a letter. '≈' marks a model AA has not measured yet: roadmodel's day-one estimate, placing the model's launch benchmarks beside those of models AA has measured (corrected for how far that maker's earlier launch tables ran ahead of AA's measurement), or, where its launch table is not available, chained through comparable launch tables, its measured earlier version, or pricing peers — each with a Score from it. AA's own figure replaces the estimate once published. Index versions are not comparable with each other; the snapshot this page carries is named below. A green ring beside the figure marks the cost/quality frontier: a model that scores higher than every other model at its effort-adjusted price or less. Hover a figure for the top score at its price.",
    url: "https://artificialanalysis.ai/",
  },
  effort: {
    label: "Effort",
    fullName: "Reasoning effort level",
    definition:
      "The reasoning effort setting at which this row's headline AA Index and category figures apply (Max, Extra high, High, Medium, Low, or Minimal). Reasoning models trade output tokens and latency for deeper thinking across these levels; hover a model's effort to compare its AA Index, relative token draw, Adj. price, and platform defaults across levels, or expand its row to see it at each effort in the table's columns.",
    url: "/docs",
  },
  value: {
    label: "Score",
    fullName: "Score (cost-adjusted market percentile)",
    definition:
      "How strongly a model punches above or below today's market at its effort-adjusted price, on a 0–100% scale. A Huber-robust regression of AA Intelligence Index on log10(effort-adjusted blended price) and model release age separates the current-generation price slope from legacy models, then scores every model against today's baseline adjusted by the local price-tier spread (narrower at high prices, wider at low prices, with a benchmark noise floor). 50% sits right on today's market line. Table colours reflect quartiles: 75%+ (green) is the top quartile above today's line, 26–74% (neutral) sits near the line, and 25% or below (muted) is the bottom quartile or an older generation — independent of the green frontier ring beside AA Index. Sorting by Score groups the table the way Group by chooses: by quality band or by cost tier.",
    url: "https://artificialanalysis.ai/",
  },
  benchmarks: {
    label: "Benchmarks cited",
    fullName: "Benchmarks cited by the catalog",
    definition:
      "The public-leaderboard figures the daily curation cited when it set this row's ratings — mixed sources and versions, so compare them only like with like. The Benchmark scores grid is the uniform, single-source alternative.",
    url: "/docs#benchmarks",
  },
};

export const COST_TIER_DEFS: Record<CostTier, { label: string; definition: string }> = {
  low: { label: "Low", definition: "Adj. price < $10 per 1M tokens." },
  medium: { label: "Medium", definition: "Adj. price $10–$14.99 per 1M tokens." },
  high: { label: "High", definition: "Adj. price $15–$24.99 per 1M tokens." },
  "very-high": { label: "Very High", definition: "Adj. price ≥ $25 per 1M tokens." },
};

// The cost tier for an effort-adjusted price (lib/pick-effort headlinePrice,
// the Adj. price column), inclusive on each tier's lower bound: the catalog's
// rule (docs/model-tier-cost-scale.md, update/build_catalog.py
// cost_tier_for_price), applied here to the price the row shows.
export function costTierForPrice(price: number): CostTier {
  if (price < 10) return "low";
  if (price < 15) return "medium";
  if (price < 25) return "high";
  return "very-high";
}

export const JURISDICTION_DEFS: Record<string, string> = {
  us: "United States — Anthropic, OpenAI, Google, xAI, Meta, Cursor, Groq.",
  eu: "European Union — Mistral (data-sovereignty / EU-regulatory workloads).",
  cn: "China — DeepSeek, z.ai (Zhipu), Moonshot. Excluded by default unless opted in.",
  uk: "United Kingdom.",
  ca: "Canada.",
  au: "Australia.",
  jp: "Japan.",
  kr: "South Korea.",
  ru: "Russia.",
  unknown: "Provider HQ not yet editorially verified.",
};

export type Weights = "open" | "closed";

// The Weights filter's two choices. `scope` is the modifier the frontier copy
// reads as "every ___ model".
export const WEIGHTS_DEFS: Record<Weights, { label: string; scope: string; definition: string }> = {
  open: {
    label: "Open",
    scope: "open-weight",
    definition:
      "The maker publishes the model's weights for download under a licence that permits running it yourself (Apache-2.0, MIT and similar), so any host, or your own hardware, can serve it.",
  },
  closed: {
    label: "Closed",
    scope: "closed-weight",
    definition:
      "The maker keeps the weights in-house and serves the model through its own API and apps, and the platforms it licenses.",
  },
};

export function jurisdictionDef(code: string): string {
  return JURISDICTION_DEFS[code] ?? `Jurisdiction code: ${code}.`;
}

// Rating rank (for sorting; higher = better) and badge colors (good → poor).
export const RATING_RANK: Record<Rating, number> = { S: 5, A: 4, B: 3, C: 2, D: 1 };

export const RATING_COLORS: Record<Rating, string> = {
  S: "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/35 dark:text-emerald-300",
  A: "bg-sky-100 text-sky-800 dark:bg-sky-500/35 dark:text-sky-300",
  B: "bg-brand-slate-100 text-brand-slate-700 dark:bg-brand-slate-700 dark:text-brand-slate-200",
  C: "bg-amber-100 text-amber-800 dark:bg-amber-500/35 dark:text-amber-300",
  D: "bg-rose-100 text-rose-700 dark:bg-rose-500/35 dark:text-rose-300",
};

// An ESTIMATED letter (set by the daily catalog automation, not derived from a
// benchmark): the same hue as a measured letter, drawn as a dashed outline
// instead of a fill so the two read apart at a glance. An outline, not a
// border, so the badge keeps the measured badge's size.
export const RATING_OUTLINE_COLORS: Record<Rating, string> = {
  S: "outline-emerald-500 text-emerald-700 dark:outline-emerald-400 dark:text-emerald-300",
  A: "outline-sky-500 text-sky-700 dark:outline-sky-400 dark:text-sky-300",
  B: "outline-brand-slate-400 text-brand-slate-600 dark:outline-brand-slate-500 dark:text-brand-slate-300",
  C: "outline-amber-500 text-amber-700 dark:outline-amber-400 dark:text-amber-300",
  D: "outline-rose-500 text-rose-700 dark:outline-rose-400 dark:text-rose-300",
};
export const ESTIMATED_BADGE = "outline-dashed outline-1 -outline-offset-1";

export const COST_TIER_RANK: Record<CostTier, number> = {
  low: 1,
  medium: 2,
  high: 3,
  "very-high": 4,
};

// Solid swatch for the tier dot beside Adj. price (Output in the Benchmark
// scores view, which has no Adj. price column).
export const COST_TIER_DOT: Record<CostTier, string> = {
  low: "bg-emerald-500",
  medium: "bg-amber-500",
  high: "bg-orange-500",
  "very-high": "bg-rose-500",
};

export const COST_TIER_COLORS: Record<CostTier, string> = {
  low: "bg-brand-slate-100 text-brand-slate-700 dark:bg-brand-slate-700 dark:text-brand-slate-200",
  medium: "bg-amber-100 text-amber-800 dark:bg-amber-500/35 dark:text-amber-300",
  high: "bg-orange-100 text-orange-800 dark:bg-orange-500/35 dark:text-orange-300",
  "very-high": "bg-rose-100 text-rose-700 dark:bg-rose-500/35 dark:text-rose-300",
};

// Provider → documentation. modelProvider() infers the provider from the model id
// so the model name can link to the right docs (per-model deep links mostly do not
// exist; the provider's model page is the canonical target).
export interface ProviderInfo {
  key: string;
  label: string;
  docUrl: string;
}

const PROVIDERS: Record<string, ProviderInfo> = {
  anthropic: {
    key: "anthropic",
    label: "Anthropic",
    docUrl: "https://docs.claude.com/en/docs/about-claude/models/overview",
  },
  openai: { key: "openai", label: "OpenAI", docUrl: "https://platform.openai.com/docs/models" },
  google: { key: "google", label: "Google", docUrl: "https://ai.google.dev/gemini-api/docs/models" },
  xai: { key: "xai", label: "xAI", docUrl: "https://docs.x.ai/docs/models" },
  deepseek: { key: "deepseek", label: "DeepSeek", docUrl: "https://api-docs.deepseek.com/" },
  mistral: {
    key: "mistral",
    label: "Mistral",
    docUrl: "https://docs.mistral.ai/getting-started/models/models_overview/",
  },
  zai: { key: "zai", label: "z.ai (Zhipu)", docUrl: "https://docs.z.ai/guides/overview/pricing" },
  groq: { key: "groq", label: "Groq", docUrl: "https://console.groq.com/docs/models" },
  cursor: { key: "cursor", label: "Cursor", docUrl: "https://cursor.com/docs/models" },
  moonshot: { key: "moonshot", label: "Moonshot", docUrl: "https://platform.moonshot.ai/docs" },
  meta: { key: "meta", label: "Meta", docUrl: "https://ai.meta.com/" },
};

// Order matters: gpt-oss must be tested before "gpt".
export function modelProvider(id: string): ProviderInfo | null {
  const s = id.toLowerCase();
  if (s.includes("gpt-oss")) return PROVIDERS.groq;
  if (/claude|opus|sonnet|haiku|fable/.test(s)) return PROVIDERS.anthropic;
  if (s.includes("gpt")) return PROVIDERS.openai;
  if (s.includes("gemini")) return PROVIDERS.google;
  if (s.includes("grok")) return PROVIDERS.xai;
  if (s.includes("deepseek")) return PROVIDERS.deepseek;
  if (s.includes("mistral") || s.includes("codestral")) return PROVIDERS.mistral;
  if (s.includes("glm")) return PROVIDERS.zai;
  if (s.includes("composer")) return PROVIDERS.cursor;
  if (s.includes("kimi")) return PROVIDERS.moonshot;
  if (s.includes("muse")) return PROVIDERS.meta;
  return null;
}

export function platformProvider(id: string): ProviderInfo | null {
  return PROVIDERS[id] ?? null;
}

export function formatPrice(value: number | null): string {
  if (value === null || value === undefined) return "—";
  // Trim trailing zeros but keep cents readable: 0.075, 0.6, 2.2, 50.
  return `$${Number(value.toFixed(4)).toString()}`;
}
