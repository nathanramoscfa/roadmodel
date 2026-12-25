// web/lib/subscriptions.ts
//
// Catalog-derived subscription options for the onboarding + settings picker
// (issue #152). Replaces the hardcoded 3-item list (which were the founder's
// own subs) with every tier in catalog.json's subscription_tiers, so the
// picker is complete AND auto-follows the daily catalog refresh — the same
// catalog-derivation pattern model-routing.ts uses for pickFreeEngine().
//
// Server-only: importing catalog.json here (a large bundled file) keeps it
// out of the client bundle. Pages call getSubscriptionOptions() and pass the
// small result to the client form as a prop.
import catalog from "@/data/catalog.json";

export interface SubscriptionOption {
  id: string;
  label: string;
  // The picker's name for the tier: the label without its "($NNN)" price
  // disambiguator, unless another tier of the same provider shares that name
  // (see pickerNames, #446).
  name: string;
  provider: string;
  // Structured monthly price (USD) from the cost-scale Subscription Tiers
  // table. The UI renders this consistently instead of the parenthetical
  // price disambiguator baked into a few labels (Phase 4.7 T1).
  monthly_usd: number;
  // Editorial, hand-seeded annual price (USD); null when the tier has no
  // verified annual plan. The UI shows "· $Y/yr (save Z%)" only when this
  // is present and below 12× monthly (Phase 4.7 T2).
  annual_usd: number | null;
}

interface SubscriptionTier {
  provider: string;
  tier: string;
  monthly_usd: number;
  // Optional: older catalogs (pre-T2) omit this key entirely; "—" rows
  // parse to null. Coalesced to null when mapping to a SubscriptionOption.
  annual_usd?: number | null;
  surface_funded: string[];
  // The models the plan runs on those surfaces, present only when it runs
  // fewer than they offer (Copilot Pro runs no Claude Opus). Absent: all.
  models_included?: string[];
  notes?: string;
}

// Preserve the three pre-#152 ids so already-saved profiles (and the
// onboarding/settings specs) keep matching after the switch to catalog
// derivation. Keyed by `${provider}|${tier}`.
const LEGACY_IDS: Record<string, string> = {
  "Anthropic|claude.ai Max ($200)": "claude-max",
  "Cursor|Cursor Ultra": "cursor-ultra",
  "OpenAI|ChatGPT Pro ($200)": "chatgpt-pro",
};

function slugify(value: string): string {
  return value
    .toLowerCase()
    .replace(/\+/g, " plus") // keep "Pro" vs "Pro+" distinct
    .replace(/\(\$(\d+)\)/g, "$1") // "($200)" -> "200"
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "");
}

// Display cleanup to official branding (the catalog stores "claude.ai Max").
// Anthropic has sold the $200 Max plan as Ultra since 2026-10-30; the catalog
// keeps the old key so saved profiles and user contexts still match it.
function cleanLabel(tier: string): string {
  if (tier === "claude.ai Max ($200)") return "Claude Ultra";
  return tier.replace(/claude\.ai Max/i, "Claude Max");
}

function tierId(provider: string, tier: string): string {
  // Slug the CLEANED label so ids read cleanly (anthropic-claude-max-100,
  // not ...claude-ai-max-100). Deterministic + provider-namespaced.
  return (
    LEGACY_IDS[`${provider}|${tier}`] ??
    slugify(`${provider} ${cleanLabel(tier)}`)
  );
}

const TIERS: SubscriptionTier[] =
  (catalog as { subscription_tiers?: SubscriptionTier[] }).subscription_tiers ??
  [];

// Catalog order is preserved (groups appear in first-seen provider order).
export function getSubscriptionOptions(): SubscriptionOption[] {
  const options = TIERS.map((t) => ({
    id: tierId(t.provider, t.tier),
    label: cleanLabel(t.tier),
    name: cleanLabel(t.tier),
    provider: t.provider,
    monthly_usd: t.monthly_usd,
    annual_usd: t.annual_usd ?? null,
  }));
  const names = pickerNames(options);
  return options.map((o) => ({ ...o, name: names.get(o.id) ?? o.label }));
}

// The catalog bakes a "($NNN)" price disambiguator into tiers a vendor sells at
// several prices under one name (ChatGPT Pro $100 / $200 / $500, Google AI
// Ultra $100 / $200). The picker shows a name without
// it where the name is unique within its provider, and keeps it where it is
// not: stripped everywhere, three rows read "ChatGPT Pro" and only the price
// column told them apart (#446).
const PRICE_SUFFIX = /\s*\(\$[\d.,]+\)\s*$/;

export function pickerNames(options: readonly SubscriptionOption[]): Map<string, string> {
  const base = (o: SubscriptionOption) => o.label.replace(PRICE_SUFFIX, "");
  const counts = new Map<string, number>();
  for (const o of options) {
    const key = `${o.provider}|${base(o)}`;
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  return new Map(
    options.map((o) => [o.id, (counts.get(`${o.provider}|${base(o)}`) ?? 0) > 1 ? o.label : base(o)]),
  );
}

// Valid id set for server-side validation (e.g. /api/profile).
export const SUBSCRIPTION_IDS: ReadonlySet<string> = new Set(
  getSubscriptionOptions().map((o) => o.id),
);

// Lookup a tier's funded access surfaces by subscription id — the basis for
// the recommender cost tie-break wiring (#163).
export function fundedSurfacesForSubscription(id: string): string[] {
  const tier = TIERS.find((t) => tierId(t.provider, t.tier) === id);
  return tier?.surface_funded ?? [];
}

// Whether the subscription funds `surface` and runs `modelId` there. A tier's
// `models_included` narrows its plan; mirrors roadmodel.cost.tier_runs_model
// and service/app/funding.py _held_plan_models. An empty `modelId` (a model
// the caller could not resolve) checks the surface alone.
export function subscriptionRunsModel(id: string, surface: string, modelId: string): boolean {
  const tier = TIERS.find((t) => tierId(t.provider, t.tier) === id);
  if (!tier || !tier.surface_funded.includes(surface)) return false;
  return !modelId || !tier.models_included || tier.models_included.includes(modelId);
}
