// web/lib/catalog-models.ts
//
// Server-only adapter: reads data/catalog.json and projects it to the small,
// serializable ModelRow[] the /models page passes to the client table. Importing
// catalog.json here (not in the client component) keeps it out of the client
// bundle — the same pattern as lib/api-providers.ts and lib/subscriptions.ts.
import catalog from "@/data/catalog.json";
import contextWindows from "@/data/context-windows.json";
import benchmarks from "@/data/benchmarks.json";
import {
  LETTER_FIGURES, boardSteps, effortGradeInputs, estimatedGradeInputs, figureAtIndex, gradedFigures,
  gradePredecessor, gradeRuns, indexLines, type IndexLine,
} from "@/lib/grade-inputs";
import { tokenEvidence } from "@/lib/token-evidence";
import effortTokens from "@/data/effort-tokens.json";
import effortRatings from "@/data/effort-ratings.json";
import indexEstimates from "@/data/index-estimates.json";

import {
  CATEGORY_ORDER,
  costTierForPrice,
  modelProvider,
  type Category,
  type ModelRow,
  type Rating,
} from "@/lib/catalog-fields";
import { extractAaIndex } from "@/lib/benchmark-scores";
import {
  fitScoreModel,
  GRID_COLUMNS,
  newUntil,
  scoreFor,
  type BenchKey,
  type BenchRow,
  type ScoreFit,
} from "@/lib/benchmark-grid";
import { withFrontier } from "@/lib/catalog-filter";
import { headlinePrice, resolveTokenMultipliers, type EffortTokensDoc } from "@/lib/pick-effort";
import { estimatedAaIndex, isLadderLevel, round1 } from "@/lib/effort-index";
import { BENCHMARKS } from "@/lib/glossary";
import { compareVersions, isNewer, version } from "@/lib/series";

interface RawModel {
  id: string;
  name: string;
  input_price_per_1m: number;
  output_price_per_1m: number;
  cache_read_per_1m: number | null;
  tiers: Record<string, string>;
  jurisdiction: string;
  headline_benchmarks?: string;
  always_thinks?: boolean;
  pricing_notes?: string;
  best_for?: string;
  superseded_by?: string | null;
  superseded_on?: string | null;
  shutdown_on?: string | null;
  retires_on?: string | null;
  added_on?: string | null;
}

const MODELS = (catalog as { models?: RawModel[] }).models ?? [];

// A superseded model leaves the catalog on its `retires_on` day
// (update/build_catalog.py dates it from RETIRE_AFTER_DAYS; the benchmark cron
// then drops the row). Hiding it here from that UTC day on keeps the page right
// even while a stale data/catalog.json still lists it.
export function pastLeaveDate(retiresOn: string | null | undefined, now: Date): boolean {
  return !!retiresOn && now.toISOString().slice(0, 10) >= retiresOn;
}

function liveModels(now: Date = new Date()): RawModel[] {
  return MODELS.filter((m) => !pastLeaveDate(m.retires_on, now));
}

interface RawMethod {
  id?: string;
  name?: string;
  provider?: string;
  provider_jurisdiction: string;
  supports_models: string[];
}
const RAW_METHODS = (catalog as { access_methods?: RawMethod[] }).access_methods ?? [];

// The open-weight models: the ones a local method (Ollama, on the operator's
// own hardware) serves. The selector curates that list by licence, so the
// recommender's local option and this page's Weights filter read one list.
const OPEN_WEIGHTS = new Set(
  RAW_METHODS
    .filter((m) => m.provider_jurisdiction === "local")
    .flatMap((m) => m.supports_models),
);

// The models an open-weight host serves: it sets their speed, as it sets
// their price. Mirrors update/derive_ratings.py HOST_METHODS
// (tests/test_derived_ratings.py holds the two together).
const HOST_METHODS: readonly string[] = ["groq-api"];
const HOST_SERVED = new Set(
  RAW_METHODS
    .filter((m) => m.id !== undefined && HOST_METHODS.includes(m.id))
    .flatMap((m) => m.supports_models),
);

interface RawBench {
  aa_slug?: string;
  aa_name?: string;
  epoch_model?: string | null;
  lmarena_names?: Record<string, string>;
  release_date?: string | null;
  evaluations: Record<string, number | null>;
  median_output_tokens_per_second?: number | null;
  median_time_to_first_token_seconds?: number | null;
  effort?: string | null;
  aa_effort?: string | null;
  effort_variants?: Record<string, { evaluations?: Record<string, number | null> }>;
}
const BENCH = (benchmarks as { models?: Record<string, RawBench> }).models ?? {};

