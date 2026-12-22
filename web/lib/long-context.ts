import type { Rating } from "./catalog-fields";

// Records v1 uses the same six logs for every model. Compare identical text
// across tokenizers. A missing or partial run never becomes a zero score.
export const LOG_LENGTHS = [4096, 32768] as const;
export const TASK_LABELS = { lookup: "Look up a value", trace: "Follow two links", latest: "Find the last update" };
export const LOG_TASKS = Object.keys(TASK_LABELS) as (keyof typeof TASK_LABELS)[];
export const CHECKS = 8;
export const LONG_BANDS = [
  { letter: "S", least: 95 }, { letter: "A", least: 85 },
  { letter: "B", least: 70 }, { letter: "C", least: 50 },
] as const;
export const LONG_RULE = LONG_BANDS.map(({ letter, least }) => letter + " from " + least + "%").join(", ") + ", else D";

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
  const letter: Rating = LONG_BANDS.find((b) => correct * 100 >= b.least * total)?.letter ?? "D";
  const retries = run.runs.filter((s) => s.retry).length;
  return { kind: "long" as const, retries, groups, correct, total, letter, date: run.date, effort: run.effort };
}
