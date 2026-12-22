import type { ReactNode } from "react";
import {
  COMPOSITE_DERIVATION, DERIVATION_BANDS, ESTIMATE_CEILING, GRID_COLUMN_BY_KEY,
  RANK_OUT_OF, SPEED_BANDS, evidenceLabel, type BenchKey, type RatingRow,
} from "@/lib/benchmark-grid";
import { CATEGORY_DEFS, formatPrice, ratingBadge, type Category, type ModelRow, type Rating } from "@/lib/catalog-fields";
import { gradeBasis, gradeEvidence, type GradeEvidence } from "@/lib/grade-evidence";
import { effortWord } from "@/lib/pick-effort";

const strong = "text-brand-slate-900 dark:text-brand-slate-50";
const muted = "text-brand-slate-600 dark:text-brand-slate-300";
const panel = "mt-2 space-y-1.5 rounded-md bg-brand-slate-50 px-3 py-2 dark:bg-brand-slate-900/70";
const number = (x: number) => Number(x.toFixed(4)).toString();
const pct = (fraction: number) => Number((100 * fraction).toFixed(2)) + "%";
const figure = (key: BenchKey, value: number) => {
  const unit = GRID_COLUMN_BY_KEY[key].unit;
  if (unit === "fraction") return number(100 * value) + "%";
  return String(value) + (unit === "elo" ? " Elo" : "");
};

function Line({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-3">
      <span>{label}</span>
      <strong className={strong}>{children}</strong>
    </div>
  );
}

type Numeric = Exclude<GradeEvidence, { kind: "curated" | "missing" }>;
function Scale({ evidence: e }: { evidence: Numeric }) {
  const thresholds = e.kind === "rank"
    ? e.bands.map(({ letter, limit }) => ({ letter, cutoff: "<" + pct(limit / RANK_OUT_OF) }))
    : e.kind === "gap"
      ? DERIVATION_BANDS.map(({ letter, max }) => ({ letter, cutoff: "≤" + max }))
      : SPEED_BANDS.map(({ letter, least }) => ({ letter, cutoff: "≥" + least }));
  const unit = e.kind === "rank" ? "Position from the top" : e.kind === "gap" ? "ECI gap in points" : "Output tokens per second";
  return (
    <div className="mt-3" data-testid="rating-scale">
      <p className="mb-1 text-[11px]">{unit} · first matching grade wins</p>
      <div className="grid grid-cols-5 gap-0.5 text-center text-[11px]">
        {[...thresholds, { letter: "D", cutoff: "Rest" }].map(({ letter, cutoff }) => (
          <div key={letter} data-active={letter === e.letter}
            className={"rounded px-0.5 py-1 " + (letter === e.letter
              ? ratingBadge(letter as Rating, "measured")
              : "bg-brand-slate-100 dark:bg-brand-slate-700/70")}>
            <span className="block font-bold">{letter}</span>{cutoff}
          </div>
        ))}
      </div>
    </div>
  );
}

