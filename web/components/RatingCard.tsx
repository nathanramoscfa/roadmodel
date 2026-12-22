import type { ReactNode } from "react";
import {
  COMPOSITE_DERIVATION, DERIVATION_BANDS, ESTIMATE_CEILING, GRID_COLUMN_BY_KEY,
  RANK_OUT_OF, SPEED_BANDS, evidenceLabel, type BenchKey, type RatingRow,
} from "@/lib/benchmark-grid";
import { CATEGORY_DEFS, formatPrice, ratingBadge, type Category, type ModelRow, type Rating } from "@/lib/catalog-fields";
import { gradeBasis, gradeEvidence, type GradeEvidence } from "@/lib/grade-evidence";
import { CHECKS, LOG_TASKS, ACCURACY_BANDS, TASK_LABELS } from "@/lib/test-grades";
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

type Numeric = Exclude<GradeEvidence, { kind: "unmeasured" | "missing" }>;
function Scale({ evidence: e }: { evidence: Numeric }) {
  const thresholds = e.kind === "rank"
    ? e.bands.map(({ letter, limit }) => ({ letter, cutoff: "<" + pct(limit / RANK_OUT_OF) }))
    : e.kind === "gap"
      ? DERIVATION_BANDS.map(({ letter, max }) => ({ letter, cutoff: "≤" + max }))
      : e.kind === "long" || e.kind === "vision" || e.kind === "challenge"
        ? ACCURACY_BANDS.map(({ letter, least }) => ({ letter, cutoff: "≥" + least + "%" }))
        : SPEED_BANDS.map(({ letter, least }) => ({ letter, cutoff: "≥" + least }));
  const unit = e.kind === "rank" ? "Position from the top" : e.kind === "gap" ? "ECI gap in points" : e.kind === "long" || e.kind === "vision" || e.kind === "challenge" ? "Correct answers" : "Output tokens per second";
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
          cat === "multimodal" ? (
            <p>People compare pairs of answers to the same image prompt. A higher Elo means
              people more often preferred this model’s answer. We rank models with Vision scores only.</p>
          ) : <p>LMArena Agent compares multi-step task performance. We rank the normalized scores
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

function VisionMath({ evidence: e, stats }: {
  evidence: Extract<GradeEvidence, { kind: "vision" }>; stats: ModelRow["vision_source"];
}) {
  return (
    <>
      <div className={panel}>
        <Line label="Roadmodel visual test">{e.date} · {e.effort === "none" ? "reasoning off" : e.effort + " effort"}</Line>
        <p>Every model reads the <a href="/vision-sheet.png" target="_blank" rel="noreferrer"
          className="font-medium text-brand-accent underline">same test image</a>. Each exact answer earns one point.</p>
        <Line label="Read bar heights">{e.bars} / {CHECKS}</Line>
        <Line label="Look up table cells">{e.table} / {CHECKS}</Line>
        <Line label="Count shapes and colors">{e.shapes} / {CHECKS}</Line>
        <p className={"font-semibold " + strong} data-testid="rating-calculation">
          ({e.bars} + {e.table} + {e.shapes}) ÷ {e.total} {e.correct * 100 % e.total === 0 ? "=" : "≈"} {pct(e.correct / e.total)} → {e.letter}
        </p>
      </div>
      <p className="mt-2" data-testid="rating-limits">
        {e.retry && <>We retried an incomplete response with a larger output limit. </>}
        {stats && <strong>{stats.perfect} of {stats.tested} tested models scored 24/24. </strong>}
        One image tests basic visual reading. A perfect score tells us little about harder images or photographs.
      </p>
    </>
  );
}

function LongMath({ evidence: e, window }: {
  evidence: Extract<GradeEvidence, { kind: "long" }>; window?: number | null;
}) {
  const max = Math.max(...e.groups.flatMap((g) => g.samples.map((s) => s.tokens)));
  return (
    <>
      <div className={panel}>
        <Line label="Roadmodel Records v1">{e.date} · {e.effort} effort</Line>
        <p>All models read the same logs. Each cell shows exact matches out of eight,
          then the input tokens counted by this model’s provider.</p>
        <table className="w-full text-right text-[11px]">
          <thead><tr>
            <th className="text-left">Task</th>
            {e.groups.map((g, i) => <th key={g.target}>{i ? "Long log" : "Short log"}</th>)}
          </tr></thead>
          <tbody>
            {LOG_TASKS.map((key, i) => (
              <tr key={key}>
                <th scope="row" className="text-left font-medium">{TASK_LABELS[key]}</th>
                {e.groups.map(({ samples, target }) => (
                  <td key={target} className="py-0.5">
                    <strong className={strong}>{samples[i].correct}/{CHECKS}</strong>
                    <span className="block">{samples[i].tokens.toLocaleString("en-US")} tok</span>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        <p className={"font-semibold " + strong} data-testid="rating-calculation">
          {e.correct} ÷ {e.total} {e.correct * 100 % e.total === 0 ? "=" : "≈"} {pct(e.correct / e.total)} → {e.letter}
        </p>
      </div>
      <p className="mt-2" data-testid="rating-limits">
        {e.retries > 0 && <>We retried {e.retries} incomplete {e.retries === 1 ? "response" : "responses"} with a higher output limit. </>}
        The longest test used {max.toLocaleString("en-US")} tokens.
        {window && <> The listed window holds {window.toLocaleString("en-US")} tokens.</>} Results describe
        these six logs only. Equal scores can hide differences on longer or harder tasks.
      </p>
    </>
  );
}

function ChallengeMath({ evidence: e, window, pilot = false }: {
  evidence: Extract<GradeEvidence, { kind: "challenge" }>; window?: number | null; pilot?: boolean;
}) {
  const labels = e.vision ? ["Chart", "Register", "Map"] : ["Links", "Updates"];
  return (
    <div className={panel} data-testid={pilot ? "rating-pilot" : "rating-challenge"}>
      <Line label={(pilot ? "Pilot" : "Roadmodel") + " · Level " + e.level}>{e.date} · {e.effort} effort</Line>
      <p>{e.vision
        ? `Move down ${e.level} chart marker${e.level === 1 ? "" : "s"}, then read that series in another week. Follow ${e.level + 1} steps in the register and on the map.`
        : `Follow ${e.level + 2} links per answer. In the update task, use the last of ${e.level + 3} values at each step.`}
        {" "}Each column of answers is out of four.</p>
      <table className="w-full text-right text-[11px]">
        <thead><tr><th className="text-left">Form</th>
          {!e.vision && <th>Input tokens</th>}
          {labels.map((l) => <th key={l}>{l}</th>)}<th>Total</th>
        </tr></thead>
        <tbody>{e.runs.map((r) => (
          <tr key={r.form + "-" + r.target}>
            <th scope="row" className="text-left font-medium">{r.form === 1 ? "A" : "B"}{!e.vision && (r.target === 4096 ? " · Short" : " · Long")}</th>
            {!e.vision && <td>{r.tokens.toLocaleString("en-US")}</td>}
            {r.parts.map((n, i) => <td key={labels[i]}>{n}</td>)}
            <td className={strong}>{r.correct}</td>
          </tr>
        ))}</tbody>
      </table>
      <p className={"font-semibold " + strong} data-testid={pilot ? "pilot-calculation" : "rating-calculation"}>
        ({e.runs.map((r) => r.correct).join(" + ")}) ÷ {e.total} {e.correct * 100 % e.total === 0 ? "=" : "≈"} {pct(e.correct / e.total)}
        {!pilot && <> → {e.letter}</>}
      </p>
      {pilot && <p>This harder trial has no weight in the grade. We check whether both forms consistently separate tied models across the comparison group.</p>}
      {e.runs.some((r) => r.retry) && <p>We retried incomplete responses. Every complete response counts.</p>}
      {!pilot && !e.vision && window && <p>The {window.toLocaleString("en-US")}-token window is capacity. Only the four logs above count toward accuracy.</p>}
    </div>
  );
}

export function RatingCard({ model: m, category: cat, rating, market, level }: {
  model: ModelRow; category: Category; rating: Rating | null; market: readonly RatingRow[]; level?: string;
}) {
  const challenge = (cat === "multimodal" || cat === "long-context") ? m.challenges?.[cat] : undefined;
  const basis = gradeBasis(m, cat, level);
  const e = gradeEvidence(m, cat, market, level);
  const elos = cat === "multimodal" ? market.flatMap((r) => r.bench?.values.lmarena_vision ?? []) : [];
  const elo = m.bench?.values.lmarena_vision;
  const calculated = e.kind !== "missing" && e.kind !== "unmeasured";
  const inputs = COMPOSITE_DERIVATION[cat]?.parts ?? (e.kind === "gap" ? ["eci" as const]
    : e.kind === "rank" && e.key ? [e.key] : []);
  return (
    <div className={"w-[25rem] max-w-full text-xs leading-[1.125rem] tabular-nums " + muted} data-testid="rating-card-body">
      <div className="flex items-center justify-between gap-3">
        <div>
          <div className={"text-sm font-semibold " + strong}>{m.name}{level && ` · ${effortWord(level)}`}</div>
          <span>{CATEGORY_DEFS[cat].fullName} · {basis === "measured" ? "Measured" : basis === "unmeasured" ? (cat === "multimodal" && m.text_only ? "Text only" : "No complete test") : "Estimated"}</span>
        </div>
        {rating && <span className={"px-3 py-1.5 rounded text-base font-bold " + ratingBadge(rating, basis)}>{rating}</span>}
      </div>
      <div data-testid="rating-evidence">
        {e.kind === "challenge" && <ChallengeMath evidence={e} window={m.context_window} />}
        {e.kind === "vision" && <VisionMath evidence={e} stats={m.vision_source} />}
        {cat === "multimodal" && elo != null && (e.kind === "vision" || e.kind === "challenge") && (
          <div className={panel}>
            <Line label="LMArena Vision">{elo} Elo · #{1 + elos.filter((v) => v > elo).length} of {elos.length}</Line>
            <p>{m.vision_source?.name ?? "Arena Vision"} · {m.vision_source?.date}</p>
            <p>Arena measures human preferences on image prompts. It has no weight in this test score.</p>
          </div>
        )}
        {e.kind === "unmeasured" && (
          <div className={panel} data-testid="rating-limits">
            {cat === "multimodal"
              ? <p>{m.text_only
                  ? "This model’s listed route accepts text only. The image test does not apply."
                  : "There is no complete image test or Arena Vision score for this model."}</p>
              : <p>No complete {challenge?.active ? "level " + challenge.active : "Records v1"} result for this model.{" "}
                {m.long_incomplete === "length" ? "The model hit the output limit before finishing."
                  : m.long_incomplete === "invalid" ? "A response failed the format or comparability checks."
                  : m.long_incomplete === "unavailable" ? "The test route did not return a usable response."
                  : m.id === "composer-2.5" ? "Composer 2.5 has no direct route for these tests."
                  : challenge?.active ? "We need answers on both forms at this level." : "We need answers to all 48 questions across six logs."}
                {m.context_window && <> Its {m.context_window.toLocaleString("en-US")}-token window describes how much text fits. Accuracy needs a separate test.</>}</p>}
            {cat === "long-context" && m.long_partial?.length && (
              <>
                <Line label="Logs completed">{m.long_partial.length} of 6</Line>
                {m.long_partial.map((r) => (
                  <Line key={r.target + r.task} label={TASK_LABELS[r.task as keyof typeof TASK_LABELS]}>
                    {r.correct}/{CHECKS} · {r.tokens.toLocaleString("en-US")} tokens
                  </Line>
                ))}
                <p>All six logs are required for a comparable grade.</p>
              </>
            )}
            <p>We leave this model out of the grade comparison.</p>
          </div>
        )}
        {challenge?.pilot && <ChallengeMath evidence={challenge.pilot} pilot />}
        {e.kind === "long" && <LongMath evidence={e} window={m.context_window} />}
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
        {e.kind === "rank" && cat === "multimodal" && (
          <p className="mt-2">The visual test has no complete result. This grade uses Arena rank
            {m.vision_source?.date && <> from {m.vision_source.date}</>}.</p>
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