const GRADE_RUNS = gradeRuns(BENCH);
const GRADED = gradedFigures(BENCH);
const BOARD_STEPS = boardSteps(BENCH);
// Each measured model's headline effort, the run an unmeasured successor's
// estimate is anchored to (update/derive_ratings.py effort_figures).
const GRADE_HEADS = Object.fromEntries(
  Object.entries(BENCH).map(([id, row]) => [id, row.effort ?? row.aa_effort ?? null]),
);
const INDEX_KEY = "eci";

// roadmodel's day-one estimate of an unmeasured model's AA Index, from its
// launch table (docs/index-estimates.json, src/roadmodel/estimate.py).
interface RawEstimate {
  index: number;
  band: number;
  method?: string;
  anchors: string[];
  // The top level the model's effort dials offer: the setting a vendor's
  // launch table reports, and the one the recommender places it at.
  effort?: string | null;
  // The models whose launch tables placed it, when its own table is too thin.
  via?: string[];
  // Its estimated letter figures (benchmarks.json keys, as fractions), from its
  // own launch table.
  figures?: Record<string, number>;
  letters?: Partial<Record<Category, Rating>>;
}
const ESTIMATES = (indexEstimates as { models?: Record<string, RawEstimate> }).models ?? {};

// The estimate for a model AA has not measured, rounded to a whole point (its
// band is about four), or null when its launch table is too thin.
export function estimateFor(
  id: string,
): { index: number; band: number; method: string; anchors: string[]; effort: string | null; via: string[] } | null {
  const e = ESTIMATES[id];
  if (!e || typeof e.index !== "number" || !Number.isFinite(e.index)) return null;
  return {
    index: Math.round(e.index),
    band: e.band,
    method: e.method ?? "anchors",
    anchors: e.anchors ?? [],
    effort: e.effort ?? null,
    via: e.via ?? [],
  };
}

// The earlier version whose LMArena WebDev rating an estimate carries
// (src/roadmodel/estimate.py carried_figures).
function webdevSource(id: string): string | null {
  if (ESTIMATES[id]?.figures?.lmarena_webdev == null) return null;
  const rated = Object.keys(BENCH).filter((m) => BENCH[m].evaluations?.lmarena_webdev != null);
  const source = gradePredecessor(id, rated);
  return source && nameOf(source);
}

// Each effort's output-token multiplier (docs/effort-tokens.json,
// update/measure_effort_tokens.py): measured, else derived, else inherited
// day-one from the newest same-series predecessor.
const TOKEN_DOC = effortTokens as EffortTokensDoc;

const EFFORT_RATINGS =
  (effortRatings as { models?: Record<string, Record<string, Partial<Record<Category, Rating>>>> })
    .models ?? {};

// An estimate's figures, an LMArena one read at the headline effort of the
// earlier version it stands on (update/derive_ratings.py estimates_at_row_effort).
function estimatedFigures(id: string): Partial<Record<BenchKey, number>> {
  const e = ESTIMATES[id];
  if (!e || typeof e.index !== "number" || !Number.isFinite(e.index)) return {};
  const figures: Partial<Record<BenchKey, number>> = { ...e.figures, eci: e.index };
  const source = gradePredecessor(id, Object.keys(BENCH));
  for (const [key, g] of Object.entries((source && GRADED[source]) || {}) as [BenchKey, { value: number; measured: number }][]) {
    if (figures[key] != null) figures[key] = Number((figures[key]! + g.value - g.measured).toFixed(4));
  }
  return figures;
}

// A model's measured letter figures, each LMArena one at the row's effort.
function measuredFigures(id: string): Partial<Record<BenchKey, number>> {
  const evaluations = BENCH[id]?.evaluations ?? {};
  return Object.fromEntries(LETTER_FIGURES.flatMap((key) => {
    const v = GRADED[id]?.[key]?.value ?? evaluations[key];
    return typeof v === "number" && Number.isFinite(v) ? [[key, v]] : [];
  }));
}

// Every letter figure on ECI, over the catalog the letters were derived from.
const LINES = indexLines(MODELS.map((m) => measuredFigures(m.id)));

