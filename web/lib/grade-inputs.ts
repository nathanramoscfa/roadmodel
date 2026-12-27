// Server-only counterpart of update/derive_ratings.py effort_figures.
// The generated file contains letters only. Recover their inputs from the
// same snapshot, including older runs used to estimate changes in effort.
import type { BenchKey, GradedFigure } from "./benchmark-grid";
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
  lmarena_names?: Record<string, string>;
  effort_variants?: Record<string, Run>;
};
type Runs = Record<string, Figures>;
type Inputs = NonNullable<ModelRow["grade_inputs"]>;
// The figures the letters read (update/derive_ratings.py LETTER_FIGURES).
export const LETTER_FIGURES: readonly BenchKey[] =
  ["eci", "lmarena_webdev", "lmarena_agent", "gpqa_diamond", "simpleqa_verified"];
const keys = LETTER_FIGURES;

// The LMArena boards the grades read. Each tests a model at an effort of its
// own choosing, which the run's name states ("Claude Haiku 5.5 (High)"), while
// the row stands for the highest effort any source measured. These four mirror
// update/derive_ratings.py (named_effort, board_effort_steps, at_row_effort,
// _runs); grade-evidence.spec.ts checks every letter against its evidence.
const BOARDS: Partial<Record<BenchKey, string>> = { lmarena_webdev: "webdev", lmarena_agent: "agent" };
const boardKeys = Object.keys(BOARDS) as BenchKey[];
const rank = (level: string) => (EFFORT_LADDER as readonly string[]).indexOf(level);

export function namedEffort(name: string | undefined): string | null {
  if (!name) return null;
  const lowered = name.toLowerCase().trim();
  const inner = /\(([^)]*)\)/.exec(lowered)?.[1].replace(/\b(?:x-high|extra high)\b/g, "xhigh");
  const word = inner?.match(/[a-z]+/g)?.find((w) => w === "minimal" || rank(w) >= 0);
  if (word) return word === "minimal" ? null : word;
  return EFFORT_LADDER.find((lv) => lowered.endsWith("_" + lv) || lowered.endsWith("-" + lv)) ?? null;
}

function boardEffort(row: Measurement, key: BenchKey): string | null {
  const board = BOARDS[key];
  return board ? namedEffort(row.lmarena_names?.[board]) : null;
}

export type BoardSteps = Partial<Record<BenchKey, number>>;
export type Fill = { lines: IndexLines; headline: Partial<Record<BenchKey, number>> };

// What one effort level is worth on each board: the median difference per
// level over the models it measured at two efforts, never below 0.
export function boardSteps(bench: Record<string, Measurement>): BoardSteps {
  return Object.fromEntries(boardKeys.map((key) => {
    const perLevel = Object.values(bench).flatMap((row) => {
      const top = row.evaluations?.[key], at = boardEffort(row, key);
      if (top == null || at === null) return [];
      return Object.entries(row.effort_variants ?? {}).flatMap(([level, run]) => {
        const v = run.evaluations?.[key];
        return v == null || rank(level) < 0 || level === at ? [] : [(top - v) / (rank(at) - rank(level))];
      });
    });
    return [key, perLevel.length ? Math.max(0, median(perLevel)) : 0];
  }));
}

// Each model's LMArena figures read at its headline effort, where the board
// ran it at another.
export function gradedFigures(bench: Record<string, Measurement>): Record<string, Partial<Record<BenchKey, GradedFigure>>> {
  const steps = boardSteps(bench);
  const out: Record<string, Partial<Record<BenchKey, GradedFigure>>> = {};
  for (const [id, row] of Object.entries(bench)) {
    const to = row.effort ?? row.aa_effort;
    for (const key of boardKeys) {
      const measured = row.evaluations?.[key], from = boardEffort(row, key), step = steps[key]!;
      if (measured == null || !from || !to || rank(to) < 0 || from === to || step === 0) continue;
      const levels = rank(to) - rank(from);
      (out[id] ??= {})[key] = {
        value: rounded(key, measured + step * levels, false), measured, from, to, levels, step,
      };
    }
  }
  return out;
}

