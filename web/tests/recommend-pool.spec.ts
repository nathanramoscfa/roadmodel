// web/tests/recommend-pool.spec.ts
//
// /recommend draws the cost/quality frontier over the models the viewer can
// run: the catalog access methods their saved plans cover or their enabled
// API providers sell per token, in a jurisdiction they allow (the service's
// accessible_model_ids, mirrored by lib/funding reachableModelIds), less the
// models the recommender sets aside too. Pure tests over the pool and the
// frontier it carries, then the page for a signed-in Claude Max holder.

import { test, expect } from "@playwright/test";

import catalog from "../data/catalog.json";
import { inJurisdictions } from "../lib/catalog-filter";
import { getModelRows } from "../lib/catalog-models";
import { frontierOf } from "../lib/frontier-points";
import { headlinePrice } from "../lib/pick-effort";
import { reachableModelIds } from "../lib/funding";
import { picksData, viewerPool } from "../lib/recommend-picks";
import { fundedSurfacesForSubscription } from "../lib/subscriptions";
import { recordedAnswer } from "./fixtures/answers";
import { resetE2eState, signInViaCallback } from "./fixtures/onboarding-auth";

const ALL = ["us", "eu", "uk", "ca", "au", "jp", "kr", "cn"];
const methods = catalog.access_methods as { id: string; provider: string; billing: string; supports_models: string[] }[];
const offeredOn = (surfaces: readonly string[]) =>
  new Set(methods.filter((m) => surfaces.includes(m.id)).flatMap((m) => m.supports_models));

test("no saved plan and no API provider: no pool, as the service applies no filter", () => {
  expect(reachableModelIds([], [], ALL)).toBeNull();
});

test("a plan reaches exactly the models its surfaces offer", () => {
  const reach = reachableModelIds(["claude-max"], [], ALL)!;
  const offered = offeredOn(fundedSurfacesForSubscription("claude-max"));
  expect(reach.size).toBeGreaterThan(0);
  expect([...reach].sort()).toEqual(getModelRows().map((m) => m.id).filter((id) => offered.has(id)).sort());
  for (const id of offeredOn(["openai-api"])) expect(reach.has(id), `${id} is OpenAI's`).toBe(false);
});

test("an enabled API provider reaches its pay-per-token methods' models", () => {
  const reach = reachableModelIds([], ["openai"], ALL)!;
  const offered = new Set(
    methods
      .filter((m) => m.provider === "openai" && ["per-token", "subscription-or-key"].includes(m.billing))
      .flatMap((m) => m.supports_models),
  );
  expect(reach.size).toBeGreaterThan(0);
  for (const id of reach) expect(offered.has(id)).toBe(true);
});

test("a jurisdiction the viewer leaves out takes its models out of reach", () => {
  const juris = new Map(catalog.models.map((m) => [m.id, m.jurisdiction]));
  const withCn = reachableModelIds(["cursor-ultra"], [], ALL)!;
  const withoutCn = reachableModelIds(["cursor-ultra"], [], ALL.filter((j) => j !== "cn"))!;
  expect([...withCn].some((id) => juris.get(id) === "cn")).toBe(true);
  expect([...withoutCn].some((id) => juris.get(id) === "cn")).toBe(false);
});

test("the pool sets aside a superseded model while its successor is in reach, and a benched one", () => {
  const rows = getModelRows();
  const reach = reachableModelIds(["claude-max"], [], ALL)!;
  // Marked here, not looked up: a superseded model leaves the live rows on its
  // retires_on day, so a plan doesn't always have one in reach.
  const [superseded, successor] = rows.filter((m) => reach.has(m.id) && m.aa_index !== null && !m.superseded_by);
  const models = rows.map((m) => (m.id === superseded.id ? { ...m, superseded_by: successor.id } : m));
  const pool = viewerPool(models, reach)!;
  expect(pool.has(superseded.id)).toBe(false);
  expect(pool.has(successor.id)).toBe(true);
  // Its successor benched, the superseded model stands in again.
  const benched = viewerPool(models, reach, [successor.id])!;
  expect(benched.has(successor.id)).toBe(false);
  expect(benched.has(superseded.id)).toBe(true);
});