// A model's letter figures at its headline effort (update/derive_ratings.py
// filled_figures): what it was measured at; for one with no measured ECI, what
// its estimate gives for the rest; then what measured models have at its ECI.
function letterFigures(id: string) {
  const measured = measuredFigures(id);
  const all = measured.eci != null ? { ...measured } : { ...estimatedFigures(id), ...measured };
  const fromEci: BenchKey[] = [];
  if (all.eci != null) {
    for (const [key, line] of Object.entries(LINES) as [BenchKey, IndexLine][]) {
      if (all[key] != null) continue;
      all[key] = figureAtIndex(key, line, all.eci);
      fromEci.push(key);
    }
  }
  const estimated = Object.fromEntries(
    Object.entries(all).filter(([key]) => measured[key as BenchKey] == null),
  ) as Partial<Record<BenchKey, number>>;
  return { all, estimated, fromEci };
}

// Preserve raw inputs at each effort, even if only one part of a pair ran.
// LMArena's figures count at the effort its board ran the model at.
// Both the table and the smaller recommendation payload use these values.
function directByEffort(id: string): ModelRow["direct_by_effort"] {
  const runs = BENCH[id]?.effort_variants;
  const lower = Object.entries(GRADED[id] ?? {}) as [BenchKey, { from: string; measured: number }][];
  if (!runs && !lower.length) return undefined;
  const out: Record<string, Partial<Record<BenchKey, number | null>>> = Object.fromEntries(
    Object.entries(runs ?? {}).map(([level, run]) => [level, { ...run.evaluations }]),
  );
  for (const [key, { from, measured }] of lower) (out[from] ??= {})[key] ??= measured;
  return out;
}

// The AA Index at each effort AA measured the model at, or undefined when it
// names none.
function indexByEffort(id: string): Record<string, number> | undefined {
  const raw = BENCH[id];
  if (!raw) return undefined;
  const out: Record<string, number> = {};
  for (const [level, row] of Object.entries(raw.effort_variants ?? {})) {
    const v = row.evaluations?.[INDEX_KEY];
    if (typeof v === "number" && Number.isFinite(v)) out[level] = v;
  }
  const head = raw.evaluations[INDEX_KEY];
  const effort = raw.effort ?? raw.aa_effort;
  if (effort && typeof head === "number" && Number.isFinite(head)) out[effort] = head;
  return Object.keys(out).length > 0 ? out : undefined;
}

// Every AA-measured model's index at each scorer effort AA ran it at: the
// rows estimatedAaIndex reads the median shift between two efforts from.
function ladderIndex(): Record<string, Record<string, number>> {
  const out: Record<string, Record<string, number>> = {};
  for (const id of Object.keys(BENCH)) {
    const by = ladderOnly(indexByEffort(id));
    if (Object.keys(by).length > 0) out[id] = by;
  }
  return out;
}

function ladderOnly(by: Record<string, number> | undefined): Record<string, number> {
  return Object.fromEntries(Object.entries(by ?? {}).filter(([lv]) => isLadderLevel(lv)));
}

// roadmodel's estimate of the AA Index at each effort the model offers (one
// AA ran it at, one its output tokens were measured at, or its headline one)
// that Artificial Analysis did not run it at, read from the efforts it stands
// at (estimatedAaIndex), as a roadmap's Settings read it (scoring.ladder_aa):
// - AA's own figures, where AA ran the model at named efforts;
// - roadmodel's estimate at its headline effort, for a model AA has not
//   measured: shaped like its newest measured earlier version where AA ran
//   that one at the same effort (scoring.with_estimates moves the copied row
//   to the estimate), else moved by the median shift (scoring._estimated_row);
// - its newest measured earlier version's figures, for a later version that
//   stands on them.
// The headline effort itself is left out: the row's own AA Index is its figure.
function indexEstimatesByEffort(
  id: string,
  row: Pick<
    ModelRow,
    "aa_index_source" | "aa_index_effort" | "aa_index_by_effort" | "token_multiplier_by_effort"
  >,
  ladder: Record<string, Record<string, number>>,
): Record<string, number> | undefined {
  const measured = ladderOnly(row.aa_index_by_effort);
  const head = row.aa_index_effort ?? null;
  let have = measured;
  if (Object.keys(have).length === 0) {
    const source = inheritedSource(id);
    const prev = (source && ladder[source]) || {};
    const estimate = ESTIMATES[id]?.index;
    if (row.aa_index_source === "estimated" && head && isLadderLevel(head) && typeof estimate === "number") {
      have =
        head in prev
          ? Object.fromEntries(Object.entries(prev).map(([lv, v]) => [lv, round1(v + estimate - prev[head])]))
          : { [head]: estimate };
    } else if (row.aa_index_source === "inherited") {
      have = prev;
    }
  }
  const others = Object.entries(ladder).flatMap(([m, by]) => (m === id ? [] : [by]));
  const offered = new Set([
    ...Object.keys(row.aa_index_by_effort ?? {}),
    ...Object.keys(row.token_multiplier_by_effort ?? {}),
    ...(head ? [head] : []),
  ]);
  const out: Record<string, number> = {};
  for (const level of offered) {
    if (level in measured || level === head) continue;
    const v = estimatedAaIndex(have, level, others);
    if (v !== null) out[level] = v;
  }
  return Object.keys(out).length > 0 ? out : undefined;
}

