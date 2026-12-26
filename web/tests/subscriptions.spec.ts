// web/tests/subscriptions.spec.ts
//
// Issue #152 — the subscription picker options are derived from
// catalog.json's subscription_tiers (not a hardcoded 3-item list). These
// pure tests pin the derivation: legacy ids preserved, labels cleaned,
// every tier present, grouped providers.

import { test, expect } from "@playwright/test";

import {
  SUBSCRIPTION_IDS,
  fundedSurfacesForSubscription,
  getSubscriptionOptions,
  pickerNames,
  subscriptionRunsModel,
} from "../lib/subscriptions";
import catalog from "../data/catalog.json";

test("derives every catalog subscription tier", () => {
  const opts = getSubscriptionOptions();
  // 17 tiers in the current catalog across 5 providers.
  expect(opts.length).toBeGreaterThanOrEqual(15);
  const providers = new Set(opts.map((o) => o.provider));
  expect(providers).toEqual(
    new Set(["Anthropic", "OpenAI", "Google", "Cursor", "GitHub"]),
  );
});

test("GitHub Copilot's paid plans fund the copilot surface", () => {
  const copilot = getSubscriptionOptions().filter((o) => o.provider === "GitHub");
  expect(copilot.map((o) => o.label).sort()).toEqual([
    "Copilot Max",
    "Copilot Pro",
    "Copilot Pro+",
  ]);
  for (const o of copilot) {
    expect(fundedSurfacesForSubscription(o.id)).toEqual(["copilot"]);
  }
});

test("Copilot Pro runs fewer models on copilot than Pro+", () => {
  // The catalog's models_included (update/plan-models.json, read from
  // GitHub's per-plan table): Copilot Pro runs no Claude Opus.
  expect(subscriptionRunsModel("github-copilot-pro", "copilot", "claude-haiku-5-5")).toBe(true);
  expect(subscriptionRunsModel("github-copilot-pro", "copilot", "claude-opus-5-5")).toBe(false);
  expect(subscriptionRunsModel("github-copilot-pro-plus", "copilot", "claude-opus-5-5")).toBe(true);
  // A surface the plan does not fund, and an unresolved model (surface only).
  expect(subscriptionRunsModel("github-copilot-pro", "cursor", "claude-haiku-5-5")).toBe(false);
  expect(subscriptionRunsModel("github-copilot-pro", "copilot", "")).toBe(true);
  // A plan without the key runs every model its surfaces offer.
  expect(subscriptionRunsModel("claude-max", "claude-code", "claude-opus-5-5")).toBe(true);
});

test("Claude Pro runs every Claude model but Fable", () => {
  // Pro pays for Fable with usage credits (update/plan-models.json, read from
  // Anthropic's article); Max and Ultra include it. Ids come from the catalog,
  // so a new version of either family does not break this.
  const claudeCode = catalog.access_methods.find((m) => m.id === "claude-code")!;
  const pro = "anthropic-claude-pro";
  expect(claudeCode.supports_models.some((m) => m.startsWith("claude-fable-"))).toBe(true);
  for (const surface of ["claude-code", "claude-web"]) {
    for (const model of claudeCode.supports_models) {
      const fable = model.startsWith("claude-fable-");
      expect(subscriptionRunsModel(pro, surface, model), `${model} on ${surface}`).toBe(!fable);
      expect(subscriptionRunsModel("claude-max", surface, model)).toBe(true);
    }
  }
});

test("The X Subscription's plans fund cursor for Grok Build's own models only", () => {
  // Grok Build (formerly Cursor) sells The X Subscription to new customers;
  // its weekly pool covers Grok Build's own models (update/plan-models.json,
  // read from the page's "Included models" sentence). The legacy Cursor plans
  // keep covering every model.
  const cursor = getSubscriptionOptions().filter((o) => o.provider === "Cursor");
  expect(cursor.map((o) => o.label)).toEqual([
    "Cursor Pro",
    "Cursor Pro+",
    "Cursor Ultra",
    "X Subscription Plus",
    "X Subscription Premium",
    "X Subscription Super",
    "X Subscription Ultra",
  ]);
  const premium = "cursor-x-subscription-premium";
  expect(cursor.map((o) => o.id)).toContain(premium);
  expect(fundedSurfacesForSubscription(premium)).toEqual(["cursor"]);
  expect(subscriptionRunsModel(premium, "cursor", "grok-4.7")).toBe(true);
  expect(subscriptionRunsModel(premium, "cursor", "claude-opus-5-5")).toBe(false);
  expect(subscriptionRunsModel("cursor-ultra", "cursor", "claude-opus-5-5")).toBe(true);
});

