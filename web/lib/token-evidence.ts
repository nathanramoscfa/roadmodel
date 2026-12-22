// Explain the multipliers recorded by update/measure_effort_tokens.py. The
// raw averages and calibration are rounded in the snapshot. Always price
// with the stored multiplier, never a reconstruction from those averages.
import { EFFORT_LADDER } from "./effort-index";
import { effortWord } from "./pick-effort";

type Measurement = { mean_output_tokens: number; runs: number; multiplier: number };
type Calibration = { factor: number; pairs: number };
type TokenSnapshot = {
  derived?: Record<string, Record<string, number>>;
  reference: { mean_output_tokens: number; level: string; models: number };
  probes: number;
  lanes: Record<string, Calibration>;
  models: Record<string, { lane: string; levels: Record<string, Measurement> }>;
};

export interface TokenEvidence {
  reference: number;
  referenceLevel: string;
  models: number;
  probes: number;
  calibration?: Calibration;
  levels: Record<string, { runs: number; mean: number; pooled?: string[] }>;
  derived: string[];
}

export function tokenEvidence(id: string, doc: TokenSnapshot): TokenEvidence {
  const model = doc.models[id];
  const levels: TokenEvidence["levels"] = {};
  // Recreate only the grouping in monotone(): merge neighboring task
  // averages when the lower effort produced more tokens. The lane factor
  // is constant within a model, so the ordering is the same before scaling.
  const blocks: { levels: string[]; mean: number }[] = [];
  for (const level of EFFORT_LADDER) {
    const sample = model?.levels[level];
    if (!sample) continue;
    levels[level] = { runs: sample.runs, mean: sample.mean_output_tokens };
    let block = { levels: [String(level)], mean: sample.mean_output_tokens };
    while (blocks.length && blocks[blocks.length - 1].mean > block.mean) {
      const prev = blocks.pop()!;
      block = {
        levels: [...prev.levels, ...block.levels],
        mean: (prev.mean * prev.levels.length + block.mean * block.levels.length) /
          (prev.levels.length + block.levels.length),
      };
    }
    blocks.push(block);
  }
  for (const block of blocks) {
    if (block.levels.length > 1) {
      for (const level of block.levels) levels[level].pooled = block.levels;
    }
  }
  return {
    reference: doc.reference.mean_output_tokens,
    referenceLevel: effortWord(doc.reference.level),
    models: doc.reference.models,
    probes: doc.probes,
    calibration: model ? doc.lanes[model.lane] : undefined,
    levels,
    derived: Object.keys(doc.derived?.[id] ?? {}),
  };
}
