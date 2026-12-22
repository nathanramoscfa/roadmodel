// web/components/ScoreCards.tsx
//
// What the /models hover cards say. One visual language:
//   ScoreBreakdownCard — a table Score, taken apart into parts that add up to
//                        the printed figure (lib/benchmark-grid scoreBreakdown)
//   IndexCard          — a table AA Index: the figure, the AA model it was
//                        measured as, the model's own benchmarks ranked in the
//                        catalog with a verdict on whether they bear the index
//                        out (lib/benchmark-grid indexEvidence), and the top
//                        score at its price or less (the frontier)
//   FrontierPointCard  — a dot on the frontier chart: AA Index, blended price,
//                        and where it stands across the whole catalog
//   FrontierStepCard   — the frontier line: the top score a price buys
// Every card that shows a Score also shows FrontierStatus: the Score measures
// vertical distance from the continuous whole-catalog price line, and
// FrontierStatus shows the top model at that price or less in the whole catalog
// or the active Provider/Jurisdiction pool (FrontierScope).
// Figures come from the same ScoreFit the table and charts use, so a card can
// never disagree with the cell or the dot it explains.
import { createContext, useContext, type ReactNode } from "react";

import {
  blendedPrice,
  DERIVATION_BANDS,
  ESTIMATE_CEILING,
  SPEED_RULE,
  formatBench,
  formatScore,
  formatSigned,
  GRID_COLUMN_BY_KEY,
  scoreBreakdown,
  scoreFor,
  VALUE_HIGH,
  VALUE_LOW,
  type BenchColumn,
  type EvidenceVerdict,
  type IndexEvidence,
  type ScoreFit,
} from "@/lib/benchmark-grid";
import {
  CATEGORY_DEFS,
  COST_TIER_DEFS,
  COST_TIER_DOT,
  costTierForPrice,
  ratingBadge,
  type RatingBasis,
  formatPrice,
  type Category,
  type CostTier,
  type ModelRow,
  type Rating,
} from "@/lib/catalog-fields";
import { RATING_SCALE } from "@/lib/glossary";
import { EFFORT_TOKEN_MULTIPLIER, effortLabel, effortPrice, effortWord, headlinePrice, headlineTokenShare, type EffortLevel } from "@/lib/pick-effort";
import { effortLadder, formatAdjPrice, formatStepIndex, formatTokens } from "@/lib/effort-ladder";

const RATING_MEANING: Record<string, string> = Object.fromEntries(
  RATING_SCALE.map((r) => [r.rating, r.meaning]),
);

// Which models the frontier compares (lib/catalog-filter poolScope), as a
// modifier for "every ___ model": null for the whole catalog, else "US + EU"
// or "Anthropic" on /models, or YOUR_MODELS on /recommend. The pages provide
// it; the cards read it.
export const FrontierScope = createContext<string | null>(null);

// The /recommend scope: the models the viewer's Settings reach.
export const YOUR_MODELS = "your";

const MUTED = "text-brand-slate-500 dark:text-brand-slate-400";
const STRONG = "text-brand-slate-900 dark:text-brand-slate-50";
const RULE = "border-brand-slate-200 dark:border-brand-slate-600";

// A price in a card: always two decimals, so "$8.00" lines up with "$6.65".
const usd = (v: number) => `$${v.toFixed(2)}`;

// One decimal, typographic minus, no sign for positives: "57.6", "−5.2".
// "≈" before an index AA has not measured: an earlier version's copy,
// roadmodel's estimate from the launch table, or, on /recommend, a measured
// model read at an effort AA did not measure it at.
function approx(m: Pick<ModelRow, "aa_index_source" | "aa_index_level_estimated">): string {
  return m.aa_index_source === "inherited" || m.aa_index_source === "estimated" || m.aa_index_level_estimated
    ? "≈"
    : "";
}

