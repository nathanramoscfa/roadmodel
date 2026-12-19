// web/tests/models.spec.ts
//
// The /models catalog reference page (public): renders the full model table,
// the "how to read this" legend, sortable columns, the provider + jurisdiction
// + weights + cost filters (which drive the charts too), the ratings/benchmark-scores
// view toggle, the uniform Artificial
// Analysis figures (under the letters and as the full grid), the expanded row,
// and benchmark + provider-doc links.

import { readFileSync } from "node:fs";
import path from "node:path";

import { test, expect } from "@playwright/test";

import { scoresFor } from "../lib/benchmark-scores";
import {
  bandFor,
  benchSortValue,
  blendedPrice,
  fitScoreModel,
  formatBench,
  formatScore,
  GRID_COLUMN_BY_KEY,
  GRID_COLUMNS,
  indexEvidence,
  newUntil,
  paretoFrontier,
  COMPOSITE_DERIVATION,
  compositeScores,
  RANK_DERIVATION,
  SPEED_BANDS,
  SPEED_RULE,
  rankLetter,
  scoreFor,
  VALUE_HIGH,
  VALUE_LOW,
  type BenchKey,
  type BenchRow,
} from "../lib/benchmark-grid";
import { modelProvider } from "../lib/catalog-fields";
import { estimateFor, estimatedCategories, getModelRows, inheritedSource, pastLeaveDate } from "../lib/catalog-models";
import {
  effortWord,
  headlinePrice,
  headlineTokenShare,
  resolveTokenMultipliers,
  type EffortTokensDoc,
} from "../lib/pick-effort";
import { isNewer } from "../lib/series";
import { liveCatalog } from "./fixtures/live-catalog";

// Expected row counts are DERIVED from the catalog the page renders, never
// hardcoded. The catalog grows whenever the daily refresh cron picks up a new
// upstream model, and a hardcoded count turns every one of those cron PRs red
// — which is what stranded the catalog-refresh PRs from #392 onward. Reading
// the same JSON the page imports keeps this a rendering test (does every
// catalog model reach the table?) instead of a snapshot of a moving number.
//
// `data/catalog.json` is the build-time copy of docs/catalog.json that
// web/scripts/sync-catalog.mjs writes; the `pretest` npm hook refreshes it
// before Playwright starts, so it always matches the server under test.
interface CatalogModel {
  id: string;
  jurisdiction?: string;
  name: string;
  input_price_per_1m: number;
  output_price_per_1m: number;
  added_on?: string | null;
}
const catalog = liveCatalog<{
  models: CatalogModel[];
  access_methods: { id: string; provider_jurisdiction: string; supports_models: string[] }[];
}>();

const MODEL_COUNT = catalog.models.length;

// A superseded model leaves on its retires_on day (update/build_catalog.py
// dates it from RETIRE_AFTER_DAYS). The page hides it from then on even while a
// stale data/catalog.json still lists it (the benchmark cron deadlocked on the
// first retirement day, 2026-10-24, and the rows stayed up). The letters were
// derived over the built catalog's models, so a spec that re-derives a letter
// ranks over RAW_MODELS; one that counts rendered rows reads `catalog`.
const RAW_MODELS = (
  JSON.parse(readFileSync(path.join(process.cwd(), "data", "catalog.json"), "utf8")) as {
    models: (CatalogModel & { superseded_by?: string | null; retires_on?: string | null })[];
  }
).models;

// The open-weight models: the ones the catalog's local (Ollama) method serves,
// a list the selector curates by licence.
const OPEN_WEIGHT_IDS = new Set(
  catalog.access_methods.filter((m) => m.provider_jurisdiction === "local").flatMap((m) => m.supports_models),
);

// The structured benchmark layer the grid reads (data/benchmarks.json is the
// synced copy of docs/benchmarks.json, like the catalog).
interface BenchModel {
  aa_slug: string;
  aa_name: string;
  aa_effort?: string | null;
  release_date?: string | null;
  evaluations: Record<string, number | null>;
  median_output_tokens_per_second: number | null;
}
const benchmarks = JSON.parse(
  readFileSync(path.join(process.cwd(), "data", "benchmarks.json"), "utf8"),
) as { models: Record<string, BenchModel> };
const effortTokens = JSON.parse(
  readFileSync(path.join(process.cwd(), "data", "effort-tokens.json"), "utf8"),
) as EffortTokensDoc;
const MEASURED_COUNT = catalog.models.filter((m) => benchmarks.models[m.id]).length;

// --- The one composite number (AA Index) --------------------------------------

interface ScoredModel extends CatalogModel {
  headline_benchmarks?: string;
}
const scored = catalog.models as ScoredModel[];
// The AA Index column reads the structured layer first and falls back to the
// cron's prose citation, so mirror that here to derive the expected values.
function aaIndexFor(m: ScoredModel): number | null {
  const structured = benchmarks.models[m.id]?.evaluations.artificial_analysis_intelligence_index;
  if (typeof structured === "number") return structured;
  return scoresFor(m.headline_benchmarks ?? "").aaIndex;
}

// The figure the AA Index column shows: AA's own (or the cited one), else
// roadmodel's estimate from the launch table (docs/index-estimates.json), else,
// for a later version AA has not measured, its newest measured earlier
// version's index; both marked ≈. Only AA's own figures enter the Score fit.
function shownIndexFor(m: ScoredModel): number | null {
  const own = aaIndexFor(m);
  if (own !== null) return own;
  const est = estimateFor(m.id);
  if (est) return est.index;
  const source = inheritedSource(m.id);
  const copied = source ? benchmarks.models[source]?.evaluations.artificial_analysis_intelligence_index : null;
  return typeof copied === "number" ? copied : null;
}

// The index a model's Score is read from: AA's own, else the estimate (or
// inherited fallback).
function scoreIndexFor(m: ScoredModel): number | null {
  return shownIndexFor(m);
}

const WITH_AA = scored.find((m) => aaIndexFor(m) !== null)!;
// An Anthropic model from today's catalog, for tests that need one by maker.
const ANTHROPIC_MODEL = catalog.models.find((m) => /^(claude-|opus-|sonnet-|haiku-)/.test(m.id))!;
const WITHOUT_ANY = scored.find((m) => shownIndexFor(m) === null);
const AA_VALUE = String(aaIndexFor(WITH_AA));

// The frontier, computed independently of the page: every measured model at
// its blended price, and its leader — the highest AA Index at its price or
// less, the cheapest of those on a tie, catalog order last. A model that is
// its own leader is on the frontier. `pool` is who it competes with: the
// whole catalog, or the models the Provider + Jurisdiction filters keep.
interface Measured {
  m: ScoredModel;
  price: number;
  index: number;
  releaseDate: string | null;
}
function headlineEffortFor(m: ScoredModel): string | null {
  const b = benchmarks.models[m.id];
  const measured = b?.evaluations.artificial_analysis_intelligence_index;
  if (typeof measured === "number") return b?.aa_effort ?? null;
  return estimateFor(m.id)?.effort ?? null;
}

function effectivePrice(m: ScoredModel): number {
  return headlinePrice({
    input_price_per_1m: m.input_price_per_1m,
    output_price_per_1m: m.output_price_per_1m,
    aa_index_effort: headlineEffortFor(m),
    token_multiplier_by_effort: resolveTokenMultipliers(m.id, effortTokens),
  });
}

// The cost tier the page shows: the Adj. price's band, on the catalog's
// boundaries (Low < $10, Medium < $15, High < $25, else Very High).
function tierOf(m: ScoredModel): string {
  const p = effectivePrice(m);
  return p < 10 ? "low" : p < 15 ? "medium" : p < 25 ? "high" : "very-high";
}

const MEASURED: Measured[] = scored
  .map((m) => ({
    m,
    price: effectivePrice(m),
    index: shownIndexFor(m),
    releaseDate: benchmarks.models[m.id]?.release_date ?? null,
  }))
  .filter((r): r is Measured => r.index !== null);
// The rows the Score fit and the Score charts read: AA's own figures.
const FITTED = MEASURED.filter((r) => aaIndexFor(r.m) !== null);
function leaderOf(r: Measured, pool: Measured[] = MEASURED): Measured {
  const cheaper = pool.filter((o) => o.price <= r.price);
  const top = Math.max(...cheaper.map((o) => o.index));
  const tied = cheaper.filter((o) => o.index === top);
  const cheapest = Math.min(...tied.map((o) => o.price));
  return tied.find((o) => o.price === cheapest)!;
}


const CN_MODEL_COUNT = catalog.models.filter((m) => m.jurisdiction === "cn").length;
// Mirror the table's comparator exactly: price, then name ascending on a tie
// (ModelCatalog.tsx applies `localeCompare` WITHOUT the sort direction, so ties
// read A→Z in both directions). Sorting on price alone left ties to Array.sort's
// stability, which is catalog order — fine until 2026-09-05, when Fable 5.1
// landed at the same $50 output price as Fable 5 and the two models disagreed
// about which row comes first.
const byOutputPrice = [...catalog.models].sort(
  (a, b) =>
    a.output_price_per_1m - b.output_price_per_1m || a.name.localeCompare(b.name),
);
const CHEAPEST_MODEL = byOutputPrice[0].name;
const priciestPrice =
  byOutputPrice[byOutputPrice.length - 1].output_price_per_1m;
const PRICIEST_MODEL = byOutputPrice.find(
  (m) => m.output_price_per_1m === priciestPrice,
)!.name;

test("renders the catalog table, legend, and model links", async ({ page }) => {
  await page.goto("/models");

  await expect(page.getByRole("heading", { name: "Model catalog" })).toBeVisible();
  await expect(page.getByText("How to read this table")).toBeVisible();
  await expect(page.getByTestId("model-catalog")).toBeVisible();

  // Every catalog model renders as a row.
  await expect(page.getByTestId("model-row")).toHaveCount(MODEL_COUNT);

  // Model names link to their provider's docs in a new tab. Any Anthropic
  // model the catalog carries today (models retire as newer ones supersede them).
  const claude = page
    .locator(`[data-testid="model-row"][data-model-id="${ANTHROPIC_MODEL.id}"]`)
    .getByRole("link", { name: ANTHROPIC_MODEL.name, exact: true });
  await expect(claude).toHaveAttribute("href", /^https:\/\/docs\.claude\.com\//);
  await expect(claude).toHaveAttribute("target", "_blank");
});

test("the page leads with the filters and the frontier chart, then the table, the Score charts, then the full key", async ({ page }) => {
  await page.goto("/models");
  const top = async (loc: ReturnType<typeof page.locator>) => (await loc.boundingBox())!.y;
  const filters = await top(page.getByTestId("catalog-filters"));
  const frontierPanel = await top(page.getByTestId("frontier-panel"));
  const table = await top(page.getByTestId("model-catalog"));
  const charts = await top(page.getByTestId("score-charts"));
  const legend = await top(page.getByTestId("catalog-legend"));
  const reference = await top(page.locator("#benchmarks"));
  expect(filters).toBeLessThan(frontierPanel);
  expect(frontierPanel).toBeLessThan(table);
  expect(table).toBeLessThan(charts);
  expect(charts).toBeLessThan(legend);
  expect(legend).toBeLessThan(reference);
  // The page's filters sit outside the table: they drive every chart too.
  await expect(page.getByTestId("model-catalog").getByLabel("Filter by provider")).toHaveCount(0);
  await expect(page.getByTestId("catalog-filters").getByLabel("Filter by provider")).toHaveCount(1);
  // The table's caption points down to the key, and the key above the table
  // defines the two things readers trip on.
  await expect(page.getByTestId("model-catalog").locator('a[href="#how-to-read"]')).toHaveCount(1);
  await expect(page.getByTestId("catalog-legend")).toHaveAttribute("id", "how-to-read");
  await expect(page.getByTestId("table-key")).toContainText(
    "Cost/quality frontier: the top score at every price.",
  );
  await expect(page.getByTestId("table-key")).toContainText("Blended price = (3 × input + 1 × output) ÷ 4.");
  await expect(page.getByTestId("score-color-key")).toContainText("75%+ top quartile above the line");
  await expect(page.getByTestId("score-color-key")).toContainText("Independent of the frontier ring.");
});

// The frontier chart is the page's overview, so its plot opens on the first
// screen of a 1280x720 laptop, ahead of its legend and explanation. Under the
// table it started 4,500px down, six screens of scrolling at that size, where
// few visitors reach.
test("the frontier plot starts on the first screen of a laptop", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  await page.goto("/models");
  // At least 160px of the plot (its top gridlines and the frontier's priciest
  // steps) shows without scrolling.
  const plot = (await page.getByTestId("frontier-chart").boundingBox())!;
  expect(plot.y).toBeLessThan(720 - 160);
});

// The rows scroll in a box about two thirds of the screen tall, under a header
// pinned to the box's top, so the column names stay in view on every row and
// the Score charts follow a short scroll after the table.
test("the table scrolls in its own box under a pinned header", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");
  const box = page.getByTestId("catalog-scroll");
  const size = await box.evaluate((el) => ({ client: el.clientHeight, scroll: el.scrollHeight }));
  expect(size.client).toBeLessThanOrEqual(Math.ceil(0.7 * 900) + 2);
  expect(size.scroll).toBeGreaterThan(size.client);

  // Scrolled to its last row, the header still sits at the box's top.
  await box.scrollIntoViewIfNeeded();
  await box.evaluate((el) => el.scrollTo(0, el.scrollHeight));
  await expect(page.getByTestId("model-row").last()).toBeInViewport();
  const boxTop = (await box.boundingBox())!.y;
  const headTop = (await box.locator("thead").boundingBox())!.y;
  expect(Math.abs(headTop - boxTop)).toBeLessThanOrEqual(2);
  await expect(box.getByRole("button", { name: /^Sort by Coding/ })).toBeInViewport();
});

