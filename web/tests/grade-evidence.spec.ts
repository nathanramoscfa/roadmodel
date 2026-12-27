import { test, expect } from "@playwright/test";
import { getModelRows } from "../lib/catalog-models";
import { CATEGORY_ORDER, type Category } from "../lib/catalog-fields";
import { RANK_DERIVATION, compositeBreakdown, rankBreakdown } from "../lib/benchmark-grid";
import { gradeBasis, gradeCoverage, gradeEvidence } from "../lib/grade-evidence";
import {
  boardSteps, effortGradeInputs, estimatedGradeInputs, gradeRuns, gradedFigures, namedEffort,
} from "../lib/grade-inputs";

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
          const coverage = gradeCoverage(m, cat);
          expect(coverage.missing.length, label).toBeGreaterThan(0);
          expect(coverage.basis, label).toBe(coverage.direct.length || coverage.related != null ? "partial" : "estimated");
        } else {
          expect(ev.letter, label).toBe(letters[cat]);
        }
      }
    }
  }
});

test("only the full pair sets the grade and evidence stays local to its effort and host", () => {
  const source = market.find((m) => gradeBasis(m, "knowledge") === "measured")!;
  const m = { ...source, aa_estimated_categories: null, factuality: 1700,
    bench: { ...source.bench!, values: { ...source.bench!.values, gpqa_diamond: 0, simpleqa_verified: null } },
    direct_by_effort: { low: { simpleqa_verified: 0.33 } } };
  expect(gradeCoverage(m, "knowledge")).toMatchObject({
    basis: "partial", direct: [{ key: "gpqa_diamond", value: 0 }], missing: ["simpleqa_verified"],
  });
  expect(gradeCoverage(m, "knowledge", "low")).toMatchObject({
    basis: "partial", direct: [{ key: "simpleqa_verified", value: 0.33 }], missing: ["gpqa_diamond"],
  });
  expect(gradeBasis(m, "knowledge", "medium")).toBe("estimated");
  expect(gradeEvidence(m, "knowledge", market).kind).toBe("missing");
  expect(gradeBasis({ ...m, bench: null }, "knowledge")).toBe("partial");
  expect(gradeBasis({ ...m, bench: null, factuality: null }, "knowledge")).toBe("estimated");
  const peer = market.find((p) => p.id !== source.id && gradeBasis(p, "knowledge") === "measured")!;
  expect(gradeEvidence(peer, "knowledge", [m, peer])).toEqual(gradeEvidence(peer, "knowledge", [peer]));
  const timed = { ...m, speed_from_host: true, bench: { ...m.bench, values: { ...m.bench.values, median_output_tokens_per_second: 250 } } };
  expect(gradeBasis(timed, "speed")).toBe("partial");
  expect(gradeEvidence(timed, "speed", [timed]).kind).toBe("missing");
  expect(gradeBasis({ ...timed, speed_from_host: false }, "speed")).toBe("measured");
});

test("partial grades show the observed values, missing tests and source of the letter", async ({ page }) => {
  await page.goto("/");
  const card = page.getByTestId("rating-card");
  for (const m of market.filter((row) => !row.superseded_by)) {
    for (const cat of CATEGORY_ORDER) {
      const { basis, related, missing } = gradeCoverage(m, cat);
      if (basis !== "partial") continue;
      const badge = page.locator(`[data-testid="model-row"][data-model-id="${m.id}"] [data-category="${cat}"]`);
      await expect(badge).toHaveAttribute("data-basis", "partial");
      await expect(badge).toHaveCSS("outline-style", "solid");
      await badge.hover();
      await expect(card).toContainText("Partially measured");
      const partial = card.getByTestId("rating-partial");
      if (cat === "speed") {
        await expect(partial).toContainText("Groq");
        await expect(partial).toContainText(`${related} tokens/s`);
      } else {
        await expect(partial).toContainText("Missing");
        await expect(partial).toContainText(`${2 - missing.length} of 2`);
        if (related != null) await expect(partial).toContainText(`${related} Elo`);
      }
      await expect(card).toContainText(/estimate/i);
      await page.mouse.move(1, 1);
      await expect(card).toHaveCount(0);
    }
  }
});

