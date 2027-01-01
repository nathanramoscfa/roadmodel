import { ORIGIN_HEADERS } from "./fixtures/origin";
// web/tests/onboarding.spec.ts
//
// Phase 4 Step 2 — profile onboarding flow. Uses the ROADMODEL_E2E_AUTH
// test harness (see web/lib/auth.ts) because CI runs against placeholder
// Supabase credentials and cannot drive a live magic-link round-trip.

import { test, expect } from "@playwright/test";

import { modelNamesInJurisdiction, modelsInJurisdiction } from "../lib/catalog-models";

import {
  resetE2eState,
  signInViaCallback,
} from "./fixtures/onboarding-auth";

// The cn-jurisdiction model the mock picks, from the very function the mock
// calls. A literal ("Kimi K2.5") outlived the model, and a copy of the rule
// that read the raw catalog kept DeepSeek-V4-Pro past its 2026-11-01
// retires_on, which the app's live list drops: both stranded these tests.
const CN_PICK = modelNamesInJurisdiction("cn")[0] ?? "Kimi K3";

test.describe.configure({ mode: "serial" });

test.beforeEach(async ({ page }) => {
  await resetE2eState(page);
});

test("first-time signed-in user lands on /onboarding", async ({ page }) => {
  await signInViaCallback(page);
  await expect(page).toHaveURL(/\/onboarding/);
  await expect(
    page.getByRole("heading", { name: /Tell us about your setup/i }),
  ).toBeVisible();
});

test("save-and-continue persists prefs and surfaces budget priority", async ({
  page,
}) => {
  await signInViaCallback(page);
  await page.getByLabel(/Claude Ultra.*\$200\/mo/i).check();
  await page.getByLabel(/Cursor Ultra/i).check();
  await page.getByRole("radio", { name: /^Quality$/i }).check();

  const savePromise = page.waitForResponse(
    (resp) =>
      resp.url().includes("/api/profile") &&
      resp.request().method() === "PATCH",
  );
  await page.getByRole("button", { name: /Save and continue/i }).click();
  const saveResponse = await savePromise;
  const profile = await saveResponse.json();
  expect(profile.subscriptions).toEqual(["claude-max", "cursor-ultra"]);
  expect(profile.budget_priority).toBe("best");
  expect(profile.onboarded_at).toBeTruthy();
  await expect(page).toHaveURL("/");

  // /recommend now shows all three priority cards per submit, with the saved
  // emphasis (Quality = "best") highlighted. Mock the fan-out at the browser
  // level (the real route's 3 parallel upstream calls are verified in prod, and
  // the in-process E2E self-fetch is too slow to run 3× under CI). The mock
  // mirrors what the real edge emits: a per-card "Budget priority: X" rationale
  // and primary = the user's saved priority.
  await page.route("**/api/recommend", (route) =>
    route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        primary: "best",
        recommendations: [
          { priority: "cheap", model: "Claude 4.5 Haiku", platform: "Claude Code", settings: { rationale: "Budget priority: cheap." }, comparison_table: [] },
          { priority: "balanced", model: "GPT-5.4", platform: "Codex", settings: { rationale: "Budget priority: balanced." }, comparison_table: [] },
          { priority: "best", model: "Claude Opus 4.8", platform: "Claude Code", settings: { rationale: "Chosen for deep reasoning. Budget priority: best." }, comparison_table: [] },
        ],
      }),
    }),
  );
  await page.goto("/recommend");
  await page
    .getByPlaceholder(/Describe the task/i)
    .fill("profile onboarding smoke");
  await page.getByRole("button", { name: /^Recommend/ }).click();
  // The real route self-fetches the mock recommender once per priority, which
  // can take well past the default 5s locally: wait for the result itself.
  await expect(page.getByTestId("recommend-result")).toBeVisible({ timeout: 30_000 });
  // The saved emphasis (best) is the highlighted/default card; scope to it.
  const qualityCard = page.locator('[data-priority="best"]');
  await expect(qualityCard.getByText("Default")).toBeVisible();
  // The model name is a matrix column header (was a card heading pre-redesign).
  await expect(qualityCard.getByText(/Claude Opus 4\.8/i)).toBeVisible();
  // The saved emphasis (best) is the selected pick, so its rationale renders in
  // the detail panel beside the matrix — an always-visible "Why this model?"
  // region carrying the budget priority (#173). It is a sibling of the matrix,
  // not nested in the column, so scope to the page.
  const why = page.getByRole("region", { name: /Why this model/i });
  await expect(why).toBeVisible();
  await expect(why.getByText(/Budget priority: best/i)).toBeVisible();
});

