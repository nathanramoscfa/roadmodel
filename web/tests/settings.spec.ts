// web/tests/settings.spec.ts
//
// Issue #154 — the /settings page lets a signed-in user edit the same
// preferences as onboarding, AFTER the one-shot onboarding has run. Uses
// the ROADMODEL_E2E_AUTH harness (see web/lib/auth.ts), like onboarding.spec.ts.

import { getModelRows } from "../lib/catalog-models";
import { reachableModelIds } from "../lib/funding";
import { ORIGIN_HEADERS } from "./fixtures/origin";
import { test, expect } from "@playwright/test";

import {
  resetE2eState,
  signInViaCallback,
} from "./fixtures/onboarding-auth";

test.describe.configure({ mode: "serial" });

test.beforeEach(async ({ page }) => {
  await resetE2eState(page);
});

// Onboard first (subscriptions + budget), then settings must pre-fill them.
async function onboardWith(page: import("@playwright/test").Page) {
  await signInViaCallback(page);
  await page.getByLabel(/Claude Ultra.*\$200\/mo/i).check();
  await page.getByLabel(/Cursor Ultra/i).check();
  await page.getByLabel("DeepSeek").check();
  await page.getByRole("radio", { name: /^Quality$/i }).check();
  await page.getByRole("button", { name: /Save and continue/i }).click();
  await expect(page).toHaveURL("/");
}

test("/settings pre-fills the saved preferences", async ({ page }) => {
  await onboardWith(page);
  await page.goto("/settings");
  await expect(
    page.getByRole("heading", { name: /^Settings$/i }),
  ).toBeVisible();
  await expect(page.getByLabel(/Claude Ultra.*\$200\/mo/i)).toBeChecked();
  await expect(page.getByLabel(/Cursor Ultra/i)).toBeChecked();
  await expect(page.getByLabel(/ChatGPT Pro.*\$200\/mo/i)).not.toBeChecked();
  // API-access selection (Phase 4.8) pre-fills too.
  await expect(page.getByLabel("DeepSeek")).toBeChecked();
  await expect(page.getByLabel("OpenAI")).not.toBeChecked();
  await expect(page.getByRole("radio", { name: /^Quality$/i })).toBeChecked();
});

test("/settings save PATCHes the profile and stays on the page", async ({
  page,
}) => {
  await onboardWith(page);
  await page.goto("/settings");

  // Drop one subscription, then save changes.
  await page.getByLabel(/Cursor Ultra/i).uncheck();
  const savePromise = page.waitForResponse(
    (resp) =>
      resp.url().includes("/api/profile") &&
      resp.request().method() === "PATCH",
  );
  await page.getByRole("button", { name: /Save changes/i }).click();
  const profile = await (await savePromise).json();
  expect(profile.subscriptions).toEqual(["claude-max"]);
  // API-access selection survives a settings save untouched (Phase 4.8).
  expect(profile.api_providers).toEqual(["deepseek"]);
  expect(profile.budget_priority).toBe("best");

  // Settings stays put (no redirect) and confirms inline.
  await expect(page).toHaveURL(/\/settings/);
  await expect(page.getByText(/Preferences saved\./i)).toBeVisible();
});

test("pinning a priority as default on /recommend persists and Settings reflects it, without wiping subscriptions", async ({
  page,
}) => {
  // Onboard with a subscription + Balanced so we can prove the default-emphasis
  // change is a true MERGE (it must not reset subscriptions to defaults).
  await signInViaCallback(page);
  await page.getByLabel(/Claude Ultra.*\$200\/mo/i).check();
  await page.getByRole("radio", { name: /^Balanced$/i }).check();
  await page.getByRole("button", { name: /Save and continue/i }).click();
  await expect(page).toHaveURL("/");

  // /recommend now shows all three priority cards per submit. Mock the recommend
  // fan-out at the browser level (so the REAL /api/profile merge below is still
  // exercised), submit, then pin Quality as the default via its card control.
  await page.route("**/api/recommend", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        primary: "balanced",
        recommendations: [
          { priority: "cheap", model: "Claude 4.5 Haiku", platform: "Claude Code", settings: {}, comparison_table: [] },
          { priority: "balanced", model: "GPT-5.4", platform: "Codex", settings: {}, comparison_table: [] },
          { priority: "best", model: "Claude Opus 4.8", platform: "Claude Code", settings: {}, comparison_table: [] },
        ],
      }),
    }),
  );
  await page.goto("/recommend");
  await page.getByPlaceholder(/Describe the task/i).fill("build a SQL agent");
  await page.getByRole("button", { name: /^Recommend/ }).click();
  const qualityCard = page.locator('[data-priority="best"]');
  await expect(qualityCard).toBeVisible();

  // Redesign: select the Quality column, then pin it as default from the
  // selected-pick detail panel (the "Set as default" control moved off the
  // per-card chrome into the detail).
  await qualityCard.click();
  const patchPromise = page.waitForResponse(
    (resp) =>
      resp.url().includes("/api/profile") &&
      resp.request().method() === "PATCH",
  );
  await page.getByRole("button", { name: /Set as default/i }).click();
  const profile = await (await patchPromise).json();
  expect(profile.budget_priority).toBe("best");
  // The merge preserves the subscription chosen at onboarding (issue: a
  // budget-only PATCH used to reset every other field to its default).
  expect(profile.subscriptions).toEqual(["claude-max"]);

  // The Quality card now leads with the Default badge (optimistic highlight).
  await expect(qualityCard.getByText("Default")).toBeVisible();

  // Settings reflects the change — no need to re-pick it there.
  await page.goto("/settings");
  await expect(page.getByRole("radio", { name: /^Quality$/i })).toBeChecked();
  await expect(page.getByLabel(/Claude Ultra.*\$200\/mo/i)).toBeChecked();
});

