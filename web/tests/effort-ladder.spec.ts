// web/tests/effort-ladder.spec.ts
//
// /models shows a model at every effort it offers, one click or hover away
// from its row: the Effort column's card lists each effort's AA Index, token
// draw and Adj. price, and expanding a row (ratings view) adds one row per
// other effort in the table's own columns (lib/effort-ladder.ts). Where
// Artificial Analysis did not run a model at an effort, the AA Index there is
// roadmodel's estimate (lib/effort-index.ts), the scorer's rule: both copies
// give the shared cases in fixtures/effort-index-cases.json
// (tests/test_web_effort_index.py checks the scorer's).

import { test, expect } from "@playwright/test";

import cases from "./fixtures/effort-index-cases.json";
import { gradeBasis } from "../lib/grade-evidence";
import { costTierForPrice, type Category, type ModelRow } from "../lib/catalog-fields";
import { currentModelIds } from "../lib/catalog-filter";
import { getModelRows } from "../lib/catalog-models";
import { estimatedAaIndex, isLadderLevel, round1 } from "../lib/effort-index";
import { effortLadder, formatAdjPrice, formatStepIndex } from "../lib/effort-ladder";
import { headlinePrice, resolveTokenMultipliers } from "../lib/pick-effort";

const MODELS = cases.models as Record<string, Record<string, number>>;

test("the web estimates an unmeasured effort's AA Index as the scorer does", () => {
  for (const c of cases.cases as { model: string; level: string; expected: number | null }[]) {
    const others = Object.entries(MODELS).flatMap(([m, by]) => (m === c.model ? [] : [by]));
    expect(estimatedAaIndex(MODELS[c.model], c.level, others), `${c.model} at ${c.level}`).toBe(c.expected);
  }
  for (const [value, expected] of cases.rounding as [number, number][]) {
    expect(round1(value), `round(${value}, 1)`).toBe(expected);
  }
});

const ROWS = getModelRows();

test("each effort's Adj. price scales the output price by the tokens drawn there", () => {
  for (const row of ROWS) {
    const steps = effortLadder(row);
    const order = ["max", "xhigh", "high", "medium", "low", "minimal"];
    expect(steps.map((s) => order.indexOf(s.level))).toEqual(
      steps.map((s) => order.indexOf(s.level)).sort((a, b) => a - b),
    );
    for (const s of steps) {
      const price = (3 * row.input_price_per_1m + s.tokens * row.output_price_per_1m) / 4;
      expect(s.price, `${row.id} at ${s.level}`).toBeCloseTo(price, 9);
      expect(s.tier).toBe(costTierForPrice(s.price));
      // AA's own figure wherever it ran the model at that effort.
      const own = row.aa_index_by_effort?.[s.level];
      if (own !== undefined) expect(s).toMatchObject({ index: own, indexEstimated: false });
    }
    // The headline step is the row itself: its Adj. price, tier and AA Index.
    const head = steps.find((s) => s.headline);
    if (row.aa_index_effort && head) {
      expect(head.price).toBe(headlinePrice(row));
      expect(head.tier).toBe(row.tier_cost);
      expect(head.index).toBe(row.aa_index_by_effort?.[head.level] ?? row.aa_index);
    }
  }
});

test("an estimate between two measured efforts lies between their figures", () => {
  for (const row of ROWS) {
    const measured = Object.entries(row.aa_index_by_effort ?? {}).filter(([lv]) => isLadderLevel(lv));
    for (const [level, v] of Object.entries(row.aa_index_by_effort_estimated ?? {})) {
      expect(level in (row.aa_index_by_effort ?? {}), `${row.id} at ${level} is measured`).toBe(false);
      expect(level).not.toBe(row.aa_index_effort);
      const rank = (lv: string) => ["low", "medium", "high", "xhigh", "max"].indexOf(lv);
      const below = measured.filter(([lv]) => rank(lv) < rank(level));
      const above = measured.filter(([lv]) => rank(lv) > rank(level));
      if (below.length && above.length) {
        const lo = below.reduce((a, b) => (rank(b[0]) > rank(a[0]) ? b : a))[1];
        const hi = above.reduce((a, b) => (rank(b[0]) < rank(a[0]) ? b : a))[1];
        expect(v).toBeGreaterThanOrEqual(Math.min(lo, hi) - 0.05);
        expect(v).toBeLessThanOrEqual(Math.max(lo, hi) + 0.05);
      }
    }
  }
});

