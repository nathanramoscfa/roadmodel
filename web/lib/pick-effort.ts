// web/lib/pick-effort.ts
//
// A pick runs its model at an effort, and Artificial Analysis measures a
// reasoning model at each effort separately: GPT-6 Luna reads 21.5 on the AA
// Index at low and 38.1 at max. The recommender reads its picks off the
// viewer's frontier drawn over each model at every effort AA measured
// (roadmodel scoring.effort_settings), each placed at its price at that
// effort (effortPrice). A pick's facts read the same way here:
// its AA Index and Score at the effort it runs, and whether anything the
// viewer can run beats it there.
import { blendedPrice, scoreFor } from "@/lib/benchmark-grid";
import type { PicksData, SlimRow } from "@/lib/recommend-picks";
import { compareVersions, isNewer, version } from "@/lib/series";

// Expected output tokens at each effort, relative to a typical model at high,
// for a model or effort not measured (docs/effort-tokens.json). Mirrors
// EFFORT_TOKEN_MULTIPLIER in src/roadmodel/scoring.py
// (tests/test_web_effort_sync.py holds the two together).
export const EFFORT_TOKEN_MULTIPLIER = {
  low: 0.6,
  medium: 0.8,
  high: 1,
  xhigh: 1.6,
  max: 2.5,
} as const;

export type EffortLevel = keyof typeof EFFORT_TOKEN_MULTIPLIER;

// The tokens a model draws at an effort, relative to a typical model at high:
// measured where update/measure_effort_tokens.py ran it there (else derived
// from its measured efforts), else the uniform table. Mirrors
// scoring.token_multiplier.
export function tokenMultiplier(row: SlimRow, level: EffortLevel): number {
  return row.token_multiplier_by_effort?.[level] ?? EFFORT_TOKEN_MULTIPLIER[level];
}

// A model's price at an effort, in USD per 1M blended tokens: its blended
// list price (3 input : 1 output) with only the output part scaled by the
// tokens it draws there. An effort changes what the model writes, not what
// it is sent. Mirrors scoring.effort_price.
export function effortPrice(row: SlimRow, level: EffortLevel): number {
  const input = 3 * row.input_price_per_1m;
  const output = row.output_price_per_1m * tokenMultiplier(row, level);
  return (input + output) / 4;
}

export interface EffortTokensDoc {
  settable?: Record<string, string[]>;
  models?: Record<string, { levels?: Record<string, { multiplier?: number }> }>;
  speeds?: Record<string, { median_output_tokens_per_second?: number | null; runs?: number; lane?: string }>;
  derived?: Record<string, Record<string, number>>;
}

function mergeEffortMap(
  out: Record<string, number>,
  raw: Record<string, number> | undefined,
): void {
  for (const [level, v] of Object.entries(raw ?? {})) {
    if (typeof v === "number" && Number.isFinite(v) && v > 0) out[level] = v;
  }
}

function mergeMeasuredMap(
  out: Record<string, number>,
  levels: Record<string, { multiplier?: number }> | undefined,
): void {
  for (const [level, row] of Object.entries(levels ?? {})) {
    const v = row.multiplier;
    if (typeof v === "number" && Number.isFinite(v) && v > 0) out[level] = v;
  }
}

// Each effort's output-token multiplier for `id`: direct measured over direct
// derived, falling back day-one to the newest measured/derived same-series
// predecessor per level when `id` is not yet in `doc`.
export function resolveTokenMultipliers(
  id: string,
  doc: EffortTokensDoc,
): Record<string, number> | undefined {
  const out: Record<string, number> = {};
  const models = doc.models ?? {};
  const derived = doc.derived ?? {};
  const preds = [...new Set([...Object.keys(models), ...Object.keys(derived)])]
    .filter((old) => isNewer(old, id))
    .sort((a, b) => compareVersions(version(a), version(b)) || a.localeCompare(b));
  for (const old of preds) {
    mergeEffortMap(out, derived[old]);
  }
  for (const old of preds) {
    mergeMeasuredMap(out, models[old]?.levels);
  }
  // A predecessor can supply a missing measurement, never a new dial.
  // Keep the current model's own benchmark levels even if its API can't
  // set them, as derive_targets_for does in measure_effort_tokens.py.
  const offered = doc.settable?.[id];
  if (offered) {
    for (const level of Object.keys(out)) if (!offered.includes(level)) delete out[level];
  }
  mergeEffortMap(out, derived[id]);
  mergeMeasuredMap(out, models[id]?.levels);
  return Object.keys(out).length > 0 ? out : undefined;
}