test("grade counts follow visible headline rows and the view switch", async ({ page }) => {
  await page.goto("/");
  const check = async () => {
    const counts = page.getByTestId("grade-counts");
    for (const [basis, text] of [["measured", "measured"], ["partial", "partially measured"], ["estimated", "estimated"]]) {
      const n = await page.locator(`[data-testid="model-row"] [data-basis="${basis}"]`).count();
      await expect(counts).toContainText(`${n} ${text}`);
    }
  };
  await check();
  const first = market.find((m) => !m.superseded_by)!;
  await page.getByPlaceholder("Model, provider, or benchmark…").fill(first.name);
  await expect(page.locator(`[data-testid="model-row"][data-model-id="${first.id}"]`)).toBeVisible();
  await check();
  await page.getByRole("button", { name: "Benchmark scores", exact: true }).click();
  await expect(page.getByTestId("grade-counts")).toHaveCount(0);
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

test("an unmeasured model's efforts stand on its predecessor's runs, moved by its estimate", () => {
  // update/derive_ratings.py effort_figures: a later version on its
  // predecessor's runs, each moved by the estimate's gap to the headline run.
  const field = { "claude-opus-5-5": { high: { eci: 150, lmarena_agent: 0.3 }, medium: { eci: 148, lmarena_agent: 0.25 } } };
  const inputs = estimatedGradeInputs(
    "claude-opus-5-6", { index: 155, figures: { lmarena_agent: 0.33 } },
    { "claude-opus-5-5": "high" }, field, () => "Opus 5.5",
  );
  expect(inputs.medium.eci?.value).toBe(153);
  expect(inputs.medium.lmarena_agent?.value).toBe(0.28);
  expect(inputs.medium.eci?.explanation).toContain("Estimated from Opus 5.5 at Medium (148), moved by 5 points");
  expect(inputs.low).toBeUndefined();

  // LMArena WebDev is the earlier version's own rating at each effort.
  const rated = estimatedGradeInputs(
    "claude-opus-5-6", { index: 155, figures: { lmarena_webdev: 1800 } }, { "claude-opus-5-5": "high" },
    { "claude-opus-5-5": { high: { eci: 150, lmarena_webdev: 1800 }, medium: { eci: 148, lmarena_webdev: 1750 } } },
    () => "Opus 5.5",
  );
  expect(rated.medium.lmarena_webdev).toEqual({
    value: 1750, explanation: "Carried over from Opus 5.5 at Medium (1750) until LMArena rates this model.",
  });

  // A new series stands on the estimate alone, at its top effort.
  const fresh = estimatedGradeInputs(
    "nova-1", { index: 160, effort: "high" }, { two: "high" },
    { two: { high: { eci: 140 }, low: { eci: 136 } } },
  );
  expect(fresh.low.eci?.value).toBe(156);
  expect(fresh.low.eci?.explanation).toMatch(/^High is estimated at 160\./);
  expect(estimatedGradeInputs("nova-1", undefined, {}, {})).toEqual({});
});

// A board that ran "low" at High and "top" at Max; "pair" at both, 0.02 a level.
const BOARD_BENCH = {
  pair: {
    effort: "max", lmarena_names: { agent: "Pair (Max)" }, evaluations: { lmarena_agent: 0.3 },
    effort_variants: { high: { evaluations: { lmarena_agent: 0.26 } } },
  },
  low: { effort: "max", lmarena_names: { agent: "Low (High)" }, evaluations: { eci: 150, lmarena_agent: 0.1 } },
  top: { effort: "max", lmarena_names: { agent: "Top (Max)" }, evaluations: { lmarena_agent: 0.12 } },
};

test("an LMArena score is graded at the headline effort and kept as measured at its own", () => {
  expect(namedEffort("Claude Opus 5.6 (High)")).toBe("high");
  expect(namedEffort("GPT-5.6 Sol (xHigh, Codex Harness)")).toBe("xhigh");
  expect(namedEffort("Some Model (Extra High)")).toBe("xhigh");
  expect(namedEffort("Some Model (Minimal)")).toBeNull();
  expect(namedEffort("GLM-5.3-Flash")).toBeNull();

  const steps = boardSteps(BOARD_BENCH);
  expect(steps.lmarena_agent).toBeCloseTo(0.02, 10);
  expect(steps.lmarena_webdev).toBe(0);
  const graded = gradedFigures(BOARD_BENCH);
  expect(Object.keys(graded)).toEqual(["low"]);
  expect(graded.low.lmarena_agent).toMatchObject({ value: 0.14, measured: 0.1, from: "high", to: "max", levels: 2 });

  // The run counts at the effort it was made at, and nowhere else.
  const runs = gradeRuns(BOARD_BENCH);
  expect(runs.low).toEqual({ high: { lmarena_agent: 0.1 }, max: { eci: 150 } });
  const inputs = effortGradeInputs("low", "max", runs, { lmarena_agent: 0.14 }, steps);
  expect(inputs.high.lmarena_agent).toEqual({ value: 0.1 });
  expect(inputs.xhigh.lmarena_agent?.value).toBe(0.12);
  expect(inputs.xhigh.lmarena_agent?.explanation).toContain("Max (14, estimated)");
  expect(inputs.medium.lmarena_agent?.value).toBe(0.08);
  expect(inputs.medium.lmarena_agent?.explanation).toBe("High scored 10. One effort level is worth 2 points on this board.");
});

test("an adjusted score moves the grade, never the benchmark table, and its card says so", async ({ page }) => {
  await page.goto("/");
  const card = page.getByTestId("rating-card");
  const adjusted = market.filter((m) => !m.superseded_by && m.bench?.graded?.lmarena_agent && gradeBasis(m, "agentic") === "measured");
  for (const m of adjusted) {
    const g = m.bench!.graded!.lmarena_agent!;
    expect(m.bench!.values.lmarena_agent).toBe(g.measured);
    expect(m.direct_by_effort?.[g.from]?.lmarena_agent).toBe(g.measured);
    const badge = page.locator(`[data-testid="model-row"][data-model-id="${m.id}"] [data-category="agentic"]`);
    await badge.hover();
    await expect(card.getByTestId("rating-moved")).toContainText("LMArena ran Agent at");
    await expect(card.getByTestId("rating-calculation")).toContainText("→ " + await badge.innerText());
    await page.mouse.move(1, 1);
    await expect(card).toHaveCount(0);
  }
  const plain = market.find((m) => !m.superseded_by && !m.bench?.graded && gradeBasis(m, "agentic") === "measured")!;
  await page.locator(`[data-testid="model-row"][data-model-id="${plain.id}"] [data-category="agentic"]`).hover();
  await expect(card.getByTestId("rating-calculation")).toBeVisible();
  await expect(card.getByTestId("rating-moved")).toHaveCount(0);
});