// Every measured run by effort, an LMArena figure at the effort its board ran.
export function gradeRuns(bench: Record<string, Measurement>): Record<string, Runs> {
  return Object.fromEntries(Object.entries(bench).map(([id, row]) => {
    const head = row.effort ?? row.aa_effort;
    const runs: Runs = {};
    for (const level of EFFORT_LADDER) {
      const figures = (level === head ? row : row.effort_variants?.[level])?.evaluations;
      if (figures) runs[level] = { ...figures };
    }
    for (const key of boardKeys) {
      const at = boardEffort(row, key), value = row.evaluations?.[key];
      if (value == null || !head || rank(head) < 0 || !at || at === head) continue;
      delete runs[head][key];
      const run = (runs[at] ??= {});
      run[key] ??= value;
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

// A letter figure as a line on ECI, no higher than the best measured
// (update/derive_ratings.py IndexLine).
export interface IndexLine { intercept: number; slope: number; best: number }
export type IndexLines = Partial<Record<BenchKey, IndexLine>>;
// The fewest measured models a line may rest on (LINE_MIN).
export const LINE_MIN = 8;

// Each letter figure on ECI over the rows measured on both: the Theil-Sen line,
// the median slope between two models and then the median intercept. Mirrors
// update/derive_ratings.py index_lines.
export function indexLines(rows: readonly Partial<Record<string, number | null>>[]): IndexLines {
  const out: IndexLines = {};
  for (const key of keys) {
    if (key === "eci") continue;
    const pairs = rows.flatMap((r) => r.eci != null && r[key] != null ? [[r.eci, r[key]!] as const] : []);
    const slopes = pairs.flatMap(([x1, y1], i) =>
      pairs.slice(i + 1).flatMap(([x2, y2]) => x1 === x2 ? [] : [(y2 - y1) / (x2 - x1)]));
    if (pairs.length < LINE_MIN || !slopes.length) continue;
    const slope = median(slopes);
    if (slope <= 0) continue;
    out[key] = {
      slope, intercept: median(pairs.map(([x, y]) => y - slope * x)), best: Math.max(...pairs.map(([, y]) => y)),
    };
  }
  return out;
}

// The figure measured models have at an ECI (IndexLine.at): WebDev to a tenth,
// as LMArena prints it, fractions to four places, an accuracy within 0 and 1.
export function figureAtIndex(key: BenchKey, line: IndexLine, index: number): number {
  const value = Math.min(line.best, line.intercept + line.slope * index);
  return key === "lmarena_webdev" ? round1(value) : rounded(key, value);
}

// `moved`: the model's figures read at `head` from a lower effort, and `steps`
// what a level is worth on their boards. Neither is a measured run, so neither
// enters another model's median shift. `fill`: the lines a figure the model has
// at no effort is read from, never above its headline one.
export function effortGradeInputs(
  id: string,
  head: string | null,
  field: Record<string, Runs>,
  moved: Figures = {},
  steps: BoardSteps = {},
  fill?: Fill,
): Inputs {
  const out: Inputs = {};
  const levels = EFFORT_LADDER;
  const top = levels.findIndex((lv) => lv === head);
  if (top <= 0 || !field[id]) return out;
  const peers = Object.entries(field).filter(([other]) => other !== id).map(([, runs]) => runs);
  for (const key of keys) {
    const have = levels.map((lv) => field[id][lv]?.[key]);
    const raised = have[top] == null && moved[key] != null;
    if (raised) have[top] = moved[key];
    const step = raised ? steps[key] : undefined;
    const stood = (i: number) =>
      `${effortWord(levels[i])} ${raised && i === top ? "is estimated at" : "scored"} ${points(key, have[i]!)}.`;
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
        explanation = `Interpolated ${i - lo}/${hi - lo} of the way from ${effortWord(from)} (${points(key, base)}) to ${effortWord(levels[hi])} (${points(key, have[hi]!)}${raised && hi === top ? ", estimated" : ""}).`;
      } else {
        const shifts = peers.flatMap((runs) => {
          const x = runs[from]?.[key], y = runs[level]?.[key];
          return x != null && y != null ? [y - x] : [];
        });
        if (shifts.length) {
          const shift = median(shifts);
          value = base + (i < a ? Math.min(0, shift) : Math.max(0, shift));
          const delta = points(key, shift);
          explanation = `${stood(a)} The median shift across ${shifts.length} paired ${shifts.length === 1 ? "model was" : "models was"} ${delta} points.`;
          if (value === base && shift !== 0) explanation += " We use zero when the change reverses the effort order.";
        } else if (key === "eci" && !Object.values(field).some((r) =>
          levels.filter((lv) => r[lv]?.eci != null).length > 1)) {
          value = base + (i - a) * EFFORT_STEP_INDEX;
          explanation = `${base} − ${a - i} × ${EFFORT_STEP_INDEX} points per effort step, rounded to one decimal.`;
        } else if (step !== undefined) {
          value = base + (i - a) * step;
          explanation = `${stood(a)} One effort level is worth ${points(key, step)} points on this board.`;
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
  for (const [key, line] of Object.entries(fill?.lines ?? {}) as [BenchKey, IndexLine][]) {
    if (levels.some((lv) => field[id][lv]?.[key] != null)) continue;
    for (const [level, figures] of Object.entries(out)) {
      if (!figures.eci) continue;
      const value = figureAtIndex(key, line, figures.eci.value);
      const headline = fill!.headline[key] ?? Infinity;
      figures[key] = {
        value: Math.min(headline, value),
        explanation: `Estimated from this model's ECI at ${effortWord(level)} (${figures.eci.value}): what measured models at that ECI typically score.`
          + (value > headline ? " Capped at the headline result." : ""),
      };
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
  graded: Record<string, Partial<Record<BenchKey, GradedFigure>>> = {},
  steps: BoardSteps = {},
  fill?: Fill,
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
  const moved: Figures = {};
  let basis: (level: string, key: BenchKey) => string;
  if (source && head && field[source]?.[head]) {
    // The source's own figures, an LMArena one wherever its board ran it: the
    // estimate and the source are both read at the headline effort, so the gap
    // between them is the same at either.
    const raised = graded[source] ?? {};
    const anchor: Figures = { ...field[source][head] };
    for (const key of boardKeys) {
      const g = raised[key];
      if (g) {
        anchor[key] = g.measured;
        if (guess[key] != null) moved[key] = rounded(key, g.value + guess[key]! - g.measured, false);
      }
    }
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
  const out = effortGradeInputs(id, effortHead, { ...field, [id]: runs }, moved, steps, fill);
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