export interface PriceableRow {
  input_price_per_1m: number;
  output_price_per_1m: number;
  aa_index_effort?: string | null;
  token_multiplier_by_effort?: Record<string, number>;
}

// The output-token multiplier at a model's headline effort (`aa_index_effort`),
// matching scoring.token_multiplier (measured multiplier, else uniform table);
// null when the row has no headline effort.
export function headlineTokenShare(
  row: Pick<PriceableRow, "aa_index_effort" | "token_multiplier_by_effort">,
): number | null {
  const level = row.aa_index_effort;
  if (!level) return null;
  const measured = row.token_multiplier_by_effort?.[level];
  if (typeof measured === "number" && Number.isFinite(measured) && measured > 0) {
    return measured;
  }
  if (level in EFFORT_TOKEN_MULTIPLIER) {
    return EFFORT_TOKEN_MULTIPLIER[level as EffortLevel];
  }
  if (level === "minimal") return EFFORT_TOKEN_MULTIPLIER.low;
  return 1;
}

// Blended price scaled by the output tokens drawn at the model's headline
// effort: only the output share multiplies, keeping 3 × input intact.
export function headlinePrice(row: PriceableRow): number {
  const share = headlineTokenShare(row);
  if (share === null) return blendedPrice(row.input_price_per_1m, row.output_price_per_1m);
  const input = 3 * row.input_price_per_1m;
  const output = row.output_price_per_1m * share;
  return (input + output) / 4;
}

// A surface's word for a level, compared case- and spacing-free: Claude
// Code's "Extra high" is xhigh, its Ultracode stands for max, and so does
// Codex's ultra (the scorer reads both as max).
const LEVEL_WORDS: Record<string, EffortLevel> = {
  low: "low",
  medium: "medium",
  high: "high",
  xhigh: "xhigh",
  extrahigh: "xhigh",
  max: "max",
  ultracode: "max",
  ultra: "max",
};

const LEVEL_LABEL: Record<EffortLevel, string> = {
  low: "Low",
  medium: "Medium",
  high: "High",
  xhigh: "Extra high",
  max: "Max",
};

export function effortLabel(level: EffortLevel): string {
  return LEVEL_LABEL[level];
}

// Any AA effort name as the dials word it ("xhigh" → "Extra high"), Gemini's
// "minimal" included; an unknown name is shown as given.
export function effortWord(level: string): string {
  if (level === "minimal") return "Minimal";
  return level in LEVEL_LABEL ? LEVEL_LABEL[level as EffortLevel] : level;
}

// The level a pick's settings run it at: Effort, or Intelligence on Codex.
export function pickEffort(settings: Record<string, unknown> | null | undefined): EffortLevel | null {
  const raw = settings?.effort ?? settings?.intelligence;
  if (typeof raw !== "string" || !raw) return null;
  return LEVEL_WORDS[raw.toLowerCase().replace(/[\s_-]+/g, "")] ?? null;
}

export interface EffortPoint {
  row: SlimRow;
  level: EffortLevel | null;
  index: number;
  price: number;
}

// A model's points on the frontier: one per effort AA measured, at its price
// there (effortPrice), or its headline figure at list price.
export function effortPoints(row: SlimRow): EffortPoint[] {
  if (row.aa_index === null) return [];
  const by: Record<string, number> = {
    ...(row.aa_index_by_effort_estimated ?? {}),
    ...(row.aa_index_by_effort ?? {}),
  };
  const levels = (Object.keys(EFFORT_TOKEN_MULTIPLIER) as EffortLevel[]).filter(
    (l) => typeof by[l] === "number" && Number.isFinite(by[l]),
  );
  if (levels.length === 0) {
    if (row.aa_index === null) return [];
    const headLevel =
      row.aa_index_effort && row.aa_index_effort in EFFORT_TOKEN_MULTIPLIER
        ? (row.aa_index_effort as EffortLevel)
        : null;
    return [{ row, level: headLevel, index: row.aa_index, price: headlinePrice(row) }];
  }
  return levels.map((level) => ({
    row,
    level,
    index: by[level],
    price: effortPrice(row, level),
  }));
}