test("Group by Cost tier: Score within each tier (priciest first); Output toggles to cheapest-first", async ({ page }) => {
  await page.goto("/models");

  // Cost tier: one header row per cost tier, priciest tier first, so a cheap
  // model's high score cannot read as "better than the frontier model" three
  // rows above it.
  await page.getByTestId("group-by-tier").click();
  const tiersPresent = new Set(scored.map((m) => tierOf(m)));
  await expect(page.getByTestId("score-group")).toHaveCount(tiersPresent.size);
  const groupOrder = await page
    .getByTestId("score-group")
    .evaluateAll((rows) => rows.map((r) => r.getAttribute("data-tier")));
  const rank: Record<string, number> = { low: 1, medium: 2, high: 3, "very-high": 4 };
  for (let i = 1; i < groupOrder.length; i += 1) {
    expect(rank[groupOrder[i - 1]!]).toBeGreaterThan(rank[groupOrder[i]!]);
  }
  // Each header prices its rows on both scales: output (matching the Output
  // column) and effort-adjusted (the Adj. price column, which sets the tier
  // and which the Score is fitted on).
  const money = (v: number, digits: number) => `$${Number(v.toFixed(digits)).toString()}`;
  for (const tier of tiersPresent) {
    const inTier = scored.filter((m) => tierOf(m) === tier);
    const outs = inTier.map((m) => m.output_price_per_1m);
    const blends = inTier.map(effectivePrice);
    const range = (vals: number[], digits: number) => {
      const lo = money(Math.min(...vals), digits);
      const hi = money(Math.max(...vals), digits);
      return lo === hi ? lo : `${lo}–${hi}`;
    };
    const header = page.locator(`[data-testid="score-group"][data-tier="${tier}"]`);
    await expect(header.getByTestId("score-group-prices")).toContainText(`output ${range(outs, 4)}`);
    await expect(header.getByTestId("score-group-prices")).toContainText(`effort-adjusted ${range(blends, 2)}`);
  }
  // Each row's Adj. price is the effort-adjusted blended price the Score uses,
  // and sorting by it puts the priciest first.
  for (const m of scored) {
    await expect(page.locator(`[data-testid="model-row"][data-model-id="${m.id}"]`).getByTestId("effort-price")).toHaveText(
      money(effectivePrice(m), 2),
    );
  }
  await page.getByRole("button", { name: "Adj. price", exact: true }).click();
  // Ties fall to the name, A→Z, as the table breaks them.
  const byAdj = [...scored].sort((a, b) => effectivePrice(b) - effectivePrice(a) || a.name.localeCompare(b.name));
  await expect(page.getByTestId("model-row").first()).toHaveAttribute("data-model-id", byAdj[0]!.id);
  await expect(page.getByTestId("model-row").last()).toHaveAttribute("data-model-id", byAdj[byAdj.length - 1]!.id);
  // Sorting by AA Index still puts the highest-index model on top, and the lowest/unmeasured last.
  await page.getByRole("button", { name: /^AA Index/ }).click();
  const byIndex = [...scored]
    .filter((m) => shownIndexFor(m) !== null)
    .sort((a, b) => shownIndexFor(b)! - shownIndexFor(a)!);
  const top = byIndex[0];
  const bottom = byIndex[byIndex.length - 1];
  await expect(page.getByTestId("model-row").first()).toContainText(top.name);
  if (WITHOUT_ANY) {
    await expect(page.getByTestId("model-row").last().getByTestId("aa-index")).toHaveText("—");
  } else {
    await expect(page.getByTestId("model-row").last().getByTestId("aa-index")).toContainText(
      String(shownIndexFor(bottom)),
    );
  }

  await page.getByRole("button", { name: /Output/ }).click();
  await expect(page.getByTestId("model-row").first()).toContainText(PRICIEST_MODEL);
  await page.getByRole("button", { name: /Output/ }).click();
  await expect(page.getByTestId("model-row").first()).toContainText(CHEAPEST_MODEL);
});

test("jurisdiction is a checkbox per code, all checked; any combination narrows the rows", async ({ page }) => {
  await page.goto("/models");
  const codes = [...new Set(catalog.models.map((m) => m.jurisdiction ?? ""))];
  const box = (code: string) => page.getByTestId(`jurisdiction-${code}`);
  const countIn = (keep: string[]) => catalog.models.filter((m) => keep.includes(m.jurisdiction ?? "")).length;

  const group = page.getByRole("group", { name: "Jurisdiction" });
  await expect(group.getByRole("checkbox")).toHaveCount(codes.length);
  for (const code of codes) await expect(box(code)).toBeChecked();
  await expect(page.getByTestId("clear-filters")).toHaveCount(0);

  // "No China": uncheck CN and every other jurisdiction stays.
  await group.getByRole("checkbox", { name: "CN" }).uncheck();
  const noCn = codes.filter((c) => c !== "cn");
  await expect(page.getByTestId("model-row")).toHaveCount(countIn(noCn));
  for (const m of catalog.models.filter((x) => x.jurisdiction === "cn")) {
    await expect(page.locator(`[data-testid="model-row"][data-model-id="${m.id}"]`)).toHaveCount(0);
  }
  await expect(page.getByTestId("clear-filters")).toBeVisible();

  // Only CN: exactly the catalog's cn-jurisdiction models (DeepSeek, GLM,
  // Kimi); the count follows the catalog rather than pinning today's lineup.
  for (const code of noCn) await box(code).uncheck();
  await box("cn").check();
  await expect(page.getByTestId("model-row")).toHaveCount(CN_MODEL_COUNT);

  // Nothing checked is allowed, and says so.
  await box("cn").uncheck();
  await expect(page.getByTestId("model-row")).toHaveCount(0);
  await expect(page.getByText("No models match your filters.")).toBeVisible();

  await page.getByTestId("clear-filters").click();
  await expect(page.getByTestId("model-row")).toHaveCount(MODEL_COUNT);
  for (const code of codes) await expect(box(code)).toBeChecked();
});

test("unchecking CN takes it out of every chart and redraws the frontier over the rest", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");
  await page.getByTestId("jurisdiction-cn").uncheck();

  const pool = MEASURED.filter((r) => r.m.jurisdiction !== "cn");
  const onFrontier = pool.filter((r) => leaderOf(r, pool) === r).sort((a, b) => a.price - b.price);
  const catalogFrontier = new Set(MEASURED.filter((r) => leaderOf(r) === r).map((r) => r.m.id));

  // The Score charts: every non-CN measured model, no CN dot, and each dot
  // keeps its whole-catalog Score.
  const fit = fitScoreModel(FITTED.map((r) => ({ price: r.price, index: r.index, releaseDate: r.releaseDate })))!;
  const charted = pool.filter((r) => aaIndexFor(r.m) !== null);
  const scorePanel = page.getByTestId("score-charts");
  await expect(scorePanel.getByTestId("score-charts-filter")).toContainText("Jurisdiction: US + EU");
  await expect(scorePanel.getByTestId("score-chart-point")).toHaveCount(charted.length);
  const some = charted[0];
  await expect(
    scorePanel.locator(`[data-testid="score-chart-point"][data-model-id="${some.m.id}"]`),
  ).toHaveAttribute(
    "aria-label",
    new RegExp(`Score ${formatScore(scoreFor(fit, some.price, some.index))}`),
  );

  // The frontier chart: every non-CN measured model, the frontier recomputed
  // over them, and the line through exactly those models.
  const panel = page.getByTestId("frontier-panel");
  await expect(panel.getByTestId("frontier-filter")).toContainText("redrawn over the US + EU models");
  await expect(panel.getByTestId("frontier-chart-point")).toHaveCount(pool.length);
  await expect(panel.locator('[data-testid="frontier-chart-point"][data-frontier="1"]')).toHaveCount(onFrontier.length);
  await expect(panel.getByTestId("frontier-line")).toHaveAttribute(
    "data-frontier-ids",
    onFrontier.map((r) => r.m.id).join(","),
  );
  await expect(panel).toContainText(`That keeps ${onFrontier.length} of the ${pool.length} models plotted.`);

  // The table rings the same models, and says what they are compared with.
  await expect(page.locator('[data-testid="aa-index"][data-frontier="1"]')).toHaveCount(onFrontier.length);
  await expect(page.getByTestId("frontier-scope")).toHaveText("US + EU");

  // A model a CN model used to beat: its card now names the non-CN model that
  // holds the top score at its price, or puts it on the frontier.
  const promoted = pool.find((r) => leaderOf(r).m.jurisdiction === "cn");
  test.info().annotations.push({ type: "models a CN model beat", description: String(pool.filter((r) => leaderOf(r).m.jurisdiction === "cn").length) });
  if (promoted) {
    const lead = leaderOf(promoted, pool);
    const cell = page.locator(`[data-testid="model-row"][data-model-id="${promoted.m.id}"] [data-testid="aa-index"]`);
    await expect(cell).toHaveAttribute("data-beaten-by", lead === promoted ? "" : lead.m.id);
    await cell.getByTestId("aa-index-trigger").hover();
    const status = page.getByTestId("aa-index-card").getByTestId("frontier-status");
    await expect(status).toContainText("Across US + EU models");
    await expect(status).toHaveAttribute("data-frontier", lead === promoted ? "1" : "0");
    if (lead === promoted) expect(catalogFrontier.has(promoted.m.id)).toBe(false);
  }

  // "Show every model" puts the whole catalog back, charts included.
  await panel.getByRole("button", { name: "Show every model" }).click();
  await expect(page.getByTestId("jurisdiction-cn")).toBeChecked();
  await expect(panel.getByTestId("frontier-chart-point")).toHaveCount(MEASURED.length);
  await expect(panel.getByTestId("frontier-filter")).toHaveCount(0);
});

test("a Cost tier narrows the charts to its models; the frontier still spans every price", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");
  // The charted tier with the fewest measured models: the narrowest band on the page.
  const counts = new Map<string, number>();
  for (const r of FITTED) counts.set(tierOf(r.m), (counts.get(tierOf(r.m)) ?? 0) + 1);
  const tier = [...counts.entries()].sort((a, b) => a[1] - b[1])[0][0];
  await page.getByLabel("Filter by cost tier").selectOption(tier);
  const inTier = MEASURED.filter((r) => tierOf(r.m) === tier);
  const catalogFrontier = new Set(MEASURED.filter((r) => leaderOf(r) === r).map((r) => r.m.id));

  // One Score chart, the tier's own.
  await expect(page.getByTestId("score-chart")).toHaveCount(1);
  await expect(page.getByTestId("score-chart")).toHaveAttribute("data-tier", tier);
  await expect(page.getByTestId("score-chart-point")).toHaveCount(inTier.filter((r) => aaIndexFor(r.m) !== null).length);

  // The frontier chart: the tier's models, ringed only if they hold the top
  // score across the whole catalog (a band's cheapest model is not ringed for
  // starting the band), one continuous grey market line, and a line whose every
  // step is a whole-catalog frontier model.
  const panel = page.getByTestId("frontier-panel");
  await expect(panel.getByTestId("frontier-chart-point")).toHaveCount(inTier.length);
  for (const r of inTier) {
    await expect(panel.locator(`[data-testid="frontier-chart-point"][data-model-id="${r.m.id}"]`)).toHaveAttribute(
      "data-frontier",
      catalogFrontier.has(r.m.id) ? "1" : "0",
    );
  }
  await expect(panel.getByTestId("frontier-market-line")).toHaveCount(1);
  await expect(panel.getByTestId("frontier-market-band")).toHaveCount(1);
  await expect(panel.getByTestId("frontier-tier-label")).toHaveCount(0);
  const ids = ((await panel.getByTestId("frontier-line").getAttribute("data-frontier-ids")) ?? "").split(",").filter(Boolean);
  expect(ids.length).toBeGreaterThan(0);
  for (const id of ids) expect(catalogFrontier.has(id)).toBe(true);
  // A step held by a model outside the band is named, since it has no dot.
  const offBand = ids.filter((id) => !inTier.some((r) => r.m.id === id));
  await expect(panel.getByTestId("frontier-off-band")).toHaveCount(offBand.length > 0 ? 1 : 0);
  for (const id of offBand) {
    await expect(panel.getByTestId("frontier-off-band")).toContainText(catalog.models.find((m) => m.id === id)!.name);
  }
  // Every ringed model in the band is named, and no other.
  const tierLabeledIds = await panel
    .getByTestId("frontier-model-label")
    .evaluateAll((els) => els.map((e) => e.getAttribute("data-model-id")!));
  expect(tierLabeledIds.sort()).toEqual(inTier.filter((r) => catalogFrontier.has(r.m.id)).map((r) => r.m.id).sort());
  const offOnlyTier = ["very-high", "high", "medium", "low"].find(
    (t) => MEASURED.some((r) => tierOf(r.m) === t) && !MEASURED.some((r) => tierOf(r.m) === t && catalogFrontier.has(r.m.id)),
  );
  if (offOnlyTier) {
    await page.getByLabel("Filter by cost tier").selectOption(offOnlyTier);
    await expect(panel.getByTestId("frontier-chart-point")).toHaveCount(
      MEASURED.filter((r) => tierOf(r.m) === offOnlyTier).length,
    );
    await expect(panel.getByTestId("frontier-model-label")).toHaveCount(0);
  }
  test.info().annotations.push({ type: "off-band frontier steps", description: `${tier}: ${offBand.join(",")}` });
});

test("Weights: Open keeps only the open-weight models and redraws the frontier over them; Closed keeps the rest", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");
  const open = catalog.models.filter((m) => OPEN_WEIGHT_IDS.has(m.id));
  // Both sides are populated, and every listed id is a catalogued model.
  expect(open.length).toBeGreaterThan(0);
  expect(open.length).toBeLessThan(MODEL_COUNT);
  expect(RAW_MODELS.filter((m) => OPEN_WEIGHT_IDS.has(m.id)).length).toBe(OPEN_WEIGHT_IDS.size);
  const rows = page.getByTestId("model-row");
  const panel = page.getByTestId("frontier-panel");
  const frontierOf = (pool: Measured[]) =>
    pool.filter((r) => leaderOf(r, pool) === r).sort((a, b) => a.price - b.price).map((r) => r.m.id).join(",");

  await expect(page.getByTestId("weights-all")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("clear-filters")).toHaveCount(0);

  await page.getByTestId("weights-open").click();
  await expect(page.getByTestId("weights-open")).toHaveAttribute("aria-pressed", "true");
  await expect(rows).toHaveCount(open.length);
  for (const m of open) {
    await expect(page.locator(`[data-testid="model-row"][data-model-id="${m.id}"]`)).toHaveAttribute("data-weights", "open");
  }
  const openPool = MEASURED.filter((r) => OPEN_WEIGHT_IDS.has(r.m.id));
  await expect(panel.getByTestId("frontier-chart-point")).toHaveCount(openPool.length);
  await expect(panel.getByTestId("frontier-line")).toHaveAttribute("data-frontier-ids", frontierOf(openPool));
  await expect(panel.getByTestId("frontier-filter")).toContainText("redrawn over the open-weight models");
  await expect(page.getByTestId("frontier-scope")).toHaveText("open-weight");
  await expect(page.getByTestId("score-charts-filter")).toContainText("Open weights");

  // With a jurisdiction narrowed too, the scope names both.
  await page.getByTestId("jurisdiction-cn").uncheck();
  await expect(rows).toHaveCount(open.filter((m) => m.jurisdiction !== "cn").length);
  await expect(page.getByTestId("frontier-scope")).toHaveText("open-weight US + EU");
  await page.getByTestId("jurisdiction-cn").check();

  await page.getByTestId("weights-closed").click();
  await expect(rows).toHaveCount(MODEL_COUNT - open.length);
  const closedPool = MEASURED.filter((r) => !OPEN_WEIGHT_IDS.has(r.m.id));
  await expect(panel.getByTestId("frontier-chart-point")).toHaveCount(closedPool.length);
  await expect(panel.getByTestId("frontier-line")).toHaveAttribute("data-frontier-ids", frontierOf(closedPool));
  await expect(page.getByTestId("frontier-scope")).toHaveText("closed-weight");
  for (const id of await rows.evaluateAll((els) => els.map((e) => e.getAttribute("data-model-id")))) {
    expect(OPEN_WEIGHT_IDS.has(id ?? "")).toBe(false);
  }

  // The expanded row says which kind a model is.
  const firstOpen = open[0];
  await page.getByTestId("weights-all").click();
  await expect(rows).toHaveCount(MODEL_COUNT);
  await expect(page.getByTestId("frontier-scope")).toHaveCount(0);
  await page.locator(`[data-testid="model-row"][data-model-id="${firstOpen.id}"]`).getByRole("button", { name: `Show details for ${firstOpen.name}` }).click();
  await expect(page.getByTestId("model-weights")).toContainText("Open weights:");
  await expect(page.getByTestId("legend-weights")).toContainText("Closed");
});

