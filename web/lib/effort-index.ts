// web/lib/effort-index.ts
//
// The AA Intelligence Index a model would read at an effort Artificial
// Analysis did not run it at, read from the efforts it did: between two
// measured efforts, read between them; above or below them all, the nearest
// measured effort moved by the median shift between those two efforts across
// every other model AA measured at both. Mirrors estimated_aa_index in
// src/roadmodel/scoring.py, the rule the recommender and a roadmap's Settings
// read an unmeasured effort by (backtested 2026-10-30 against AA's own rows:
// about 0.8 points off between two efforts, 1.4 a level away, 2.5 further).
// tests/test_web_effort_index.py and web/tests/effort-ladder.spec.ts check
// both copies against the same cases (web/tests/fixtures/effort-index-cases.json).

// The scorer's effort levels, lowest first (scoring.EFFORT_LADDER). Gemini's
// "minimal" sits below them and is never estimated.
export const EFFORT_LADDER = ["low", "medium", "high", "xhigh", "max"] as const;
// Per-rung ECI step when the benchmark layer has single-effort headline runs only
// (mirrors EFFORT_STEP_INDEX in src/roadmodel/scoring.py).
export const EFFORT_STEP_INDEX = 1.2;
export type LadderLevel = (typeof EFFORT_LADDER)[number];

export function isLadderLevel(level: string): level is LadderLevel {
  return (EFFORT_LADDER as readonly string[]).includes(level);
}

function rank(level: string): number {
  return EFFORT_LADDER.indexOf(level as LadderLevel);
}

// statistics.median: the middle value, or the mean of the two middle ones.
export function median(values: number[]): number {
  const s = [...values].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 === 1 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

// Python's round(x, 1): the binary value rounded to the nearest tenth, an
// exact tie to the even tenth. Only a value ending in .25 or .75 can tie.
export function round1(x: number): number {
  if (Number.isInteger(x * 4) && !Number.isInteger(x * 2)) {
    const down = Math.floor(x * 10);
    return (down % 2 === 0 ? down : down + 1) / 10;
  }
  return Number(x.toFixed(1));
}

// `have`: the model's AA Index at each effort it stands at. `others`: every
// other AA-measured model's index by effort. The figure at `level`: its own
// where it has one, else the estimate; null when it stands at no ladder
// effort, or no other model measured at both efforts says how they differ.
export function estimatedAaIndex(
  have: Record<string, number>,
  level: string,
  others: readonly Record<string, number>[],
): number | null {
  const own = Object.keys(have).filter(isLadderLevel);
  if (own.length === 0 || !isLadderLevel(level)) return null;
  if (level in have) return have[level];
  const i = rank(level);
  const lo = own.filter((lv) => rank(lv) < i);
  const hi = own.filter((lv) => rank(lv) > i);
  if (lo.length > 0 && hi.length > 0) {
    const a = lo.reduce((x, y) => (rank(y) > rank(x) ? y : x));
    const b = hi.reduce((x, y) => (rank(y) < rank(x) ? y : x));
    const t = (i - rank(a)) / (rank(b) - rank(a));
    return round1(have[a] + t * (have[b] - have[a]));
  }
  const a =
    lo.length > 0
      ? lo.reduce((x, y) => (rank(y) > rank(x) ? y : x))
      : hi.reduce((x, y) => (rank(y) < rank(x) ? y : x));
  const shifts = others.flatMap((row) =>
    typeof row[level] === "number" && typeof row[a] === "number" ? [row[level] - row[a]] : [],
  );
  if (shifts.length === 0) {
    const anyMulti = others.some((row) => Object.keys(row).filter(isLadderLevel).length >= 2);
    if (!anyMulti) {
      return round1(have[a] + (i - rank(a)) * EFFORT_STEP_INDEX);
    }
    return null;
  }
  return round1(have[a] + median(shifts));
}

// Equal-weight isotonic regression for the two measurement series that
// cannot decrease as effort rises (token usage and estimated grade inputs).
export function monotoneBlocks(samples: { level: string; value: number }[]) {
  const blocks: { levels: string[]; sum: number }[] = [];
  for (const { level, value } of samples) {
    const block = { levels: [level], sum: value };
    while (blocks.length) {
      const prev = blocks[blocks.length - 1];
      if (prev.sum / prev.levels.length <= block.sum / block.levels.length) break;
      blocks.pop();
      block.levels.unshift(...prev.levels);
      block.sum += prev.sum;
    }
    blocks.push(block);
  }
  return blocks.map(({ levels, sum }) => ({ levels, mean: sum / levels.length }));
}