test("preserves the legacy ids for the original three tiers", () => {
  const byId = new Map(getSubscriptionOptions().map((o) => [o.id, o]));
  expect(byId.get("claude-max")?.label).toBe("Claude Ultra");
  expect(byId.get("claude-max")?.provider).toBe("Anthropic");
  expect(byId.get("cursor-ultra")?.label).toBe("Cursor Ultra");
  expect(byId.get("chatgpt-pro")?.label).toBe("ChatGPT Pro ($200)");
});

test("cleans 'claude.ai Max' labels to 'Claude Max' and slugs the rest", () => {
  const opts = getSubscriptionOptions();
  // No label leaks the catalog's "claude.ai" wording.
  expect(opts.some((o) => /claude\.ai/i.test(o.label))).toBe(false);
  // A non-legacy tier gets a derived, provider-namespaced slug.
  const max100 = opts.find((o) => o.label === "Claude Max ($100)");
  expect(max100?.id).toBe("anthropic-claude-max-100");
});

test("carries the structured monthly_usd price through to the options", () => {
  const byId = new Map(getSubscriptionOptions().map((o) => [o.id, o]));
  // Claude Ultra (saved as "claude-max") and Claude Max carry their own price.
  expect(byId.get("claude-max")?.monthly_usd).toBe(200);
  expect(byId.get("anthropic-claude-max-100")?.monthly_usd).toBe(100);
  // A unique-name tier carries its price too.
  expect(byId.get("cursor-ultra")?.monthly_usd).toBe(200);
});

test("carries the editorial annual_usd (null where no annual plan)", () => {
  const byId = new Map(getSubscriptionOptions().map((o) => [o.id, o]));
  // Claude Pro is the seeded annual plan ($200/yr vs $20/mo).
  expect(byId.get("anthropic-claude-pro")?.annual_usd).toBe(200);
  // Cursor Ultra carries its verified annual ($1920/yr = $160/mo billed
  // annually, the standard 20% Cursor annual discount on $200/mo).
  expect(byId.get("cursor-ultra")?.annual_usd).toBe(1920);
  // A tier with no annual plan carries null (the "—" cell). Anthropic Max
  // is monthly-only.
  expect(byId.get("claude-max")?.annual_usd).toBeNull();
});

test("SUBSCRIPTION_IDS matches the derived options and funds map to surfaces", () => {
  const opts = getSubscriptionOptions();
  expect(SUBSCRIPTION_IDS.size).toBe(opts.length);
  expect(SUBSCRIPTION_IDS.has("claude-max")).toBe(true);
  // Legacy Anthropic Max funds the Claude surfaces (basis for #163).
  expect(fundedSurfacesForSubscription("claude-max")).toContain("claude-code");
  expect(fundedSurfacesForSubscription("nonexistent-id")).toEqual([]);
});

// #446: three rows read "ChatGPT Pro" (and two "Google AI Ultra") once the "($NNN)" disambiguator was stripped; only the price column
// told them apart. A name keeps its price where a sibling shares it.
test("picker names stay unique within each provider", () => {
  const opts = getSubscriptionOptions();
  const byProvider = new Map<string, string[]>();
  for (const o of opts) byProvider.set(o.provider, [...(byProvider.get(o.provider) ?? []), o.name]);
  for (const [provider, names] of byProvider) {
    expect(new Set(names).size, `${provider}: ${names.join(", ")}`).toBe(names.length);
  }
  const byId = new Map(opts.map((o) => [o.id, o.name]));
  expect(byId.get("chatgpt-pro")).toBe("ChatGPT Pro ($200)");
  expect(byId.get("claude-max")).toBe("Claude Ultra");
  expect(byId.get("anthropic-claude-max-100")).toBe("Claude Max");
  // A unique name loses the disambiguator it does not need.
  expect(opts.find((o) => o.label === "ChatGPT Plus")?.name).toBe("ChatGPT Plus");
});

test("pickerNames strips the price only where the name is unique in its provider", () => {
  const opt = (id: string, provider: string, label: string) => ({
    id,
    label,
    name: label,
    provider,
    monthly_usd: 1,
    annual_usd: null,
  });
  const names = pickerNames([
    opt("a", "P", "Solo ($10)"),
    opt("b", "P", "Twin ($10)"),
    opt("c", "P", "Twin ($20)"),
    opt("d", "Q", "Twin ($30)"),
  ]);
  expect(names.get("a")).toBe("Solo");
  expect(names.get("b")).toBe("Twin ($10)");
  expect(names.get("c")).toBe("Twin ($20)");
  expect(names.get("d")).toBe("Twin"); // another provider's twin does not collide
});
