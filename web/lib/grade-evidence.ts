// Reproduce the displayed letter using the full benchmark population.
// Inject only this model's estimate or alternate effort. Every peer retains
// its measured headline figures, including peers outside the viewer's stack.
import {
  CATEGORY_FIGURE, COMPOSITE_DERIVATION, GAP_DERIVATION, RANK_DERIVATION, SPEED_BANDS,
  compositeBreakdown, gapBreakdown, gapLetter, gradedValue, rankBreakdown, type BenchKey, type RatingRow,
} from "./benchmark-grid";
import type { Category, ModelRow, RatingBasis } from "./catalog-fields";

export function gradeCoverage(m: ModelRow, cat: Category, level?: string) {
  const key = CATEGORY_FIGURE[cat];
  const keys = COMPOSITE_DERIVATION[cat]?.parts ?? (key ? [key] : []);
  const results = level ? m.direct_by_effort?.[level] : m.bench?.values;
  const hosted = cat === "speed" && m.speed_from_host;
  const direct = keys.flatMap((k) => {
    const value = results?.[k];
    return !hosted && value != null ? [{ key: k, value }] : [];
  });
  const missing = keys.filter((k) => !direct.some((d) => d.key === k));
  // Different tasks and endpoints provide context only. A headline run
  // cannot stand in for a measurement at another effort.
  const related = cat === "knowledge" && !level ? m.factuality
    : cat === "coding" ? results?.lmarena_coding
    : hosted ? results?.median_output_tokens_per_second : null;
  const basis: RatingBasis = keys.length && !missing.length ? "measured"
    : direct.length || related != null ? "partial" : "estimated";
  return { basis, direct, missing, related };
}

export function gradeBasis(m: ModelRow, cat: Category, level?: string) {
  return gradeCoverage(m, cat, level).basis;
}

export function gradeEvidence(m: ModelRow, cat: Category, market: readonly RatingRow[], level?: string) {
  const basis = gradeBasis(m, cat, level);
  const composite = COMPOSITE_DERIVATION[cat];
  const key = CATEGORY_FIGURE[cat];
  const keys = composite?.parts ?? (key ? [key] : []);
  const values: Partial<Record<BenchKey, number>> = {};
  for (const k of keys) {
    // What the model was measured at stands, and an estimate fills the rest. A
    // host's timing is another endpoint's, so it stands for nothing here.
    const value = level ? m.grade_inputs?.[level]?.[k]?.value
      : cat === "speed" && basis !== "measured" ? null
      : gradedValue(m, k) ?? m.aa_estimated_figures?.[k];
    if (value != null) values[k] = value;
  }
  if (keys.some((k) => values[k] == null) || !keys.length) {
    return { kind: "missing" } as const;
  }
  const field = market.map((r) => r.id === m.id ? { id: m.id, bench: { values } } : r);
  if (cat === "speed") {
    const speed = values.median_output_tokens_per_second!;
    const index = SPEED_BANDS.findIndex((b) => speed >= b.least);
    const band = SPEED_BANDS[index];
    const next = index < 0 ? SPEED_BANDS.at(-1) : SPEED_BANDS[index - 1];
    return { kind: "speed", speed, letter: band?.letter ?? "D", min: band?.least, next } as const;
  }
  const bands = GAP_DERIVATION[cat];
  if (bands) {
    const { score, components } = gapBreakdown({ id: m.id, bench: { values } }, cat)!;
    const scores = field.flatMap((r) => gapBreakdown(r, cat)?.score ?? []);
    const top = Math.max(score, ...scores);
    const gap = top - score;
    return {
      kind: "gap", score, top, gap, bands, components, letter: gapLetter(gap, bands), count: scores.length,
    } as const;
  }
  // A component rank is counted from the bottom. The final rank is from
  // the top, with a different denominator and ties kept together.
  const rows = compositeBreakdown(field, keys);
  const { score, components } = rows.find((r) => r.id === m.id)!;
  return {
    kind: "rank", score, components,
    ...rankBreakdown(score, rows.map((r) => r.score), RANK_DERIVATION[cat]!),
  } as const;
}

export type GradeEvidence = ReturnType<typeof gradeEvidence>;