// The model's row read at one effort: named for it, its AA Index and effort there.
export function named(row: SlimRow, level: EffortLevel, index: number): SlimRow {
  return { ...row, name: `${row.name} · ${effortLabel(level)}`, aa_index: index, aa_index_effort: level };
}

export interface PickAtEffort {
  // The pick's row as it runs: named for its effort, its AA Index, Score and
  // frontier mark read there. The model's own row when AA did not measure
  // the pick's effort (or the pick names none).
  row: SlimRow;
  // What beats it at its price or less, read the same way; null on the
  // frontier or with no measured effort (the row's own mark then holds).
  leader: SlimRow | null;
  // The effort the facts were read at, or null.
  level: EffortLevel | null;
  // The tokens the pick draws at its effort relative to a typical model at
  // high (tokenMultiplier): the Score's price, like the chart's, scales the
  // output part of the blended price by this (effortPrice). Null with no level.
  tokenShare: number | null;
}

// The AA Index and price the service read for an option at its level
// (lib/api.ts RankedOption): the figures a roadmap's Settings print. The index
// may be an estimate for a level Artificial Analysis did not measure the model
// at, which the catalog's rows cannot supply.
export interface OptionFacts {
  index?: number | null;
  // Whether the service read that index as an estimate. A model Artificial
  // Analysis names no effort for is measured once, and that figure stands at
  // whatever level a surface with no dial runs it: measured, at a level the
  // catalog's rows do not name.
  indexEstimated?: boolean;
  price?: number | null;
}

export function pickAtEffort(
  data: PicksData,
  row: SlimRow,
  level: EffortLevel | null,
  facts: OptionFacts = {},
): PickAtEffort {
  const measured = level ? row.aa_index_by_effort?.[level] : undefined;
  const estimated = level ? row.aa_index_by_effort_estimated?.[level] : undefined;
  const index = level ? (measured ?? facts.index ?? estimated ?? undefined) : undefined;
  if (!level || index === undefined) {
    const leader = row.value_beaten_by ? (data.rows[row.value_beaten_by] ?? null) : null;
    return { row, leader, level: null, tokenShare: null };
  }
  const price = facts.price ?? effortPrice(row, level);
  // The strongest point the viewer can run at this price or less that scores
  // higher; ties on index go to the cheaper.
  const rowInPool = (r: SlimRow) => data.pool === null || data.pool.includes(r.id);
  const leader =
    Object.values(data.rows)
      .filter(rowInPool)
      .flatMap(effortPoints)
      .filter((p) => p.price <= price + 1e-9 && p.index > index)
      .sort((a, b) => b.index - a.index || a.price - b.price)[0] ?? null;
  // The Score weighs the AA Index at this effort against the price the
  // frontier places it at (the same figure the chart plots), so a higher
  // effort is credited its higher index and charged for its extra tokens.
  const tokenShare = tokenMultiplier(row, level);
  const at: SlimRow = {
    ...named(row, level, index),
    // A level Artificial Analysis did not measure this model at: the index
    // is roadmodel's estimate from the levels it did (shown ≈), unless the
    // service says the figure it read is a measurement.
    aa_index_level_estimated: measured === undefined && facts.indexEstimated !== false,
    value_score: scoreFor(data.fit, price, index),
    value_frontier: rowInPool(row) && leader === null,
    value_beaten_by: leader ? leader.row.id : null,
  };
  return {
    row: at,
    leader: leader ? (leader.level ? named(leader.row, leader.level, leader.index) : leader.row) : null,
    level,
    tokenShare,
  };
}
