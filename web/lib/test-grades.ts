import type { Rating } from "./catalog-fields";

// Records v1 uses the same six logs for every model. Compare identical text
// across tokenizers. A missing or partial run never becomes a zero score.
export const LOG_LENGTHS = [4096, 32768] as const;
export const TASK_LABELS = { lookup: "Look up a value", trace: "Follow two links", latest: "Find the last update" };
export const LOG_TASKS = Object.keys(TASK_LABELS) as (keyof typeof TASK_LABELS)[];
export const CHECKS = 8;
export const ACCURACY_BANDS = [
  { letter: "S", least: 95 }, { letter: "A", least: 85 },
  { letter: "B", least: 70 }, { letter: "C", least: 50 },
] as const;
export const ACCURACY_RULE = ACCURACY_BANDS.map(({ letter, least }) => letter + " from " + least + "%").join(", ") + ", else D";

function accuracyLetter(correct: number, total: number): Rating {
  return ACCURACY_BANDS.find((b) => correct * 100 >= b.least * total)?.letter ?? "D";
}

export interface VisionRun {
  model: string;
  date: string;
  effort: string;
  runs: { bars: number; table: number; shapes: number; retry?: boolean }[];
}

export function visionEvidence(run?: VisionRun) {
  if (!run?.model || !run.date || !run.effort || !Array.isArray(run.runs) ||
      run.runs.length !== 1 || !run.runs[0]) return null;
  const { bars, table, shapes, retry } = run.runs[0];
  if (![bars, table, shapes].every((n) => Number.isInteger(n) && n >= 0 && n <= CHECKS)) return null;
  const correct = bars + table + shapes;
  const total = 3 * CHECKS;
  return {
    kind: "vision" as const, date: run.date, effort: run.effort, retry,
    bars, table, shapes, correct, total, letter: accuracyLetter(correct, total),
  };
}

interface Sample {
  target: number;
  task: string;
  correct: number;
  tokens: number;
  retry?: boolean;
}

export interface LongRun {
  model: string;
  effort: string;
  date: string;
  runs: Sample[];
}

export function longEvidence(run?: LongRun) {
  const total = LOG_TASKS.length * LOG_LENGTHS.length * CHECKS;
  if (!run?.model || !run.date || !run.effort || !Array.isArray(run.runs) ||
      run.runs.length * CHECKS !== total) return null;
  let correct = 0;
  const groups = [];
  for (const target of LOG_LENGTHS) {
    const samples = [];
    for (const task of LOG_TASKS) {
      const sample = run.runs.find((s) => s?.target === target && s.task === task);
      if (!sample || !Number.isInteger(sample.correct) || sample.correct < 0 ||
          sample.correct > CHECKS || !Number.isInteger(sample.tokens) ||
          sample.tokens < target * 0.8 || sample.tokens > target * 1.5) return null;
      correct += sample.correct;
      samples.push(sample);
    }
    groups.push({ target, samples });
  }
  const letter = accuracyLetter(correct, total);
  const retries = run.runs.filter((s) => s.retry).length;
  return { kind: "long" as const, retries, groups, correct, total, letter, date: run.date, effort: run.effort };
}