test("a Provider narrows the charts to its models and redraws the frontier over them", async ({ page }) => {
  await page.goto("/models");
  await page.getByLabel("Filter by provider").selectOption("Anthropic");
  const pool = MEASURED.filter((r) => modelProvider(r.m.id)?.label === "Anthropic");
  const onFrontier = pool.filter((r) => leaderOf(r, pool) === r).sort((a, b) => a.price - b.price);

  const scoreIds = await page.getByTestId("score-chart-point").evaluateAll((els) => els.map((e) => e.getAttribute("data-model-id")));
  expect(scoreIds.length).toBeGreaterThan(0);
  for (const id of scoreIds) expect(pool.some((r) => r.m.id === id)).toBe(true);

  const panel = page.getByTestId("frontier-panel");
  await expect(panel.getByTestId("frontier-chart-point")).toHaveCount(pool.length);
  await expect(panel.getByTestId("frontier-line")).toHaveAttribute(
    "data-frontier-ids",
    onFrontier.map((r) => r.m.id).join(","),
  );
  await expect(page.getByTestId("frontier-scope")).toHaveText("Anthropic");
  const providerFrontierIds = new Set(onFrontier.map((r) => r.m.id));
  const providerLabeledIds = await panel
    .getByTestId("frontier-model-label")
    .evaluateAll((els) => els.map((e) => e.getAttribute("data-model-id")!));
  // Every model on this provider's frontier is named, and no other.
  expect(providerLabeledIds.length).toBeGreaterThan(0);
  expect(providerLabeledIds.sort()).toEqual([...providerFrontierIds].sort());
});

test("the benchmark-scores view is a uniform grid: one AA column per evaluation", async ({ page }) => {
  await page.goto("/models");
  await page.getByTestId("view-benchmarks").click();

  // Every grid column (minus the Intelligence Index, which keeps its own AA
  // Index column) renders for every row, on its own scale.
  const bodyCols = GRID_COLUMNS.filter((c) => c.key !== "artificial_analysis_intelligence_index");
  await expect(page.getByTestId("model-row")).toHaveCount(MODEL_COUNT);
  await expect(page.getByTestId("bench-cell")).toHaveCount(MODEL_COUNT * bodyCols.length);
  await expect(page.getByText(`${MEASURED_COUNT} measured by Artificial Analysis`)).toBeVisible();

  // A measured model shows the API's value formatted on the column's scale;
  // an unmeasured model shows a dash in every column.
  const measuredId = catalog.models.find((m) => benchmarks.models[m.id]?.evaluations.hle !== null && benchmarks.models[m.id])!;
  const hle = benchmarks.models[measuredId.id].evaluations.hle!;
  const row = page.getByTestId("model-row").filter({ hasText: measuredId.name }).first();
  await expect(row.locator('[data-bench="hle"]')).toHaveText(formatBench(hle, "fraction"));
  const unmeasured = catalog.models.find((m) => !benchmarks.models[m.id]);
  if (unmeasured) {
    const bare = page.getByTestId("model-row").filter({ hasText: unmeasured.name }).first();
    for (const c of bodyCols) await expect(bare.locator(`[data-bench="${c.key}"]`)).toHaveText("—");
  }

  // Every measured cell is tinted by its within-column quintile, computed over
  // the rows the page shows with the same helpers it uses. Not over every
  // benchmark row: a retired model keeps its row in benchmarks.json, but it
  // leaves the table on its retires_on day (ten did on 2026-12-01 and 12-03).
  const hleSorted = getModelRows()
    .map((r) => benchSortValue(r.bench, "hle"))
    .filter((v): v is number => typeof v === "number")
    .sort((a, b) => a - b);
  await expect(row.locator('[data-bench="hle"]')).toHaveAttribute("data-band", String(bandFor(hle, hleSorted)));
  const bestHle = catalog.models.find((m) => benchmarks.models[m.id]?.evaluations.hle === hleSorted[hleSorted.length - 1])!;
  await expect(
    page.getByTestId("model-row").filter({ hasText: bestHle.name }).first().locator('[data-bench="hle"]'),
  ).toHaveAttribute("data-band", "5");

  await expect(row.locator('[data-bench="hle"]')).not.toHaveAttribute("title");
  await row.locator('[data-bench="hle"] [data-testid="bench-trigger"]').hover();
  const benchCard = page.getByTestId("bench-card");
  await expect(benchCard).toContainText("Catalog rank");
  await expect(benchCard).toContainText("Column leader");

  // Headers link to the source and are sortable; sorting Coding Index puts the
  // top value first and rows without one last.
  await page.getByRole("button", { name: "Sort by Artificial Analysis Coding Index" }).click();
  const values = getModelRows()
    .map((r) => benchSortValue(r.bench, "artificial_analysis_coding_index"))
    .filter((v): v is number => typeof v === "number");
  const top = Math.max(...values);
  await expect(
    page.getByTestId("model-row").first().locator('[data-bench="artificial_analysis_coding_index"]'),
  ).toHaveText(formatBench(top, "index"));
  await expect(page.getByTestId("model-row").last().locator('[data-bench="artificial_analysis_coding_index"]')).toHaveText("—");

  // The grid fits the same 1280px budget as the ratings view.
  await page.setViewportSize({ width: 1280, height: 900 });
  const overflow = await page
    .getByTestId("model-catalog")
    .locator("table")
    .evaluate((t) => t.parentElement!.scrollWidth - t.parentElement!.clientWidth);
  expect(overflow).toBe(0);
});

test("rating cells are letters only; the Score column is the cost-adjusted score, grouped by cost tier", async ({ page }) => {
  await page.goto("/models");

  await expect(page.getByTestId("cell-figure")).toHaveCount(0);

  // Frontier = no catalog model, in any cost tier, is both cheaper and higher
  // on the AA Index, priced blended like the Score; recompute from the same
  // inputs and compare row by row. The ring sits beside the AA Index, never on
  // the within-tier Score.
  const inputs = scored.map((m) => ({
    m,
    price: effectivePrice(m),
    index: shownIndexFor(m),
  }));
  const frontier = new Set([...paretoFrontier(inputs)].map((r) => r.m.id));
  expect(frontier.size).toBeGreaterThan(2);
  await expect(page.locator('[data-testid="aa-index"][data-frontier="1"]')).toHaveCount(frontier.size);
  await expect(page.getByTestId("frontier-mark")).toHaveCount(frontier.size);
  for (const id of frontier) {
    await expect(
      page.locator(`[data-testid="model-row"][data-model-id="${id}"] [data-testid="frontier-mark"]`),
    ).toHaveCount(1);
  }
  await expect(page.locator('[data-testid="value-cell"] [data-testid="frontier-mark"]')).toHaveCount(0);
  const cheapestMeasured = [...inputs].filter((r) => r.index !== null).sort((a, b) => a.price - b.price || b.index! - a.index!)[0];
  expect(frontier.has(cheapestMeasured.m.id)).toBe(true);

  // The score = AA Index minus the continuous market fit (index ~ α + b·log10
  // effort-adjusted blended price) over every measured model. Recompute from
  // the same inputs and compare every rendered figure.
  const fitInputs = scored.map((m) => ({
    price: effectivePrice(m),
    index: aaIndexFor(m),
    releaseDate: benchmarks.models[m.id]?.release_date ?? null,
  }));
  const fit = fitScoreModel(fitInputs);
  expect(fit).not.toBeNull();
  expect(fit!.n).toBeGreaterThan(10);
  expect(fit!.slope).toBeGreaterThan(0); // pricier models do score higher, on average
  expect(fit!.sigma).toBeGreaterThan(0);
  const scoreOf = (m: ScoredModel) =>
    scoreFor(fit, effectivePrice(m), scoreIndexFor(m));
  for (const m of scored) {
    // Match on the id: a name filter for "Fable 5" would also hit "Fable 5.1".
    const row = page.locator(`[data-testid="model-row"][data-model-id="${m.id}"]`);
    const sc = scoreOf(m);
    await expect(row.getByTestId("value-cell")).toContainText(sc === null ? "—" : formatScore(sc));
  }
  // Every fitted AA-measured model maps onto a 0–100% Value percentile against
  // today's Huber-robust, vintage-controlled market line.
  const values = scored
    .filter((m) => aaIndexFor(m) !== null)
    .map(scoreOf)
    .filter((v): v is number => v !== null);
  expect(values.length).toBe(fit!.n);
  expect(fit!.vintageAdjusted).toBe(true);
  expect(fit!.r2).toBeGreaterThan(0.7);
  for (const v of values) {
    expect(v).toBeGreaterThanOrEqual(0);
    expect(v).toBeLessThanOrEqual(100);
  }

  // The header tooltips carry live statistics, never a typed-in figure: the
  // Score fit it just computed, and the AA snapshot the page just read.
  const scoreInfo = page.getByRole("link", {
    name: "Score (cost-adjusted market percentile) definition",
  });
  await scoreInfo.hover();
  await expect(
    page.locator('[role="tooltip"]').filter({ hasText: `Fit over ${fit!.n} measured models` }),
  ).toBeVisible();
  await page.mouse.move(2, 2);
  await expect(page.getByTestId("glossary-card")).toHaveCount(0);

  const aaInfo = page.getByRole("link", {
    name: "Artificial Analysis Intelligence Index definition",
  });
  await aaInfo.hover();
  await expect(
    page
      .locator('[role="tooltip"]')
      .filter({ hasText: `${MEASURED_COUNT} of ${MODEL_COUNT} catalog models measured` }),
  ).toBeVisible();
  await page.mouse.move(2, 2);
  await expect(page.getByTestId("glossary-card")).toHaveCount(0);

  // Grouped by cost tier (priciest first): one header row per tier present,
  // ordered by score inside each tier, unmeasured last.
  await page.getByTestId("group-by-tier").click();
  const tiersPresent = new Set(scored.map((m) => tierOf(m)));
  await expect(page.getByTestId("score-group")).toHaveCount(tiersPresent.size);
  const groupOrder = await page.getByTestId("score-group").evaluateAll((rows) => rows.map((r) => r.getAttribute("data-tier")));
  const rank: Record<string, number> = { low: 1, medium: 2, high: 3, "very-high": 4 };
  for (let i = 1; i < groupOrder.length; i += 1) expect(rank[groupOrder[i - 1]!]).toBeGreaterThan(rank[groupOrder[i]!]);
  const cells = await page.getByTestId("model-row").evaluateAll((rows) =>
    rows.map((r) => ({
      tier: r.getAttribute("data-tier-cost") ?? "",
      value: r.querySelector('[data-testid="value-cell"]')?.getAttribute("data-value") ?? "",
    })),
  );
  let measuredSeen = 0;
  for (const tier of groupOrder) {
    const group = cells.filter((c) => c.tier === tier);
    const measured = group.filter((c) => c.value !== "").map((c) => Number(c.value));
    measuredSeen += measured.length;
    for (let i = 1; i < measured.length; i += 1) expect(measured[i - 1]).toBeGreaterThanOrEqual(measured[i]);
    // Unmeasured rows trail their tier's measured rows.
    const firstBlank = group.findIndex((c) => c.value === "");
    if (firstBlank !== -1) expect(group.slice(firstBlank).every((c) => c.value === "")).toBe(true);
  }
  // Every fitted model has a Score, and so does every unmeasured one with an estimate or inherited index.
  const unmeasuredWithIndex = scored.filter((m) => aaIndexFor(m) === null && shownIndexFor(m) !== null).length;
  expect(measuredSeen).toBe(fit!.n + unmeasuredWithIndex);
});

