// web/lib/funding.ts
//
// Funding-aware cost annotation for the recommender edge (Phase 4.8 T2,
// issues #260 / #163). Given the recommended model and the user's declared
// funding — held subscriptions + enabled API providers — compute the user's
// CHEAPEST reachable path and a short note to append to the rationale.
//
// Deterministic + catalog-derived. It NEVER changes which model is selected
// (the maintainer decision is consider-all, surface-the-cheaper, never gate);
// it only annotates the recommendation the LLM already returned. Runs purely
// at the web edge — no service / prompt / package change.
import { poolState, type PoolObservation } from "./pools";
import catalog from "@/data/catalog.json";

import {
  fundedSurfacesForSubscription,
  getSubscriptionOptions,
  subscriptionRunsModel,
} from "./subscriptions";

interface CatalogModel {
  id: string;
  name: string;
  output_price_per_1m: number | null;
  jurisdiction?: string;
}

interface CatalogMethod {
  id: string;
  provider: string;
  billing: string;
  supports_models: string[];
}

const MODELS: CatalogModel[] =
  (catalog as { models?: CatalogModel[] }).models ?? [];
const METHODS: CatalogMethod[] =
  (catalog as { access_methods?: CatalogMethod[] }).access_methods ?? [];

// Billing kinds reachable with the user's own API key (mirror api-providers.ts).
const API_BILLING: ReadonlySet<string> = new Set([
  "per-token",
  "subscription-or-key",
]);

const PROVIDER_LABELS: Record<string, string> = {
  anthropic: "Anthropic",
  openai: "OpenAI",
  google: "Google",
  mistral: "Mistral",
  deepseek: "DeepSeek",
  xai: "xAI",
  cursor: "Cursor",
};

// Map both the catalog display name and the id to the model id, since the
// recommender canonicalizes its `model` to the catalog display name (#174)
// but supports_models is keyed by id.
//
// Keyed by a NORMALIZED name, not the literal: the service ships the selector
// via PyPI release while this catalog deploys with main, so the two can name
// the same model differently for days ("Claude 4.5 Haiku" vs "Haiku 4.5").
// Sorting the word tokens and dropping the family prefix makes both spellings
// (and either casing) resolve to claude-4.5-haiku.
const FAMILY_PREFIXES = new Set(["claude"]);
function nameKey(name: string): string {
  return name
    .toLowerCase()
    .split(/[\s_-]+/)
    .filter((t) => t && !FAMILY_PREFIXES.has(t))
    .sort()
    .join(" ");
}
const NAME_TO_ID = new Map<string, string>();
for (const m of MODELS) {
  NAME_TO_ID.set(nameKey(m.name), m.id);
  NAME_TO_ID.set(nameKey(m.id), m.id);
  NAME_TO_ID.set(m.id, m.id);
}
function modelIdFor(name: string): string | undefined {
  return NAME_TO_ID.get(name) ?? NAME_TO_ID.get(nameKey(name));
}
const ID_TO_MODEL = new Map(MODELS.map((m) => [m.id, m]));
const METHOD_BY_ID = new Map(METHODS.map((m) => [m.id, m]));
// Strip the catalog's " ($NNN)" name disambiguator for a clean note
// (mirrors the picker's display treatment in ProfilePreferencesForm).
const SUB_LABEL = new Map(
  getSubscriptionOptions().map((o) => [
    o.id,
    o.label.replace(/\s*\(\$[\d.,]+\)\s*$/, ""),
  ]),
);

const MONEY = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
  minimumFractionDigits: 0,
  maximumFractionDigits: 2,
});

function providerLabel(id: string): string {
  return PROVIDER_LABELS[id] ?? id;
}

// The jurisdictions the service allows when a request names none
// (service/app/funding.py _BASELINE_JURISDICTIONS).
const BASELINE_JURISDICTIONS = ["us", "eu", "uk", "ca", "au", "jp", "kr"];

// The catalog models a signed-in user can run, from the Settings they saved:
// a model qualifies when an access method that offers it is covered by one of
// their plans, or sells it per token through a provider whose API they
// enabled, and its jurisdiction is one they allow. Null when they saved no
// plan and no API provider, which is also when the recommender applies no
// access filter. Mirrors service/app/funding.py accessible_model_ids, the
// filter every pick passes through, so /recommend draws the same set.
export function reachableModelIds(
  subscriptions: readonly string[],
  apiProviders: readonly string[],
  allowedJurisdictions: readonly string[],
): Set<string> | null {
  if (subscriptions.length === 0 && apiProviders.length === 0) return null;
  const funded = new Set(subscriptions.flatMap((s) => fundedSurfacesForSubscription(s)));
  const enabled = new Set(apiProviders);
  const reachable = new Set<string>();
  for (const m of METHODS) {
    const byApi = API_BILLING.has(m.billing) && enabled.has(m.provider);
    if (!byApi && !funded.has(m.id)) continue;
    for (const id of m.supports_models) {
      // A held plan may run fewer models than its surface offers.
      if (byApi || subscriptions.some((s) => subscriptionRunsModel(s, m.id, id))) reachable.add(id);
    }
  }
  const allowed = new Set(
    (allowedJurisdictions.length > 0 ? allowedJurisdictions : BASELINE_JURISDICTIONS).map((j) =>
      j.trim().toLowerCase(),
    ),
  );
  const out = new Set<string>();
  for (const m of MODELS) {
    if (!reachable.has(m.id)) continue;
    const j = (m.jurisdiction ?? "").trim().toLowerCase();
    if (j && !allowed.has(j)) continue;
    out.add(m.id);
  }
  return out;
}

