// Server-only counterpart of update/derive_ratings.py effort_figures.
// The generated file contains letters only. Recover their inputs from the
// same snapshot, including older runs used to estimate changes in effort.
import type { BenchKey } from "./benchmark-grid";
import type { ModelRow } from "./catalog-fields";
import { EFFORT_LADDER, EFFORT_STEP_INDEX, median, monotoneBlocks, round1 } from "./effort-index";
import { effortWord } from "./pick-effort";
import { compareVersions, isNewer, version } from "./series";

// The Agent and accuracy columns display fractions as percentages.
function points(key: BenchKey, value: number) {
  const fraction = key !== "eci" && key !== "lmarena_webdev";
  return Number((value * (fraction ? 100 : 1)).toFixed(4));
}

type Figures = Record<string, number | null>;
type Run = { evaluations?: Figures };
type Measurement = Run & {
  effort?: string | null;
  aa_effort?: string | null;
  effort_variants?: Record<string, Run>;
};
type Runs = Record<string, Figures>;
type Inputs = NonNullable<ModelRow["grade_inputs"]>;
const keys: BenchKey[] = ["eci", "lmarena_webdev", "lmarena_agent", "gpqa_diamond", "simpleqa_verified"];

export function gradeRuns(bench: Record<string, Measurement>): Record<string, Runs> {
  return Object.fromEntries(Object.entries(bench).map(([id, row]) => {
    const head = row.effort ?? row.aa_effort;
    const runs: Runs = {};
    for (const level of EFFORT_LADDER) {
      const figures = (level === head ? row : row.effort_variants?.[level])?.evaluations;
      if (figures) runs[level] = figures;
    }
    return [id, runs];
  }));
}

function rounded(key: BenchKey, v: number, clamp = true) {
  if (key === "eci") return round1(v);
  if (clamp && (key === "gpqa_diamond" || key === "simpleqa_verified")) v = Math.max(0, Math.min(1, v));
  // As for round1, an exact halfway value rounds to the even neighbor.
  if (Number.isInteger(v * 32) && !Number.isInteger(v * 16)) {
    const down = Math.floor(v * 10000);
    return (down % 2 === 0 ? down : down + 1) / 10000;
  }
  return Number(v.toFixed(4));
}

export function effortGradeInputs(id: string, head: string | null, field: Record<string, Runs>): Inputs {
  const out: Inputs = {};
  const levels = EFFORT_LADDER;
  const top = levels.findIndex((lv) => lv === head);
  if (top <= 0 || !field[id]) return out;
  const peers = Object.entries(field).filter(([other]) => other !== id).map(([, runs]) => runs);
  for (const key of keys) {
    const have = levels.map((lv) => field[id][lv]?.[key]);
    const known = have.flatMap((v, i) => v != null ? [i] : []);
    if (!known.length) continue;
    const estimates: { level: string; value: number; explanation: string }[] = [];
    for (let i = 0; i < top; i++) {
      const level = levels[i];
      const actual = have[i];
      if (actual != null) {
        (out[level] ??= {})[key] = { value: actual };
        continue;
      }
      const lo = known.filter((j) => j < i).at(-1);
      const hi = known.find((j) => j > i);
      const a = lo ?? hi!;
      const from = levels[a];
      const base = have[a]!;
      let value: number;
      let explanation: string;
      if (lo != null && hi != null) {
        const t = (i - lo) / (hi - lo);
        value = base + t * (have[hi]! - base);
        explanation = `Interpolated ${i - lo}/${hi - lo} of the way from ${effortWord(from)} (${points(key, base)}) to ${effortWord(levels[hi])} (${points(key, have[hi]!)}).`;
      } else {
        const shifts = peers.flatMap((runs) => {
          const x = runs[from]?.[key], y = runs[level]?.[key];
          return x != null && y != null ? [y - x] : [];
        });
        if (shifts.length) {
          const shift = median(shifts);
          value = base + (i < a ? Math.min(0, shift) : Math.max(0, shift));
          const delta = points(key, shift);
          explanation = `${effortWord(from)} scored ${points(key, base)}. The median shift across ${shifts.length} paired ${shifts.length === 1 ? "model was" : "models was"} ${delta} points.`;
          if (value === base && shift !== 0) explanation += " We use zero when the change reverses the effort order.";
        } else if (key === "eci" && !Object.values(field).some((r) =>
          levels.filter((lv) => r[lv]?.eci != null).length > 1)) {
          value = base + (i - a) * EFFORT_STEP_INDEX;
          explanation = `${base} − ${a - i} × ${EFFORT_STEP_INDEX} points per effort step, rounded to one decimal.`;
        } else continue;
      }
      estimates.push({ level, value: rounded(key, value), explanation });
    }
    for (const { levels: group, mean } of monotoneBlocks(estimates)) {
      const capped = Math.min(mean, have[top] ?? Infinity);
      for (const level of group) {
        let explanation = estimates.find((v) => v.level === level)!.explanation;
        if (group.length > 1) explanation += ` Averaged across ${group.map(effortWord).join(", ")} to keep estimates in order.`;
        if (mean > capped) explanation += " Capped at the headline result.";
        (out[level] ??= {})[key] = { value: rounded(key, capped), explanation };
      }
    }
  }
  return out;
}

