#!/usr/bin/env node
// web/scripts/sync-catalog.mjs
//
// Build-time copy of docs/catalog.json → web/data/catalog.json so
// web/lib/model-routing.ts can `import` the JSON via Next.js'
// tsconfig `@/data/catalog.json` alias — plus docs/benchmarks.json
// (the Artificial Analysis layer the /models grid reads) alongside
// it. Runs under both the local `next dev` and the production
// `next build` flows (wired via the
// "predev" and "prebuild" npm scripts), and also fires on Vercel
// build hooks because Vercel honors prebuild like any standard
// npm hook.
//
// Failure mode is fail-loud-by-design: if docs/catalog.json is
// missing or unreadable, the script prints a pointer at the
// expected source and exits non-zero. Better than silently
// shipping an empty or stale catalog — the engine resolver would
// crash with NoEligibleEngineError at the first request anyway,
// and a build-time failure is cheaper than a runtime one.

import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const webRoot = path.resolve(here, "..");
const repoRoot = path.resolve(webRoot, "..");

const SOURCE = path.join(repoRoot, "docs", "catalog.json");
const DEST_DIR = path.join(webRoot, "data");
const DEST = path.join(DEST_DIR, "catalog.json");
const BENCH_SOURCE = path.join(repoRoot, "docs", "benchmarks.json");
const BENCH_DEST = path.join(DEST_DIR, "benchmarks.json");
// The recommender's engine registry: the service runs engines from it and the
// /recommend menu is built from it (lib/recommend-engines.ts), so both
// deployments read the one file. Required, like the catalog.
const ENGINES_SOURCE = path.join(repoRoot, "service", "app", "engines.json");
const ENGINES_DEST = path.join(DEST_DIR, "engines.json");
// The measured figures the menu shows per engine (scripts/
// eval_recommend_engines.py --summary-json). Optional: without it the menu
// shows the registry's engines with catalog prices only.
const EVAL_SOURCE = path.join(repoRoot, "docs", "engine-eval.json");
const EVAL_DEST = path.join(DEST_DIR, "engine-eval.json");
// The keyless lane's measured agreement with the AI recommender (scripts/
// eval_keyless_agreement.py). Required: /recommend states its figures beside
// every Quick pick, and lib/keyless-eval.ts reads only this copy.
const KEYLESS_EVAL_SOURCE = path.join(repoRoot, "docs", "keyless-eval.json");
const KEYLESS_EVAL_DEST = path.join(DEST_DIR, "keyless-eval.json");
// Measured output tokens per model and effort (update/measure_effort_tokens.py).
// Required: the /recommend chart prices each effort by it, as the scorer does.
const EFFORT_TOKENS_SOURCE = path.join(repoRoot, "docs", "effort-tokens.json");
const EFFORT_TOKENS_DEST = path.join(DEST_DIR, "effort-tokens.json");
// The letters each model's run at its other efforts earns (update/
// derive_ratings.py). Required: the /recommend matrix rates a pick at its effort.
const EFFORT_RATINGS_SOURCE = path.join(repoRoot, "docs", "effort-ratings.json");
const EFFORT_RATINGS_DEST = path.join(DEST_DIR, "effort-ratings.json");
// roadmodel's estimate of each unmeasured model's AA Index, from its launch
// table (update/build_index_estimates.py). Optional: without it, an unmeasured
// model shows its earlier version's index, or no index.
const ESTIMATES_SOURCE = path.join(repoRoot, "docs", "index-estimates.json");
const ESTIMATES_DEST = path.join(DEST_DIR, "index-estimates.json");