test("too few measured models for a frontier: no pool", () => {
  const models = getModelRows();
  const one = models.find((m) => m.aa_index !== null)!;
  expect(viewerPool(models, new Set([one.id]))).toBeNull();
});

test("without a pool the page falls back to the catalog in the viewer's jurisdictions alone", () => {
  const allowed = ALL.filter((j) => j !== "cn");
  const models = inJurisdictions(getModelRows(), allowed);
  // No plan and no key, then a key for a maker the viewer left out.
  for (const keys of [[], ["deepseek"]]) {
    const pool = viewerPool(models, reachableModelIds([], keys, allowed));
    expect(pool).toBeNull();
    const data = picksData(models, { pool });
    const { points } = frontierOf(data, null);
    expect(points.length).toBeGreaterThan(1);
    expect(points.filter((p) => p.row.jurisdiction === "cn").map((p) => p.key)).toEqual([]);
    for (const row of Object.values(data.rows)) {
      if (row.value_beaten_by) expect(data.rows[row.value_beaten_by], `${row.id}'s leader`).toBeDefined();
    }
  }
  // Every jurisdiction allowed: the whole catalog, as before.
  expect(inJurisdictions(getModelRows(), ALL)).toEqual(getModelRows());
});

test("the frontier is redrawn over the pool: every mark and every leader is a model the viewer can run", () => {
  const models = getModelRows();
  const pool = viewerPool(models, reachableModelIds(["claude-max", "chatgpt-pro"], [], ALL))!;
  const data = picksData(models, { pool });
  expect(data.pool).toEqual([...pool].sort());
  let onFrontier = 0;
  for (const row of Object.values(data.rows)) {
    if (!pool.has(row.id)) {
      expect(row.value_frontier, `${row.id} is outside the pool`).toBe(false);
      expect(row.value_beaten_by).toBeNull();
      continue;
    }
    if (row.aa_index === null) continue;
    if (row.value_frontier) {
      onFrontier += 1;
      continue;
    }
    const leader = data.rows[row.value_beaten_by!];
    expect(pool.has(leader.id), `${row.id} is beaten by ${leader.id}, a model in the pool`).toBe(true);
    expect(leader.aa_index!).toBeGreaterThanOrEqual(row.aa_index);
    expect(headlinePrice(leader)).toBeLessThanOrEqual(headlinePrice(row));
  }
  expect(onFrontier).toBeGreaterThanOrEqual(2);
});