test("measured letters match the published bands; every other letter is marked estimated with rich hover cards", async ({ page }) => {
  await page.goto("/models");

  // Column order: chevron, model, provider, juris, input, output, Adj. price, AA index,
  // effort, value, then coding, planning, agentic, multimodal, long-context, knowledge, speed.
  const CODING_TD = 10;
  const KNOWLEDGE_TD = 10 + 5;
  const hleAll = Object.values(benchmarks.models)
    .map((m) => m.evaluations.hle)
    .filter((v): v is number => typeof v === "number");
  const leader = Math.max(...hleAll) * 100;
  const band = (gap: number) => (gap <= 5 ? "S" : gap <= 20 ? "A" : gap <= 35 ? "B" : gap <= 50 ? "C" : "D");
  // Planning reads the AA Intelligence Index, in index points, led over the
  // built catalog (update/derive_ratings.py's live models).
  const indexOf = (id: string) => benchmarks.models[id]?.evaluations.artificial_analysis_intelligence_index;
  const indexLeader = Math.max(
    ...RAW_MODELS.map((m) => indexOf(m.id)).filter((v): v is number => typeof v === "number"),
  );
  let planningMeasured = 0;

  const rows = page.getByTestId("model-row");
  const n = await rows.count();
  let derivedSeen = 0;
  let estimatedSeen = 0;
  let sampleMeasuredKnowledge: string | null = null;
  let sampleLaunchKnowledge: string | null = null;
  let sampleCappedKnowledge: string | null = null;
  let sampleMeasuredPlanning: string | null = null;
  for (let i = 0; i < n; i += 1) {
    const r = rows.nth(i);
    // The row's id, not the name cell's text (which can carry a superseded tag).
    const id = (await r.getAttribute("data-model-id"))!;
    const model = catalog.models.find((m) => m.id === id)!;
    const hle = benchmarks.models[model.id]?.evaluations.hle;
    const cell = r.locator("td").nth(KNOWLEDGE_TD).getByTestId("rating-cell");
    await expect(cell).not.toHaveAttribute("title");
    if (typeof hle === "number") {
      await expect(cell).toHaveAttribute("data-basis", "measured");
      await expect(cell).toHaveText(band(leader - hle * 100));
      sampleMeasuredKnowledge ??= id;
      derivedSeen += 1;
    } else {
      // An estimate in a derived category names the benchmark: roadmodel's
      // launch-table estimate of it, or the one that would measure it.
      await expect(cell).toHaveAttribute("data-basis", "estimated");
      if (estimatedCategories(model.id).includes("knowledge")) {
        sampleLaunchKnowledge ??= id;
      } else {
        sampleCappedKnowledge ??= id;
      }
      estimatedSeen += 1;
    }
    // Planning is measured on the AA Intelligence Index wherever AA has it.
    const planning = r.locator("td").nth(CODING_TD + 1).getByTestId("rating-cell");
    await expect(planning).not.toHaveAttribute("title");
    const index = indexOf(model.id);
    if (typeof index === "number") {
      await expect(planning).toHaveAttribute("data-basis", "measured");
      await expect(planning).toHaveText(band(indexLeader - index));
      sampleMeasuredPlanning ??= id;
      planningMeasured += 1;
    } else {
      await expect(planning).toHaveAttribute("data-basis", "estimated");
    }
    // Multimodal is always an estimate: AA runs no multimodal evaluation.
    const multimodal = r.locator("td").nth(CODING_TD + 3).getByTestId("rating-cell");
    await expect(multimodal).toHaveAttribute("data-basis", "estimated");
    await expect(multimodal).not.toHaveAttribute("title");
  }
  expect(planningMeasured).toBe(catalog.models.filter((m) => typeof indexOf(m.id) === "number").length);
  expect(planningMeasured).toBeGreaterThan(0);
  // Every measured model's letter is derived: as many as the catalog measures
  // on HLE (the count moves as models arrive and retire).
  const measuredOnHle = catalog.models.filter(
    (m) => typeof benchmarks.models[m.id]?.evaluations.hle === "number",
  ).length;
  expect(derivedSeen).toBe(measuredOnHle);
  expect(derivedSeen).toBeGreaterThan(0);
  expect(estimatedSeen).toBeGreaterThan(0);

  // Hover representative cells to verify structured RatingCard contents.
  const rowOf = (mid: string) => page.locator(`[data-testid="model-row"][data-model-id="${mid}"]`);
  const clearRatingCard = async () => {
    await page.mouse.move(2, 2);
    await expect(page.getByTestId("rating-card")).toHaveCount(0);
  };
  if (sampleMeasuredKnowledge) {
    await rowOf(sampleMeasuredKnowledge).locator("td").nth(KNOWLEDGE_TD).getByTestId("rating-trigger").hover();
    const card = page.getByTestId("rating-card");
    await expect(card).toContainText("Humanity's Last Exam");
    await expect(card).toContainText("Gap to leader");
    await clearRatingCard();
  }
  if (sampleLaunchKnowledge) {
    await rowOf(sampleLaunchKnowledge).locator("td").nth(KNOWLEDGE_TD).getByTestId("rating-trigger").hover();
    const card = page.getByTestId("rating-card");
    await expect(card).toContainText("Humanity's Last Exam");
    await expect(card).toContainText("launch benchmarks");
    await clearRatingCard();
  }
  if (sampleCappedKnowledge) {
    await rowOf(sampleCappedKnowledge).locator("td").nth(KNOWLEDGE_TD).getByTestId("rating-trigger").hover();
    const card = page.getByTestId("rating-card");
    await expect(card).toContainText("Humanity's Last Exam");
    await expect(card).toContainText("unmeasured estimate stops at A");
    await clearRatingCard();
  }
  if (sampleMeasuredPlanning) {
    await rowOf(sampleMeasuredPlanning).locator("td").nth(CODING_TD + 1).getByTestId("rating-trigger").hover();
    const card = page.getByTestId("rating-card");
    await expect(card).toContainText("Artificial Analysis Intelligence Index");
    await expect(card).toContainText("Gap to leader");
    await clearRatingCard();
  }
  await rows.first().locator("td").nth(CODING_TD + 3).getByTestId("rating-trigger").hover();
  await expect(page.getByTestId("rating-card")).toContainText(
    "Artificial Analysis runs no uniform benchmark for multimodal.",
  );
});

test("agentic letters are each model's rank on Terminal-Bench 4.0, with the letter spread held fixed", async ({ page }) => {
  await page.goto("/models");
  // Column order: chevron, model, provider, juris, input, output, Adj. price,
  // AA index, effort, value, then coding, planning, agentic, …
  const AGENTIC_TD = 12;
  const shares = RANK_DERIVATION.agentic!;
  const tb = DERIVED_FIELD.terminalbench_v4_0;
  const rows = page.getByTestId("model-row");
  const n = await rows.count();
  const seen: Record<string, number> = {};
  let sampleAgenticId: string | null = null;
  for (let i = 0; i < n; i += 1) {
    const r = rows.nth(i);
    const id = (await r.getAttribute("data-model-id"))!;
    const v = benchRowOf(id)?.values.terminalbench_v4_0 ?? null;
    const cell = r.locator("td").nth(AGENTIC_TD).getByTestId("rating-cell");
    await expect(cell).not.toHaveAttribute("title");
    if (v === null) {
      await expect(cell).toHaveAttribute("data-basis", "estimated");
      continue;
    }
    const letter = rankLetter(v, tb, shares);
    seen[letter] = (seen[letter] ?? 0) + 1;
    sampleAgenticId ??= id;
    await expect(cell).toHaveAttribute("data-basis", "measured");
    await expect(cell).toHaveText(letter);
  }
  if (sampleAgenticId) {
    await page
      .locator(`[data-testid="model-row"][data-model-id="${sampleAgenticId}"]`)
      .locator("td")
      .nth(AGENTIC_TD)
      .getByTestId("rating-trigger")
      .hover();
    const card = page.getByTestId("rating-card");
    await expect(card).toContainText("Terminal-Bench 4.0");
    await expect(card).toContainText("of every 40 measured models, the top 9 are S");
  }
  // Every measured model is lettered, and the leader is S.
  expect(Object.values(seen).reduce((a, b) => a + b, 0)).toBe(
    catalog.models.filter((m) => benchRowOf(m.id)?.values.terminalbench_v4_0 != null).length,
  );
  expect(seen.S ?? 0).toBeGreaterThan(0);
  test.info().annotations.push({ type: "agentic spread", description: JSON.stringify(seen) });
});

test("coding letters are each model's rank on SciCode + Terminal-Bench 4.0, and only a launch-table estimate reaches S in a measured category", async ({ page }) => {
  await page.goto("/models");
  // Column order: chevron, model, provider, juris, input, output, Adj. price,
  // AA index, effort, value, then coding, planning, agentic, multimodal, long-context, knowledge, …
  const TD: Record<string, number> = { coding: 10, planning: 11, agentic: 12, "long-context": 14, knowledge: 15 };
  const composite = COMPOSITE_DERIVATION.coding!;
  const scores = compositeScores(
    RAW_MODELS.map((m) => ({ id: m.id, bench: benchRowOf(m.id) })),
    composite.parts,
  );
  const sorted = [...scores.values()].sort((a, b) => a - b);
  const shares = RANK_DERIVATION.coding!;
  const rows = page.getByTestId("model-row");
  const n = await rows.count();
  let measured = 0;
  let sampleCodingId: string | null = null;
  let sampleLaunchCell: { id: string; td: number } | null = null;
  let sampleCappedCell: { id: string; td: number } | null = null;
  for (let i = 0; i < n; i += 1) {
    const r = rows.nth(i);
    const id = (await r.getAttribute("data-model-id"))!;
    const coding = r.locator("td").nth(TD.coding).getByTestId("rating-cell");
    await expect(coding).not.toHaveAttribute("title");
    const v = scores.get(id);
    if (v !== undefined) {
      measured += 1;
      sampleCodingId ??= id;
      await expect(coding).toHaveAttribute("data-basis", "measured");
      await expect(coding).toHaveText(rankLetter(v, sorted, shares));
    }
    // In a derived category an estimate stops at A, except where roadmodel's
    // launch-table estimate places the category's benchmark: that letter can be S.
    const launchEstimated = new Set<string>(estimatedCategories(id));
    for (const [cat, td] of Object.entries(TD)) {
      const cell = r.locator("td").nth(td).getByTestId("rating-cell");
      await expect(cell).not.toHaveAttribute("title");
      if ((await cell.getAttribute("data-basis")) !== "estimated") continue;
      if (launchEstimated.has(cat)) {
        sampleLaunchCell ??= { id, td };
      } else {
        await expect(cell).not.toHaveText("S");
        sampleCappedCell ??= { id, td };
      }
    }
  }
  expect(measured).toBe(catalog.models.filter((m) => scores.has(m.id)).length);
  expect(measured).toBeGreaterThan(0);

  const rowOf = (mid: string) => page.locator(`[data-testid="model-row"][data-model-id="${mid}"]`);
  const clearCodingCard = async () => {
    await page.mouse.move(2, 2);
    await expect(page.getByTestId("rating-card")).toHaveCount(0);
  };
  if (sampleCodingId) {
    await rowOf(sampleCodingId).locator("td").nth(TD.coding).getByTestId("rating-trigger").hover();
    const card = page.getByTestId("rating-card");
    await expect(card).toContainText("SciCode + Terminal-Bench 4.0");
    await expect(card).toContainText("of every 40 measured models, the top 8 are S");
    await clearCodingCard();
  }
  if (sampleLaunchCell) {
    await rowOf(sampleLaunchCell.id).locator("td").nth(sampleLaunchCell.td).getByTestId("rating-trigger").hover();
    await expect(page.getByTestId("rating-card")).toContainText("launch benchmarks");
    await clearCodingCard();
  }
  if (sampleCappedCell) {
    await rowOf(sampleCappedCell.id).locator("td").nth(sampleCappedCell.td).getByTestId("rating-trigger").hover();
    await expect(page.getByTestId("rating-card")).toContainText("unmeasured estimate stops at A");
  }
});

test("speed letters are each model's measured tokens per second, and a host's or an untimed model's is an estimate", async ({ page }) => {
  await page.goto("/models");
  const SPEED_TD = 16; // after knowledge, the last category
  const hosted = new Set(
    (catalog.access_methods as { id: string; supports_models: string[] }[])
      .filter((m) => m.id === "groq-api")
      .flatMap((m) => m.supports_models),
  );
  const rows = page.getByTestId("model-row");
  const n = await rows.count();
  const sample: Partial<Record<"measured" | "untimed" | "hosted", string>> = {};
  for (let i = 0; i < n; i += 1) {
    const r = rows.nth(i);
    const id = (await r.getAttribute("data-model-id"))!;
    const v = benchRowOf(id)?.values.median_output_tokens_per_second ?? null;
    const letter = (await r.locator("td").nth(SPEED_TD).getByTestId("rating-cell").innerText()).trim();
    if (hosted.has(id)) sample.hosted ??= id;
    else if (v === null) {
      sample.untimed ??= id;
      expect(letter, id).not.toBe("S");
    } else {
      sample.measured ??= id;
      expect(letter, id).toBe(SPEED_BANDS.find((b) => v >= b.least)?.letter ?? "D");
    }
  }
  const says = {
    measured: [SPEED_RULE, "Measured by Artificial Analysis"],
    untimed: ["the version it follows"],
    hosted: ["An outside host serves"],
  };
  for (const [kind, texts] of Object.entries(says) as [keyof typeof says, string[]][]) {
    const id = sample[kind];
    expect(id, `the catalog has a ${kind} model`).toBeTruthy();
    const trigger = page
      .locator(`[data-testid="model-row"][data-model-id="${id}"]`)
      .locator("td")
      .nth(SPEED_TD)
      .getByTestId("rating-trigger");
    await trigger.hover();
    const card = page.getByTestId("rating-card");
    for (const text of texts) await expect(card).toContainText(text);
    await expect(card).toContainText(kind === "measured" ? "Measured evidence" : "Rating basis");
    await page.mouse.move(2, 2);
    await expect(card).toHaveCount(0);
  }
});

test("every model off the frontier names the model that beats it, from any cost tier", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");

  const measured = MEASURED;
  let offFrontier = 0;
  let crossTier = 0;
  for (const r of measured) {
    const lead = leaderOf(r);
    const cell = page.locator(`[data-testid="model-row"][data-model-id="${r.m.id}"] [data-testid="aa-index"]`);
    await expect(cell).toHaveAttribute("data-beaten-by", lead === r ? "" : lead.m.id);
    if (lead !== r) {
      offFrontier += 1;
      expect(lead.price).toBeLessThanOrEqual(r.price);
      expect(lead.index).toBeGreaterThanOrEqual(r.index);
      if (tierOf(lead.m) !== tierOf(r.m)) crossTier += 1;
    }
  }
  expect(offFrontier).toBeGreaterThan(0);

  // The case that reads as a contradiction without this: the best Score in the
  // table that has no dot. Its AA Index card and its Score card both name the
  // model that beats it; a frontier model's cards say it is on the frontier.
  const fit = fitScoreModel(FITTED.map((o) => ({ price: o.price, index: o.index, releaseDate: o.releaseDate })));
  const scoreOf = (o: (typeof measured)[number]) =>
    (scoreIndexFor(o.m) === null ? null : scoreFor(fit, o.price, o.index)) ?? -Infinity;
  const beaten = measured.filter((r) => leaderOf(r) !== r).sort((a, b) => scoreOf(b) - scoreOf(a))[0];
  const lead = leaderOf(beaten);
  const row = page.locator(`[data-testid="model-row"][data-model-id="${beaten.m.id}"]`);
  await row.getByTestId("aa-index-trigger").hover();
  const indexCard = page.getByTestId("aa-index-card");
  await expect(indexCard).toContainText(beaten.m.name);
  await expect(indexCard.getByTestId("frontier-status")).toHaveAttribute("data-beaten-by", lead.m.id);
  await expect(indexCard.getByTestId("frontier-status")).toContainText(
    `Top score at this price or less: ${lead.m.name}`,
  );
  await page.mouse.move(2, 2);
  await expect(indexCard).toHaveCount(0);
  await row.getByTestId("score-trigger").hover();
  await expect(page.getByTestId("score-card").getByTestId("frontier-status")).toContainText(lead.m.name);
  await page.mouse.move(2, 2);
  await expect(page.getByTestId("score-card")).toHaveCount(0);

  const onFrontier = measured.find((r) => leaderOf(r) === r)!;
  await page
    .locator(`[data-testid="model-row"][data-model-id="${onFrontier.m.id}"]`)
    .getByTestId("aa-index-trigger")
    .hover();
  await expect(page.getByTestId("aa-index-card").getByTestId("frontier-status")).toContainText(
    "On the cost/quality frontier.",
  );
  // Recorded, not asserted: whether today's leaders cross tiers is data.
  test.info().annotations.push({ type: "cross-tier leaders", description: String(crossTier) });
});