// The model whose AA row an unmeasured later version stands on until AA
// measures it: the newest earlier version of its series in the snapshot, the
// rule /recommend ranks by (src/roadmodel/scoring.py inherit_unmeasured).
// Null for a model in the snapshot, and for a new series.
function hasIndex(id: string): boolean {
  const v = BENCH[id]?.evaluations?.[INDEX_KEY];
  return typeof v === "number" && Number.isFinite(v);
}

export function inheritedSource(id: string): string | null {
  if (hasIndex(id)) return null;
  const older = Object.keys(BENCH).filter((m) => hasIndex(m) && isNewer(m, id));
  if (older.length === 0) return null;
  return older.sort((a, b) => compareVersions(version(b), version(a)) || (a < b ? 1 : a > b ? -1 : 0))[0];
}

function nameOf(id: string): string {
  return (
    MODELS.find((m) => m.id === id)?.name ??
    BENCH[id]?.epoch_model ??
    BENCH[id]?.aa_name ??
    id
  );
}

// Project a benchmarks.json entry (plus first-party speed from effort-tokens.json)
// to exactly the grid's columns.
function benchRowFor(id: string): BenchRow | null {
  const raw = BENCH[id];
  const speedFromTokens = TOKEN_DOC.speeds?.[id]?.median_output_tokens_per_second ?? null;
  if (!raw && !(typeof speedFromTokens === "number" && speedFromTokens > 0)) return null;
  const values = {} as Record<BenchKey, number | null>;
  for (const col of GRID_COLUMNS) {
    let v: number | null | undefined;
    if (col.key === "median_output_tokens_per_second") {
      v = raw?.median_output_tokens_per_second ?? speedFromTokens;
      if (v !== null && v !== undefined && v <= 0) v = null;
    } else {
      v = raw?.evaluations?.[col.key];
    }
    values[col.key] = typeof v === "number" && Number.isFinite(v) ? v : null;
  }
  const lmName = raw?.lmarena_names ? Object.values(raw.lmarena_names)[0] : undefined;
  const label = raw?.epoch_model ?? lmName ?? raw?.aa_name ?? id;
  return {
    aa_slug: raw?.aa_slug ?? id,
    aa_name: label,
    release_date: raw?.release_date ?? null,
    values,
    graded: GRADED[id],
  };
}

