import { test, expect } from "@playwright/test";
import { getModelRows } from "../lib/catalog-models";
import { CATEGORY_ORDER, type Category } from "../lib/catalog-fields";
import { RANK_DERIVATION, compositeBreakdown, rankBreakdown } from "../lib/benchmark-grid";
import { gradeBasis, gradeEvidence } from "../lib/grade-evidence";
import baselineLogs from "../data/long-context.json";
import { challengeEvidence, challengeFor, longEvidence, visionEvidence } from "../lib/test-grades";
import { effortGradeInputs } from "../lib/grade-inputs";

const market = getModelRows();

test("the evidence reproduces every numeric grade at each effort", () => {
  for (const m of market) {
    for (const [level, letters] of Object.entries({ "": m.tiers, ...m.tiers_by_effort })) {
      for (const cat of CATEGORY_ORDER) {
        if (!letters[cat]) continue;
        const ev = gradeEvidence(m, cat, market, level || undefined);
        const label = `${m.id} ${level} ${cat}`;
        if (ev.kind === "unmeasured") {
          throw new Error("Letter without direct evidence " + label);
        } else if (ev.kind === "missing") {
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

test("Score immediately precedes Effort and all seven letters have evidence cards", async ({ page }) => {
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
    } else if (await badge.getAttribute("data-basis") === "unmeasured") {
      await expect(badge).toHaveText(/^(N\/A|—)$/);
      await expect(card.getByTestId("rating-limits")).toBeVisible();
      await expect(card.getByTestId("rating-scale")).toHaveCount(0);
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

test("direct Vision results take precedence, with independent Arena rank as a fallback", () => {
  const scores = market.flatMap((m) => m.bench?.values.lmarena_vision ?? []);
  for (const m of market) {
    const elo = m.bench?.values.lmarena_vision;
    const sheet = visionEvidence(m.vision_run);
    const rank = elo == null ? null : rankBreakdown(elo, scores, RANK_DERIVATION.coding!).letter;
    expect(m.tiers.multimodal).toBe(m.challenges?.multimodal?.result?.letter ?? sheet?.letter ?? rank);
    const fallback = gradeEvidence({ ...m, challenges: undefined, vision_run: undefined }, "multimodal", market);
    expect(fallback.kind === "rank" ? fallback.letter : null).toBe(rank);
    const evidence = gradeEvidence({ ...m, context_window: 10 }, "long-context", market);
    expect(evidence.kind === "long" || evidence.kind === "challenge" ? evidence.letter : null).toEqual(m.tiers["long-context"]);
  }
});

test("Vision grades require three complete integer components, eight points each", () => {
  const run = { model: "vendor/test", date: "2026-12-22", effort: "low" };
  for (const [shapes, letter] of [[8, "S"], [7, "S"], [6, "A"], [5, "A"], [4, "B"], [0, "C"]] as const) {
    expect(visionEvidence({ ...run, runs: [{ bars: 8, table: 8, shapes }] }))
      .toMatchObject({ correct: 16 + shapes, total: 24, letter });
  }
  for (const shapes of [9, -1, 1.5, NaN]) {
    expect(visionEvidence({ ...run, runs: [{ bars: 8, table: 8, shapes }] })).toBeNull();
  }
  expect(visionEvidence({ ...run, runs: [] })).toBeNull();
  expect(visionEvidence({ ...run, runs: [{ bars: 0, table: 0, shapes: 0 }] })?.letter).toBe("D");
});

test("long context requires all six distinct runs and grades the unrounded share of hits", () => {
  const sample = Object.values(baselineLogs.models)[0];
  const runs = sample.runs;
  expect(longEvidence({ ...sample, runs: runs.slice(1) })).toBeNull();
  expect(longEvidence({ ...sample, runs: [runs[1], ...runs.slice(1)] })).toBeNull();
  for (const bad of [{ correct: -1 }, { correct: 9 }, { tokens: 0 }, { target: 1024 }]) {
    expect(longEvidence({ ...sample, runs: [{ ...runs[0], ...bad }, ...runs.slice(1)] })).toBeNull();
  }
  for (const [hits, letter] of [[48, "S"], [46, "S"], [45, "A"], [41, "A"], [40, "B"],
    [34, "B"], [33, "C"], [24, "C"], [23, "D"], [0, "D"]] as const) {
    const e = longEvidence({ ...sample, runs: runs.map((r, i) => ({ ...r, correct: Math.max(0, Math.min(8, hits - i * 8)) })) });
    expect(e).toMatchObject({ letter, correct: hits, total: 48 });
  }
});

test("Window is absent and both measured grades sort missing results last both ways", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("button", { name: "Window", exact: true })).toHaveCount(0);
  await expect(page.getByTestId("context-window")).toHaveCount(0);
  await expect(page.getByTestId("rating-cell").filter({ hasText: "Unmeasured" })).toHaveCount(0);
  for (const [label, cell] of [["Vision", '[data-category="multimodal"]'],
    ["Long-context", '[data-category="long-context"]']]) {
    for (const dir of [-1, 1]) {
      await page.getByRole("button", { name: "Sort by " + label, exact: true }).click();
      const texts = await page.getByTestId("model-row").locator(cell).allTextContents();
      const numbers = texts.map((x) => "DCBAS".indexOf(x));
      const values = numbers.filter((n) => n >= 0);
      expect(values.length).toBeGreaterThan(0);
      expect(numbers.slice(0, values.length)).toEqual(values.sort((a, b) => dir * (a - b)));
    }
  }
  await page.getByTestId("view-benchmarks").click();
  await expect(page.getByRole("columnheader", { name: /^ECI/ })).toHaveAttribute("aria-sort", "descending");
});

test("visual evidence distinguishes a tested sheet from an unsupported input and partial logs", async ({ page }) => {
  await page.goto("/");
  const card = page.getByTestId("rating-card");
  for (const [model, category] of [
    [market.find((m) => !m.superseded_by && m.vision_run), "multimodal"],
    [market.find((m) => !m.superseded_by && m.text_only), "multimodal"],
    [market.find((m) => !m.superseded_by && m.long_partial?.length), "long-context"],
  ] as const) {
    if (!model) continue;
    const row = page.locator(`[data-testid="model-row"][data-model-id="${model.id}"]`);
    const badge = row.locator(`[data-category="${category}"]`);
    await badge.hover();
    await expect(card).toBeVisible();
    if (category === "long-context") {
      await expect(badge).toHaveText("—");
      await expect(card).toContainText(`${model.long_partial!.length} of 6`);
      await expect(card.getByTestId("rating-scale")).toHaveCount(0);
    } else if (model.text_only) {
      await expect(badge).toHaveText("N/A");
      await expect(card).toContainText("accepts text only");
    } else {
      await expect(card).toContainText("scored 24/24");
      const link = card.getByRole("link", { name: "same test image" });
      await expect(link).toHaveAttribute("href", "/vision-sheet.png");
      const response = await page.request.get("/vision-sheet.png");
      expect(response.headers()["content-type"]).toContain("image/png");
    }
    await page.mouse.move(1, 1);
    await expect(card).toHaveCount(0);
  }
});

test("a pilot never changes a grade, and promoted forms must be complete and consistent", () => {
  for (const vision of [true, false]) {
    const runs = [1, 2].flatMap((form) => (vision ? [0] : [4096, 32768]).map((target) => ({
      form, task: vision ? "board" : "chains", target, tokens: target || 2150,
      correct: vision ? 11 : 7, parts: vision ? [4, 4, 3] : [3, 4],
    })));
    const row = { date: "2026-12-22", model: "vendor/model", effort: "low", runs };
    const levels = { "1": { digest: "a".repeat(64), models: { test: row } } };
    const pending = challengeFor({ active: 0, levels }, vision, "test");
    expect(pending.result).toBeNull();
    expect(pending.pilot?.letter).toBe("A");
    const active = challengeFor({ active: 1, levels }, vision, "test");
    expect(active.result).toMatchObject({ letter: "A", total: vision ? 24 : 32, correct: vision ? 22 : 28 });
    const cat = vision ? "multimodal" : "long-context";
    const model = { ...market[0], challenges: { [cat]: active } };
    expect(gradeEvidence(model, cat, market)).toMatchObject({ kind: "challenge", letter: "A" });
    expect(challengeEvidence(vision, 1, { ...row, runs: runs.slice(1) })).toBeNull();
    for (const change of [{ form: 2 }, { parts: [4, 4] }, { correct: 0 }, { tokens: 10 }]) {
      expect(challengeEvidence(vision, 1, { ...row, runs: [{ ...runs[0], ...change }, ...runs.slice(1)] })).toBeNull();
    }
  }
});

test("the grade card separates the pilot from the calculation that sets the letter", async ({ page }) => {
  await page.goto("/");
  for (const category of ["multimodal", "long-context"] as const) {
    const model = market.find((m) => !m.superseded_by && m.challenges?.[category]?.pilot);
    if (!model) continue;
    const pilot = model.challenges![category]!.pilot!;
    const row = page.locator('[data-testid="model-row"][data-model-id="' + model.id + '"]');
    await row.locator('[data-category="' + category + '"]').hover();
    const card = page.getByTestId("rating-card");
    await expect(card.getByTestId("rating-calculation")).toHaveCount(1);
    await expect(card.getByTestId("rating-pilot")).toContainText("no weight");
    await expect(card.getByTestId("pilot-calculation")).toContainText(pilot.runs.map((r) => r.correct).join(" + "));
    await page.mouse.move(1, 1);
  }
});