test("an off-frontier card names each model's token draw, and says when it outweighs a lower list price", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");
  const listOf = (m: ScoredModel) => blendedPrice(m.input_price_per_1m, m.output_price_per_1m);
  const drawOf = (m: ScoredModel) => {
    const effort = headlineEffortFor(m);
    if (!effort) return null;
    const share = headlineTokenShare({
      aa_index_effort: effort,
      token_multiplier_by_effort: resolveTokenMultipliers(m.id, effortTokens),
    })!;
    // "At …" opens the sentence and "at …" the leader's clause after it.
    return `${effortWord(effort)}, ${m.name} writes ${share.toFixed(2)}×`;
  };
  const beaten = MEASURED.filter((r) => leaderOf(r) !== r && (drawOf(r.m) || drawOf(leaderOf(r).m)));
  expect(beaten.length).toBeGreaterThan(0);
  const outweighs = (r: Measured) =>
    listOf(r.m) < listOf(leaderOf(r).m) - 1e-9 && leaderOf(r).price < r.price - 1e-9;
  // A model cheaper on list (and often in a cheaper cost tier) than the model
  // that beats it is the case that reads as a contradiction without the line.
  const cases = [beaten.find(outweighs), beaten.find((r) => !outweighs(r))].filter(
    (r): r is Measured => r !== undefined,
  );
  for (const r of cases) {
    const lead = leaderOf(r);
    await page
      .locator(`[data-testid="model-row"][data-model-id="${r.m.id}"]`)
      .getByTestId("aa-index-trigger")
      .hover();
    const line = page.getByTestId("aa-index-card").getByTestId("frontier-status-tokens");
    for (const draw of [drawOf(r.m), drawOf(lead.m)]) {
      if (draw) await expect(line).toContainText(draw);
    }
    await expect(line).toContainText("the output tokens of a typical model at High");
    if (outweighs(r)) {
      await expect(line).toContainText(`That outweighs ${r.m.name}’s lower list price.`);
    } else {
      await expect(line).not.toContainText("lower list price");
    }
    await page.mouse.move(2, 2);
    await expect(page.getByTestId("aa-index-card")).toHaveCount(0);
  }
  // Recorded, not asserted: whether a list-cheaper model loses today is data.
  test.info().annotations.push({ type: "list-cheaper losers", description: String(beaten.filter(outweighs).length) });
});

test("Group by Quality is the default: AA Index bands, highest Score first in each; Cost tier puts the tiers back", async ({ page }) => {
  await page.goto("/models");
  // Quality is the default grouping, listed first, and the caption says what it answers.
  await expect(page.getByTestId("group-by-quality")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("group", { name: "Group by" }).getByRole("button")).toHaveText(["Quality", "Cost tier"]);
  await expect(page.getByTestId("grouping-note")).toContainText("the best buy at each level");
  await expect(page.getByTestId("score-group")).toHaveCount(0);

  // Ten-point bands, best first, an unmeasured group last; within a band the
  // highest Score first, unmeasured Scores last, the name breaking a tie.
  const fit = fitScoreModel(
    scored.map((m) => ({
      price: effectivePrice(m),
      index: aaIndexFor(m),
      releaseDate: benchmarks.models[m.id]?.release_date ?? null,
    })),
  );
  const bandOf = (v: number | null) => (v === null ? null : Math.floor(v / 10) * 10);
  const rowsIn = scored.map((m) => ({
    m,
    band: bandOf(shownIndexFor(m)),
    score: scoreFor(fit, effectivePrice(m), scoreIndexFor(m)),
  }));
  const bands = [...new Set(rowsIn.map((r) => r.band).filter((b): b is number => b !== null))].sort((a, b) => b - a);
  const groups = await page.getByTestId("quality-group").evaluateAll((els) => els.map((e) => e.getAttribute("data-band")));
  expect(groups).toEqual([...bands.map(String), ...(rowsIn.some((r) => r.band === null) ? ["none"] : [])]);
  const order = (dir: 1 | -1) =>
    [...rowsIn]
      .sort((a, b) => {
        if (a.band !== b.band) return a.band === null ? 1 : b.band === null ? -1 : b.band - a.band;
        if (a.score !== b.score) return a.score === null ? 1 : b.score === null ? -1 : (a.score - b.score) * dir;
        return a.m.name.localeCompare(b.m.name);
      })
      .map((r) => r.m.id);
  const actual = () => page.getByTestId("model-row").evaluateAll((els) => els.map((e) => e.getAttribute("data-model-id")));
  expect(await actual()).toEqual(order(-1));
  const top = page.locator(`[data-testid="quality-group"][data-band="${bands[0]}"]`);
  await expect(top).toContainText(`AA Index ${bands[0]}–${(bands[0] + 9.9).toFixed(1)}`);
  await expect(top.getByTestId("quality-group-prices")).toContainText("highest Score first");
  await expect(page.getByRole("columnheader", { name: /^Score/ })).toHaveAttribute("aria-sort", "descending");

  // The Score header flips the order inside each band; the bands stay put.
  await page.getByRole("button", { name: "Score", exact: true }).click();
  await expect(top.getByTestId("quality-group-prices")).toContainText("lowest Score first");
  expect(await actual()).toEqual(order(1));

  await page.getByTestId("group-by-tier").click();
  await expect(page.getByTestId("group-by-tier")).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByTestId("grouping-note")).toContainText("the best buy at your budget");
  await expect(page.getByTestId("quality-group")).toHaveCount(0);
  await expect(page.getByTestId("score-group")).toHaveCount(new Set(scored.map((m) => tierOf(m))).size);
});

test("the table's group headers carry no frontier sentence, in either grouping", async ({ page }) => {
  await page.goto("/models");
  for (const grouping of ["group-by-quality", "group-by-tier"]) {
    await page.getByTestId(grouping).click();
    await expect(page.getByTestId("model-row").first()).toBeVisible();
    await expect(page.getByTestId("group-beaten")).toHaveCount(0);
    await expect(page.locator("table")).not.toContainText("The top score");
  }
});

test("the frontier chart plots every measured model and joins the frontier with a step line", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");
  const panel = page.getByTestId("frontier-panel");
  await expect(panel).toBeVisible();

  // Every measured model is a dot; the green ones are exactly the frontier.
  await expect(panel.getByTestId("frontier-chart-point")).toHaveCount(MEASURED.length);
  const onFrontier = MEASURED.filter((r) => leaderOf(r) === r).sort((a, b) => a.price - b.price);
  await expect(panel.locator('[data-testid="frontier-chart-point"][data-frontier="1"]')).toHaveCount(onFrontier.length);
  for (const r of onFrontier) {
    await expect(panel.locator(`[data-testid="frontier-chart-point"][data-model-id="${r.m.id}"]`)).toHaveAttribute(
      "data-frontier",
      "1",
    );
  }
  // The line joins them cheapest to priciest, each one scoring higher than the last.
  await expect(panel.getByTestId("frontier-line")).toHaveAttribute(
    "data-frontier-ids",
    onFrontier.map((r) => r.m.id).join(","),
  );
  for (let i = 1; i < onFrontier.length; i += 1) {
    expect(onFrontier[i].index).toBeGreaterThan(onFrontier[i - 1].index);
  }
  // Every model on the cost/quality frontier is named and no other model is,
  // and no name overlaps a dot.
  const labeledIds = await panel
    .getByTestId("frontier-model-label")
    .evaluateAll((els) => els.map((e) => e.getAttribute("data-model-id")!));
  expect(labeledIds.sort()).toEqual(onFrontier.map((r) => r.m.id).sort());
  const labelOverlaps = await panel.getByTestId("frontier-chart").evaluate((fig) => {
    const num = (el: Element, a: string) => Number(el.getAttribute(a));
    const dots = [...fig.querySelectorAll('[data-testid="frontier-chart-point"]')].map((d) => ({
      id: d.getAttribute("data-model-id")!,
      cx: num(d, "cx"),
      cy: num(d, "cy"),
    }));
    const rects = [
      ...fig.querySelectorAll('[data-testid="frontier-model-label"]'),
    ].map((g) => {
      const r = g.querySelector("rect")!;
      return {
        modelId: g.getAttribute("data-model-id"),
        text: g.textContent ?? "",
        x: num(r, "x"),
        y: num(r, "y"),
        w: num(r, "width"),
        h: num(r, "height"),
      };
    });
    const hits: string[] = [];
    for (const lb of rects) {
      for (const dt of dots) {
        const reach = dt.id === lb.modelId ? 5 : 8;
        const dx0 = dt.cx - reach;
        const dy0 = dt.cy - reach;
        const dw = 2 * reach;
        if (lb.x < dx0 + dw && dx0 < lb.x + lb.w && lb.y < dy0 + dw && dy0 < lb.y + lb.h) {
          hits.push(`${lb.text} overlaps ${dt.id}`);
        }
      }
    }
    return hits;
  });
  expect(labelOverlaps).toEqual([]);

  // One continuous grey Score line across the plotted price range, no tier labels.
  await expect(panel.getByTestId("frontier-market-line")).toHaveCount(1);
  await expect(panel.getByTestId("frontier-market-band")).toHaveCount(1);
  await expect(panel.getByTestId("frontier-tier-label")).toHaveCount(0);
  await expect(panel).toContainText(`That keeps ${onFrontier.length} of the ${MEASURED.length} models plotted.`);

  // Dot centres on screen, to hover only where nothing else sits.
  await panel.getByTestId("frontier-chart").scrollIntoViewIfNeeded();
  const centres = await panel.getByTestId("frontier-chart-point").evaluateAll((els) =>
    els.map((el) => {
      const r = el.getBoundingClientRect();
      return { id: el.getAttribute("data-model-id")!, x: r.x + r.width / 2, y: r.y + r.height / 2 };
    }),
  );
  const clearOf = (x: number, y: number, except?: string) =>
    centres.every((c) => c.id === except || Math.hypot(c.x - x, c.y - y) > 24);

  // A model off the frontier: its card names the top score at its price.
  const offId = centres.find(
    (c) => MEASURED.some((r) => r.m.id === c.id && leaderOf(r) !== r) && clearOf(c.x, c.y, c.id),
  )!.id;
  const off = MEASURED.find((r) => r.m.id === offId)!;
  await panel.locator(`[data-testid="frontier-chart-point"][data-model-id="${off.m.id}"]`).hover({ force: true });
  const card = page.getByTestId("frontier-card");
  await expect(card).toContainText(off.m.name);
  await expect(card.getByTestId("frontier-status")).toContainText(
    `Top score at this price or less: ${leaderOf(off).m.name}`,
  );
  await page.mouse.move(2, 2);
  await expect(card).toHaveCount(0);

  // The line: a point on a flat stretch, clear of every dot, names the ringed
  // model at that stretch's left end — the top score that price buys.
  const svgBox = (await panel.getByTestId("frontier-chart").locator("svg").boundingBox())!;
  let spot: { x: number; y: number; holder: string } | null = null;
  for (let i = 0; i < onFrontier.length && !spot; i += 1) {
    const from = centres.find((c) => c.id === onFrontier[i].m.id)!;
    const to =
      i + 1 < onFrontier.length
        ? centres.find((c) => c.id === onFrontier[i + 1].m.id)!.x
        : svgBox.x + svgBox.width - 30;
    for (let x = from.x + 14; x < to - 14 && !spot; x += 6) {
      if (clearOf(x, from.y)) spot = { x, y: from.y, holder: onFrontier[i].m.name };
    }
  }
  expect(spot).not.toBeNull();
  await page.mouse.move(spot!.x, spot!.y);
  await expect(card).toBeVisible();
  await expect(card.getByTestId("frontier-step-card")).toContainText(spot!.holder);
});

