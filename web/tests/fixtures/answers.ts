// web/tests/fixtures/answers.ts
//
// The recorded /api/recommend answers, read against the catalog the site
// renders today. The service only names models in the catalog, and a model
// leaves it on its own retirement date, by rule and with no review
// (update/supersede.py). So a recorded model that has left is given the name
// and id of the newest model in its series: the answer the service would send.
// Until a model leaves, the recording is returned as it was captured.

import { readFileSync } from "node:fs";
import path from "node:path";

import type { MultiRecommendResponse } from "../../lib/api";
import { getModelRows } from "../../lib/catalog-models";
import { compareVersions, isNewer, version } from "../../lib/series";

// Every model name and id the answer carries, wherever it sits.
function modelsIn(value: unknown, found = new Set<string>()): Set<string> {
  if (Array.isArray(value)) value.forEach((v) => modelsIn(v, found));
  else if (value !== null && typeof value === "object") {
    for (const [key, v] of Object.entries(value)) {
      if ((key === "model" || key === "model_id") && typeof v === "string") found.add(v);
      else modelsIn(v, found);
    }
  }
  return found;
}

const escaped = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

export function recordedAnswer(file: "recommend-response.json" | "recommend-ranked.json"): string {
  let text = readFileSync(path.join(__dirname, file), "utf8");
  const rows = getModelRows();
  const live = new Set(rows.flatMap((r) => [r.id, r.name]));
  for (const recorded of modelsIn(JSON.parse(text))) {
    if (live.has(recorded)) continue;
    const newest = rows
      .filter((r) => isNewer(recorded, r.id))
      .sort((a, b) => compareVersions(version(b.id), version(a.id)))[0];
    if (!newest) continue;
    const isId = recorded === recorded.toLowerCase();
    // Whole names only: "Opus 5" is not the start of "Opus 5.5".
    text = text.replace(
      new RegExp(`(?<![\\w.-])${escaped(recorded)}(?![\\w-]|\\.\\d)`, "g"),
      isId ? newest.id : newest.name,
    );
  }
  return text;
}

// The model an answer picks for one priority.
export function pickedModel(answer: string, priority: "cheap" | "balanced" | "best"): string {
  const { recommendations } = JSON.parse(answer) as MultiRecommendResponse;
  return recommendations.find((r) => r.priority === priority)!.model;
}