async function main() {
  let raw;
  try {
    raw = await readFile(SOURCE, "utf8");
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    console.error(
      `[sync-catalog] failed to read ${SOURCE}: ${msg}\n` +
        `  Restore the file (it is the canonical model catalog) ` +
        `or run \`update-cache\` to regenerate it.`,
    );
    process.exitCode = 1;
    return;
  }

  // Sanity-check the JSON parses + carries a non-empty `models`
  // array before writing — a partial download would otherwise sit
  // in web/data/catalog.json and bypass the next freshness check.
  let parsed;
  try {
    parsed = JSON.parse(raw);
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    console.error(`[sync-catalog] ${SOURCE} is not valid JSON: ${msg}`);
    process.exitCode = 1;
    return;
  }
  if (
    !parsed ||
    !Array.isArray(parsed.models) ||
    parsed.models.length === 0
  ) {
    console.error(
      `[sync-catalog] ${SOURCE} has no models array; refusing to copy.`,
    );
    process.exitCode = 1;
    return;
  }

  await mkdir(DEST_DIR, { recursive: true });
  await writeFile(DEST, raw, "utf8");
  console.log(
    `[sync-catalog] copied ${parsed.models.length} models → ${path.relative(webRoot, DEST)}`,
  );

  // The benchmark layer is a sibling of the catalog: a refresh from
  // update/fetch_aa_benchmarks.py must reach the build the same way,
  // and the same fail-loud rule applies (a missing file would ship a
  // grid of dashes and read as "AA measured nothing").
  let benchRaw;
  try {
    benchRaw = await readFile(BENCH_SOURCE, "utf8");
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    console.error(
      `[sync-catalog] failed to read ${BENCH_SOURCE}: ${msg}\n` +
        `  Regenerate it with \`python update/fetch_aa_benchmarks.py\`.`,
    );
    process.exitCode = 1;
    return;
  }
  let bench;
  try {
    bench = JSON.parse(benchRaw);
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    console.error(`[sync-catalog] ${BENCH_SOURCE} is not valid JSON: ${msg}`);
    process.exitCode = 1;
    return;
  }
  if (!bench || typeof bench.models !== "object" || bench.models === null) {
    console.error(`[sync-catalog] ${BENCH_SOURCE} has no models object; refusing to copy.`);
    process.exitCode = 1;
    return;
  }
  await writeFile(BENCH_DEST, benchRaw, "utf8");
  console.log(
    `[sync-catalog] copied ${Object.keys(bench.models).length} benchmark rows → ${path.relative(webRoot, BENCH_DEST)}`,
  );

  let enginesRaw;
  try {
    enginesRaw = await readFile(ENGINES_SOURCE, "utf8");
    const engines = JSON.parse(enginesRaw);
    if (!Array.isArray(engines.engines) || engines.engines.length === 0) {
      throw new Error("no engines array");
    }
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    console.error(
      `[sync-catalog] failed to read ${ENGINES_SOURCE}: ${msg}\n` +
        `  It is the recommender's engine registry; restore it from git.`,
    );
    process.exitCode = 1;
    return;
  }
  await writeFile(ENGINES_DEST, enginesRaw, "utf8");
  console.log(`[sync-catalog] copied the engine registry → ${path.relative(webRoot, ENGINES_DEST)}`);

  let evalRaw = '{"engines": {}}\n';
  try {
    evalRaw = await readFile(EVAL_SOURCE, "utf8");
    JSON.parse(evalRaw);
  } catch {
    console.warn(`[sync-catalog] no ${path.relative(repoRoot, EVAL_SOURCE)}; the engine menu shows prices only`);
    evalRaw = '{"engines": {}}\n';
  }
  await writeFile(EVAL_DEST, evalRaw, "utf8");

  let keylessRaw;
  try {
    keylessRaw = await readFile(KEYLESS_EVAL_SOURCE, "utf8");
    const record = JSON.parse(keylessRaw);
    if (
      !Number.isInteger(record.agree) ||
      !Number.isInteger(record.total) ||
      record.total <= 0 ||
      typeof record.evaluated_on !== "string" ||
      !Array.isArray(record.probes) ||
      record.probes.length === 0
    ) {
      throw new Error("missing agree / total / evaluated_on / probes");
    }
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    console.error(
      `[sync-catalog] failed to read ${KEYLESS_EVAL_SOURCE}: ${msg}\n` +
        `  Regenerate it with \`python scripts/eval_keyless_agreement.py\`.`,
    );
    process.exitCode = 1;
    return;
  }
  await writeFile(KEYLESS_EVAL_DEST, keylessRaw, "utf8");
  console.log(`[sync-catalog] copied the keyless agreement record → ${path.relative(webRoot, KEYLESS_EVAL_DEST)}`);

  const windows = await readFile(path.join(repoRoot, "docs", "context-windows.json"), "utf8");
  const capacities = JSON.parse(windows).models;
  if (!capacities || !Object.values(capacities).every((n) => Number.isSafeInteger(n) && n > 0)) {
    throw new Error("Invalid context-window sizes");
  }
  await writeFile(path.join(DEST_DIR, "context-windows.json"), windows, "utf8");
  for (const [file, protocol] of [["long-context.json", "records-v1"], ["vision.json", "visual-sheet-v1"]]) {
    const raw = await readFile(path.join(repoRoot, "docs", file), "utf8");
    const snapshot = JSON.parse(raw);
    if (snapshot.protocol !== protocol || !snapshot.models || typeof snapshot.models !== "object" || Array.isArray(snapshot.models)) {
      throw new Error(`Invalid measurements in ${file}`);
    }
    await writeFile(path.join(DEST_DIR, file), raw, "utf8");
  }

  const progressive = await readFile(path.join(repoRoot, "docs", "progressive.json"), "utf8");
  const challenges = JSON.parse(progressive);
  for (const test of [challenges.vision, challenges.long]) {
    if (challenges.protocol !== "progressive-v1" || !test?.levels || !Number.isInteger(test.active) ||
        test.active < 0 || test.active > 4 || (test.active && !test.levels[test.active]?.models)) {
      throw new Error("Invalid progressive benchmark level");
    }
  }
  await writeFile(path.join(DEST_DIR, "progressive.json"), progressive, "utf8");

  let tokensRaw;
  try {
    tokensRaw = await readFile(EFFORT_TOKENS_SOURCE, "utf8");
    const record = JSON.parse(tokensRaw);
    if (!record || typeof record.models !== "object" || record.models === null) {
      throw new Error("no models object");
    }
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    console.error(
      `[sync-catalog] failed to read ${EFFORT_TOKENS_SOURCE}: ${msg}\n` +
        `  Regenerate it with \`python update/measure_effort_tokens.py\`.`,
    );
    process.exitCode = 1;
    return;
  }
  await writeFile(EFFORT_TOKENS_DEST, tokensRaw, "utf8");
  console.log(`[sync-catalog] copied the effort token measurements → ${path.relative(webRoot, EFFORT_TOKENS_DEST)}`);

  let ratingsRaw;
  try {
    ratingsRaw = await readFile(EFFORT_RATINGS_SOURCE, "utf8");
    const record = JSON.parse(ratingsRaw);
    if (!record || typeof record.models !== "object" || record.models === null) {
      throw new Error("no models object");
    }
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    console.error(
      `[sync-catalog] failed to read ${EFFORT_RATINGS_SOURCE}: ${msg}\n` +
        `  Regenerate it with \`python update/derive_ratings.py --write\`.`,
    );
    process.exitCode = 1;
    return;
  }
  await writeFile(EFFORT_RATINGS_DEST, ratingsRaw, "utf8");
  console.log(`[sync-catalog] copied the per-effort ratings → ${path.relative(webRoot, EFFORT_RATINGS_DEST)}`);

  let estimatesRaw = '{"models": {}}\n';
  try {
    estimatesRaw = await readFile(ESTIMATES_SOURCE, "utf8");
    const record = JSON.parse(estimatesRaw);
    if (!record || typeof record.models !== "object" || record.models === null) {
      throw new Error("no models object");
    }
  } catch (err) {
    const msg = err instanceof Error ? err.message : String(err);
    console.warn(`[sync-catalog] no usable ${path.relative(repoRoot, ESTIMATES_SOURCE)} (${msg}); no index estimates`);
    estimatesRaw = '{"models": {}}\n';
  }
  await writeFile(ESTIMATES_DEST, estimatesRaw, "utf8");
  console.log(`[sync-catalog] copied the index estimates → ${path.relative(webRoot, ESTIMATES_DEST)}`);
}

await main();
