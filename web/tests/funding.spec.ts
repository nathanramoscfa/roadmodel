// web/tests/funding.spec.ts
//
// Phase 4.8 T2 (#260 / #163) — the edge funding annotation. Pure tests over
// fundingNoteForModel: a held subscription yields a $0 path, an enabled API
// provider yields a PAYG path, a subscription beats an API key, and nothing
// declared (or an unknown model) yields no note (the recommendation is shown
// without a funding line — never suppressed).

import { test, expect } from "@playwright/test";

import {
  fundingNoteForModel,
  personalizeComparison,
  reachableModelIds,
} from "../lib/funding";

test("a held subscription that funds the model yields a $0 path", () => {
  const note = fundingNoteForModel("Claude Haiku 5.5", ["claude-max"], []);
  expect(note).toContain("$0 path");
  expect(note).toContain("Claude Max");
  // The "($200)" disambiguator is stripped from the note.
  expect(note).not.toContain("($200)");
});

test("an enabled API provider yields a pay-per-token path", () => {
  const note = fundingNoteForModel("Claude Haiku 5.5", [], ["anthropic"]);
  expect(note).toContain("Anthropic API");
  expect(note).toMatch(/\/M output/);
});

test("a held subscription beats an enabled API key", () => {
  const note = fundingNoteForModel(
    "Claude Haiku 5.5",
    ["claude-max"],
    ["anthropic"],
  );
  expect(note).toContain("$0 path");
});

test("the legacy family-prefixed name still resolves (service releases lag the catalog)", () => {
  // The catalog says "Haiku 5.5"; a service built from an older PyPI release
  // may answer with the family in front, in either order ("Claude 4.5 Haiku"
  // was the form for Haiku 4.5, retired 2026-12-01). All reach the same $0 path.
  const legacy = fundingNoteForModel("Claude 5.5 Haiku", ["claude-max"], []);
  const prefixed = fundingNoteForModel("Claude Haiku 5.5", ["claude-max"], []);
  const current = fundingNoteForModel("Haiku 5.5", ["claude-max"], []);
  expect(legacy).toContain("$0 path");
  expect(prefixed).toContain("$0 path");
  expect(current).toContain("$0 path");
  expect(fundingNoteForModel("haiku 5.5", ["claude-max"], [])).toContain("$0 path");
});

test("no declared funding → no note (recommendation still shown)", () => {
  expect(fundingNoteForModel("Claude Haiku 5.5", [], [])).toBeNull();
});

test("an unknown model → no note", () => {
  expect(
    fundingNoteForModel("Not A Real Model", ["claude-max"], ["anthropic"]),
  ).toBeNull();
});

// --- Phase 4.8 T3: personalizeComparison (cost-table personalization) ---

const CLAUDE_CODE_ROW = {
  model_id: "claude-4.5-haiku",
  platform_id: "claude-code",
  platform_name: "Claude Code",
  total_usd: 0.01,
};
const ANTHROPIC_API_ROW = {
  model_id: "claude-4.5-haiku",
  platform_id: "anthropic-api",
  platform_name: "Anthropic API",
  total_usd: 0.012,
};

test("personalize: a held subscription marks the row $0 and funded", () => {
  const [row] = personalizeComparison([CLAUDE_CODE_ROW], ["claude-max"], []);
  expect(row.funded).toBe(true);
  expect(row.your_cost).toBe("$0 · Claude Max");
});

test("personalize: an enabled API provider shows a pay-per-token path", () => {
  const [row] = personalizeComparison([ANTHROPIC_API_ROW], [], ["anthropic"]);
  expect(row.funded).toBe(false);
  expect(row.your_cost).toContain("your Anthropic API");
});

test("personalize: a path the user does not fund reads as not funded", () => {
  // Holds Claude Max (funds claude-code) but not an Anthropic API key.
  const [row] = personalizeComparison([ANTHROPIC_API_ROW], ["claude-max"], []);
  expect(row.funded).toBe(false);
  expect(row.your_cost).toBe("pay-per-token (not funded)");
});

test("personalize: funded rows are ranked ahead of unfunded ones", () => {
  const rows = personalizeComparison(
    [ANTHROPIC_API_ROW, CLAUDE_CODE_ROW],
    ["claude-max"],
    [],
  );
  expect(rows[0].platform_id).toBe("claude-code"); // funded -> first
  expect(rows[0].funded).toBe(true);
  expect(rows[1].platform_id).toBe("anthropic-api");
  expect(rows[1].funded).toBe(false);
});

test("personalize: anon / no declared funding leaves rows unchanged", () => {
  const rows = personalizeComparison([CLAUDE_CODE_ROW, ANTHROPIC_API_ROW], [], []);
  expect(rows).toEqual([CLAUDE_CODE_ROW, ANTHROPIC_API_ROW]);
  expect(rows[0].your_cost).toBeUndefined();
});

// --- A plan that runs fewer models than its surface (Copilot Pro) ---

test("Copilot Pro reaches only the models it runs on copilot", () => {
  const pro = reachableModelIds(["github-copilot-pro"], [], []);
  expect(pro?.has("claude-haiku-5-5")).toBe(true);
  expect(pro?.has("claude-opus-5-5")).toBe(false);
  const plus = reachableModelIds(["github-copilot-pro-plus"], [], []);
  expect(plus?.has("claude-opus-5-5")).toBe(true);
  // A key reaches what the plan leaves out.
  expect(reachableModelIds(["github-copilot-pro"], ["anthropic"], [])?.has("claude-opus-5-5")).toBe(true);
});

test("no $0 note or funded row for a model Copilot Pro leaves out", () => {
  expect(fundingNoteForModel("Opus 5.5", ["github-copilot-pro"], [])).toBeNull();
  expect(fundingNoteForModel("Opus 5.5", ["github-copilot-pro-plus"], [])).toContain("$0 path");
  expect(fundingNoteForModel("Haiku 5.5", ["github-copilot-pro"], [])).toContain("Copilot Pro");
  const row = { platform_id: "copilot", model_id: "claude-opus-5-5", total_usd: 1 };
  const [opus] = personalizeComparison([row], ["github-copilot-pro"], []);
  expect(opus.funded).toBe(false);
  const [plus] = personalizeComparison([row], ["github-copilot-pro-plus"], []);
  expect(plus.funded).toBe(true);
});

test("an X Subscription plan reaches its pool models, not third-party ones", () => {
  const premium = "cursor-x-subscription-premium";
  const reached = reachableModelIds([premium], [], []);
  expect(reached?.has("grok-4.7")).toBe(true);
  expect(reached?.has("claude-opus-5-5")).toBe(false);
  expect(reachableModelIds(["cursor-ultra"], [], [])?.has("claude-opus-5-5")).toBe(true);
  const row = { platform_id: "cursor", model_id: "claude-opus-5-5", total_usd: 1 };
  const [opus] = personalizeComparison([row], [premium], []);
  expect(opus.funded).toBe(false);
});
