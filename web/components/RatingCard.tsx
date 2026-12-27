import type { ReactNode } from "react";
import {
  CATEGORY_FIGURE, COMPOSITE_DERIVATION, ESTIMATE_CEILING, GRID_COLUMN_BY_KEY,
  POINT_SCALES, RANK_OUT_OF, SPEED_BANDS, evidenceLabel, type BenchKey, type RatingRow,
} from "@/lib/benchmark-grid";
import { BASIS_LABEL, CATEGORY_DEFS, formatPrice, ratingBadge, type Category, type ModelRow, type Rating } from "@/lib/catalog-fields";
import { gradeCoverage, gradeEvidence, type GradeEvidence } from "@/lib/grade-evidence";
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

type Numeric = Exclude<GradeEvidence, { kind: "missing" }>;
function Scale({ evidence: e }: { evidence: Numeric }) {
  const thresholds = e.kind === "rank"
    ? e.bands.map(({ letter, limit }) => ({ letter, cutoff: "<" + pct(limit / RANK_OUT_OF) }))
    : e.kind === "gap"
      ? e.bands.map(({ letter, max }) => ({ letter, cutoff: "≤" + max }))
      : SPEED_BANDS.map(({ letter, least }) => ({ letter, cutoff: "≥" + least }));
  const unit = e.kind === "rank" ? "Position from the top" : e.kind === "gap"
    ? (e.components[0].key === "eci" ? "ECI gap in points" : "Gap to the leader in LMArena points")
    : "Output tokens per second";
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

const names = (keys: readonly BenchKey[]) => keys.map((k) => GRID_COLUMN_BY_KEY[k].label).join(" and ");

// The gap to the category leader: ECI as it stands, or LMArena figures in
// LMArena points, averaged when there are two.
function GapMath({ evidence: e, cat, estimated }: {
  evidence: Extract<GradeEvidence, { kind: "gap" }>; cat: Category; estimated: readonly BenchKey[];
}) {
  const eci = e.components[0].key === "eci";
  const unit = eci ? "ECI" : "pts";
  const about = (key: BenchKey) => estimated.includes(key) ? "≈" : "";
  return (
    <div className={panel}>
      <Line label={evidenceLabel(cat)!}>{number(e.score)} {unit}</Line>
      {eci ? (
        <p>Planning uses ECI as a proxy for general reasoning. We compare this score with
          the highest ECI in the comparison group.</p>
      ) : (
        <>
          <p>One LMArena point is one point of Agent, or {1 / POINT_SCALES.lmarena_webdev!} of
            WebDev’s Elo rating. Negative scores are possible.</p>
          {e.components.map((c) => (
            <div key={c.key} data-testid="rating-component">
              <Line label={GRID_COLUMN_BY_KEY[c.key].label}>
                {about(c.key)}{figure(c.key, c.value)} = {number(c.points)} pts
              </Line>
            </div>
          ))}
          {e.components.length > 1 && (
            <p className={"font-medium " + strong} data-testid="rating-mean">
              Equal weights · ({e.components.map((c) => number(c.points)).join(" + ")}) ÷ {e.components.length} = {number(e.score)}
            </p>
          )}
        </>
      )}
      <Line label={`Best of ${e.count} models`}>{number(e.top)} {unit}</Line>
      <Line label="Gap to leader">
        <span data-testid="rating-calculation">{number(e.top)} − {number(e.score)} = {number(e.gap)} pts → {e.letter}</span>
      </Line>
    </div>
  );
}

function RankMath({ evidence: e, cat, estimated }: {
  evidence: Extract<GradeEvidence, { kind: "rank" }>; cat: Category; estimated: readonly BenchKey[];
}) {
  const first = e.better + 1;
  const last = e.better + e.tied;
  const rank = first === last ? `#${first}` : `Tied #${first}–${last}`;
  const ahead = e.better === 1 ? "One model ranks" : e.better + " models rank";
  const cutoff = e.bands.find((b) => b.letter === e.letter)?.limit;
  return (
    <>
      <div className={panel}>
        <Line label={evidenceLabel(cat)!}>{pct(e.score)}</Line>
        <p>Each test has equal weight. We compare this model with those that have both results.
          Each lower score counts as one win and each tied peer counts as half. Scores too close for
          the test to tell apart, given how many questions it asks, count as tied.</p>
        {e.components.map((p) => (
          <div key={p.key} data-testid="rating-component">
            <Line label={GRID_COLUMN_BY_KEY[p.key].label}>
              {estimated.includes(p.key) && "≈"}{figure(p.key, p.value)}
            </Line>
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

export function RatingCard({ model: m, category: cat, rating, market, level }: {
  model: ModelRow; category: Category; rating: Rating; market: readonly RatingRow[]; level?: string;
}) {
  const { basis, direct, missing, related } = gradeCoverage(m, cat, level);
  const lane = m.speed_lane === "openrouter" ? "OpenRouter" : m.speed_lane === "claude-code" ? "Claude Code" : m.speed_lane;
  const missingNames = names(missing);
  const e = gradeEvidence(m, cat, market, level);
  const calculated = e.kind !== "missing";
  const inputs: readonly BenchKey[] = cat === "speed" ? []
    : COMPOSITE_DERIVATION[cat]?.parts ?? [CATEGORY_FIGURE[cat]!];
  // The headline figures the letter stands on that nothing measured, and those
  // of them read from the model's ECI rather than from a launch table.
  const guessed = level ? [] : inputs.filter((k) => missing.includes(k));
  const fromEci = guessed.filter((k) => m.figures_from_eci?.includes(k));
  const eci = m.bench?.values.eci ?? m.aa_estimated_figures?.eci;
  return (
    <div className={"w-[25rem] max-w-full text-xs leading-[1.125rem] tabular-nums " + muted} data-testid="rating-card-body">
      <div className="flex items-center justify-between gap-3">
        <div>
          <div className={"text-sm font-semibold " + strong}>{m.name}{level && ` · ${effortWord(level)}`}</div>
          <span>{CATEGORY_DEFS[cat].fullName} · {BASIS_LABEL[basis]}</span>
        </div>
        {rating && <span className={"px-3 py-1.5 rounded text-base font-bold " + ratingBadge(rating, basis)}>{rating}</span>}
      </div>
      <div data-testid="rating-evidence">
        {basis === "partial" && (
          <div className={panel} data-testid="rating-partial">
            {cat === "speed" ? (
              <>
                <Line label={lane ?? "Other endpoint"}>{related} tokens/s{m.speed_runs && ` · ${m.speed_runs} runs`}</Line>
                <p>Groq serves this model in the catalog. We have no timing for that endpoint.
                  Throughput can vary by host, so the rate above carries zero weight in this grade.</p>
              </>
            ) : (
              <>
                <Line label={direct.length ? "Measured" : "Related test only"}>{direct.length} of {direct.length + missing.length} required tests</Line>
                {direct.map(({ key, value }) => (
                  <Line key={key} label={GRID_COLUMN_BY_KEY[key].label}>{figure(key, value)}</Line>
                ))}
                <p>Missing {missingNames}{level && ` at ${effortWord(level)}`}.</p>
                {related != null && (
                  <>
                    <Line label={cat === "coding" ? "Arena Coding" : "Arena Text Factuality"}>{related} Elo</Line>
                    <p>{cat === "coding"
                      ? "This measures preference between coding answers."
                      : "This combines answer preference with fact checks."} It carries zero weight in the grade.</p>
                  </>
                )}
                <p>{level
                  ? "The calculation below estimates the missing inputs at this effort."
                  : calculated ? "The two tests have equal weight. We estimate the missing result."
                    : "The two tests have equal weight. We cannot grade an incomplete pair."}</p>
              </>
            )}
          </div>
        )}
        {e.kind === "missing" && (
          <div className={panel} data-testid="rating-limits">
            <Line label="Usual benchmark">{evidenceLabel(cat)}</Line>
            {cat === "speed" ? (
              m.speed_from_host
                ? <p>The catalog keeps its {rating} estimate for Groq until a Groq measurement is available.</p>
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
                {basis === "estimated" && <p>Missing {missingNames}. There is no complete result to grade.</p>}
                <p>Without a complete result or an ECI to estimate it from, we keep the existing catalog
                  assessment. This estimate is capped at {ESTIMATE_CEILING}.</p>
                <p className={strong}>Catalog grade {rating} · {rating === ESTIMATE_CEILING ? "at" : "below"} the cap → {rating}</p>
              </>
            )}
          </div>
        )}
        {calculated && basis !== "measured" && !level && (
          <p className="mt-2" data-testid="rating-estimate">
            {basis === "estimated" && `Missing ${missingNames}. `}
            {fromEci.length < guessed.length && (m.aa_estimate_method === "prior"
              ? "This estimate uses measured peers at a similar price and release date. "
              : m.aa_estimate_method === "predecessor"
                ? "This estimate uses the earlier model in this series. "
                : "We place the model’s launch benchmarks on the same scale as measured results. ")}
            {cat === "coding" && m.webdev_carried_from &&
              `LMArena WebDev is ${m.webdev_carried_from}’s rating, used until LMArena rates this model. `}
            {fromEci.length > 0 && `We estimate ${names(fromEci)} from this model’s ${
              m.bench?.values.eci == null ? "estimated " : ""}ECI (${eci}): what measured models at that ECI typically score. `}
            Only this model’s estimate enters the comparison.
          </p>
        )}
        {e.kind === "rank" && <RankMath cat={cat} evidence={e} estimated={guessed} />}
        {e.kind === "gap" && <GapMath cat={cat} evidence={e} estimated={guessed} />}
        {calculated && !level && inputs.map((key) => {
          const g = m.bench?.graded?.[key];
          return g && (
            <p key={key} className="mt-2" data-testid="rating-moved">
              LMArena ran {GRID_COLUMN_BY_KEY[key].short} at {effortWord(g.from)}: {figure(key, g.measured)}. We
              read it at {effortWord(g.to)} as ≈{figure(key, g.value)}, adding what {g.levels === 1 ? "one effort level is" : `${g.levels} effort levels are`} worth
              on that board, so models tested at different efforts compare fairly.
            </p>
          );
        })}
        {e.kind === "speed" && (
          <div className={panel}>
            <Line label="Output speed">{e.speed} tokens/s</Line>
            {m.speed_runs && <Line label="Timed runs">{m.speed_runs} · {lane}</Line>}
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
        {(e.kind === "rank" || e.kind === "gap") && (
          <p className="mt-2 text-[11px]">Grades compare the full catalog and use unrounded calculations. Settings and filters change which rows you see.</p>
        )}
      </div>
    </div>
  );
}