// Compute the user's cheapest funded path to `modelName` and return a short
// note, or null when the user has declared no funding that reaches the model
// (in which case the recommendation is shown without a funding line — never
// suppressed). A held subscription ($0 marginal) always beats an API path.
export function fundingNoteForModel(
  modelName: string,
  subscriptions: readonly string[],
  apiProviders: readonly string[],
  pools: readonly PoolObservation[] = [],
): string | null {
  const id = modelIdFor(modelName);
  if (!id) return null;

  const reaching = METHODS.filter((m) => m.supports_models.includes(id));
  if (reaching.length === 0) return null;
  const reachingIds = new Set(reaching.map((m) => m.id));

  // 1. Cheapest possible: a held subscription that funds a reaching surface.
  for (const sub of subscriptions) {
    const funded = fundedSurfacesForSubscription(sub);
    if (
      funded.some(
        (surface) =>
          reachingIds.has(surface) &&
          subscriptionRunsModel(sub, surface, id) &&
          poolState(pools, surface) !== "exhausted",
      )
    ) {
      const label = SUB_LABEL.get(sub) ?? sub;
      return `You have a $0 path to ${modelName} via your ${label} subscription.`;
    }
  }

  // 2. Otherwise: an API provider the user enabled that reaches the model.
  const enabled = new Set(apiProviders);
  const apiMethod = reaching.find(
    (m) => API_BILLING.has(m.billing) && enabled.has(m.provider) && poolState(pools, m.id) !== "exhausted",
  );
  if (apiMethod) {
    const out = ID_TO_MODEL.get(id)?.output_price_per_1m;
    const costPart =
      typeof out === "number" ? ` (~${MONEY.format(out)}/M output)` : "";
    return `Cheapest for you: ${modelName} via your ${providerLabel(
      apiMethod.provider,
    )} API${costPart}.`;
  }

  return null;
}

// Phase 4.8 T3 (#260 / #163). Re-rank + relabel the recommended model's
// per-platform cost rows to the REQUESTING user's funding, so the cost table
// shows THEIR subscription-$0 vs API-pay-per-token tradeoff instead of the
// service's bundled (founder) funding. Each row gains `your_cost` (display
// string) + `funded` (boolean); rows are reordered funded-first, then by cost.
//
// Deterministic + catalog-derived; runs at the web edge (no service/package
// change). When the user has declared NO funding (anon), rows are returned
// unchanged so the table keeps the service's existing funding column exactly
// as before — mirroring fundingNoteForModel's "no note for anon" posture.
export function personalizeComparison(
  rows: readonly Record<string, unknown>[],
  subscriptions: readonly string[],
  apiProviders: readonly string[],
  pools: readonly PoolObservation[] = [],
): Record<string, unknown>[] {
  if ((subscriptions.length === 0 && apiProviders.length === 0) || rows.length === 0) {
    return [...rows];
  }

  // The held subscription that funds a row's surface for its model (first
  // wins), for the "$0 · <subscription>" label. A plan may run fewer models
  // than its surface offers (Copilot Pro runs no Claude Opus).
  const subFor = (surface: string, modelId: string): string | undefined => {
    const sub = subscriptions.find((s) => subscriptionRunsModel(s, surface, modelId));
    return sub === undefined ? undefined : (SUB_LABEL.get(sub) ?? sub);
  };
  const enabledApi = new Set(apiProviders);

  const RANK_FUNDED = 0;
  const RANK_API = 1;
  const RANK_UNFUNDED = 2;

  const annotated = rows.map((row) => {
    const platformId =
      typeof row.platform_id === "string" ? row.platform_id : "";
    const modelId =
      typeof row.model_id === "string"
        ? row.model_id
        : typeof row.model === "string"
          ? (modelIdFor(row.model) ?? "")
          : "";

    let rank: number = RANK_UNFUNDED;
    let yourCost = "pay-per-token (not funded)";
    let funded = false;

    const sub = subFor(platformId, modelId);
    const state = poolState(pools, platformId);
    if (sub && state === "exhausted") {
      yourCost = platformId === "claude-code" ? "pool exhausted · usage credits at list price" : "pool exhausted";
    } else if (sub) {
      rank = RANK_FUNDED;
      funded = true;
      yourCost = `$0 · ${sub}${state === "tight" ? " · pool tight" : ""}`;
    } else {
      const method = METHOD_BY_ID.get(platformId);
      if (
        method &&
        API_BILLING.has(method.billing) &&
        enabledApi.has(method.provider) && state !== "exhausted"
      ) {
        rank = RANK_API;
        const out = modelId
          ? ID_TO_MODEL.get(modelId)?.output_price_per_1m
          : undefined;
        const rate =
          typeof out === "number" ? `~${MONEY.format(out)}/M out` : "pay-per-token";
        yourCost = `${rate} · your ${providerLabel(method.provider)} API`;
      }
    }
    if (platformId === "openrouter" && state === "exhausted") yourCost = "prepaid reserve exhausted · add credits";
    const personalizedRow: Record<string, unknown> = {
      ...row,
      your_cost: yourCost,
      funded,
    };
    return { row: personalizedRow, rank };
  });

  annotated.sort((a, b) => {
    if (a.rank !== b.rank) return a.rank - b.rank;
    const at =
      typeof a.row.total_usd === "number" ? a.row.total_usd : Number.POSITIVE_INFINITY;
    const bt =
      typeof b.row.total_usd === "number" ? b.row.total_usd : Number.POSITIVE_INFINITY;
    return at - bt;
  });

  return annotated.map((a) => a.row);
}
