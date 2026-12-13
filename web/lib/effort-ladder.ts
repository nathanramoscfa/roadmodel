// web/lib/effort-ladder.ts
//
// A /models row at each effort its model offers: what the Effort column's card
// lists and the expanded row's effort rows show. One step per effort, highest
// first, each with the AA Index there (Artificial Analysis's figure where it
// ran the model at that effort, else roadmodel's estimate, shown ≈), the
// output tokens the model draws there, and the Adj. price and cost tier they
// set: the headline step's are the row's own.
import { costTierForPrice, type CostTier, type ModelRow } from "@/lib/catalog-fields";
import { headlinePrice, headlineTokenShare } from "@/lib/pick-effort";

// Highest first; Gemini's "minimal" sits below Low.
export const EFFORT_LEVEL_ORDER = ["max", "xhigh", "high", "medium", "low", "minimal"] as const;

export interface EffortStep {
  level: string;
  // The effort the row's own AA Index, Score and Adj. price are read at.
  headline: boolean;
  // The AA Index at this effort, or null when nothing says how it does there.
  index: number | null;
  // Whether that index is roadmodel's estimate rather than AA's measurement.
  indexEstimated: boolean;
  // Output tokens drawn here, relative to a typical model at High.
  tokens: number;
  // The Adj. price here: (3 × input + tokens × output) ÷ 4, per 1M tokens.
  price: number;
  tier: CostTier;
}

type PricedRow = Pick<
  ModelRow,
  "input_price_per_1m" | "output_price_per_1m" | "token_multiplier_by_effort"
>;

// The output-token multiplier at `level`: the model's measured draw, else
// the typical one (lib/pick-effort.ts headlineTokenShare's rule).
export function tokensAtEffort(row: PricedRow, level: string): number {
  return headlineTokenShare({ ...row, aa_index_effort: level }) ?? 1;
}

// The Adj. price at `level`, by the rule the Adj. price column applies at
// the headline effort (lib/pick-effort.ts headlinePrice).
export function priceAtEffort(row: PricedRow, level: string): number {
  return headlinePrice({ ...row, aa_index_effort: level });
}

export function effortLadder(row: ModelRow): EffortStep[] {
  const head = row.aa_index_effort ?? null;
  const measured = row.aa_index_by_effort ?? {};
  const estimated = row.aa_index_by_effort_estimated ?? {};
  const offered = new Set([
    ...Object.keys(measured),
    ...Object.keys(row.token_multiplier_by_effort ?? {}),
    ...Object.keys(estimated),
    ...(head ? [head] : []),
  ]);
  const rowEstimated = row.aa_index_source === "estimated" || row.aa_index_source === "inherited";
  return EFFORT_LEVEL_ORDER.filter((level) => offered.has(level)).map((level) => {
    const own = measured[level];
    const headline = level === head;
    const index = own ?? (headline ? row.aa_index : (estimated[level] ?? null));
    const price = priceAtEffort(row, level);
    return {
      level,
      headline,
      index,
      indexEstimated: own === undefined && index !== null && (!headline || rowEstimated),
      tokens: tokensAtEffort(row, level),
      price,
      tier: costTierForPrice(price),
    };
  });
}

// The index as the row shows it: AA's figure as given; an estimate read from
// AA's own efforts to a tenth (it is about one point off), and one from
// roadmodel's estimate of an unmeasured model to a whole point, as the row's
// own AA Index is.
export function formatStepIndex(step: EffortStep, row: Pick<ModelRow, "aa_index_source">): string {
  if (step.index === null) return "—";
  if (!step.indexEstimated) return String(step.index);
  return row.aa_index_source === "snapshot" ? `≈${step.index.toFixed(1)}` : `≈${Math.round(step.index)}`;
}

// "7.4×": the token multiplier to the tenth, "0.75×" below 1 where a tenth
// would hide the difference between efforts.
export function formatTokens(tokens: number): string {
  return `${tokens < 1 ? tokens.toFixed(2) : tokens.toFixed(1)}×`;
}

// "$40.08", "$6.77", "$10": an Adj. price as the Adj. price column prints it.
export function formatAdjPrice(v: number): string {
  return `$${Number(v.toFixed(2)).toString()}`;
}