function RankMath({ evidence: e, cat }: {
  evidence: Extract<GradeEvidence, { kind: "rank" }>; cat: Category;
}) {
  const first = e.better + 1;
  const last = e.better + e.tied;
  const rank = first === last ? `#${first}` : `Tied #${first}–${last}`;
  const ahead = e.better === 1 ? "One model ranks" : e.better + " models rank";
  const cutoff = e.bands.find((b) => b.letter === e.letter)?.limit;
  return (
    <>
      <div className={panel}>
        <Line label={evidenceLabel(cat)!}>{e.components ? pct(e.score) : figure(e.key!, e.score)}</Line>
        {e.components ? (
          <>
            <p>Each test has equal weight. We compare only models with both results.
              Each lower score counts as one win and each tied peer counts as half.</p>
            {e.components.map((p) => (
              <div key={p.key} data-testid="rating-component">
                <Line label={GRID_COLUMN_BY_KEY[p.key].label}>{figure(p.key, p.value)}</Line>
                {p.peers > 0 ? (
                  <p>{p.equal
                    ? `${p.below} lower and ${p.equal} tied · (${p.below} + ${p.equal} ÷ 2) ÷ ${p.peers}`
                    : `${p.below} lower ÷ ${p.peers} peers`} ≈ {pct(p.fraction)}</p>
                ) : <p>This is the only complete result, so it leads.</p>}
              </div>
            ))}
            <p className={"font-medium " + strong} data-testid="rating-mean">
              Equal weights · ({e.components.map((p) => pct(p.fraction)).join(" + ")}) ÷ {e.components.length} ≈ {pct(e.score)}
            </p>
          </>
        ) : (
          <p>LMArena Agent compares multi-step task performance. We rank the normalized scores
            from highest to lowest. Negative scores are possible.</p>
        )}
      </div>
      <div className={panel}>
        <Line label="Catalog rank">{rank} of {e.of}</Line>
        <p>{e.tied === 1
          ? `${ahead} higher. We add half a place to use the midpoint of this rank.`
          : `${ahead} higher. All ${e.tied} tied models share the midpoint of their places.`}</p>
        <p data-testid="rating-calculation" className={"font-semibold " + strong}>
          ({e.better} + {e.tied === 1 ? "0.5" : `${e.tied} ÷ 2`}) ÷ {e.of} ≈ {pct(e.fraction)} from the top → {e.letter}
        </p>
        <p>{e.better === 0
          ? "First place always earns S, including a tie for first."
          : cutoff
            ? `The ${e.letter} cutoff is ${cutoff} ÷ ${RANK_OUT_OF} = ${pct(cutoff / RANK_OUT_OF)} from the top. Smaller percentages rank higher.`
            : "This position falls outside the first four grade bands."}</p>
      </div>
    </>
  );
}