test("removing Cursor updates the table, frontier, filters and initial HTML together", async ({ page }) => {
  await onboardWith(page);
  const ids = async (testId: string) => page.getByTestId(testId)
    .evaluateAll((nodes) => nodes.map((n) => n.getAttribute("data-model-id")).sort());
  const market = getModelRows();
  const onlyCursor = market.filter((m) => m.id.startsWith("composer-"));
  const rows = page.getByTestId("model-row");
  await expect(page.getByTestId("frontier-chart-point").first()).toBeAttached();
  await expect(page.getByTestId("frontier-chart")).toContainText("Your models, one chart");
  for (const m of onlyCursor) {
    expect(await ids("model-row")).toContain(m.id);
    expect(await ids("frontier-chart-point")).toContain(m.id);
  }

  await page.goto("/settings");
  await page.getByLabel(/Cursor Ultra/i).uncheck();
  await page.getByRole("button", { name: /Save changes/i }).click();
  await expect(page.getByText(/Preferences saved\./i)).toBeVisible();
  await page.goto("/");
  const reach = reachableModelIds(["claude-max"], ["deepseek"], ["us", "eu", "cn"])!;
  const expected = market.filter((m) => reach.has(m.id) && !(m.superseded_by && reach.has(m.superseded_by)));
  const checkCatalog = async () => {
    await expect(rows).toHaveCount(expected.length);
    await expect(page.getByTestId("frontier-chart-point")).toHaveCount(expected.filter((m) => m.aa_index !== null).length);
    expect(await ids("model-row")).toEqual(expected.map((m) => m.id).sort());
    expect(await ids("frontier-chart-point")).toEqual(expected.filter((m) => m.aa_index !== null).map((m) => m.id).sort());
    for (const id of await page.getByTestId("aa-index").evaluateAll((els) => els.map((el) => el.getAttribute("data-beaten-by")))) {
      if (id) expect(reach.has(id)).toBe(true);
    }
  };
  await checkCatalog();
  await expect(page.getByLabel("Filter by provider").locator('option[value="Cursor"]')).toHaveCount(0);
  await page.getByLabel("Filter by provider").selectOption("Anthropic");
  await page.getByTestId("clear-filters").click();
  await checkCatalog();
  const html = await (await page.request.get("/")).text();
  for (const m of onlyCursor) expect(html).not.toContain(m.id);
  await page.getByTestId("view-benchmarks").click();
  await checkCatalog();

  // With one model or none the catalog must never widen to fill the plot.
  const save = async (api_providers: string[], allowed_jurisdictions: string[]) => {
    const res = await page.request.patch("/api/profile", {
      headers: ORIGIN_HEADERS, data: { subscriptions: [], api_providers, allowed_jurisdictions },
    });
    expect(res.ok()).toBe(true);
    await page.goto("/");
  };
  await save(["deepseek"], ["cn"]);
  const api = reachableModelIds([], ["deepseek"], ["cn"])!;
  const apiRows = market.filter((m) => api.has(m.id) && !(m.superseded_by && api.has(m.superseded_by)));
  await expect(rows).toHaveCount(apiRows.length);
  await expect(page.getByTestId("frontier-chart-point")).toHaveCount(apiRows.filter((m) => m.aa_index !== null).length);
  await save(["deepseek"], ["eu"]);
  await expect(page.getByText(/No current models match your saved access/)).toBeVisible();
  await expect(rows).toHaveCount(0);
  await expect(page.getByTestId("frontier-chart-point")).toHaveCount(0);

  // Clearing the last source never silently switches to the full market.
  await save([], ["eu"]);
  await expect(rows).toHaveCount(0);
  await page.getByRole("link", { name: /browse current models/i }).click();
  const eu = market.filter((m) => m.jurisdiction === "eu" && !m.superseded_by);
  await expect(rows).toHaveCount(eu.length);
  expect(await ids("model-row")).toEqual(eu.map((m) => m.id).sort());
});