test("Group by Quality marks the table's AA Index bands on the frontier chart; Cost tier clears them", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");
  const panel = page.getByTestId("frontier-panel");
  await expect(panel).toHaveAttribute("data-grouping", "quality");
  await expect(panel.getByTestId("frontier-chart-point")).toHaveCount(MEASURED.length);
  await expect(panel.getByTestId("frontier-bands-note")).toContainText("the cheapest way to reach a level");

  // Each band that holds a model is named, best first: the table's quality groups.
  const bandOf = (v: number) => Math.min(90, Math.floor(v / 10) * 10);
  const populated = [...new Set(MEASURED.map((r) => bandOf(r.index)))].sort((a, b) => b - a);
  const tableGroups = await page
    .getByTestId("quality-group")
    .evaluateAll((els) => els.map((e) => e.getAttribute("data-band")).filter((b) => b !== "none"));
  expect(tableGroups).toEqual(populated.map(String));
  const names = panel.getByTestId("frontier-band-label");
  await expect(names).toHaveCount(populated.length);
  expect(await names.evaluateAll((els) => els.map((e) => e.getAttribute("data-band")))).toEqual(populated.map(String));
  await expect(names.first()).toHaveText(`${populated[0]}–${(populated[0] + 9.9).toFixed(1)}`);

  // A row per ten points from the axis's foot, every other one shaded; every
  // dot sits in its own band's row, and each name beside its row, right of the plot.
  const layout = await panel.getByTestId("frontier-chart").evaluate((fig) => {
    const num = (el: Element, a: string) => Number(el.getAttribute(a));
    return {
      rows: [...fig.querySelectorAll('[data-testid="frontier-band-stripe"]')].map((r) => ({
        band: num(r, "data-band"),
        shaded: r.getAttribute("data-shaded") === "1",
        right: num(r, "x") + num(r, "width"),
        top: num(r, "y"),
        bottom: num(r, "y") + num(r, "height"),
      })),
      dots: [...fig.querySelectorAll('[data-testid="frontier-chart-point"]')].map((d) => ({
        id: d.getAttribute("data-model-id")!,
        cy: num(d, "cy"),
      })),
      names: [...fig.querySelectorAll('[data-testid="frontier-band-label"]')].map((t) => ({
        band: num(t, "data-band"),
        x: num(t, "x"),
        y: num(t, "y"),
      })),
    };
  });
  expect(layout.rows.map((r) => r.band)).toEqual(layout.rows.map((_, i) => i * 10));
  for (let i = 1; i < layout.rows.length; i += 1) expect(layout.rows[i].shaded).not.toBe(layout.rows[i - 1].shaded);
  for (const d of layout.dots) {
    const r = MEASURED.find((m) => m.m.id === d.id)!;
    const row = layout.rows.find((x) => x.band === bandOf(r.index))!;
    expect(d.cy, `${r.m.name} (AA ${r.index}) in its row`).toBeGreaterThanOrEqual(row.top - 0.5);
    expect(d.cy, `${r.m.name} (AA ${r.index}) in its row`).toBeLessThanOrEqual(row.bottom + 0.5);
  }
  for (const n of layout.names) {
    const row = layout.rows.find((x) => x.band === n.band)!;
    expect(n.x).toBeGreaterThan(row.right);
    expect(Math.abs(n.y - 4 - (row.top + row.bottom) / 2)).toBeLessThan(1);
  }

  // Grouped by cost tier, the rows and names step aside; the dots stay.
  await page.getByTestId("group-by-tier").click();
  await expect(panel).toHaveAttribute("data-grouping", "tier");
  await expect(panel.getByTestId("frontier-band-stripe")).toHaveCount(0);
  await expect(names).toHaveCount(0);
  await expect(panel.getByTestId("frontier-bands-note")).toHaveCount(0);
  await expect(panel.getByTestId("frontier-chart-point")).toHaveCount(MEASURED.length);
});

test("a superseded model is tagged with its successor and the day it leaves", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");
  const superseded = (catalog.models as (CatalogModel & {
    superseded_by?: string | null;
    retires_on?: string | null;
  })[]).filter((m) => m.superseded_by);
  await expect(page.getByTestId("superseded-tag")).toHaveCount(superseded.length);
  if (superseded.length === 0) return;
  const m = superseded[0];
  const successor = catalog.models.find((x) => x.id === m.superseded_by)!;
  const tag = page.locator(`[data-testid="model-row"][data-model-id="${m.id}"] [data-testid="superseded-tag"]`);
  await expect(tag).toHaveAttribute("data-superseded-by", successor.id);
  await expect(tag).toContainText(`Superseded by ${successor.name}`);
  await expect(tag).toContainText("leaves");
  await tag.getByTestId("superseded-trigger").hover();
  const card = page.getByTestId("superseded-card");
  await expect(card).toContainText(`Superseded by ${successor.name}.`);
  await expect(card).toContainText(`leaves the catalog on ${m.retires_on}`);
});

test("a deprecated model says its maker shuts it down", async ({ page }) => {
  // update/extract_deprecations.py + update/supersede.py: shutdown_on is the
  // maker's day. With a replacement in the catalog the model is superseded
  // and its card says why; without one it is tagged "Shuts down <day>".
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");
  const models = catalog.models as (CatalogModel & {
    superseded_by?: string | null;
    shutdown_on?: string | null;
  })[];
  const unreplaced = models.filter((m) => m.shutdown_on && !m.superseded_by);
  await expect(page.getByTestId("shutdown-tag")).toHaveCount(unreplaced.length);
  for (const m of unreplaced) {
    const row = page.locator(`[data-testid="model-row"][data-model-id="${m.id}"]`);
    await expect(row.getByTestId("shutdown-tag")).toContainText("Shuts down");
  }
  const replaced = models.find((m) => m.shutdown_on && m.superseded_by);
  if (!replaced) return;
  const row = page.locator(`[data-testid="model-row"][data-model-id="${replaced.id}"]`);
  await row.getByTestId("superseded-trigger").hover();
  await expect(page.getByTestId("superseded-card-deprecated")).toContainText(
    `will shut it down on ${replaced.shutdown_on}`,
  );
});

test("the leave date is a UTC day: hidden from its first second", () => {
  expect(pastLeaveDate("2026-10-24", new Date("2026-10-23T23:59:59Z"))).toBe(false);
  expect(pastLeaveDate("2026-10-24", new Date("2026-10-24T00:00:00Z"))).toBe(true);
  expect(pastLeaveDate("2026-10-24", new Date("2026-11-30T12:00:00Z"))).toBe(true);
  expect(pastLeaveDate(null, new Date("2999-01-01T00:00:00Z"))).toBe(false);
});

test("the loader drops a row past its leave date and keeps every other", () => {
  const ids = (now: Date) => new Set(getModelRows(now).map((r) => r.id));
  const dated = RAW_MODELS.filter((m) => m.retires_on);
  const untagged = RAW_MODELS.filter((m) => !m.retires_on).map((m) => m.id);
  const later = ids(new Date("2999-01-01T00:00:00Z"));
  expect(dated.filter((m) => later.has(m.id))).toEqual([]);
  expect(untagged.filter((id) => !later.has(id))).toEqual([]);
  if (dated.length === 0) return;
  const first = dated.map((m) => m.retires_on!).sort()[0];
  const before = ids(new Date(Date.parse(`${first}T00:00:00Z`) - 1));
  expect(dated.filter((m) => !before.has(m.id))).toEqual([]);
  const on = ids(new Date(`${first}T00:00:00Z`));
  expect(dated.filter((m) => m.retires_on === first && on.has(m.id))).toEqual([]);
});

test("the home page shows no row past its leave date", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");
  const rows = page.locator('[data-testid="model-row"]');
  await expect(rows).toHaveCount(MODEL_COUNT);
  for (const m of RAW_MODELS.filter((x) => pastLeaveDate(x.retires_on, new Date()))) {
    await expect(page.locator(`[data-testid="model-row"][data-model-id="${m.id}"]`)).toHaveCount(0);
  }
});

// New counts from the release AA dates; before AA lists a model, from the day
// it joined the catalog (update/stamp_added.py).
function newUntilOf(m: CatalogModel, now: Date): string | null {
  return newUntil(benchmarks.models[m.id]?.release_date ?? m.added_on, now);
}

test("a model released in the last two weeks carries a New tag that says when it clears", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");
  const now = new Date();
  const fresh = catalog.models.filter((m) => newUntilOf(m, now) !== null);
  await expect(page.getByTestId("new-tag")).toHaveCount(fresh.length);
  test.info().annotations.push({ type: "new models", description: fresh.map((m) => m.id).join(", ") });
  for (const m of fresh) {
    const tag = page.locator(`[data-testid="model-row"][data-model-id="${m.id}"] [data-testid="new-tag"]`);
    await expect(tag).toHaveAttribute("data-new-until", newUntilOf(m, now)!);
    await expect(tag).toContainText("New");
    await tag.getByTestId("new-trigger").hover();
    const card = page.getByTestId("new-card");
    await expect(card).toContainText(`${m.name} is new`);
    await expect(card).toContainText(
      benchmarks.models[m.id] ? "launch-window results" : "awaits its first Artificial Analysis measurement",
    );
    await page.mouse.move(0, 0);
    await expect(card).toHaveCount(0);
  }
});

// The page's BenchRow and per-column sorted values, rebuilt from the same JSON,
// so the card's ranks and verdict are checked against an independent build.
function benchRowOf(id: string): BenchRow | null {
  const raw = benchmarks.models[id];
  if (!raw) return null;
  const values = {} as Record<BenchKey, number | null>;
  for (const c of GRID_COLUMNS) {
    const v = c.key === "median_output_tokens_per_second" ? raw.median_output_tokens_per_second : raw.evaluations[c.key];
    values[c.key] = typeof v === "number" && Number.isFinite(v) && !(c.unit === "tok/s" && v <= 0) ? v : null;
  }
  return { aa_slug: raw.aa_slug, aa_name: raw.aa_name, release_date: raw.release_date ?? null, values };
}
const COLUMN_VALUES = Object.fromEntries(
  GRID_COLUMNS.map((c) => [
    c.key,
    catalog.models
      .map((m) => benchRowOf(m.id)?.values[c.key] ?? null)
      .filter((v): v is number => v !== null)
      .sort((a, b) => a - b),
  ]),
) as Record<BenchKey, number[]>;
// The same columns over the built catalog: the field the letters were ranked in.
const DERIVED_FIELD = Object.fromEntries(
  GRID_COLUMNS.map((c) => [
    c.key,
    RAW_MODELS.map((m) => benchRowOf(m.id)?.values[c.key] ?? null)
      .filter((v): v is number => v !== null)
      .sort((a, b) => a - b),
  ]),
) as Record<BenchKey, number[]>;

test("the AA Index card names the AA model it was measured as and ranks its own benchmarks", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");

  // Every measured model's verdict, computed independently (recorded, not
  // asserted: which models lean is data).
  const verdicts = catalog.models
    .map((m) => ({ m, e: indexEvidence(benchRowOf(m.id), COLUMN_VALUES) }))
    .filter((x) => x.e !== null);
  const leaning = verdicts.filter((x) => x.e!.verdict === "above" || x.e!.verdict === "below");
  test.info().annotations.push({
    type: "index leans from its benchmarks",
    description: leaning.map((x) => `${x.m.id}: ${x.e!.verdict}`).join(", ") || "none",
  });

  // The top AA Index in the catalog: the figure a reader is most likely to doubt.
  const withVerdict = verdicts.filter((x) => x.e!.verdict !== null);
  const top = withVerdict.sort((a, b) => b.e!.index.value - a.e!.index.value)[0];
  const e = top.e!;
  const row = page.locator(`[data-testid="model-row"][data-model-id="${top.m.id}"]`);
  await row.getByTestId("aa-index-trigger").hover();
  const card = page.getByTestId("aa-index-card");
  await expect(card.getByTestId("index-measured-as")).toContainText(
    `Measured as ${benchmarks.models[top.m.id].aa_name}`,
  );
  const evidence = card.getByTestId("index-evidence");
  await expect(evidence).toHaveAttribute("data-verdict", e.verdict!);
  const rows = evidence.getByTestId("index-evidence-row");
  await expect(rows).toHaveCount(e.items.length);
  const best = e.items[0];
  const col = GRID_COLUMN_BY_KEY[best.key];
  await expect(rows.first()).toHaveText(`${formatBench(best.value, col.unit)}#${best.rank} of ${best.of}`);
  await expect(evidence.getByTestId("index-evidence-index")).toContainText(`#${e.index.rank} of ${e.index.of}`);
  await expect(evidence.getByTestId("index-verdict")).toBeVisible();
});

test("the expanded row carries the cited (mixed-source) benchmarks and pricing detail", async ({ page }) => {
  await page.goto("/models");

  // A row whose curation cited Terminal-Bench 2.1: expanding it reveals the
  // citation, linkified to its source leaderboard — evidence for the letters,
  // kept out of the main table because citations differ in source and scale.
  const tb = scored.find((m) => /Terminal-Bench 2\.1 (\d+(?:\.\d+)?)/.test(m.headline_benchmarks ?? ""))!;
  const tbScore = /Terminal-Bench 2\.1 (\d+(?:\.\d+)?)/.exec(tb.headline_benchmarks ?? "")![1];
  const row = page.getByTestId("model-row").filter({ hasText: tb.name }).first();
  await expect(page.getByTestId("model-detail")).toHaveCount(0);

  await row.getByRole("button", { name: `Show details for ${tb.name}` }).click();
  const detail = page.getByTestId("model-detail");
  await expect(detail).toHaveCount(1);
  await expect(detail).toContainText("Benchmarks cited");
  // The benchmark name is a glossary link (its hidden tooltip sits between the
  // name and the figure in the DOM), so check the two halves separately.
  // One link per Terminal-Bench citation: a row may cite 4.0 beside 2.1.
  const tbCitations = (tb.headline_benchmarks ?? "").match(/Terminal-Bench \d/g)!.length;
  await expect(detail.locator('a[href="https://www.tbench.ai/"]')).toHaveCount(tbCitations);
  await expect(detail).toContainText(`2.1 ${tbScore}`);
  // Pricing detail moved out of the main table into the row.
  await expect(detail).toContainText("Cache read");
  await expect(detail).toContainText(/Cost tier/);
  const blended = blendedPrice(tb.input_price_per_1m, tb.output_price_per_1m);
  await expect(detail).toContainText(`Blended$${Number(blended.toFixed(2)).toString()}`);
});

test("the cost tier is a dot beside Adj. price (Output in the Benchmark scores view), not a column", async ({ page }) => {
  await page.goto("/models");

  const priciest = page.getByTestId("model-row").filter({ hasText: PRICIEST_MODEL }).first();
  await expect(priciest.getByTestId("effort-price").getByTestId("cost-tier-dot")).toHaveAttribute("data-tier", "very-high");
  const cheapest = page.getByTestId("model-row").filter({ hasText: CHEAPEST_MODEL }).first();
  await expect(cheapest.getByTestId("effort-price").getByTestId("cost-tier-dot")).toHaveAttribute("data-tier", "low");
  // Every row's dot is the band its Adj. price falls in, whatever its list
  // output price would say.
  for (const m of scored) {
    await expect(
      page.locator(`[data-testid="model-row"][data-model-id="${m.id}"]`).getByTestId("cost-tier-dot"),
    ).toHaveAttribute("data-tier", tierOf(m));
  }
  // One dot per row, and only in the Adj. price cell.
  const rows = page.getByTestId("model-row");
  await expect(page.getByTestId("cost-tier-dot")).toHaveCount(await rows.count());
  await expect(page.locator('[data-testid="effort-price"] [data-testid="cost-tier-dot"]')).toHaveCount(await rows.count());

  // The Benchmark scores view has no Adj. price, so the dot sits beside Output.
  await page.getByTestId("view-benchmarks").click();
  await expect(page.getByTestId("effort-price")).toHaveCount(0);
  await expect(priciest.getByTestId("cost-tier-dot")).toHaveAttribute("data-tier", "very-high");
  await expect(priciest.getByTestId("cost-tier-dot")).toHaveCount(1);
});

