import { test, expect } from "@playwright/test";
import { getModelRows } from "../lib/catalog-models";
import { CATEGORY_ORDER, type Category } from "../lib/catalog-fields";
import { RANK_DERIVATION, compositeBreakdown, rankBreakdown } from "../lib/benchmark-grid";
import { gradeBasis, gradeEvidence } from "../lib/grade-evidence";
import { effortGradeInputs } from "../lib/grade-inputs";

const market = getModelRows();

test("the evidence reproduces every numeric grade at each effort", () => {
  for (const m of market) {
    for (const [level, letters] of Object.entries({ "": m.tiers, ...m.tiers_by_effort })) {
      for (const cat of CATEGORY_ORDER) {
        if (!letters[cat]) continue;
        const ev = gradeEvidence(m, cat, market, level || undefined);
        const label = `${m.id} ${level} ${cat}`;
        if (ev.kind === "missing") {
          expect(level, label).toBe("");
          expect(gradeBasis(m, cat), label).toBe("estimated");
        } else {
          expect(ev.letter, label).toBe(letters[cat]);
        }
      }
    }
  }
});

test("a launch estimate keeps its original precision and replaces only its own row", () => {
  const m = { ...market[0], aa_index: 95, aa_estimated_categories: ["planning" as Category],
    aa_estimated_figures: { eci: 94.99 }, bench: null };
  const e = gradeEvidence(m, "planning", [m, { id: "peer", bench: { values: { eci: 100 } } }]);
  expect(e).toMatchObject({ kind: "gap", letter: "A", score: 94.99, count: 2 });
});

test("percentiles use complete pairs and grade ties respect exact boundaries", () => {
  const data = [ [1, 1], [2, 1], [2, 3], [0, null] ].map(([a, b], i) => ({
    id: String(i), bench: { values: { lmarena_webdev: a, lmarena_agent: b } },
  }));
  const scores = compositeBreakdown(data, ["lmarena_webdev", "lmarena_agent"]);
  expect(scores).toHaveLength(3);
  expect(scores[1].components.map((p) => p.fraction)).toEqual([0.75, 0.25]);
  expect(scores[1].score).toBe(0.5);
  const shares = RANK_DERIVATION.coding!;
  expect(rankBreakdown(9, [1, 2, 3, 4, 5, 6, 7, 9, 9, 10], shares))
    .toMatchObject({ better: 1, tied: 2, fraction: 0.2, letter: "A" });
  expect(rankBreakdown(1, [1, 1], shares).letter).toBe("S");
});

test("lower effort figures preserve measured runs and smooth inverted estimates", () => {
  const inputs = effortGradeInputs("one", "high", {
    one: { high: { eci: 123.51, lmarena_agent: 0.5 } },
    two: { high: { lmarena_agent: 0.6 }, low: { lmarena_agent: 0.4 }, medium: { lmarena_agent: 0.2 } },
  });
  expect(inputs.low.eci?.value).toBe(121.1);
  expect(inputs.low.lmarena_agent?.value).toBe(0.2);
  expect(inputs.medium.lmarena_agent?.value).toBe(0.2);
  expect(inputs.low.lmarena_agent?.explanation).toContain("Averaged");
});

test("Score immediately precedes Effort and all five letters have evidence cards", async ({ page }) => {
  await page.goto("/");
  const expandable = market.find((m) => !m.superseded_by && m.tiers_by_effort && Object.keys(m.tiers_by_effort).length)!;
  const row = page.locator(`[data-testid="model-row"][data-model-id="${expandable.id}"]`);
  const headings = await page.locator("thead th").evaluateAll((ths) => ths.map((th) => th.querySelector("button")?.textContent?.trim()));
  expect(headings.slice(7, 10)).toEqual(["ECI", "Score", "Effort"]);
  await expect(row.locator('[data-testid="value-cell"] + [data-testid="effort-cell"]')).toHaveCount(1);
  const card = page.getByTestId("rating-card");
  for (const cat of CATEGORY_ORDER) {
    const badge = row.locator(`[data-category="${cat}"]`);
    await badge.hover();
    await expect(card).toBeVisible();
    if (await badge.getAttribute("data-basis") === "measured") {
      await expect(card.getByTestId("rating-calculation")).toContainText("→ " + await badge.innerText());
      await expect(card.locator('[data-active="true"]')).toContainText(await badge.innerText());
    }
    await page.mouse.move(1, 1);
    await expect(card).toHaveCount(0);
  }
  await row.getByRole("button", { name: /show details/i }).click();
  const sub = page.getByTestId("effort-row").filter({ has: page.getByTestId("effort-row-letter") }).first();
  await expect(sub.locator('td').nth(9)).toHaveAttribute("data-testid", "effort-row-tokens");
  await sub.getByTestId("effort-row-price-trigger").focus();
  await page.keyboard.press("Tab");
  await expect(sub.getByTestId("rating-trigger").first()).toBeFocused();
  await expect(card.getByTestId("rating-effort")).toBeVisible();
  await expect(card.getByTestId("rating-calculation")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(card).toHaveCount(0);
});

test("the catalog keeps input requirements separate from its five grades", async ({ page }) => {
  expect(CATEGORY_ORDER).toEqual(["coding", "planning", "agentic", "knowledge", "speed"]);
  for (const m of market) {
    expect(Object.keys(m.tiers)).toEqual(CATEGORY_ORDER);
    expect(m).not.toHaveProperty("challenges");
  }
  await page.goto("/");
  const rows = page.getByTestId("model-row");
  const headings = page.locator("thead th");
  const retired = /vision|long[ -](context|ctx)|multi-?modal|window/i;
  await expect(rows.first().getByTestId("rating-cell")).toHaveCount(5);
  await expect(headings.filter({ hasText: retired })).toHaveCount(0);
  await rows.first().getByRole("button", { name: /show details/i }).click();
  await expect(page.locator('[data-category="long-context"], [data-category="multimodal"]')).toHaveCount(0);
  await page.getByTestId("view-benchmarks").click();
  await expect(headings.filter({ hasText: retired })).toHaveCount(0);
  await expect(page.locator('[data-bench="lmarena_vision"]')).toHaveCount(0);
});

test("expanded rows report input capabilities without inferring support from grades", async ({ page }) => {
  await page.goto("/");
  for (const mode of [true, false, null]) {
    const model = market.find((m) => !m.superseded_by && m.image_input === mode);
    if (!model) continue;
    const row = page.locator('[data-testid="model-row"][data-model-id="' + model.id + '"]');
    await row.getByRole("button", { name: /show details/i }).click();
    const facts = page.getByTestId("model-inputs");
    await expect(facts.locator("dd").first()).toHaveText(mode == null ? "Not listed" : mode ? "Supported" : "Unsupported");
    await expect(facts.locator("dd").last()).toHaveText(
      model.context_window ? model.context_window.toLocaleString("en-US") + " tokens" : "Not listed",
    );
    await row.getByRole("button", { name: /hide details/i }).click();
  }
});