test.describe("signed in with saved Settings", () => {
  test.describe.configure({ mode: "serial" });

  test.beforeEach(async ({ page }) => {
    await resetE2eState(page);
  });

  // A real /api/recommend answer whose Quality pick runs on Claude Code; its
  // Cost and Balanced picks run on Google and OpenAI surfaces.
  const FIXTURE = recordedAnswer("recommend-response.json");

  test("the chart and the frontier marks are the viewer's own models", async ({ page }) => {
    // The Quality pick is the viewer's highest-scoring model at the effort it
    // scores that, which nothing beats, read from live data: the recorded one
    // leaves the pool the day it is superseded.
    const models = getModelRows();
    const pool = viewerPool(models, reachableModelIds(["claude-max"], [], ALL))!;
    const rows = picksData(models, { pool }).rows;
    // An estimate stands on the frontier less its margin.
    const counted = (r: (typeof rows)[string]) => r.aa_index! - (r.aa_index_margin ?? 0);
    const [top] = [...pool].map((id) => rows[id]).filter((r) => r.aa_index !== null && r.aa_index_effort)
      .sort((a, b) => counted(b) - counted(a));
    const body = JSON.parse(FIXTURE);
    const best = body.recommendations.find((r: { priority: string }) => r.priority === "best");
    best.model = top.name;
    best.settings.effort = top.aa_index_effort;

    await signInViaCallback(page);
    await page.getByLabel(/Claude Ultra.*\$200\/mo/i).check();
    await page.getByRole("button", { name: /Save and continue/i }).click();
    await expect(page).toHaveURL("/");

    await page.route("**/api/recommend", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) }),
    );
    await page.goto("/recommend");
    await page.getByPlaceholder(/Describe the task/i).fill("Refactor a data pipeline into typed modules.");
    await page.getByRole("button", { name: /^Recommend/ }).click();

    const chart = page.getByTestId("picks-chart");
    await expect(page.getByTestId("picks-chart-scope")).toContainText("models you can use");
    await expect(chart).toContainText("Where the picks sit");
    const points = chart.getByTestId("picks-chart-point");
    await expect(points.first()).toBeAttached();
    // Every plotted point is a model Claude Max reaches: the rest of the
    // catalog is no candidate, and is not drawn.
    for (const id of await points.evaluateAll((els) => els.map((e) => e.getAttribute("data-model-id")))) {
      expect(pool.has(id!), `${id} is a model Claude Max reaches`).toBe(true);
    }
    await expect(chart).toContainText("On your frontier");

    // The pick is the top score among the Claude Max models, and
    // its card says so of the viewer's models.
    const quality = page.locator('[data-priority="best"]');
    await expect(quality.getByTestId("pick-frontier")).toHaveText("On your frontier");
    await quality.getByTestId("pick-aa-index").hover();
    await expect(page.getByTestId("frontier-status")).toContainText("Across your models");
  });

  test("before any answer the page draws the viewer's own frontier", async ({ page }) => {
    await signInViaCallback(page);
    await page.getByLabel(/Claude Ultra.*\$200\/mo/i).check();
    await page.getByRole("button", { name: /Save and continue/i }).click();
    await expect(page).toHaveURL("/");
    await page.goto("/recommend");
    const pool = viewerPool(getModelRows(), reachableModelIds(["claude-max"], [], ALL))!;
    const chart = page.getByTestId("picks-chart");
    await expect(chart).toContainText("Your cost/quality frontier");
    await expect(page.getByTestId("picks-chart-scope")).toContainText("models you can use");
    await expect(chart.getByTestId("picks-chart-pick")).toHaveCount(0);
    // No pick, so no selected pick's line and no key for one.
    await expect(chart.getByTestId("picks-chart-path-legend")).toHaveCount(0);
    const ids = await chart
      .getByTestId("picks-chart-point")
      .evaluateAll((els) => els.map((e) => e.getAttribute("data-model-id")));
    expect(ids.length).toBeGreaterThan(1);
    for (const id of ids) expect(pool.has(id!), `${id} is a model Claude Max reaches`).toBe(true);
    await expect(page.getByTestId("recommend-intro")).toContainText("It reads your frontier");
  });

  test("a category specialist off the frontier reads as the top model for its category", async ({ page }) => {
    // A model the frontier over the viewer's own models marks beaten, picked
    // from live data: a fixed name breaks on its retirement day (Fable 5.1
    // left on 2026-12-01, and every Claude model left stands on the Claude
    // Max frontier), so the viewer holds ChatGPT Pro as well.
    const models = getModelRows();
    const pool = viewerPool(models, reachableModelIds(["claude-max", "chatgpt-pro"], [], ALL))!;
    const rows = picksData(models, { pool }).rows;
    const beaten = [...pool].map((id) => rows[id]).find((r) => r.aa_index !== null && !r.value_frontier)!;
    expect(beaten, "a model in the pool off its frontier").toBeTruthy();

    await signInViaCallback(page);
    await page.getByLabel(/Claude Ultra.*\$200\/mo/i).check();
    await page.getByLabel(/ChatGPT Pro.*\$200\/mo/i).check();
    await page.getByRole("button", { name: /Save and continue/i }).click();
    await expect(page).toHaveURL("/");

    // As the multimodal specialist it is the top model for that work.
    const body = JSON.parse(FIXTURE);
    const best = body.recommendations.find((r: { priority: string }) => r.priority === "best");
    Object.assign(best, {
      model: beaten.name,
      platform: beaten.id.startsWith("claude-") ? "Claude Code" : "Codex",
      specialist: true,
      specialist_category: "multimodal",
    });
    await page.route("**/api/recommend", (route) =>
      route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(body) }),
    );
    await page.goto("/recommend");
    await page.getByPlaceholder(/Describe the task/i).fill("Read the chart in this screenshot.");
    await page.getByRole("button", { name: /^Recommend/ }).click();

    const quality = page.locator('[data-priority="best"]');
    await expect(quality.getByTestId("pick-specialist")).toHaveText("Top for multimodal work");
    await expect(quality.getByTestId("pick-beaten")).toHaveCount(0);
  });
});