// The model with the most efforts among those /models lists: the row a reader
// would expand to compare them. A superseded model has no row there.
function richest(): ModelRow {
  const listed = currentModelIds(ROWS, null);
  return ROWS.filter((r) => listed.has(r.id)).sort((a, b) => effortLadder(b).length - effortLadder(a).length)[0];
}

test("the Effort card lists every effort with its AA Index, tokens and Adj. price", async ({ page }) => {
  const m = richest();
  const steps = effortLadder(m);
  await page.goto("/models");
  const row = page.locator(`[data-testid="model-row"][data-model-id="${m.id}"]`);
  await row.getByTestId("effort-trigger").hover();
  const card = page.getByTestId("effort-card");
  await expect(card).toContainText("At each effort");
  const lines = card.getByTestId("effort-card-row");
  await expect(lines).toHaveCount(steps.length);
  for (const [i, s] of steps.entries()) {
    const line = lines.nth(i);
    await expect(line).toHaveAttribute("data-level", s.level);
    await expect(line.getByTestId("effort-card-price")).toHaveText(formatAdjPrice(s.price));
    await expect(line.getByTestId("effort-card-tier")).toHaveAttribute("data-tier", s.tier);
    await expect(line.getByTestId("effort-card-index")).toHaveText(formatStepIndex(s, m));
  }
  // The headline line carries the Adj. price the row shows.
  const head = steps.findIndex((s) => s.headline);
  await expect(lines.nth(head).getByTestId("effort-card-price")).toHaveText(
    (await row.getByTestId("effort-price").textContent()) ?? "",
  );
});

test("expanding a row adds one row per other effort, in the table's columns", async ({ page }) => {
  const m = richest();
  const others = effortLadder(m).filter((s) => !s.headline);
  expect(others.length, `${m.name} offers more than its headline effort`).toBeGreaterThan(0);
  await page.goto("/models");
  const models = page.getByTestId("model-row");
  const count = await models.count();
  await expect(page.getByTestId("effort-row")).toHaveCount(0);

  const row = page.locator(`[data-testid="model-row"][data-model-id="${m.id}"]`);
  await row.getByRole("button", { name: `Show details for ${m.name}` }).click();
  const efforts = page.locator(`[data-testid="effort-row"][data-model-id="${m.id}"]`);
  await expect(efforts).toHaveCount(others.length);
  // A model's efforts are rows under it, not models: the model count stands.
  await expect(models).toHaveCount(count);
  for (const [i, s] of others.entries()) {
    const r = efforts.nth(i);
    await expect(r).toHaveAttribute("data-level", s.level);
    await expect(r.getByTestId("effort-row-price")).toHaveText(formatAdjPrice(s.price));
    await expect(r.getByTestId("effort-row-tier")).toHaveAttribute("data-tier", s.tier);
    await expect(r.getByTestId("effort-row-index")).toHaveText(formatStepIndex(s, m));
    await expect(r.getByTestId("effort-row-index")).toHaveAttribute("data-estimated", s.indexEstimated ? "1" : "0");
    // The letters it earns there, filled where AA's run there carries them.
    const letters = m.tiers_by_effort?.[s.level] ?? {};
    await expect(r.getByTestId("effort-row-letter")).toHaveCount(Object.keys(letters).length);
    for (const [cat, rating] of Object.entries(letters)) {
      const badge = r.locator(`[data-testid="effort-row-letter"][data-category="${cat}"]`);
      await expect(badge).toHaveText(rating);
      await expect(badge).toHaveAttribute("data-basis", gradeBasis(m, cat as Category, s.level));
    }
    // Every row lines up with the table's columns.
    expect(await r.locator("td").count()).toBe(await row.locator("td").count());
  }
  // The effort rows come before the detail panel, right under the model.
  const order = await page
    .locator('[data-testid="model-row"], [data-testid="effort-row"], [data-testid="model-detail"]')
    .evaluateAll((els) => els.map((e) => `${e.getAttribute("data-testid")}:${e.getAttribute("data-model-id") ?? ""}`));
  const at = order.indexOf(`model-row:${m.id}`);
  expect(order.slice(at, at + others.length + 2)).toEqual([
    `model-row:${m.id}`,
    ...others.map(() => `effort-row:${m.id}`),
    "model-detail:",
  ]);

  // Collapsing hides them; the Benchmark scores view has no Adj. price, so
  // its expanded row is the detail panel alone.
  await row.getByRole("button", { name: `Hide details for ${m.name}` }).click();
  await expect(page.getByTestId("effort-row")).toHaveCount(0);
  await page.getByTestId("view-benchmarks").click();
  await row.getByRole("button", { name: `Show details for ${m.name}` }).click();
  await expect(page.getByTestId("model-detail")).toHaveCount(1);
  await expect(page.getByTestId("effort-row")).toHaveCount(0);
});