// `now` decides which models carry the "New" tag (lib/benchmark-grid
// newUntil); the page renders per request, so the tag clears on its own.
export function getModelRows(now: Date = new Date()): ModelRow[] {
  const ladder = ladderIndex();
  const models = liveModels(now);
  const rows: ModelRow[] = models.map((m) => {
    const prose = m.headline_benchmarks ?? "";
    // src/roadmodel/estimate.py can record a price-based speed fallback.
    // Only explain that heuristic when the snapshot actually records it.
    const speedGuess = ESTIMATES[m.id]?.letters?.speed;
    const speedPriceEstimate = speedGuess === m.tiers.speed && (
      (speedGuess === "A" && m.output_price_per_1m < 8 && !m.always_thinks) ||
      (speedGuess === "D" && m.output_price_per_1m >= 25)
    ) ? speedGuess : undefined;
    const bench = benchRowFor(m.id);
    const measured = bench?.values.eci ?? null;
    const cited = measured === null ? extractAaIndex(prose) : null;
    // Unmeasured: roadmodel's estimate from the launch table, else the earlier
    // version's index. Either is shown ≈; the grid columns and the effort rows
    // stay AA's measurements of this model.
    const source = measured === null && cited === null ? inheritedSource(m.id) : null;
    const estimate = measured === null && cited === null ? estimateFor(m.id) : null;
    const inheritedIndex = source && !estimate ? BENCH[source].evaluations[INDEX_KEY] : null;
    const inherited = typeof inheritedIndex === "number" && Number.isFinite(inheritedIndex) ? inheritedIndex : null;
    const figures = letterFigures(m.id);
    const fill = { lines: LINES, headline: figures.all };
    const row: Omit<ModelRow, "tier_cost"> = {
      id: m.id,
      name: m.name,
      provider: modelProvider(m.id)?.label ?? null,
      input_price_per_1m: m.input_price_per_1m,
      output_price_per_1m: m.output_price_per_1m,
      cache_read_per_1m: m.cache_read_per_1m ?? null,
      // Task eligibility includes two more categories than the website grades.
      tiers: Object.fromEntries(CATEGORY_ORDER.map((cat) => [cat, m.tiers[cat]])) as Record<Category, Rating>,
      // Cursor documents Composer 2.5 as text-only outside OpenRouter.
      image_input: (contextWindows.image_input as Record<string, boolean>)[m.id]
        ?? (m.id === "composer-2.5" ? false : null),
      jurisdiction: m.jurisdiction,
      open_weights: OPEN_WEIGHTS.has(m.id),
      context_window: (contextWindows.models as Record<string, number>)[m.id] ?? null,
      speed_from_host: HOST_SERVED.has(m.id),
      speed_runs: TOKEN_DOC.speeds?.[m.id]?.runs,
      speed_lane: TOKEN_DOC.speeds?.[m.id]?.lane,
      speed_price_estimate: speedPriceEstimate,
      grade_inputs: !EFFORT_RATINGS[m.id] ? undefined
        : BENCH[m.id]
          ? effortGradeInputs(
              m.id, BENCH[m.id]?.effort ?? BENCH[m.id]?.aa_effort ?? null, GRADE_RUNS,
              Object.fromEntries(Object.entries(GRADED[m.id] ?? {}).map(([key, g]) => [key, g.value])), BOARD_STEPS, fill,
            )
          : estimatedGradeInputs(m.id, ESTIMATES[m.id], GRADE_HEADS, GRADE_RUNS, nameOf, GRADED, BOARD_STEPS, fill),
      headline_benchmarks: prose,
      pricing_notes: m.pricing_notes ?? "",
      best_for: m.best_for ?? "",
      aa_index: measured ?? cited ?? estimate?.index ?? inherited,
      aa_index_source:
        measured !== null
          ? "snapshot"
          : cited !== null
            ? "cited"
            : estimate
              ? "estimated"
              : inherited !== null
                ? "inherited"
                : null,
      aa_inherited_from: (inherited !== null || estimate) && source ? nameOf(source) : null,
      aa_index_band: estimate?.band ?? null,
      aa_estimate_method: estimate?.method ?? null,
      aa_estimate_anchors: estimate ? estimate.anchors.map(nameOf) : null,
      aa_estimate_via: estimate && estimate.via.length ? estimate.via.map(nameOf) : null,
      aa_estimated_figures: Object.keys(figures.estimated).length ? figures.estimated : null,
      figures_from_eci: figures.fromEci.length ? figures.fromEci : null,
      webdev_carried_from: figures.estimated.lmarena_webdev != null && !figures.fromEci.includes("lmarena_webdev")
        ? webdevSource(m.id) : null,
      aa_index_by_effort: indexByEffort(m.id),
      aa_index_effort: measured !== null ? (BENCH[m.id]?.effort ?? BENCH[m.id]?.aa_effort ?? null) : (estimate?.effort ?? null),
      token_multiplier_by_effort: resolveTokenMultipliers(m.id, TOKEN_DOC),
      token_evidence: tokenEvidence(m.id, effortTokens),
      tiers_by_effort: EFFORT_RATINGS[m.id],
      direct_by_effort: directByEffort(m.id),
      factuality: BENCH[m.id]?.evaluations.lmarena_factuality,
      bench,
      value_score: null,
      value_frontier: false,
      value_beaten_by: null,
      superseded_by: m.superseded_by ?? null,
      superseded_on: m.superseded_on ?? null,
      shutdown_on: m.shutdown_on ?? null,
      retires_on: m.retires_on ?? null,
      added_on: m.added_on ?? null,
      // Counted from the release AA dates; before AA lists the model, from
      // the day it joined the catalog.
      new_until: newUntil(bench?.release_date ?? m.added_on, now),
    };
    // The cost tier goes by the Adj. price, the effort-adjusted price the
    // Score, the charts and the frontier use: the catalog's tier_cost rule,
    // computed here from the row's own data so a tier's dot always agrees
    // with the price beside it, even in the hour before a refresh re-places
    // a model the newest estimate moved.
    return {
      ...row,
      aa_index_by_effort_estimated: indexEstimatesByEffort(m.id, row, ladder),
      tier_cost: costTierForPrice(headlinePrice(row)),
    };
  });
  // The frontier across the whole catalog; the page re-marks it over the
  // models its Provider and Jurisdiction filters keep (lib/catalog-filter).
  const marked = withFrontier(rows);
  const fit = getScoreFit(marked);
  for (const r of marked) {
    r.value_score = scoreFor(
      fit,
      headlinePrice(r),
      r.aa_index,
    );
  }
  return marked;
}