test("the provider column and filter follow the model id", async ({ page }) => {
  await page.goto("/models");

  const claude = page.locator(`[data-testid="model-row"][data-model-id="${ANTHROPIC_MODEL.id}"]`);
  await expect(claude).toContainText("Anthropic");

  await page.getByLabel("Filter by provider").selectOption("Anthropic");
  const rows = page.getByTestId("model-row");
  const n = await rows.count();
  expect(n).toBeGreaterThan(0);
  for (let i = 0; i < n; i += 1) await expect(rows.nth(i)).toContainText("Anthropic");
});

test("the ratings view fits a 1280px viewport without horizontal scroll", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/models");

  const overflow = await page
    .getByTestId("model-catalog")
    .locator("table")
    .evaluate((t) => {
      const wrap = t.parentElement!;
      return wrap.scrollWidth - wrap.clientWidth;
    });
  expect(overflow).toBe(0);
});

test("sorting a category orders by letter, then AA Index", async ({ page }) => {
  await page.goto("/models");
  await page.getByRole("button", { name: /^Sort by Knowledge/ }).click();

  // Column order: chevron, model, provider, juris, input, output, Adj. price,
  // AA index, effort, value, then the seven categories — knowledge is the sixth category.
  const KNOWLEDGE_TD = 10 + 5;
  const rows = page.getByTestId("model-row");
  const count = await rows.count();
  const seen: { rating: string; aa: number | null }[] = [];
  const parse = (t: string) => (t.trim() === "—" ? null : Number.parseFloat(t.replace("≈", "")));
  for (let i = 0; i < count; i += 1) {
    const r = rows.nth(i);
    const cell = r.locator("td").nth(KNOWLEDGE_TD);
    const rating = (await cell.getByTestId("rating-cell").innerText()).trim();
    const aa = parse(await r.getByTestId("aa-index").innerText());
    seen.push({ rating, aa });
  }
  const order = "SABCD";
  for (let i = 1; i < seen.length; i += 1) {
    const prev = seen[i - 1];
    const cur = seen[i];
    expect(order.indexOf(cur.rating)).toBeGreaterThanOrEqual(order.indexOf(prev.rating));
    if (cur.rating !== prev.rating) continue;
    // Same letter: AA Index is non-increasing; rows without one sort last.
    if (prev.aa !== null && cur.aa !== null) {
      expect(cur.aa).toBeLessThanOrEqual(prev.aa);
    } else {
      expect(prev.aa === null && cur.aa !== null).toBe(false);
    }
  }
});

test("one Score chart per cost tier in either grouping, every measured model plotted with the table's figure", async ({ page }) => {
  await page.goto("/models");
  const panel = page.getByTestId("score-charts");
  await expect(panel).toBeVisible(); // open by default: the charts are the explanation

  const fit = fitScoreModel(
    scored.map((m) => ({
      price: effectivePrice(m),
      index: aaIndexFor(m),
      releaseDate: benchmarks.models[m.id]?.release_date ?? null,
    })),
  );
  expect(fit).not.toBeNull();
  const tiers = [...new Set(scored.filter((m) => aaIndexFor(m) !== null).map((m) => tierOf(m)))];
  await expect(panel.getByTestId("score-chart")).toHaveCount(tiers.length);
  const charted = () =>
    panel.getByTestId("score-chart").evaluateAll((els) => els.map((e) => e.getAttribute("data-tier")));

  // Grouped by quality (the default), the charts stay one per cost tier and say why.
  await expect(page.getByTestId("group-by-quality")).toHaveAttribute("aria-pressed", "true");
  await expect(panel.getByTestId("score-charts-grouping-note")).toContainText(
    "these charts stay one per cost tier",
  );
  const byQuality = await charted();
  expect([...byQuality].sort()).toEqual([...tiers].sort());

  for (const tier of tiers) {
    const chart = panel.locator(`[data-testid="score-chart"][data-tier="${tier}"]`);
    const inTier = scored.filter((m) => tierOf(m) === tier && aaIndexFor(m) !== null);
    await expect(chart.getByTestId("score-chart-point")).toHaveCount(inTier.length);
    for (const m of inTier) {
      const expected = formatScore(
        scoreFor(fit, effectivePrice(m), aaIndexFor(m)),
      );
      await expect(
        chart.locator(`[data-testid="score-chart-point"][data-model-id="${m.id}"]`),
      ).toHaveAttribute("aria-label", new RegExp(`Score ${expected}`));
    }
  }

  // Grouped by cost tier: the same charts, and the note steps aside.
  await page.getByTestId("group-by-tier").click();
  await expect(panel.getByTestId("score-charts-grouping-note")).toHaveCount(0);
  await expect(panel.getByTestId("score-chart")).toHaveCount(tiers.length);
  expect(await charted()).toEqual(byQuality);

  // The footnote carries the live fit, not typed figures.
  await expect(panel).toContainText(`One continuous Huber-robust, vintage-controlled fit over all ${fit!.n} AA-measured models`);
  await expect(panel.getByTestId("score-chart-band")).toHaveCount(tiers.length);
  await expect(panel).toContainText(`β = ${fit!.slope.toFixed(1)}`);
});

test("hovering a chart dot shows its model, Score, AA Index and prices; the line shows its equation", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");
  const fit = fitScoreModel(
    scored.map((m) => ({
      price: effectivePrice(m),
      index: aaIndexFor(m),
      releaseDate: benchmarks.models[m.id]?.release_date ?? null,
    })),
  )!;
  // The charts draw once they have measured their width (after hydration).
  const charted = scored.filter((m) => aaIndexFor(m) !== null).length;
  await expect(page.getByTestId("score-chart-point")).toHaveCount(charted);
  // A dot's label is its model's name alone: the Score lives on the hover card.
  const labels = page.getByTestId("score-chart-label");
  expect(await labels.count()).toBeGreaterThan(0);
  for (const { id, text } of await labels.evaluateAll((els) =>
    els.map((el) => ({ id: el.getAttribute("data-model-id")!, text: el.textContent ?? "" })),
  )) {
    expect(text).toBe(scored.find((x) => x.id === id)!.name);
  }
  // A dot no other dot overlaps, so the pointer lands on it and nothing else.
  const centres = await page.getByTestId("score-chart-point").evaluateAll((els) =>
    els.map((el) => {
      const r = el.getBoundingClientRect();
      return { id: el.getAttribute("data-model-id")!, x: r.x + r.width / 2, y: r.y + r.height / 2 };
    }),
  );
  const clearId = centres.find((c) =>
    centres.every((o) => o === c || Math.hypot(o.x - c.x, o.y - c.y) > 28),
  )!.id;
  const m = scored.find((x) => x.id === clearId)!;
  const price = effectivePrice(m);
  const sc = scoreFor(fit, price, aaIndexFor(m));

  const dot = page.locator(`[data-testid="score-chart-point"][data-model-id="${m.id}"]`);
  await dot.scrollIntoViewIfNeeded();
  await dot.hover({ force: true });
  const card = page.getByTestId("chart-card");
  await expect(card).toBeVisible();
  await expect(card).toContainText(m.name);
  await expect(card.getByTestId("point-card-score")).toHaveText(formatScore(sc));
  await expect(card).toContainText(`$${m.input_price_per_1m.toFixed(2)} per 1M tokens`);
  await expect(card).toContainText(`$${m.output_price_per_1m.toFixed(2)} per 1M tokens`);
  // It sits inside the viewport, whatever the dot's position.
  const box = (await card.boundingBox())!;
  const vw = await page.evaluate(() => document.documentElement.clientWidth);
  expect(box.x).toBeGreaterThanOrEqual(0);
  expect(box.x + box.width).toBeLessThanOrEqual(vw);

  // Leaving the dot closes the card.
  await page.mouse.move(2, 2);
  await expect(card).toHaveCount(0);

  // The line: its equation, with the market's continuous intercept and slope.
  const tier = tierOf(m);
  const line = page.locator(`[data-testid="score-chart"][data-tier="${tier}"] [data-testid="score-chart-line"]`);
  // A point ON the line, away from every dot (dots sit above the line's
  // hover target, so the pointer must be clear of them).
  const onLine = await line.evaluate((node) => {
    const el = node as unknown as SVGLineElement;
    const svg = el.ownerSVGElement!.getBoundingClientRect();
    const [x1, y1, x2, y2] = ["x1", "y1", "x2", "y2"].map((a) => Number(el.getAttribute(a)));
    const dots = [...el.ownerSVGElement!.querySelectorAll('[data-testid="score-chart-point"]')].map(
      (d) => {
        const r = d.getBoundingClientRect();
        return { x: r.x + r.width / 2, y: r.y + r.height / 2 };
      },
    );
    for (let f = 0.1; f <= 0.9; f += 0.05) {
      const x = svg.x + x1 + (x2 - x1) * f;
      const y = svg.y + y1 + (y2 - y1) * f;
      if (dots.every((d) => Math.hypot(d.x - x, d.y - y) > 20)) return { x, y };
    }
    return null;
  });
  expect(onLine).not.toBeNull();
  await page.mouse.move(onLine!.x, onLine!.y);
  await expect(card).toBeVisible();
  const num = (v: number) => (Math.round(v * 10) / 10 < 0 ? "−" : "") + Math.abs(Math.round(v * 10) / 10).toFixed(1);
  await expect(card.getByTestId("line-equation")).toContainText(
    `Expected AA Index = ${num(fit.intercept)} + ${num(fit.slope)} × log`,
  );
  await expect(card.getByTestId("line-readout")).toContainText("expected");
});

test("the Score cell opens a breakdown whose parts add up to the printed Score", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/models");
  const fit = fitScoreModel(
    scored.map((m) => ({
      price: effectivePrice(m),
      index: aaIndexFor(m),
      releaseDate: benchmarks.models[m.id]?.release_date ?? null,
    })),
  )!;
  const parse = (t: string) => Number(t.replace("−", "-").replace("+", "").replace(/[^\d.-]/g, ""));
  for (const m of scored.filter((x) => aaIndexFor(x) !== null)) {
    const row = page.locator(`[data-testid="model-row"][data-model-id="${m.id}"]`);
    const trigger = row.getByTestId("score-trigger");
    await trigger.scrollIntoViewIfNeeded();
    await trigger.hover();
    const card = page.getByTestId("score-card");
    await expect(card).toBeVisible();
    await expect(card).toContainText(m.name);
    const total = card.getByTestId("score-breakdown-total");
    const printed = (await row.getByTestId("value-cell").innerText()).trim();
    await expect(total).toHaveText(printed);
    // The ledger's rows, read back from the card as a person would.
    const index = parse(await card.getByTestId("score-breakdown-index").innerText());
    const expected = Math.abs(
      parse(await card.getByTestId("score-breakdown-expected").innerText()),
    ); // printed "− 48.9": a subtraction, not a sign
    const gap = parse(await card.getByTestId("score-breakdown-gap").innerText());
    expect(Math.round((index - expected) * 10)).toBe(Math.round(gap * 10));
    await expect(card.getByTestId("score-breakdown-sigma")).toHaveText(/^[+−]?\d+\.\d{2}σ$/);
    await expect(card).toContainText("Student-t");
    await expect(card.getByTestId("score-breakdown-formula")).toContainText("50%");
    await expect(card.getByTestId("score-breakdown-formula")).toContainText("beats");
    await expect(card.getByTestId("score-breakdown-formula")).toContainText("expected");
    expect(printed).toBe(
      formatScore(scoreFor(fit, effectivePrice(m), aaIndexFor(m))),
    );
    if (m.id === "claude-opus-5-5") {
      await expect(card.getByTestId("score-breakdown-best-effort")).toContainText("Extra high");
    }
    const market = card.getByTestId("score-breakdown-market");
    await expect(market).toContainText(`$${fit.minPrice.toFixed(2)}–$${fit.maxPrice.toFixed(2)}`);
    await expect(market).toContainText(`$${(10 ** fit.meanLogPrice).toFixed(2)}`);
    const effort = headlineEffortFor(m);
    if (effort) {
      await expect(card.getByTestId("score-breakdown-effort")).toContainText(effortWord(effort));
      await expect(card.getByTestId("score-breakdown-effort")).toContainText("output");
    }
    await page.mouse.move(2, 2);
    await expect(card).toHaveCount(0);
  }
});

test("the Score card opens from the keyboard, and an unmeasured model says why it has none", async ({ page }) => {
  await page.goto("/models");
  const trigger = page
    .locator(`[data-testid="model-row"][data-model-id="${WITH_AA.id}"]`)
    .getByTestId("score-trigger");
  await trigger.focus();
  await page.keyboard.press("Shift+Tab");
  await page.keyboard.press("Tab");
  await expect(trigger).toBeFocused();
  await expect(page.getByTestId("score-card")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("score-card")).toHaveCount(0);

  if (WITHOUT_ANY) {
    const cell = page
      .locator(`[data-testid="model-row"][data-model-id="${WITHOUT_ANY.id}"]`)
      .getByTestId("value-cell");
    await cell.getByRole("button").hover();
    await expect(page.getByRole("tooltip")).toContainText(`No Score for ${WITHOUT_ANY.name}`);
  }
});

test("the page never scrolls sideways, from a phone to a desktop", async ({ page }) => {
  for (const width of [360, 390, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/models");
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    );
    expect(overflow, `page overflow at ${width}px`).toBe(0);
  }
});