test("hovering Adj. price opens a formatted breakdown card on main and expanded effort rows", async ({ page }) => {
  const m = richest();
  const others = effortLadder(m).filter((s) => !s.headline);
  await page.goto("/models");
  const row = page.locator(`[data-testid="model-row"][data-model-id="${m.id}"]`);
  // Main row Adj. price has no native title tooltip and opens a rich HoverCard.
  await expect(row.getByTestId("effort-price")).not.toHaveAttribute("title");
  await row.getByTestId("effort-price-trigger").hover();
  const card = page.getByTestId("effort-price-card");
  await expect(card).toBeVisible();
  await expect(card.getByTestId("adj-price-card-body")).toContainText(m.name);
  await expect(card.getByTestId("adj-price-card-total")).toContainText(`$${headlinePrice(m).toFixed(2)}`);
  await expect(card.getByTestId("adj-price-formula")).toContainText("÷ 4 =");
  await expect(card.getByTestId("adj-price-list-blended")).toBeVisible();
  await expect(card.getByTestId("adj-price-tier-note")).toContainText("cost tier");
  await page.mouse.move(2, 2);
  await expect(card).toHaveCount(0);

  // Expanded sub-effort Adj. price opens the same rich card for that level.
  await row.getByRole("button", { name: `Show details for ${m.name}` }).click();
  const firstSub = page.locator(`[data-testid="effort-row"][data-model-id="${m.id}"]`).first();
  await expect(firstSub.getByTestId("effort-row-price")).not.toHaveAttribute("title");
  await firstSub.getByTestId("effort-row-price-trigger").hover();
  const subCard = page.getByTestId("effort-row-price-card");
  await expect(subCard).toBeVisible();
  await expect(subCard.getByTestId("adj-price-card-total")).toContainText(`$${others[0].price.toFixed(2)}`);
});

test("Effort card never shows phantom levels absent from a model's dial", () => {
  const inherited = resolveTokenMultipliers("example-2", {
    models: { "example-1": { levels: { low: { multiplier: 0.9 }, xhigh: { multiplier: 9 } } } },
    settable: { "example-2": ["low", "high"] },
    derived: { "example-2": { high: 1 } },
  });
  expect(inherited).toEqual({ low: 0.9, high: 1 });
  const helium = ROWS.find((r) => r.id === "gemini-helium");
  if (helium) {
    expect(effortLadder(helium).map((s) => s.level)).not.toContain("max");
  }
  const mistral = ROWS.find((r) => r.id === "mistral-large-4");
  if (mistral) {
    expect(effortLadder(mistral).map((s) => s.level)).toEqual(["high"]);
  }
});