// The market fit behind the Value column, over the rows given (the page passes
// the same rows it renders so the header stats match the cells). The fit is
// drawn through AA's own figures: an inherited index copies another model's
// point and an estimate is not a measurement, so it leaves both out. An
// estimated model still gets a Value against that line.
export function getScoreFit(
  rows: readonly (Pick<ModelRow, "input_price_per_1m" | "output_price_per_1m" | "aa_index"> &
    Partial<Pick<ModelRow, "aa_index_source" | "aa_index_effort" | "token_multiplier_by_effort" | "bench">>)[],
): ScoreFit | null {
  return fitScoreModel(
    rows.flatMap((r) =>
      r.aa_index_source === "inherited" || r.aa_index_source === "estimated"
        ? []
        : [{ price: headlinePrice(r), index: r.aa_index, releaseDate: r.bench?.release_date ?? null }],
    ),
  );
}

// "2026-06-21T12:53:54Z" → "2026-06-21 12:53 UTC". Falls back to the raw value.
function formatStamp(raw: string): string {
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(raw);
  return m ? `${m[1]} ${m[2]} UTC` : raw;
}

export function getCatalogGeneratedAt(): string {
  return formatStamp((catalog as { generated_at_utc?: string }).generated_at_utc ?? "");
}

export interface BenchmarkMeta {
  generatedAt: string;
  // Catalog models with at least one AA figure.
  measuredCount: number;
}

// Models the catalog places in a given jurisdiction, by BOTH id and display
// name — the two spellings an API payload can carry. Derived, never listed:
// a hardcoded set silently stops filtering when the catalog moves on (the cn
// guard named only `kimi-k2.5`, retired in favour of K2.7 / K3, so every other
// cn model would have slipped through a "no cn" preference).
export function modelsInJurisdiction(code: string): Set<string> {
  const out = new Set<string>();
  for (const m of liveModels()) {
    if (m.jurisdiction !== code) continue;
    out.add(m.id);
    out.add(m.name);
  }
  return out;
}

// Display names only, for a caller that needs to NAME a model of a given
// jurisdiction (the E2E mock and the test that asserts on it derive the same
// name from this, so they cannot drift apart).
export function modelNamesInJurisdiction(code: string): string[] {
  return liveModels().filter((m) => m.jurisdiction === code)
    .map((m) => m.name)
    .sort();
}

export function getBenchmarkMeta(models: readonly { id: string }[] = liveModels()): BenchmarkMeta {
  return {
    generatedAt: formatStamp((benchmarks as { generated_at_utc?: string }).generated_at_utc ?? ""),
    measuredCount: models.filter((m) => BENCH[m.id]).length,
  };
}

export interface CatalogStats {
  modelCount: number;
  // Distinct providers, plus their display labels (Anthropic, OpenAI, …) sorted.
  providerCount: number;
  providers: string[];
  // Distinct jurisdiction codes present (us / eu / cn).
  jurisdictionCount: number;
  categoryCount: number;
  benchmarkCount: number;
  generatedAt: string;
}

// Headline numbers for the home page, derived from the live catalog so they
// never drift as the daily refresh adds or re-prices models. Provider labels
// reuse the same modelProvider() inference the /models table links with.
export function getCatalogStats(): CatalogStats {
  const providerLabels = new Map<string, string>();
  const jurisdictions = new Set<string>();
  const models = liveModels();
  for (const m of models) {
    const provider = modelProvider(m.id);
    if (provider) providerLabels.set(provider.key, provider.label);
    if (m.jurisdiction) jurisdictions.add(m.jurisdiction);
  }
  const providers = [...providerLabels.values()].sort((a, b) =>
    a.localeCompare(b),
  );
  return {
    modelCount: models.length,
    providerCount: providers.length,
    providers,
    jurisdictionCount: jurisdictions.size,
    categoryCount: CATEGORY_ORDER.length,
    benchmarkCount: BENCHMARKS.length,
    generatedAt: getCatalogGeneratedAt(),
  };
}