test("Effort column separates effort from AA Index, shows EffortCard on hover, and sorts cleanly", async ({ page }) => {
  await page.goto("/models");
  const withEffort = catalog.models.find(
    (m) => (benchmarks.models[m.id] as { aa_effort?: string | null } | undefined)?.aa_effort === "xhigh",
  );
  const without = catalog.models.find(
    (m) =>
      benchmarks.models[m.id] &&
      !(benchmarks.models[m.id] as { aa_effort?: string | null }).aa_effort &&
      !estimateFor(m.id)?.effort,
  );
  expect(withEffort, "a model AA headlines at xhigh").toBeTruthy();
  const row = page.locator(`[data-testid="model-row"][data-model-id="${withEffort!.id}"]`);
  await expect(row.getByTestId("aa-index").locator('[data-testid="aa-index-effort"]')).toHaveCount(0);
  await expect(row.getByTestId("effort-cell")).toHaveAttribute("data-effort", "xhigh");
  await expect(row.getByTestId("effort-cell")).toHaveText("Extra high");
  await row.getByTestId("effort-trigger").hover();
  const card = page.getByTestId("effort-card");
  await expect(card).toContainText("Headline effort");
  await expect(card).toContainText("At each effort");

  if (catalog.models.some((m) => m.id === "gemini-4-neon")) {
    const neon = page.locator('[data-testid="model-row"][data-model-id="gemini-4-neon"]');
    await expect(neon.getByTestId("effort-cell")).toHaveAttribute("data-effort", "xhigh");
    await expect(neon.getByTestId("effort-cell")).toHaveText("Extra high");
  }
  if (without) {
    const plain = page.locator(`[data-testid="model-row"][data-model-id="${without.id}"]`);
    await expect(plain.getByTestId("effort-cell")).toHaveAttribute("data-effort", "");
    await expect(plain.getByTestId("effort-cell")).toHaveText("—");
  }

  await page.getByRole("button", { name: "Effort", exact: true }).click();
  const rank: Record<string, number> = { max: 6, xhigh: 5, high: 4, medium: 3, low: 2, minimal: 1 };
  const efforts = await page
    .getByTestId("model-row")
    .evaluateAll((els) =>
      els.map((el) => el.querySelector('[data-testid="effort-cell"]')?.getAttribute("data-effort") ?? ""),
    );
  let sawEmpty = false;
  let prev = 99;
  for (const eff of efforts) {
    if (!eff) {
      sawEmpty = true;
      continue;
    }
    expect(sawEmpty, "empty effort rows stay last").toBe(false);
    const cur = rank[eff] ?? 0;
    expect(cur).toBeLessThanOrEqual(prev);
    prev = cur;
  }
});

test("the series rule matches the recommender's (src/roadmodel/series.py)", () => {
  expect(isNewer("claude-fable-5.1", "claude-fable-5.2")).toBe(true);
  expect(isNewer("opus-4.8", "claude-opus-5-5")).toBe(true);
  expect(isNewer("gpt-5.6-terra", "gpt-6.1-terra")).toBe(true);
  expect(isNewer("claude-fable-5.2", "claude-fable-5.1")).toBe(false);
  expect(isNewer("gpt-6-sol", "gpt-6-luna")).toBe(false);
  expect(isNewer("gpt-5.5", "gpt-5.6-mini")).toBe(false);
  expect(isNewer("gpt-oss-20b", "gpt-oss-120b")).toBe(false);
});

test("a later version AA has not measured shows its earlier version's index, marked as an estimate", async ({ page }) => {
  const heir = scored.find((m) => aaIndexFor(m) === null && !estimateFor(m.id) && shownIndexFor(m) !== null);
  test.skip(!heir, "every unmeasured later version in today's catalog carries an estimate");
  const source = inheritedSource(heir!.id)!;
  const sourceName = RAW_MODELS.find((m) => m.id === source)?.name ?? benchmarks.models[source].aa_name;
  await page.goto("/models");
  const row = page.locator(`[data-testid="model-row"][data-model-id="${heir!.id}"]`);
  await expect(row.getByTestId("aa-index")).toHaveText(`≈${shownIndexFor(heir!)}`);
  await expect(row.getByTestId("aa-index-estimate")).toHaveAttribute("title", `Estimated: ${sourceName}'s AA Index, until Artificial Analysis measures ${heir!.name}`);
  // An inherited index carries a Score too, marked ≈ as well.
  await expect(row.getByTestId("value-cell")).not.toHaveAttribute("data-value", "");
  await expect(row.getByTestId("score-estimate")).toHaveText("≈");
  await row.getByTestId("aa-index-trigger").hover();
  await expect(page.getByTestId("aa-index-card")).toContainText(`An estimate: ${sourceName}'s index`);
});

test("a model AA has not measured shows roadmodel's estimate, marked ≈, with a Score and a quality band", async ({ page }) => {
  const est = scored.find((m) => {
    if (aaIndexFor(m) !== null) return false;
    const e = estimateFor(m.id);
    return (
      e !== null &&
      e.anchors.length > 0 &&
      e.via.length === 0 &&
      e.method !== "predecessor" &&
      e.method !== "prior"
    );
  });
  test.skip(!est, "no unmeasured catalog model has an anchor estimate today");
  const e = estimateFor(est!.id)!;
  await page.goto("/models");
  const row = page.locator(`[data-testid="model-row"][data-model-id="${est!.id}"]`);
  await expect(row.getByTestId("aa-index")).toHaveText(`≈${e.index}`);
  if (e.effort) {
    await expect(row.getByTestId("effort-cell")).toHaveText(effortWord(e.effort));
    await expect(row.getByTestId("effort-cell")).toHaveAttribute("data-effort", e.effort);
  }
  const mark = row.getByTestId("aa-index-estimate");
  await expect(mark).toHaveAttribute("data-source", "estimated");
  await expect(mark).toHaveAttribute(
    "title",
    `Estimated by roadmodel from ${est!.name}'s launch benchmarks (±${e.band}), until Artificial Analysis measures it`,
  );
  // A Score, read from the estimate against AA's price line, marked ≈ as well.
  await expect(row.getByTestId("value-cell")).not.toHaveAttribute("data-value", "");
  await expect(row.getByTestId("score-estimate")).toHaveText("≈");
  await row.getByTestId("aa-index-trigger").hover();
  const card = page.getByTestId("aa-index-card");
  await expect(card).toContainText("roadmodel's estimate, within about");
  const anchor = e.anchors[0];
  const anchorName = RAW_MODELS.find((m) => m.id === anchor)?.name ?? benchmarks.models[anchor].aa_name;
  await expect(card).toContainText(anchorName);
  // Grouped by quality (the default), it sits in its estimate's band, not "Not measured".
  const band = String(Math.floor(e.index / 10) * 10);
  const header = row.locator(
    `xpath=preceding-sibling::tr[@data-testid="quality-group"][1]`,
  );
  await expect(header).toHaveAttribute("data-band", band);
});

test("every catalog model has an AA Index, Score, quality band, and differentiated rating letters from day one", async ({ page }) => {
  await page.goto("/models");
  await expect(page.locator('[data-testid="quality-group"][data-band="none"]')).toHaveCount(0);
  const rows = await page.getByTestId("model-row").evaluateAll((els) =>
    els.map((el) => ({
      id: el.getAttribute("data-model-id"),
      aaText: el.querySelector('[data-testid="aa-index"]')?.textContent?.trim() ?? "",
      scoreValue: el.querySelector('[data-testid="value-cell"]')?.getAttribute("data-value") ?? "",
      scoreText: el.querySelector('[data-testid="value-cell"]')?.textContent?.trim() ?? "",
      ratings: Array.from(el.querySelectorAll('[data-testid="rating-cell"]')).map((r) => r.textContent?.trim() ?? ""),
    })),
  );
  expect(rows).toHaveLength(MODEL_COUNT);
  for (const r of rows) {
    expect(r.aaText, `${r.id} aa-index`).not.toBe("—");
    expect(r.aaText, `${r.id} aa-index`).not.toBe("");
    expect(r.scoreValue, `${r.id} value-cell data-value`).not.toBe("");
    expect(r.scoreText, `${r.id} value-cell text`).not.toBe("—");
    expect(r.ratings.join(""), `${r.id} ratings`).not.toBe("BBBBBBB");
  }
});


test("table HoverCards stay open when moving into the popup and close upon leaving it", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/models");

  const firstScored = scored.find((m) => aaIndexFor(m) !== null)!;
  const row = page.locator(`[data-testid="model-row"][data-model-id="${firstScored.id}"]`);
  const scoreTrigger = row.getByTestId("score-trigger");
  await scoreTrigger.scrollIntoViewIfNeeded();
  await scoreTrigger.hover();

  const scoreCard = page.getByTestId("score-card");
  await expect(scoreCard).toBeVisible();
  await expect(scoreCard).toContainText(firstScored.name);
  const box = (await scoreCard.boundingBox())!;

  // Sweep into the card's center and lower half (directly over lower table rows).
  await page.mouse.move(box.x + box.width / 2, box.y + box.height * 0.5, { steps: 6 });
  await page.waitForTimeout(250);
  await expect(scoreCard).toBeVisible();
  await expect(scoreCard).toContainText(firstScored.name);
  await page.mouse.move(box.x + box.width / 2, box.y + box.height * 0.85, { steps: 4 });
  await page.waitForTimeout(250);
  await expect(scoreCard).toBeVisible();
  await expect(scoreCard).toContainText(firstScored.name);

  // Clicking inside an open popup (even when the trigger is focused) keeps it open.
  await scoreTrigger.focus();
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await expect(scoreCard).toBeVisible();
  await expect(scoreCard).toContainText(firstScored.name);

  // Moving outside the popup closes it immediately.
  const outX = box.x > 24 ? box.x - 12 : box.x + box.width + 12;
  await page.mouse.move(outX, box.y + box.height / 2);
  await expect(scoreCard).toHaveCount(0);

  // Also verify rating letter HoverCards stay open when moving inside the popup.
  const ratingTrigger = row.getByTestId("rating-trigger").first();
  await ratingTrigger.hover();
  const ratingCard = page.getByTestId("rating-card");
  await expect(ratingCard).toBeVisible();
  await expect(ratingCard).toContainText(firstScored.name);
  const rBox = (await ratingCard.boundingBox())!;
  await page.mouse.move(rBox.x + rBox.width / 2, rBox.y + rBox.height / 2, { steps: 6 });
  await page.waitForTimeout(250);
  await expect(ratingCard).toBeVisible();
  await expect(ratingCard).toContainText(firstScored.name);
  const rOutX = rBox.x > 24 ? rBox.x - 12 : rBox.x + rBox.width + 12;
  await page.mouse.move(rOutX, rBox.y + rBox.height / 2);
  await expect(ratingCard).toHaveCount(0);
});

test("Score HoverCard clamps inside short viewports and scrolls its own body", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 560 });
  await page.goto("/models");

  const firstScored = scored.find((m) => aaIndexFor(m) !== null)!;
  const trigger = page
    .locator(`[data-testid="model-row"][data-model-id="${firstScored.id}"]`)
    .getByTestId("score-trigger");
  await trigger.scrollIntoViewIfNeeded();
  await trigger.hover();

  const card = page.getByTestId("score-card");
  await expect(card).toBeVisible();
  const box = (await card.boundingBox())!;
  expect(box.x).toBeGreaterThanOrEqual(7);
  expect(box.y).toBeGreaterThanOrEqual(7);
  expect(box.x + box.width).toBeLessThanOrEqual(1280 - 7);
  expect(box.y + box.height).toBeLessThanOrEqual(560 - 7);

  const scrollMetrics = await card.evaluate((el) => {
    const cs = getComputedStyle(el);
    return {
      overflowY: cs.overflowY,
      scrollHeight: el.scrollHeight,
      clientHeight: el.clientHeight,
    };
  });
  expect(scrollMetrics.overflowY).toBe("auto");
  expect(scrollMetrics.scrollHeight).toBeGreaterThan(scrollMetrics.clientHeight);
});


test("GlossaryTerm tooltips portal to document.body, stay open on pointer entry, and omit touch close button on desktop", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/models");

  // Table column-header (i) link portals cleanly outside the scroll wrapper.
  const aaInfo = page.getByRole("link", {
    name: "Artificial Analysis Intelligence Index definition",
  });
  await aaInfo.hover();
  const card = page.getByTestId("glossary-card");
  await expect(card).toBeVisible();
  await expect(card).toContainText("View source");
  await expect(card.getByTestId("floating-card-close")).toHaveCount(0);
  expect(await card.evaluate((el) => el.parentElement === document.body)).toBe(true);

  const box = (await card.boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps: 6 });
  await page.waitForTimeout(220);
  await expect(card).toBeVisible();
  const outX = box.x > 24 ? box.x - 12 : box.x + box.width + 12;
  await page.mouse.move(outX, box.y + box.height / 2);
  await expect(card).toHaveCount(0);

  // Jurisdiction cell tooltip inside the scrolled table body also portals to document.body.
  const firstJuris = page
    .getByTestId("model-row")
    .first()
    .locator("td")
    .nth(3)
    .locator('[tabindex="0"]');
  await firstJuris.hover();
  await expect(card).toBeVisible();
  expect(await card.evaluate((el) => el.parentElement === document.body)).toBe(true);
  await page.mouse.move(2, 2);
  await expect(card).toHaveCount(0);
});

test("every column header's (i) card is laid out to scan: a title, a short lead and labelled rows", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/models");
  const card = page.getByTestId("glossary-card");
  const triggers = page.locator("thead th").locator("a, [tabindex='0']").filter({ hasText: "definition" });

  for (const view of ["ratings", "benchmarks"] as const) {
    if (view === "benchmarks") await page.getByTestId("view-benchmarks").click();
    const n = await triggers.count();
    expect(n).toBeGreaterThan(10);
    for (let i = 0; i < n; i++) {
      const name = ((await triggers.nth(i).textContent()) ?? "").replace(/ definition$/, "");
      await triggers.nth(i).hover();
      await expect(card, name).toBeVisible();
      const body = card.getByTestId("info-card-body");
      await expect(body.locator("p").first(), name).toHaveText(name);
      expect(await body.getByTestId("info-section").count(), name).toBeGreaterThan(0);
      // No block of text runs past a few lines, and the card fits the screen.
      const blocks = await body.locator("p, dt, dd").allTextContents();
      for (const b of blocks) expect(b.length, `${name}: ${b}`).toBeLessThanOrEqual(180);
      const fits = await card.evaluate((el) => ({
        x: el.scrollWidth <= el.clientWidth,
        y: el.scrollHeight <= el.clientHeight,
      }));
      expect(fits, name).toEqual({ x: true, y: true });
      await page.mouse.move(2, 2);
      await expect(card).toHaveCount(0);
    }
  }
});

test("a header (i) card draws the marks the column uses", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await page.goto("/models");
  const card = page.getByTestId("glossary-card");

  await page.getByRole("link", { name: "Score (cost-adjusted market percentile) definition" }).hover();
  await expect(card.getByText(`${VALUE_HIGH}%+`, { exact: true })).toBeVisible();
  await expect(card.getByText(`≤${VALUE_LOW}%`, { exact: true })).toBeVisible();
  await page.mouse.move(2, 2);
  await expect(card).toHaveCount(0);

  // Agentic is lettered by rank: one row a letter, S to D.
  await page.getByRole("link", { name: "Agentic definition" }).hover();
  const rule = card.getByTestId("info-section").filter({ hasText: "Letter by rank" });
  await expect(rule.locator("dt")).toHaveText(["S", "A", "B", "C", "D"]);
});