test("token calculations match the stored factors, including calibrated and pooled averages", () => {
  for (const m of ROWS) {
    const e = m.token_evidence!;
    for (const [level, sample] of Object.entries(e.levels)) {
      const group = sample.pooled ?? [level];
      const avg = group.reduce((sum, l) => sum + e.levels[l].mean, 0) / group.length;
      const calculated = avg * (e.calibration?.factor ?? 1) / e.reference;
      // The snapshot rounds task means to 0.1, the lane factor and multiplier to 0.001.
      const tolerance = (0.05 + (e.calibration ? avg * 0.0005 : 0)) / e.reference + 0.0005;
      expect(Math.abs(calculated - m.token_multiplier_by_effort![level]), `${m.id} ${level}`).toBeLessThanOrEqual(tolerance);
    }
  }
});

test("Effort and Adj. price disclose the same inputs and exact pricing multiplier", async ({ page }) => {
  await page.goto("/");
  const rows = ROWS.filter((m) => !m.superseded_by);
  const candidates = [
    rows.find((r) => r.id === "gpt-6.3-astra") ?? rows.find((r) => r.aa_index_effort && !r.token_evidence?.calibration),
    rows.find((r) => r.token_evidence?.calibration && Object.values(r.token_evidence.levels).some((s) => s.pooled)),
    rows.find((r) => r.aa_index_effort && r.token_evidence?.derived.includes(r.aa_index_effort)),
    ...rows.filter((r) => !r.aa_index_effort),
  ];
  for (const m of candidates) {
    if (!m) continue;
    const row = page.locator(`[data-testid="model-row"][data-model-id="${m.id}"]`);
    await row.getByTestId("effort-trigger").hover();
    const card = page.getByTestId("effort-card");
    await expect(card).toBeVisible();
    await expect(card).not.toContainText("Default setting by surface");
    const e = m.token_evidence!;
    if (!m.aa_index_effort) {
      await expect(row.getByTestId("effort-cell")).toHaveText("Default");
      await expect(card).toContainText("standard output weight of 1");
      await expect(card.getByTestId("token-calculation")).toHaveCount(0);
    }
    for (const step of effortLadder(m)) {
      const line = card.locator(`[data-testid="token-calculation"][data-level="${step.level}"]`);
      const sample = e.levels[step.level];
      await expect(line).toContainText(`${step.tokens}×`);
      if (!sample) {
        await expect(line).toContainText("estimate");
        continue;
      }
      await expect(line).toContainText(`${sample.runs} runs`);
      await expect(line).toContainText(String(sample.mean));
      await expect(line).toContainText(`÷ ${e.reference}`);
      if (sample.pooled) await expect(line).toContainText(" + ");
      if (e.calibration) await expect(line).toContainText(`× ${e.calibration.factor}`);
    }
    const formula = await card.getByTestId("adj-price-formula").textContent();
    await page.mouse.move(2, 2);
    await expect(card).toHaveCount(0);
    await row.getByTestId("effort-price-trigger").hover();
    const price = page.getByTestId("effort-price-card");
    await expect(price.getByTestId("adj-price-formula")).toHaveText(formula!);
    if (m.aa_index_effort) {
      const factor = m.token_multiplier_by_effort![m.aa_index_effort];
      await expect(price.getByTestId("token-calculation")).toContainText(`${factor}×`);
      expect(formula).toContain(`+ ${factor} ×`);
    }
    expect(formula).toContain(`= $${headlinePrice(m).toFixed(2)}`);
    await page.mouse.move(2, 2);
    await expect(price).toHaveCount(0);
  }
});
