// Server-only counterpart of update/derive_ratings.py effort_figures.
// The generated file contains letters only. Recover their inputs from the
// same snapshot, including older runs used to estimate changes in effort.
import type { BenchKey } from "./benchmark-grid";
import type { ModelRow } from "./catalog-fields";
import { EFFORT_LADDER, EFFORT_STEP_INDEX, median, monotoneBlocks, round1 } from "./effort-index";
import { effortWord } from "./pick-effort";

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

function rounded(key: BenchKey, v: number) {
  if (key === "eci") return round1(v);
  if (key === "gpqa_diamond" || key === "simpleqa_verified") v = Math.max(0, Math.min(1, v));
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