test("renders a consistent monthly price for every subscription tier", async ({
  page,
}) => {
  await signInViaCallback(page);
  // A unique-name tier shows its price...
  await expect(page.getByLabel(/Cursor Ultra.*\$200\/mo/i)).toBeVisible();
  // ...and tiers a vendor sells at several prices under one name keep their
  // price in the name, so no two rows of a provider read alike (#446): the
  // price column alone left three rows reading "ChatGPT Pro".
  await expect(page.getByLabel(/Claude Max.*\$100\/mo/i)).toBeVisible();
  await expect(page.getByLabel(/Claude Ultra.*\$200\/mo/i)).toBeVisible();
  await expect(page.getByLabel(/ChatGPT Pro \(\$500\).*\$500\/mo/i)).toBeVisible();
  // A name unique within its provider carries no parenthetical price.
  await expect(page.getByText(/(Cursor Ultra|Claude Pro|ChatGPT Plus) \(\$/)).toHaveCount(0);
  // The price column is monthly-only for every tier — even the seeded annual
  // plan (Claude Pro) shows just "$20/mo"; no "/yr" or "save Z%" leaks into any
  // label anymore (annual display was removed as inconsistent across tiers).
  await expect(page.getByLabel(/Claude Pro.*\$20\/mo/i)).toBeVisible();
  await expect(page.getByText(/\/yr/i)).toHaveCount(0);
  await expect(page.getByText(/save \d/i)).toHaveCount(0);
});

test("captures API-access providers and persists them (Phase 4.8)", async ({
  page,
}) => {
  await signInViaCallback(page);
  // The catalog-derived "API access" section renders...
  await expect(page.getByText("API access")).toBeVisible();
  await expect(page.getByLabel("DeepSeek")).toBeVisible();
  // ...and the selected providers persist on save.
  await page.getByLabel("DeepSeek").check();
  await page.getByLabel("Anthropic").check();

  const savePromise = page.waitForResponse(
    (resp) =>
      resp.url().includes("/api/profile") &&
      resp.request().method() === "PATCH",
  );
  await page.getByRole("button", { name: /Save and continue/i }).click();
  const profile = await (await savePromise).json();
  expect([...profile.api_providers].sort()).toEqual(["anthropic", "deepseek"]);
  await expect(page).toHaveURL("/");
});

test("forwards held subscriptions + enabled API providers to the recommender (Phase 4.8 T2b)", async ({
  page,
}) => {
  await signInViaCallback(page);
  // Declare a held subscription AND an enabled API provider.
  await page.getByLabel(/Claude Ultra.*\$200\/mo/i).check();
  await page.getByLabel("DeepSeek").check();
  await page.getByRole("button", { name: /Save and continue/i }).click();
  await expect(page).toHaveURL("/");

  await page.goto("/recommend");
  await page.getByPlaceholder(/Describe the task/i).fill("forwarding smoke");
  await page.getByRole("button", { name: /^Recommend/ }).click();
  // The real route self-fetches the mock recommender once per priority, which
  // can take well past the default 5s locally: wait for the result itself.
  await expect(page.getByTestId("recommend-result")).toBeVisible({ timeout: 30_000 });
  // The page now renders three priority cards; the forwarded funding is echoed
  // in every card's rationale. The default jurisdictions include cn (#445), so
  // the mock's cn-precedence pick (a cn model from the catalog) fills every
  // card; scope to the
  // Cost card so the "Why this model" region is unambiguous.
  const card = page.locator('[data-priority="cheap"]');
  await expect(card.getByText(CN_PICK)).toBeVisible();
  // The edge forwards the user's declared funding to the service; the E2E mock
  // echoes it back, proving subscriptions + api_providers reach the upstream
  // (where the real service builds the per-user user-context that biases model
  // SELECTION). The lowercase ids appear ONLY in the echo — the T2a edge note
  // uses the display label "Claude Ultra", so matching "claude-max"/"deepseek"
  // specifically confirms the forwarded payload. The echo rides in the selected
  // pick's rationale, rendered in the detail panel beside the matrix.
  const why = page.getByRole("region", { name: /Why this model/i });
  await expect(why).toContainText("Forwarded funding");
  await expect(why).toContainText("claude-max");
  await expect(why).toContainText("deepseek");
});

test("cost table is personalized to the signed-in user's funding (Phase 4.8 T3)", async ({
  page,
}) => {
  await signInViaCallback(page);
  await page.getByLabel(/Claude Ultra.*\$200\/mo/i).check();
  // Opt into the low-risk restriction so cn is excluded and the mock returns
  // its deterministic western per-budget picks (cheap = Claude 4.5 Haiku),
  // keeping the cost-table assertions below unambiguous. This test is about
  // funding personalization, not jurisdiction.
  await page.getByText(/Advanced: jurisdiction filter/i).click();
  await page.getByLabel(/Restrict to low-risk jurisdictions/i).check();
  await page.getByRole("button", { name: /Save and continue/i }).click();
  await expect(page).toHaveURL("/");

  await page.goto("/recommend");
  await page.getByPlaceholder(/Describe the task/i).fill("personalized cost table");
  await page.getByRole("button", { name: /^Recommend/ }).click();
  // The real route self-fetches the mock recommender once per priority, which
  // can take well past the default 5s locally: wait for the result itself.
  await expect(page.getByTestId("recommend-result")).toBeVisible({ timeout: 30_000 });
  // Three cards render, each with a personalized cost table; scope to the Cost
  // card (mock's cheap pick = Claude 4.5 Haiku) so the table assertions are
  // unambiguous.
  const card = page.locator('[data-priority="cheap"]');
  await expect(card.getByText(/Claude 4\.5 Haiku/i)).toBeVisible();
  // The cost table reflects THIS user's funding, not the bundled founder
  // context: the column is "Your cost" and the Claude Code row is $0 via the
  // user's held Claude Ultra subscription. It renders in the selected pick's
  // detail panel (beside the matrix), so scope the table assertions to the page.
  await expect(
    page.getByRole("columnheader", { name: "Your cost" }),
  ).toBeVisible();
  await expect(
    page.getByRole("cell", { name: /\$0 · Claude Ultra/i }),
  ).toBeVisible();
});

test("skip persists defaults and sets onboarded_at", async ({ page }) => {
  await signInViaCallback(page);
  const savePromise = page.waitForResponse(
    (resp) =>
      resp.url().includes("/api/profile") &&
      resp.request().method() === "PATCH",
  );
  await page.getByRole("button", { name: /Skip for now/i }).click();
  const saveResponse = await savePromise;
  const profile = await saveResponse.json();
  expect(profile.subscriptions).toEqual([]);
  expect(profile.budget_priority).toBe("balanced");
  // Default INCLUDES cn (#445): the restrict toggle now ships OFF, so a
  // skip-through keeps the full default set (low-risk + cn).
  expect(profile.allowed_jurisdictions).toEqual([
    "us",
    "eu",
    "uk",
    "ca",
    "au",
    "jp",
    "kr",
    "cn",
  ]);
  expect(profile.onboarded_at).toBeTruthy();
  await expect(page).toHaveURL("/");
});

test("already-onboarded user signing in again lands on /", async ({
  page,
}) => {
  await signInViaCallback(page);
  await page.getByRole("button", { name: /Skip for now/i }).click();
  await expect(page).toHaveURL("/");

  await page.context().clearCookies();
  await signInViaCallback(page);
  await expect(page).toHaveURL("/");
  await expect(page).not.toHaveURL(/\/onboarding/);
});

test("restrict path excludes cn-jurisdiction models from recommendations", async ({
  page,
}) => {
  await signInViaCallback(page);
  // Opt IN to the low-risk restriction (#445 flipped the default OFF), which
  // narrows jurisdictions to the low-risk set (no cn).
  await page.getByText(/Advanced: jurisdiction filter/i).click();
  await page.getByLabel(/Restrict to low-risk jurisdictions/i).check();
  await page.getByRole("button", { name: /Save and continue/i }).click();
  await expect(page).toHaveURL("/");

  await page.goto("/recommend");
  await page.getByPlaceholder(/Describe the task/i).fill("restrict cn");
  await page.getByRole("button", { name: /^Recommend/ }).click();
  // The real route self-fetches the mock recommender once per priority, which
  // can take well past the default 5s locally: wait for the result itself.
  await expect(page.getByTestId("recommend-result")).toBeVisible({ timeout: 30_000 });
  // Claude 4.5 Haiku is a recommended pick.
  await expect(page.getByText(/Claude 4\.5 Haiku/i).first()).toBeVisible();
  // The cn pick is jurisdiction-excluded EVERYWHERE — not a pick and not a
  // cost-table alternative (the edge filter matches the cost row's
  // `model_name`, not just `model`).
  await expect(page.getByText(CN_PICK)).toHaveCount(0);
  // Nor a dot on the chart, which only names the models on the frontier: with
  // no plan saved it falls back to the catalog.
  const points = page.getByTestId("picks-chart-point");
  await expect(points.first()).toBeAttached();
  const drawn = await points.evaluateAll((els) => els.map((e) => e.getAttribute("data-model-id")!));
  const cn = modelsInJurisdiction("cn");
  expect(drawn.filter((id) => cn.has(id))).toEqual([]);
});

test("default path (cn included) surfaces the cn pick", async ({ page }) => {
  await signInViaCallback(page);
  // No jurisdiction change: the default now INCLUDES cn (#445), so a plain
  // save-through allows Chinese-jurisdiction models.
  await page.getByRole("button", { name: /Save and continue/i }).click();
  await expect(page).toHaveURL("/");

  await page.goto("/recommend");
  await page.getByPlaceholder(/Describe the task/i).fill("allow cn");
  await page.getByRole("button", { name: /^Recommend/ }).click();
  // The real route self-fetches the mock recommender once per priority, which
  // can take well past the default 5s locally: wait for the result itself.
  await expect(page.getByTestId("recommend-result")).toBeVisible({ timeout: 30_000 });
  // With cn allowed the mock returns the cn pick for every priority, so the
  // model appears in all three matrix columns — assert the first is visible.
  await expect(
    page.locator("[data-priority]").filter({ hasText: CN_PICK }).first(),
  ).toBeVisible();
});

test("checking restrict hides cn-based API providers from the picker", async ({
  page,
}) => {
  await signInViaCallback(page);
  // Default is unrestricted, so cn-based vendors are offered.
  await expect(page.getByLabel("DeepSeek")).toBeVisible();
  await expect(page.getByLabel("z.ai")).toBeVisible();
  // Opt into the low-risk restriction -> cn-based vendors disappear.
  await page.getByText(/Advanced: jurisdiction filter/i).click();
  await page.getByLabel(/Restrict to low-risk jurisdictions/i).check();
  await expect(page.getByLabel("DeepSeek")).toHaveCount(0);
  await expect(page.getByLabel("z.ai")).toHaveCount(0);
  // A low-risk vendor (Mistral, eu) stays visible.
  await expect(page.getByLabel("Mistral")).toBeVisible();
});

test.describe("profile API", () => {
  test("signed-out PATCH /api/profile returns 401", async ({ request }) => {
    const response = await request.patch("/api/profile", { headers: ORIGIN_HEADERS,
      data: { skip: true },
      failOnStatusCode: false,
    });
    expect(response.status()).toBe(401);
  });
});