function Curated({ model: m, cat, evidence: e }: {
  model: ModelRow; cat: Category; evidence: Extract<GradeEvidence, { kind: "curated" }>;
}) {
  const vision = cat === "multimodal";
  return (
    <>
      <div className={panel}>
        {vision ? (
          <>
            <Line label="LMArena Vision">{e.vision != null ? `${e.vision} Elo` : "No result in this snapshot"}</Line>
            {e.rank != null && <Line label="Vision rank">#{e.rank} of {e.count} measured</Line>}
            <p>People vote on pairs of answers to image prompts. The Elo score describes
              image understanding. It covers only part of multimodal ability.</p>
          </>
        ) : (
          <>
            <Line label="Context window">{m.context_window
              ? `${m.context_window.toLocaleString("en-US")} tokens` : "No listed size"}</Line>
            {m.context_window && <p>OpenRouter reports the largest available window. Your platform may allow less.</p>}
            <Line label="Long-input accuracy">No comparable test</Line>
            <p>A larger window fits more text. Accurate recall and reasoning across that text require separate tests.</p>
          </>
        )}
      </div>
      <p className="mt-2" data-testid="rating-limits">
        This {m.tiers[cat]} is a catalog assessment based on published evidence or an earlier grade.
        {vision ? " Vision Elo" : " Window size"} has no letter cutoff.
        The catalog has no numerical breakdown for this grade.
      </p>
    </>
  );
}

export function RatingCard({ model: m, category: cat, rating, market, level }: {
  model: ModelRow; category: Category; rating: Rating; market: readonly RatingRow[]; level?: string;
}) {
  const basis = gradeBasis(m, cat, level);
  const e = gradeEvidence(m, cat, market, level);
  const calculated = e.kind !== "missing" && e.kind !== "curated";
  const inputs = COMPOSITE_DERIVATION[cat]?.parts ?? (e.kind === "gap" ? ["eci" as const]
    : e.kind === "rank" && e.key ? [e.key] : []);
  return (
    <div className={"w-[25rem] max-w-full text-xs leading-[1.125rem] tabular-nums " + muted} data-testid="rating-card-body">
      <div className="flex items-center justify-between gap-3">
        <div>
          <div className={"text-sm font-semibold " + strong}>{m.name}{level && ` · ${effortWord(level)}`}</div>
          <span>{CATEGORY_DEFS[cat].fullName} · {basis === "measured" ? "Measured" : basis === "curated" ? "Curated" : "Estimated"}</span>
        </div>
        <span className={"px-3 py-1.5 rounded text-base font-bold " + ratingBadge(rating, basis)}>{rating}</span>
      </div>
      <div data-testid="rating-evidence">
        {e.kind === "curated" && <Curated model={m} cat={cat} evidence={e} />}
        {e.kind === "missing" && (
          <div className={panel} data-testid="rating-limits">
            <Line label="Usual benchmark">{evidenceLabel(cat)}</Line>
            {cat === "speed" ? (
              m.speed_from_host
                ? <p>An outside host serves this model and sets its speed. The catalog keeps the host-specific rating. Direct throughput cutoffs do not set this letter.</p>
                : m.speed_price_estimate ? (
                  <>
                    <p>With no timed result or measured predecessor, the catalog uses a price estimate.
                      {m.speed_price_estimate === "A"
                        ? " A model without mandatory reasoning and with an A or B starting grade qualifies for A below $8 per million output tokens."
                        : " A model with a B or D starting grade gets D from $25 per million output tokens."}</p>
                    <Line label="Output price per 1M">{formatPrice(m.output_price_per_1m)} {m.speed_price_estimate === "A" ? "< $8" : "≥ $25"} → {m.speed_price_estimate}</Line>
                    <p>Price alone cannot tell us the actual speed.</p>
                  </>
                ) : <p>No direct speed result. The catalog can use the speed of the version it follows or an estimated grade. This snapshot gives no measured rate for this letter.</p>
            ) : level ? (
              <p>The snapshot records the grade at this effort without enough inputs to reproduce it.</p>
            ) : (
              <>
                <p>Missing {e.missing.map((k) => GRID_COLUMN_BY_KEY[k].label).join(" and ")}.
                  There is no complete result to rank.</p>
                <p>The catalog keeps its previous assessment from published results or an earlier version.
                  An unmeasured estimate stops at {ESTIMATE_CEILING}. The cap alone does not explain the exact letter.</p>
              </>
            )}
          </div>
        )}
        {calculated && basis === "estimated" && !level && (
          <p className="mt-2">
            {m.aa_estimate_method === "prior"
              ? "This estimate uses measured peers at a similar price and role."
              : m.aa_estimate_method === "predecessor"
                ? "This estimate uses the earlier model in this series."
                : "We place the model’s launch benchmarks on the same scale as measured results."}
            {" "}Only this model’s estimate enters the comparison.
          </p>
        )}
        {e.kind === "rank" && <RankMath cat={cat} evidence={e} />}
        {e.kind === "gap" && (
          <div className={panel}>
            <Line label="Epoch Capabilities Index">{number(e.score)} ECI</Line>
            <p>Planning uses ECI as a proxy for general reasoning. We compare this score with
              the highest ECI in the comparison group.</p>
            <Line label={`Best of ${e.count} models`}>{number(e.top)} ECI</Line>
            <Line label="Gap to leader">
              <span data-testid="rating-calculation">{number(e.top)} − {number(e.score)} = {number(e.gap)} pts → {e.letter}</span>
            </Line>
          </div>
        )}
        {e.kind === "speed" && (
          <div className={panel}>
            <Line label="Output speed">{e.speed} tokens/s</Line>
            {m.speed_runs && <Line label="Timed runs">{m.speed_runs} · {m.speed_lane === "openrouter" ? "OpenRouter" : m.speed_lane === "claude-code" ? "Claude Code" : m.speed_lane}</Line>}
            <p>We divide total output tokens by total elapsed seconds across successful timed runs.
              Older runs without duration use the median reported speed.</p>
            <p className={"font-semibold " + strong} data-testid="rating-calculation">
              {e.min != null && `${e.min} ≤ `}{e.speed}{e.next && ` < ${e.next.least}`} tokens/s → {e.letter}
            </p>
          </div>
        )}
        {calculated && <Scale evidence={e} />}
        {calculated && e.letter !== rating && (
          <p className="mt-2" data-testid="rating-mismatch">The current figures yield {e.letter}. The catalog still lists {rating}.</p>
        )}
        {level && calculated && (
          <div className="mt-2 space-y-1" data-testid="rating-effort">
            <p>Only this row uses {effortWord(level)}. Other models keep their headline results.</p>
            {inputs.map((key) => {
              const input = m.grade_inputs?.[level]?.[key];
              return input?.explanation && <p key={key}>{GRID_COLUMN_BY_KEY[key].short} · {input.explanation}</p>;
            })}
          </div>
        )}
        {e.kind === "rank" && (
          <p className="mt-2 text-[11px]">Ranks use the full catalog and unrounded calculations. Settings and filters change which rows you see.</p>
        )}
      </div>
    </div>
  );
}