// An unmeasured model's estimate (docs/index-estimates.json): its AA Index and
// letter figures, and the top effort its launch table reports.
export type Estimate = { index?: number | null; effort?: string | null; figures?: Record<string, number> };

// The measured model an unmeasured later version stands on: the newest
// earlier version of its series in the snapshot (update/derive_ratings.py
// _predecessor), or null for a new series.
export function gradePredecessor(id: string, measured: readonly string[]): string | null {
  const older = measured.filter((m) => isNewer(m, id));
  if (!older.length) return null;
  return older.sort((a, b) => compareVersions(version(b), version(a)) || (a < b ? 1 : a > b ? -1 : 0))[0];
}

// The grade inputs of a model AA has not measured, as update/derive_ratings.py
// effort_figures reads them: a later version on its predecessor's runs, each
// figure moved by the gap between the estimate and the predecessor's headline
// run; a new series on the estimate alone at its top effort. Then each effort
// below the headline one is read as for a measured model.
export function estimatedGradeInputs(
  id: string,
  estimate: Estimate | undefined,
  heads: Record<string, string | null>,
  field: Record<string, Runs>,
  nameOf: (id: string) => string = (x) => x,
): Inputs {
  if (!estimate || typeof estimate.index !== "number") return {};
  const guess: Figures = {};
  for (const key of keys) {
    const v = key === "eci" ? estimate.index : estimate.figures?.[key];
    if (typeof v === "number" && Number.isFinite(v)) guess[key] = v;
  }
  const source = gradePredecessor(id, Object.keys(heads));
  const head = source ? heads[source] : null;
  let runs: Runs;
  let effortHead: string | null;
  let basis: (level: string, key: BenchKey) => string;
  if (source && head && field[source]?.[head]) {
    const anchor = field[source][head];
    runs = {};
    for (const [level, figs] of Object.entries(field[source])) {
      const shifted: Figures = {};
      for (const key of keys) {
        const f = figs[key], g = guess[key], an = anchor[key];
        if (f != null && g != null && an != null) shifted[key] = rounded(key, f + g - an, false);
      }
      runs[level] = shifted;
    }
    effortHead = head;
    const name = nameOf(source);
    basis = (level, key) => {
      // A launch table cannot place an Elo rating, so the estimate carries
      // the earlier version's own (src/roadmodel/estimate.py CARRIED_FIGURES).
      if (key === "lmarena_webdev" && guess[key] === anchor[key]) {
        return `Carried over from ${name} at ${effortWord(level)} (${points(key, field[source][level]![key]!)}) until LMArena rates this model.`;
      }
      const delta = points(key, guess[key]! - anchor[key]!);
      return `Estimated from ${name} at ${effortWord(level)} (${points(key, field[source][level]![key]!)}), moved by ${delta} points, the gap between this model's estimate (${points(key, guess[key]!)}) and ${name}'s headline run (${points(key, anchor[key]!)}).`;
    };
  } else {
    effortHead = estimate.effort ?? null;
    if (!effortHead || !EFFORT_LADDER.includes(effortHead as (typeof EFFORT_LADDER)[number])) return {};
    runs = { [effortHead]: guess };
    basis = () => "";
  }
  const out = effortGradeInputs(id, effortHead, { ...field, [id]: runs });
  for (const [level, figures] of Object.entries(out)) {
    for (const [key, input] of Object.entries(figures)) {
      if (!input) continue;
      const own = runs[level]?.[key];
      const note = own != null ? basis(level, key as BenchKey) : "";
      // The run an estimate is read from is itself estimated, not a score.
      const read = input.explanation?.replace(/^(\S+) scored /, "$1 is estimated at ");
      const parts = [note, read].filter(Boolean);
      input.explanation = parts.length ? parts.join(" ")
        : "Estimated from this model's launch table.";
    }
  }
  return out;
}