// "A", "A and B", "A, B and C".
function listNames(names: readonly string[]): string {
  if (names.length <= 1) return names.join("");
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

function num(v: number): string {
  const r = Math.round(v * 10) / 10;
  return (r < 0 ? "−" : "") + Math.abs(r).toFixed(1);
}

// Signed two-decimal figure for standardised gaps ("+1.37", "−0.86", "0.00").
function signed2(v: number): string {
  const r = Math.round(v * 100) / 100;
  if (r === 0) return "0.00";
  return (r > 0 ? "+" : "−") + Math.abs(r).toFixed(2);
}

// A model's index as the cards print it: AA's to one decimal; an estimate, good
// to about four points, as the whole number the table shows; either marked ≈
// when AA has not measured it.
export function indexText(
  m: Pick<ModelRow, "aa_index" | "aa_index_source" | "aa_index_level_estimated">,
): string {
  if (m.aa_index === null) return "—";
  return `${approx(m)}${m.aa_index_source === "estimated" ? String(Math.round(m.aa_index)) : num(m.aa_index)}`;
}

// Colour rule for a 0–100% Value percentile: top quartile (≥75%) reads green,
// bottom quartile (≤25%) reads orange, middle half stays neutral.
export function scoreToneClass(score: number): string {
  if (score >= VALUE_HIGH) return "text-emerald-700 dark:text-emerald-300";
  if (score <= VALUE_LOW) return "text-orange-700 dark:text-orange-300";
  return STRONG;
}

function CardHeader({ name, tier }: { name: string; tier: CostTier }) {
  return (
    <div className="flex items-baseline justify-between gap-4">
      <p className={"text-sm font-semibold " + STRONG}>{name}</p>
      <span className={"inline-flex shrink-0 items-center gap-1.5 text-xs " + MUTED}>
        <span className={"inline-block h-2 w-2 rounded-full " + COST_TIER_DOT[tier]} />
        {COST_TIER_DEFS[tier].label} cost
      </span>
    </div>
  );
}

function Row({
  label,
  value,
  className = "",
  valueClass = "",
  testId,
}: {
  label: ReactNode;
  value: ReactNode;
  className?: string;
  valueClass?: string;
  testId?: string;
}) {
  return (
    <div className={"flex items-baseline justify-between gap-6 " + className}>
      <span>{label}</span>
      <span
        className={"whitespace-nowrap text-right tabular-nums " + valueClass}
        data-testid={testId}
      >
        {value}
      </span>
    </div>
  );
}

// The whole-catalog half of the story, in every card (the filtered pool's,
// when the filters narrow it). A green ring marks a model on the cost/quality
// frontier: the top AA Index at its price or less.
// Any other model is shown with the model that holds the top score at its
// price or less, so a card that shows a Score shows this too.
export function FrontierStatus({
  model: m,
  leader,
}: {
  model: ModelRow;
  // The row m.value_beaten_by names; null on the frontier.
  leader: ModelRow | null;
}) {
  const scope = useContext(FrontierScope);
  if (m.aa_index === null) return null;
  const heading = (
    <p className={"mb-1 text-[11px] font-semibold uppercase tracking-wide " + MUTED}>
      {scope ? `Across ${scope} models` : "Across the whole catalog"}
    </p>
  );
  if (m.value_frontier || !leader || leader.aa_index === null) {
    return (
      <div
        className="rounded-md border border-emerald-500/40 bg-emerald-50 px-3 py-2 text-xs leading-[1.125rem] dark:bg-emerald-500/10"
        data-testid="frontier-status"
        data-frontier="1"
      >
        {heading}
        <p className="flex items-start gap-2">
          <span className="mt-[4px] inline-block h-2.5 w-2.5 shrink-0 rounded-full border-2 border-emerald-500" />
          <span>
            <span className={"font-semibold " + STRONG}>On the cost/quality frontier.</span> It
            scores higher on ECI than every other{" "}
            {scope === YOUR_MODELS ? "model you can use" : scope ? `${scope} model` : "model"} at its
            price or less.
          </span>
        </p>
      </div>
    );
  }
  const price = headlinePrice(m);
  const leaderPrice = headlinePrice(leader);
  // On /recommend an estimate stands on the frontier where the recommender
  // counts it, a margin below the figure it prints (aa_index_margin), so the
  // two are compared as counted.
  const counted = (r: ModelRow) => (r.aa_index ?? 0) - (r.aa_index_margin ?? 0);
  const asCounted = (m.aa_index_margin ?? 0) > 0 || (leader.aa_index_margin ?? 0) > 0;
  const scores = counted(leader) > counted(m) ? "scores higher" : "scores the same";
  const costs = leaderPrice < price - 1e-9 ? "costs less" : "costs the same";
  const priceLabel = m.aa_index_effort || leader.aa_index_effort ? "Effort-adjusted price" : "Blended price";
  const tokenDraw = tokenDrawText(m, leader, leaderPrice, price);
  return (
    <div
      className="rounded-md border border-brand-slate-200 bg-brand-slate-50 px-3 py-2 text-xs leading-[1.125rem] dark:border-brand-slate-600 dark:bg-brand-slate-900/70"
      data-testid="frontier-status"
      data-frontier="0"
      data-beaten-by={leader.id}
    >
      {heading}
      <p>
        <span className={"font-semibold " + STRONG}>
          Top score at this price or less: {leader.name}
        </span>{" "}
        ({COST_TIER_DEFS[leader.tier_cost].label} cost). It {scores} and {costs}.
      </p>
      <Row
        className="mt-1"
        label={asCounted ? "ECI, as counted" : "ECI"}
        value={
          asCounted
            ? `${num(counted(leader))} vs ${num(counted(m))}`
            : `${indexText(leader)}${leader.aa_index_source === "cited" ? " (cited)" : ""} vs ${indexText(m)}`
        }
        valueClass={STRONG}
        testId="frontier-status-index"
      />
      <Row label={priceLabel} value={`${usd(leaderPrice)} vs ${usd(price)}`} valueClass={STRONG} />
      {tokenDraw && (
        <p className={"mt-1 " + MUTED} data-testid="frontier-status-tokens">
          {tokenDraw}
        </p>
      )}
    </div>
  );
}

// The output tokens each model draws at its headline effort, which is what
// the effort-adjusted price scales list output price by. It explains a model
// that is cheaper on list yet costs more here.
function tokenDrawText(m: ModelRow, leader: ModelRow, leaderPrice: number, price: number): string | null {
  const draw = (r: ModelRow) => {
    const share = headlineTokenShare(r);
    return share === null || !r.aa_index_effort ? null : { effort: effortWord(r.aa_index_effort), share };
  };
  const own = draw(m);
  const lead = draw(leader);
  const typical = "the output tokens of a typical model at High";
  let text: string;
  if (own && lead) {
    text =
      `At ${own.effort}, ${m.name} writes ${own.share}× ${typical}; ` +
      `at ${lead.effort}, ${leader.name} writes ${lead.share}×.`;
  } else if (own) {
    text = `At ${own.effort}, ${m.name} writes ${own.share}× ${typical}.`;
  } else if (lead) {
    text = `At ${lead.effort}, ${leader.name} writes ${lead.share}× ${typical}.`;
  } else {
    return null;
  }
  const listCheaper =
    blendedPrice(m.input_price_per_1m, m.output_price_per_1m) <
    blendedPrice(leader.input_price_per_1m, leader.output_price_per_1m) - 1e-9;
  if (listCheaper && leaderPrice < price - 1e-9) {
    text += ` That outweighs ${m.name}’s lower list price.`;
  }
  return text;
}

// A dot on the frontier chart: the model, its AA Index and blended price, and
// where it stands across the whole catalog.
export function FrontierPointCard({ model: m, leader }: { model: ModelRow; leader: ModelRow | null }) {
  if (m.aa_index === null) return null;
  const price = headlinePrice(m);
  const share = headlineTokenShare(m);
  // /recommend: how far below its estimate the recommender counts this point.
  const margin = m.aa_index_margin ?? 0;
  return (
    <div className="w-[19rem] max-w-full" data-testid="frontier-point-card">
      <CardHeader name={m.name} tier={m.tier_cost} />
      <div className="mt-2 space-y-0.5">
        <Row label="ECI" value={`${indexText(m)}`} valueClass={"font-semibold " + STRONG} />
        {margin > 0 && (
          <Row
            label="Counted as"
            value={num(m.aa_index - margin)}
            valueClass={STRONG}
            testId="frontier-point-counted"
          />
        )}
        <Row
          label={m.aa_index_effort ? `Price at ${effortWord(m.aa_index_effort)}` : "Blended price"}
          value={`${usd(price)} per 1M tokens`}
          valueClass={STRONG}
        />
        <p className={"text-right text-xs tabular-nums " + MUTED}>
          (3 × {formatPrice(m.input_price_per_1m)} input + {formatPrice(m.output_price_per_1m)} output
          {share !== null && <> × {share}</>}) ÷ 4
        </p>
        {margin > 0 && (
          <p className={"pt-1 text-xs leading-[1.125rem] " + MUTED}>
            The index is roadmodel&rsquo;s estimate until Epoch AI measures this model. The
            recommender counts it {num(margin)} points lower for its uncertainty, and the chart plots it
            there.
          </p>
        )}
      </div>
      <div className="mt-2.5">
        <FrontierStatus model={m} leader={leader} />
      </div>
    </div>
  );
}

// The frontier line under the pointer: the top AA Index that price buys, and
// the model that holds it.
export function FrontierStepCard({ atPrice, model: m }: { atPrice: number; model: ModelRow }) {
  if (m.aa_index === null) return null;
  const price = headlinePrice(m);
  return (
    <div className="w-[19rem] max-w-full" data-testid="frontier-step-card">
      <p className={"text-sm font-semibold " + STRONG}>Top score at {usd(atPrice)} or less</p>
      <div className="mt-2 rounded-md border border-emerald-500/40 bg-emerald-50 px-3 py-2 dark:bg-emerald-500/10">
        <CardHeader name={m.name} tier={m.tier_cost} />
        <div className="mt-1.5 space-y-0.5 text-xs">
          <Row label="ECI" value={`${indexText(m)}`} valueClass={"font-semibold " + STRONG} />
          <Row
            label={m.aa_index_effort ? `Price at ${effortWord(m.aa_index_effort)}` : "Blended price"}
            value={`${usd(price)} per 1M tokens`}
            valueClass={STRONG}
          />
        </div>
      </div>
      <p className={"mt-2 text-xs leading-[1.125rem] " + MUTED}>
        The line holds this height until the next ringed model, where it steps up.
      </p>
    </div>
  );
}

// The older row only remains when its replacement is out of reach.
export function SupersededCard({ model: m }: { model: ModelRow }) {
  return (
    <div className="w-[21rem] max-w-full" data-testid="superseded-card-body">
      <CardHeader name={m.name} tier={m.tier_cost} />
      <p className={"mt-2 text-xs leading-[1.125rem] " + STRONG}>
        The replacement is currently outside your available models. This row stays until
        the replacement becomes available{m.retires_on ? ` or ${m.retires_on}` : ""}.
      </p>
      {m.shutdown_on && <p data-testid="superseded-card-deprecated">Provider shutdown on {m.shutdown_on}.</p>}
    </div>
  );
}

export function IndexCard({
  model: m,
  leader,
  snapshot,
  evidence = null,
}: {
  model: ModelRow;
  leader: ModelRow | null;
  snapshot: string;
  // The model's own benchmarks ranked in the catalog (null when AA has no
  // index for it in the snapshot).
  evidence?: IndexEvidence | null;
}) {
  if (m.aa_index === null) return null;
  return (
    <div className="w-[20rem] max-w-full" data-testid="index-card">
      <CardHeader name={m.name} tier={m.tier_cost} />
      <div className="mt-2">
        <Row
          label={<span className={"font-semibold " + STRONG}>Epoch Capabilities Index</span>}
          value={`${indexText(m)}${m.aa_index_effort ? ` at ${effortWord(m.aa_index_effort)}` : ""}`}
          valueClass={"text-sm font-bold " + STRONG}
        />
      </div>
      <p className={"mt-1 text-xs leading-[1.125rem] " + MUTED}>
        Epoch AI&rsquo;s continuous cross-benchmark capability index (CC-BY 4.0).{" "}
        {m.aa_index_source === "cited"
          ? "As cited in the catalog; this model is not in the benchmark snapshot yet."
          : m.aa_index_source === "inherited"
            ? `An estimate: ${m.aa_inherited_from}'s ECI from the snapshot of ${snapshot}, which ${m.name} stands on until Epoch AI measures it. The recommender ranks it the same way.`
            : m.aa_index_source === "estimated"
              ? m.aa_estimate_method === "prior"
                ? `roadmodel's day-one estimate, within about ${m.aa_index_band} points: placed against measured catalog models at ${m.name}'s price and role until Epoch AI measures it or its vendor publishes a benchmark comparison table. The recommender ranks it on this estimate, ${Math.round((m.aa_index_band ?? 6) * 5) / 10} points lower for its uncertainty.`
                : m.aa_estimate_method === "predecessor"
                  ? `roadmodel's estimate, within about ${m.aa_index_band} points: ${m.aa_estimate_anchors?.[0] ?? m.aa_inherited_from}'s measured ECI, until Epoch AI measures ${m.name}. The recommender ranks it on this estimate, ${Math.round((m.aa_index_band ?? 5) * 5) / 10} points lower for its uncertainty.`
                  : (m.aa_estimate_anchors?.length ?? 0) === 0
                    ? `roadmodel's estimate, within about ${m.aa_index_band} points: ${m.name}'s published component benchmarks placed on Epoch AI's ECI scale until Epoch AI measures ${m.name}. The recommender ranks it on this estimate, ${Math.round((m.aa_index_band ?? 3.5) * 5) / 10} points lower for its uncertainty.`
                    : `roadmodel's estimate, within about ${m.aa_index_band} points: ${m.aa_estimate_via ? `${m.name}'s scores in the launch benchmarks of ${listNames(m.aa_estimate_via)}` : `${m.name}'s launch benchmarks`} set beside ${listNames(m.aa_estimate_anchors ?? [])}, which Epoch AI has measured, until it measures ${m.name} too${m.aa_estimate_via ? "" : ", and adjusted by how its maker's earlier launch benchmarks compared with Epoch AI's measurements"}. The recommender ranks it on this estimate, ${Math.round((m.aa_index_band ?? 3.5) * 5) / 10} points lower for its uncertainty.`
              : `From the snapshot of ${snapshot}.`}
      </p>
      {m.bench && (
        <p className={"mt-1 text-xs leading-[1.125rem] " + MUTED} data-testid="index-measured-as">
          Measured as <span className={STRONG}>{m.bench.aa_name}</span>
          {m.bench.release_date ? `, released ${m.bench.release_date}` : ""}.
        </p>
      )}
      {evidence && evidence.items.length > 0 && <IndexEvidenceBlock evidence={evidence} />}
      <div className="mt-2.5">
        <FrontierStatus model={m} leader={leader} />
      </div>
    </div>
  );
}

const VERDICT_TEXT: Record<EvidenceVerdict, string> = {
  agrees: "Its benchmark ranks agree with its index rank: its own results bear the index out.",
  above: "Its index ranks above most of its own benchmarks; weigh the index alongside them.",
  below: "Its index ranks below most of its own benchmarks; its individual results run stronger.",
};

const VERDICT_TONE: Record<EvidenceVerdict, string> = {
  agrees: "text-emerald-700 dark:text-emerald-300",
  above: "text-amber-700 dark:text-amber-300",
  below: "text-amber-700 dark:text-amber-300",
};

// Where the model's index comes from, in its own results: each benchmark AA
// measured it on, its rank in this catalog, then the index's rank, and the
// verdict (lib/benchmark-grid indexEvidence).
function IndexEvidenceBlock({ evidence: e }: { evidence: IndexEvidence }) {
  const rank = (r: number, of: number) => (
    <span className={"ml-2 inline-block min-w-[4.25rem] text-left " + MUTED}>
      #{r} of {of}
    </span>
  );
  return (
    <div
      className="mt-2.5 rounded-md bg-brand-slate-50 px-3 py-2 dark:bg-brand-slate-900/70"
      data-testid="index-evidence"
      data-verdict={e.verdict ?? ""}
    >
      <p className={"mb-1 text-[11px] font-semibold uppercase tracking-wide " + MUTED}>
        Its own benchmarks, ranked in this catalog
      </p>
      {e.items.map((it) => {
        const col = GRID_COLUMN_BY_KEY[it.key];
        return (
          <Row
            key={it.key}
            className="text-xs"
            label={col.label}
            value={
              <>
                <span className={STRONG}>{formatBench(it.value, col.unit)}</span>
                {rank(it.rank, it.of)}
              </>
            }
            testId="index-evidence-row"
          />
        );
      })}
      <div className={"my-1 border-t " + RULE} />
      <Row
        className="text-xs"
        label={<span className="font-semibold">Epoch Capabilities Index</span>}
        value={
          <>
            <span className={"font-semibold " + STRONG}>{num(e.index.value)}</span>
            {rank(e.index.rank, e.index.of)}
          </>
        }
        testId="index-evidence-index"
      />
      {e.verdict && (
        <p
          className={"mt-1.5 text-xs leading-[1.125rem] " + VERDICT_TONE[e.verdict]}
          data-testid="index-verdict"
        >
          {VERDICT_TEXT[e.verdict]}
        </p>
      )}
    </div>
  );
}

// Subscript ten for log₁₀, kept as one unit so it never wraps apart.
const LOG10 = (
  <span className="whitespace-nowrap">
    log<sub className="text-[0.7em]">10</sub>
  </span>
);

interface BestEffortInsight {
  label: string;
  price: number;
  index: number;
  score: number;
  estimated: boolean;
}

// Check if another effort for this model achieves materially higher Value
// (≥ 5 percentage points above the currently shown effort). Surfaces cases
// like Opus 5.5 at Extra high vs Max.
function bestValueEffort(
  m: ModelRow,
  fit: ScoreFit,
  currentScore: number,
  currentEffortLabel: string | null,
): BestEffortInsight | null {
  const measured = m.aa_index_by_effort ?? {};
  const byEffort = { ...(m.aa_index_by_effort_estimated ?? {}), ...measured };
  if (Object.keys(byEffort).length === 0) return null;
  let best: BestEffortInsight | null = null;
  for (const [level, aa] of Object.entries(byEffort)) {
    if (!(level in EFFORT_TOKEN_MULTIPLIER)) continue;
    const eff = level as EffortLevel;
    const label = effortLabel(eff);
    if (currentEffortLabel && label.toLowerCase() === currentEffortLabel.toLowerCase()) continue;
    const p = effortPrice(m, eff);
    const sc = scoreFor(fit, p, aa);
    if (sc === null) continue;
    if (!best || sc > best.score) {
      best = { label, price: p, index: aa, score: sc, estimated: !(level in measured) };
    }
  }
  if (!best || best.score < currentScore + 5) return null;
  return best;
}

export function ScoreBreakdownCard({
  model: m,
  fit,
  snapshot,
  leader,
  effort = null,
}: {
  model: ModelRow;
  fit: ScoreFit;
  // Artificial Analysis snapshot stamp, e.g. "2026-09-22 22:09 UTC".
  snapshot: string;
  // The model that beats this one across the whole catalog (null on the frontier).
  leader: ModelRow | null;
  // A /recommend pick read at the effort it runs: its AA Index is the one
  // measured there, and its price is the blended price with its output part
  // scaled by the tokens it draws there relative to a typical model at high
  // (lib/pick-effort.ts effortPrice), the figure the frontier chart plots.
  effort?: { label: string; tokenShare: number } | null;
}) {
  const listPrice = blendedPrice(m.input_price_per_1m, m.output_price_per_1m);
  const defaultShare = headlineTokenShare(m);
  const activeEffort =
    effort ??
    (m.aa_index_effort && defaultShare !== null
      ? { label: effortWord(m.aa_index_effort), tokenShare: defaultShare }
      : null);
  const price = activeEffort
    ? (3 * m.input_price_per_1m + m.output_price_per_1m * activeEffort.tokenShare) / 4
    : listPrice;
  const b = scoreBreakdown(fit, price, m.aa_index);
  if (!b) return null;
  const s = b.shown;
  const delta = -s.priceAdjustment;
  const absDelta = Math.abs(delta);
  const perDouble = b.slope * Math.log10(2);
  const factor = delta >= 0 ? Math.max(1, b.priceRatio) : Math.max(1, 1 / b.priceRatio);
  const factorText = factor >= 10 ? factor.toFixed(1) : factor.toFixed(2);
  const rangeText = `${usd(fit.minPrice)}–${usd(fit.maxPrice)}`;
  const bestAlt = bestValueEffort(m, fit, b.score, activeEffort?.label ?? null);

  let marketLineSentence: ReactNode;
  if (absDelta === 0) {
    marketLineSentence = (
      <>
        The {b.marketN} measured models span {rangeText} (geometric midpoint {usd(b.typicalPrice)}).
        At {usd(b.price)}, right at that midpoint, today&rsquo;s market line sits at {num(s.marketMean)} ECI.
      </>
    );
  } else if (delta > 0) {
    marketLineSentence = (
      <>
        The {b.marketN} measured models span {rangeText} (geometric midpoint {usd(b.typicalPrice)}).
        At {usd(b.price)} ({factorText}× that midpoint), today&rsquo;s log-scale line adds{" "}
        <span className="tabular-nums">
          {num(b.slope)} × {LOG10}({factorText}) = +{num(absDelta)}
        </span>{" "}
        points to {num(s.marketMean)}, giving {num(s.expected)}.
      </>
    );
  } else {
    marketLineSentence = (
      <>
        The {b.marketN} measured models span {rangeText} (geometric midpoint {usd(b.typicalPrice)}).
        At {usd(b.price)} ({factorText}× below that midpoint), today&rsquo;s log-scale line subtracts{" "}
        <span className="tabular-nums">
          {num(b.slope)} × {LOG10}({factorText}) = {num(absDelta)}
        </span>{" "}
        points from {num(s.marketMean)}, giving {num(s.expected)}.
      </>
    );
  }

  let bandSentence: string;
  if (b.score >= VALUE_HIGH) {
    bandSentence =
      b.z >= 1
        ? `Top quartile (${VALUE_HIGH}%+, green in table): outside the local ±${num(s.sigma)} band (${signed2(b.z)}σ) — a clear lead over today\u2019s market line.`
        : `Top quartile (${VALUE_HIGH}%+, green in table): ${signed2(b.z)}σ above today\u2019s line (local band ±${num(s.sigma)}).`;
  } else if (b.score <= VALUE_LOW) {
    bandSentence =
      b.z <= -1
        ? `Bottom quartile (≤${VALUE_LOW}%, muted in table): outside the local ±${num(s.sigma)} band (${signed2(b.z)}σ) — well below today\u2019s market line.`
        : `Bottom quartile (≤${VALUE_LOW}%, muted in table): ${signed2(b.z)}σ vs. today\u2019s line (local band ±${num(s.sigma)}).`;
  } else {
    bandSentence = `Middle half (${VALUE_LOW + 1}–${VALUE_HIGH - 1}%, neutral in table): inside the local ±${num(s.sigma)} band (${signed2(b.z)}σ), close to today\u2019s market line.`;
  }

  return (
    <div className="w-[22rem] max-w-full" data-testid="score-breakdown">
      <CardHeader name={m.name} tier={m.tier_cost} />
      <p className={"mt-1 text-xs leading-[1.125rem] " + MUTED}>
        Score: 0&ndash;100% cost-adjusted market percentile &mdash; how far above or below today&rsquo;s market
        line this model sits at its {activeEffort ? "effort-adjusted" : "blended"} price, scaled by
        the local spread (50% = on the line).
      </p>

      <div className="mt-3 rounded-md bg-brand-slate-50 px-3 py-2.5 dark:bg-brand-slate-900/70">
        <p className={"mb-1.5 text-[11px] font-semibold uppercase tracking-wide " + MUTED}>
          How Score is computed
        </p>
        <Row
          label="Epoch Capabilities Index"
          value={
            m.aa_index_source === "estimated" || m.aa_index_source === "inherited" || m.aa_index_level_estimated
              ? indexText(m)
              : num(s.index)
          }
          valueClass={STRONG}
          testId="score-breakdown-index"
        />
        <Row
          label={`Expected at ${usd(b.price)} (today’s line)`}
          value={`− ${num(s.expected)}`}
          valueClass={STRONG}
          testId="score-breakdown-expected"
        />
        <div className={"mt-1 border-t pt-1 " + RULE}>
          <Row
            label="Gap vs. today’s line"
            value={`${formatSigned(s.gap)} pts`}
            valueClass={"font-medium " + STRONG}
            testId="score-breakdown-gap"
          />
        </div>
        <div className={"mt-1.5 space-y-0.5 border-t pt-1.5 " + RULE}>
          <Row
            label={`Local spread (σ at ${usd(b.price)})`}
            value={`${num(s.sigma)} pts`}
            valueClass={MUTED}
          />
          <Row
            label={
              <span className="tabular-nums">
                Standardised gap (z = {formatSigned(s.gap)} ÷ {num(s.sigma)})
              </span>
            }
            value={`${signed2(b.z)}σ`}
            valueClass={"font-medium " + STRONG}
            testId="score-breakdown-sigma"
          />
        </div>
        <div className={"mt-1.5 border-t-2 border-double pt-1.5 " + RULE}>
          <Row
            label={
              <span>
                <span className={"font-semibold " + STRONG}>Score</span>{" "}
                <span className={"text-xs tabular-nums " + MUTED}>
                  = Student-t<sub className="text-[0.7em]">{fit.df}</sub> CDF({signed2(b.z)}σ)
                </span>
              </span>
            }
            value={formatScore(s.value)}
            valueClass={"text-sm font-bold " + scoreToneClass(b.score)}
            testId="score-breakdown-total"
          />
          <p className={"mt-1 text-[11px] leading-4 " + MUTED} data-testid="score-breakdown-formula">
            On today&rsquo;s market bell curve (0σ&nbsp;=&nbsp;50%), {signed2(b.z)}σ beats{" "}
            {s.value === 0 ? "under 1%" : s.value === 100 ? "over 99%" : `about ${s.value}%`} of
            expected {fit.vintageAdjusted ? "current-gen " : ""}models at {usd(b.price)}.
          </p>
        </div>
      </div>

      {bestAlt && (
        <div
          className="mt-3 rounded-md border border-brand-accent/30 bg-brand-accent/5 px-3 py-2 text-xs leading-[1.125rem] dark:bg-brand-accent/10"
          data-testid="score-breakdown-best-effort"
        >
          <p className={"mb-1 text-[11px] font-semibold uppercase tracking-wide " + MUTED}>
            Highest-Score effort
          </p>
          <Row
            label={
              <span className={"font-semibold " + STRONG}>
                {bestAlt.label} ({bestAlt.estimated ? "≈" : ""}{num(bestAlt.index)} ECI at {usd(bestAlt.price)})
              </span>
            }
            value={formatScore(bestAlt.score)}
            valueClass={"font-bold " + scoreToneClass(bestAlt.score)}
          />
          {activeEffort && bestAlt.price < b.price && (
            <p className={"mt-0.5 " + MUTED}>
              {activeEffort.label} costs {(b.price / bestAlt.price).toFixed(1)}× more for{" "}
              {formatSigned(b.index - bestAlt.index)} ECI points.
            </p>
          )}
        </div>
      )}

      <div className="mt-3">
        <p className={"mb-1 text-[11px] font-semibold uppercase tracking-wide " + MUTED}>
          {activeEffort ? "Effort-adjusted price" : "Blended price"}
        </p>
        <Row
          label={activeEffort ? `Price at ${activeEffort.label}` : "3 input : 1 output"}
          value={`${usd(b.price)} per 1M tokens`}
          valueClass={STRONG}
        />
        <p className={"-mt-0.5 text-right text-xs tabular-nums " + MUTED}>
          (3 × {formatPrice(m.input_price_per_1m)} input + {formatPrice(m.output_price_per_1m)} output
          {activeEffort && <> × {activeEffort.tokenShare}</>}) ÷ 4
        </p>
        {activeEffort && (
          <p className={"mt-1 text-xs leading-[1.125rem] " + MUTED} data-testid="score-breakdown-effort">
            Blends 3 input + 1 output ({usd(listPrice)} list). At {activeEffort.label} effort, this
            model writes {activeEffort.tokenShare}× the output tokens of a typical model
            at High, bringing its effective blended price to {usd(b.price)}.
          </p>
        )}
      </div>

      <div className={"mt-3 border-t pt-2.5 " + RULE}>
        <p className={"mb-1 text-[11px] font-semibold uppercase tracking-wide " + MUTED}>
          How today&rsquo;s market line predicts {num(s.expected)}
        </p>
        <Row
          label={`Today’s midpoint (${b.marketN} models)`}
          value={`${num(s.marketMean)} ECI at ${usd(b.typicalPrice)}`}
          valueClass={STRONG}
        />
        <Row
          label="Price slope"
          value={`${formatSigned(perDouble)} pts per 2× price`}
          valueClass={STRONG}
        />
        <p className={"-mt-0.5 text-right text-xs tabular-nums " + MUTED}>
          ({formatSigned(b.slope)} pts per 10×)
        </p>
        <p className="mt-1.5 text-xs leading-[1.125rem]" data-testid="score-breakdown-market">
          {marketLineSentence}
          {b.vintageAdjusted && (
            <>
              {" "}
              Controlling for release age ({formatSigned(b.ageSlope)} pts/month) keeps older models
              from tilting today&rsquo;s baseline.
            </>
          )}
        </p>
      </div>

      <div className={"mt-3 space-y-1.5 border-t pt-2.5 text-xs leading-[1.125rem] " + RULE}>
        <p data-testid="score-breakdown-band">{bandSentence}</p>
        <p className={MUTED}>
          {m.aa_index_source === "cited"
            ? "ECI as cited in the catalog; this model is not in the open-benchmark snapshot yet."
            : m.aa_index_level_estimated && m.aa_index_source === "snapshot"
              ? `Measured in the open-benchmark snapshot of ${snapshot}; roadmodel estimates its ECI${m.aa_index_effort ? ` at ${effortWord(m.aa_index_effort)}` : ""} from its headline run, so this Score is an estimate too.`
            : m.aa_index_source === "inherited"
              ? `ECI estimated from ${m.aa_inherited_from}'s in the open-benchmark snapshot of ${snapshot}.`
              : m.aa_index_source === "estimated"
                ? m.aa_estimate_method === "prior"
                  ? `ECI estimated by roadmodel from measured catalog peers at ${m.name}'s price and role (±${m.aa_index_band}), so this Score is an estimate too.`
                  : m.aa_estimate_method === "predecessor"
                    ? `ECI estimated by roadmodel from ${m.aa_estimate_anchors?.[0] ?? m.aa_inherited_from}'s measured ECI (±${m.aa_index_band}), so this Score is an estimate too.`
                    : `ECI estimated by roadmodel from ${m.aa_estimate_via ? `the launch benchmarks of ${listNames(m.aa_estimate_via)}` : `${m.name}'s launch benchmarks`} (±${m.aa_index_band}), so this Score is an estimate too.`
                : `ECI from the Epoch AI snapshot of ${snapshot}.`}
        </p>
      </div>

      <div className="mt-3">
        <FrontierStatus model={m} leader={leader} />
      </div>
    </div>
  );
}

export type RatingEvidence =
  | {
      kind: "rank";
      benchmarkLabel: string;
      detail: string;
      rank: number;
      tiedEnd?: number;
      of: number;
      ruleText: string;
    }
  | {
      kind: "gap";
      benchmarkLabel: string;
      modelValue: string;
      leaderName: string;
      leaderValue: string;
      gapPoints: number;
    }
  | {
      kind: "speed";
      modelValue: string;
    }
  | {
      kind: "speed-estimated";
      fromHost: boolean;
    }
  | {
      kind: "launch-estimated";
      benchmarkLabel: string;
      launchFigures: { label: string; value: string }[];
    }
  | {
      kind: "capped-estimated";
      benchmarkLabel: string;
      measuredCount: number;
    }
  | {
      kind: "curated";
    };

// A category rating cell's hover card: the category + styled letter badge,
// scale meaning, and the benchmark measurement (or estimation basis) behind it.
export function RatingCard({
  model: m,
  category,
  rating,
  basis,
  evidence,
}: {
  model: ModelRow;
  category: Category;
  rating: Rating;
  basis: RatingBasis;
  evidence: RatingEvidence;
}) {
  const def = CATEGORY_DEFS[category];
  return (
    <div className="w-[21rem] max-w-full" data-testid="rating-card-body">
      <CardHeader name={m.name} tier={m.tier_cost} />
      <div className="mt-2 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <span className={"text-xs font-semibold " + STRONG}>{def.fullName}</span>
          <span
            className={
              "rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide " +
              (basis === "measured"
                ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-500/20 dark:text-emerald-200"
                : "bg-brand-slate-100 text-brand-slate-600 dark:bg-brand-slate-700 dark:text-brand-slate-300")
            }
          >
            {basis === "measured" ? "Measured" : basis === "curated" ? "Curated" : "Estimated"}
          </span>
        </div>
        <span
          className={
            "inline-flex min-w-[1.75rem] items-center justify-center rounded px-1.5 py-0.5 text-xs font-semibold " +
            ratingBadge(rating, basis)
          }
        >
          {rating}
        </span>
      </div>
      <p className={"mt-1 text-xs leading-[1.125rem] " + MUTED}>
        <span className={"font-semibold " + STRONG}>{rating}:</span> {RATING_MEANING[rating]}
      </p>
      <div
        className="mt-2.5 rounded-md bg-brand-slate-50 px-3 py-2 text-xs leading-[1.125rem] dark:bg-brand-slate-900/70"
        data-testid="rating-evidence"
      >
        <p className={"mb-1 text-[11px] font-semibold uppercase tracking-wide " + MUTED}>
          {basis === "measured" ? "Measured evidence" : basis === "curated" ? "Published data" : "Rating basis"}
        </p>
        {evidence.kind === "rank" && (
          <>
            <Row label="Benchmark" value={evidence.benchmarkLabel} valueClass={STRONG} />
            <Row label={m.name} value={evidence.detail} valueClass={STRONG} />
            <Row
              label="Catalog rank"
              value={
                evidence.tiedEnd
                  ? `Tied #${evidence.rank}–${evidence.tiedEnd} of ${evidence.of}`
                  : `#${evidence.rank} of ${evidence.of}`
              }
              valueClass={"font-semibold " + STRONG}
            />
            <div className={"my-1.5 border-t " + RULE} />
            <p className={MUTED}>
              Rule: {evidence.ruleText}
              {evidence.tiedEnd ? ". Ties take their middle place." : "."}
            </p>
          </>
        )}
        {evidence.kind === "gap" && (
          <>
            <Row label="Benchmark" value={evidence.benchmarkLabel} valueClass={STRONG} />
            <Row label={m.name} value={evidence.modelValue} valueClass={STRONG} />
            <Row label={evidence.leaderName ? `Leader (${evidence.leaderName})` : "Market leader"} value={evidence.leaderValue} valueClass={STRONG} />
            <Row
              label="Gap to leader"
              value={`${evidence.gapPoints.toFixed(1)} pts`}
              valueClass={"font-semibold " + STRONG}
            />
            <div className={"my-1.5 border-t " + RULE} />
            <p className={MUTED}>
              Bands: {DERIVATION_BANDS.map((b) => `${b.letter} ≤ ${b.max}`).join(", ")} pts, else D.
            </p>
          </>
        )}
        {evidence.kind === "speed" && (
          <>
            <Row label="Output speed" value={`${evidence.modelValue} tokens/s`} valueClass={"font-semibold " + STRONG} />
            <div className={"my-1.5 border-t " + RULE} />
            <p className={MUTED}>
              Rule: {SPEED_RULE}. Measured first-party on the model&rsquo;s API by roadmodel.
            </p>
          </>
        )}
        {evidence.kind === "speed-estimated" && (
          <p className={MUTED}>
            {evidence.fromHost
              ? `An outside host serves ${m.name} and sets its speed, so the letter is for that host, not direct API timing.`
              : `No direct API speed measurement for ${m.name} yet. Until measured, the letter comes from the measured speed of the version it follows (${SPEED_RULE}); with none, the daily catalog automation sets it, up to ${ESTIMATE_CEILING}.`}
          </p>
        )}
        {evidence.kind === "launch-estimated" && (
          <>
            <Row label="Benchmark" value={evidence.benchmarkLabel} valueClass={STRONG} />
            {evidence.launchFigures.map((f) => (
              <Row key={f.label} label={`${f.label} (launch est.)`} value={f.value} valueClass={STRONG} />
            ))}
            <p className={(evidence.launchFigures.length > 0 ? "mt-1.5 border-t pt-1.5 " + RULE + " " : "") + MUTED}>
              roadmodel placed {m.name}&rsquo;s launch benchmarks onto the open-benchmark scale and
              lettered it by the same rule until published.
            </p>
          </>
        )}
        {evidence.kind === "capped-estimated" && (
          <>
            <Row label="Benchmark" value={evidence.benchmarkLabel} valueClass={STRONG} />
            <Row label="Catalog measured" value={`${evidence.measuredCount} models`} valueClass={STRONG} />
            <Row label="Unmeasured ceiling" value={ESTIMATE_CEILING} valueClass={STRONG} />
            <p className={"mt-1.5 border-t pt-1.5 " + RULE + " " + MUTED}>
              Estimated by the daily catalog automation from each provider&rsquo;s published results
              until open benchmarks measure {m.name}; an unmeasured estimate stops at{" "}
              {ESTIMATE_CEILING} because S takes a measurement.
            </p>
          </>
        )}
        {evidence.kind === "curated" && category === "multimodal" && (
          <>
            <Row label="LMArena Vision" value={m.bench?.values.lmarena_vision != null
              ? `${m.bench.values.lmarena_vision} Elo` : "No result in this snapshot"} valueClass={STRONG} />
            <p className={"mt-1.5 " + MUTED}>
              Vision compares answers to image prompts in blind votes. The letter is a broader
              assessment of non-text inputs from published results. It can carry over from an earlier version.
            </p>
          </>
        )}
        {evidence.kind === "curated" && category === "long-context" && (
          <>
            <Row label="Context window" value={m.context_window
              ? `${m.context_window.toLocaleString("en-US")} tokens` : "No listed size"} valueClass={STRONG} />
            <p className={"mt-1.5 " + MUTED}>
              {m.context_window && "OpenRouter lists this maximum across routes. Your platform may set a lower limit. "}
              The letter considers capacity and published results on using long inputs accurately.
              Two models with the same window can earn different grades.
            </p>
          </>
        )}
      </div>
    </div>
  );
}

// The same calculation drives the Effort card and both price cards. These
// are the inputs of the published multiplier, not token counts backed out
// of the already rounded price.
function TokenMath({ model: m, steps }: {
  model: ModelRow;
  steps: { level: string; tokens: number }[];
}) {
  const evidence = m.token_evidence;
  const measured = steps.filter((s) => evidence?.levels[s.level]);
  const calibration = measured.length ? evidence?.calibration : undefined;
  const pooled = measured.some((s) => evidence?.levels[s.level].pooled);
  return (
    <div className={"mt-2.5 space-y-1.5 border-t pt-2 text-xs leading-[1.125rem] " + RULE + " " + MUTED}
      data-testid="token-math">
      <p className="text-[11px] font-semibold uppercase tracking-wide">How we calculate Tokens</p>
      {evidence && measured.length > 0 && (
        <>
          <p>
            We test {evidence.probes} short tasks. We average output tokens including reasoning
            for each task, then average the task results equally. We divide by{" "}
            <strong className={STRONG}>{evidence.reference} tokens</strong>, the fixed median
            across {evidence.models} models at {evidence.referenceLevel}. A result below 1× means fewer output tokens.
          </p>
          {pooled && (
            <p>When a higher effort uses fewer tokens, we average those levels to smooth out sampling noise.</p>
          )}
          {calibration && (
            <p>We multiply OpenRouter counts by {calibration.factor} to compare them with coding agents.
              This is the median agent-to-API ratio from {calibration.pairs} matched pairs.</p>
          )}
        </>
      )}
      {steps.map(({ level, tokens }) => {
        const sample = evidence?.levels[level];
        if (!sample || !evidence) {
          const origin = evidence?.derived.includes(level)
            ? level === evidence.referenceLevel.toLowerCase() && tokens === 1
              ? `Uses the standard ${evidence.referenceLevel} baseline (${evidence.reference} ÷ ${evidence.reference} = 1)`
              : "Estimated from measured efforts and typical token ratios"
            : m.token_multiplier_by_effort?.[level] != null
              ? "Uses an earlier version’s token ratio"
              : "Uses the standard weight for this effort";
          return (
            <p key={level} data-testid="token-calculation" data-level={level}>
              <strong className={STRONG}>{effortWord(level)} · {formatTokens(tokens)} estimate.</strong>{" "}
              {origin} until a direct measurement is available.
            </p>
          );
        }
        const mean = sample.pooled
          ? `(${sample.pooled.map((l) => evidence.levels[l].mean).join(" + ")}) ÷ ${sample.pooled.length}`
          : String(sample.mean);
        return (
          <div key={level} data-level={level} data-testid="token-calculation"
            className="flex flex-wrap items-baseline justify-between gap-x-2 tabular-nums">
            <span>
              {effortWord(level)} · {sample.runs} runs
              {sample.pooled && ` · mean of ${sample.pooled.map(effortWord).join(" and ")}`}
            </span>
            <span className={STRONG}>
              {mean}{calibration && ` × ${calibration.factor}`} ÷ {evidence.reference} ≈ <strong>{formatTokens(tokens)}</strong>
            </span>
          </div>
        );
      })}
      {measured.length > 0 && (
        <p className="text-[11px]">Averages are rounded for display. Prices use the full multiplier shown above.</p>
      )}
    </div>
  );
}

function PriceFormula({ model: m, tokens, price }: { model: ModelRow; tokens: number; price: number }) {
  return (
    <p className={"mt-1 font-medium tabular-nums " + STRONG} data-testid="adj-price-formula">
      (3 × {formatPrice(m.input_price_per_1m)} + {tokens} × {formatPrice(m.output_price_per_1m)}) ÷ 4 = {usd(price)}
    </p>
  );
}

export function AdjPriceCard({
  model: m,
  effort,
}: {
  model: ModelRow;
  effort?: { level: string; tokens: number; price: number; tier: CostTier };
}) {
  const level = effort?.level ?? m.aa_index_effort;
  const tokens = effort?.tokens ?? headlineTokenShare(m) ?? 1;
  const price = effort?.price ?? headlinePrice(m);
  const tier = effort?.tier ?? m.tier_cost;
  const listPrice = blendedPrice(m.input_price_per_1m, m.output_price_per_1m);
  const listTier = costTierForPrice(listPrice);
  const diff = price - listPrice;
  return (
    <div className="w-[24rem] max-w-full" data-testid="adj-price-card-body">
      <CardHeader name={m.name} tier={tier} />
      <Row
        className="mt-2"
        label={level ? `Adj. price at ${effortWord(level)}` : "Default price"}
        value={`${usd(price)} per 1M`}
        valueClass={"text-sm font-bold " + STRONG}
        testId="adj-price-card-total"
      />
      <div className="mt-2 rounded-md bg-brand-slate-50 px-3 py-2 text-xs leading-[1.125rem] dark:bg-brand-slate-900/70"
        data-testid="adj-price-breakdown">
        <p className={MUTED}>
          We price three parts input and one part output. {level
            ? "Only the output changes with effort."
            : "Default uses the list rates with an output weight of 1."}
        </p>
        <Row className="mt-1" label="Input per 1M" value={formatPrice(m.input_price_per_1m)} valueClass={STRONG} />
        <Row label="Output per 1M" value={formatPrice(m.output_price_per_1m)} valueClass={STRONG} />
        {m.cache_read_per_1m !== null && (
          <Row label="Cache read (excluded)" value={formatPrice(m.cache_read_per_1m)} valueClass={MUTED} />
        )}
        {level && (
          <>
            <p className={"mt-1.5 border-t pt-1.5 tabular-nums " + RULE} data-testid="adj-price-list-blended">
              List blend · (3 × {formatPrice(m.input_price_per_1m)} + {formatPrice(m.output_price_per_1m)}) ÷ 4 = {usd(listPrice)}
            </p>
            <p className={"mt-1.5 " + MUTED}>Adjusted for {formatTokens(tokens)} the reference output</p>
          </>
        )}
        <PriceFormula model={m} tokens={tokens} price={price} />
        {Math.abs(diff) >= 0.005 && (
          <p className={"mt-1 tabular-nums " + MUTED} data-testid="adj-price-delta">
            {usd(price)} − {usd(listPrice)} ≈ {diff < 0 ? "−" : "+"}{usd(Math.abs(diff))} per 1M
          </p>
        )}
      </div>
      {level && <TokenMath model={m} steps={[{ level, tokens }]} />}
      <p className={"mt-2 border-t pt-2 text-xs " + RULE + " " + MUTED} data-testid="adj-price-tier-note">
        <strong className={STRONG}>{COST_TIER_DEFS[tier].label} cost tier.</strong>{" "}
        {COST_TIER_DEFS[tier].definition}
        {tier !== listTier && ` The list blend falls in the ${COST_TIER_DEFS[listTier].label} tier.`}
      </p>
    </div>
  );
}

export function EffortCard({ model: m }: { model: ModelRow }) {
  const steps = effortLadder(m);
  const anyEstimated = steps.some((s) => s.indexEstimated);
  return (
    <div className="w-[25rem] max-w-full" data-testid="effort-card-body">
      <CardHeader name={m.name} tier={m.tier_cost} />
      <Row
        className="mt-2"
        label="Headline effort"
        value={m.aa_index_effort ? effortWord(m.aa_index_effort) : "Default"}
        valueClass={"text-sm font-bold " + STRONG}
      />
      {!m.aa_index_effort && (
        <div className={"mt-1 text-xs leading-[1.125rem] " + MUTED}>
          This benchmark row has no named effort level. We use the standard
          output weight of 1, so the adjusted price equals the list blend.
          <PriceFormula model={m} tokens={1} price={headlinePrice(m)} />
        </div>
      )}
      {steps.length > 0 && (
        <>
          <div className="mt-2 rounded-md bg-brand-slate-50 px-2 py-2 text-xs leading-[1.125rem] dark:bg-brand-slate-900/70"
            data-testid="effort-variants">
            <p className={"mb-1 text-[11px] font-semibold uppercase tracking-wide " + MUTED}>At each effort</p>
            <table className="w-full tabular-nums">
              <thead>
                <tr className={"text-[10px] uppercase tracking-wide " + MUTED}>
                  <th className="text-left font-medium">Effort</th>
                  <th className="text-right font-medium">ECI</th>
                  <th className="text-right font-medium">Tokens</th>
                  <th className="text-right font-medium">Adj. price</th>
                </tr>
              </thead>
              <tbody>
                {steps.map((s) => (
                  <tr key={s.level} data-testid="effort-card-row" data-level={s.level}
                    data-estimated={s.indexEstimated ? "1" : "0"}
                    className={s.headline ? "font-semibold " + STRONG : STRONG}>
                    <td className="py-px text-left">{effortWord(s.level)}</td>
                    <td className="py-px text-right" data-testid="effort-card-index">{formatStepIndex(s, m)}</td>
                    <td className="py-px text-right">{!m.token_evidence?.levels[s.level] && "≈"}{formatTokens(s.tokens)}</td>
                    <td className="whitespace-nowrap py-px text-right" data-testid="effort-card-price">
                      <span data-testid="effort-card-tier" data-tier={s.tier}
                        title={`${COST_TIER_DEFS[s.tier].label} cost tier`}
                        className={"mr-1 inline-block h-1.5 w-1.5 rounded-full " + COST_TIER_DOT[s.tier]} />
                      {formatAdjPrice(s.price)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {(anyEstimated || steps.some((s) => !m.token_evidence?.levels[s.level])) && (
              <p className={"mt-1 " + MUTED}>≈ in the table marks an estimate.</p>
            )}
          </div>
          <TokenMath model={m} steps={steps} />
          <div className={"mt-2 border-t pt-2 text-xs leading-[1.125rem] " + RULE + " " + MUTED}>
            Each price uses (3 × input + Tokens × output) ÷ 4 per 1M.
            {m.aa_index_effort && (
              <>
                {" "}At {effortWord(m.aa_index_effort)} we get
                <PriceFormula model={m} tokens={headlineTokenShare(m) ?? 1} price={headlinePrice(m)} />
              </>
            )}
          </div>
        </>
      )}
    </div>
  );
}

// A Benchmark-scores cell's hover card: the measured value, rank, percentile band, and leader.
export function BenchCellCard({
  model: m,
  column,
  value,
  rank,
  of,
  leaderValue,
  bandLabel,
}: {
  model: ModelRow;
  column: BenchColumn;
  value: number;
  rank: number;
  of: number;
  leaderValue: string;
  bandLabel: string;
}) {
  return (
    <div className="w-[19rem] max-w-full" data-testid="bench-card-body">
      <CardHeader name={m.name} tier={m.tier_cost} />
      <div className="mt-2.5 rounded-md bg-brand-slate-50 px-3 py-2 text-xs leading-[1.125rem] dark:bg-brand-slate-900/70">
        <Row label={column.label} value={formatBench(value, column.unit)} valueClass={"font-semibold " + STRONG} />
        <Row label="Catalog rank" value={`#${rank} of ${of}`} valueClass={STRONG} />
        <Row label="Percentile band" value={bandLabel} valueClass={STRONG} />
        <Row label="Column leader" value={leaderValue} valueClass={STRONG} />
      </div>
      <p className={"mt-2 text-xs leading-[1.125rem] " + MUTED}>
        Measured by {column.source}{m.bench ? ` as ${m.bench.aa_name}` : ""}.
      </p>
    </div>
  );
}
