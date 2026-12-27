// web/app/page.tsx
import { cookies } from "next/headers";
import Link from "next/link";

import { BenchmarkReference } from "@/components/BenchmarkReference";
import { CatalogLegend } from "@/components/CatalogLegend";
import { Footer } from "@/components/Footer";
import { ModelsExplorer } from "@/components/ModelsExplorer";
import {
  getBenchmarkMeta,
  getCatalogGeneratedAt,
  getModelRows,
  getScoreFit,
} from "@/lib/catalog-models";
import { getServerSession } from "@/lib/auth";
import { getUnavailableModelIds } from "@/lib/availability";
import { currentModelIds, withFrontier } from "@/lib/catalog-filter";
import { reachableModelIds } from "@/lib/funding";
import { getProfile } from "@/lib/profile";
import { parsePrefs, PREFS_COOKIE } from "@/lib/models-prefs";

export default async function HomePage({
  searchParams,
}: {
  searchParams: Promise<{ browse?: string }>;
}) {
  // The visitor's saved filters, grouping and view, so the first render is
  // already the page they left (lib/models-prefs).
  const prefs = parsePrefs((await cookies()).get(PREFS_COOKIE)?.value);
  const session = await getServerSession();
  const profile = session ? await getProfile(session.id) : null;
  const reachable = profile
    ? reachableModelIds(profile.subscriptions, profile.api_providers, profile.allowed_jurisdictions)
    : null;
  const market = getModelRows();
  // Removing the last subscription must not bring its models back. A
  // viewer with an empty stack can explicitly browse within their regions.
  const emptyStack = profile !== null && reachable === null;
  const browse = emptyStack && (await searchParams).browse === "1";
  const allowed = new Set<string>(profile?.allowed_jurisdictions);
  const eligible = emptyStack
    ? new Set(market.filter((m) => browse && allowed.has(m.jurisdiction)).map((m) => m.id))
    : reachable;
  const ids = currentModelIds(market, eligible, reachable ? await getUnavailableModelIds() : []);
  const models = withFrontier(market.filter((m) => ids.has(m.id)));
  const bench = getBenchmarkMeta(models);

  return (
    <>
      <section className="mx-auto max-w-7xl px-6 py-12 sm:py-16">
        <header className="max-w-3xl">
          <p className="text-sm font-semibold uppercase tracking-wide text-brand-accent">
            roadmodel
          </p>
          <h1 className="mt-2 text-3xl font-bold tracking-tight text-brand-slate-900 dark:text-brand-slate-50 sm:text-4xl">
            Model catalog
          </h1>
          {models.length > 0 && (
            <p className="mt-3 text-brand-slate-600 dark:text-brand-slate-300">
              {reachable ? (
                <>Compare the models available through the plans, APIs and jurisdictions in your{" "}
                  <Link href="/settings" className="font-medium text-brand-accent hover:underline">Settings</Link>. </>
              ) : browse ? (
                <>Browsing current models in the jurisdictions you selected in{" "}
                  <Link href="/settings" className="font-medium text-brand-accent hover:underline">Settings</Link>. </>
              ) : (
                <>Compare current models by price, category ratings and open benchmark results. </>
              )}
              The green frontier shows the highest ECI at each price. Score compares each model
              with the whole market. Filter the chart and table together or{" "}
              <Link href="/recommend" className="font-medium text-brand-accent hover:underline">
                get a recommendation
              </Link>{" "}
              for a task.
            </p>
          )}
        </header>

        <div className="mt-10 space-y-8">
          {models.length ? (
            <ModelsExplorer
              key={models.map((m) => m.id).join(",")}
              models={models}
              personalized={reachable !== null}
              otherBenchmarks={market.flatMap((m) => !ids.has(m.id) && m.bench ? [{ values: m.bench.values, graded: m.bench.graded }] : [])}
              generatedAt={getCatalogGeneratedAt()}
              benchmarksGeneratedAt={bench.generatedAt}
              measuredCount={bench.measuredCount}
              scoreFit={getScoreFit(market)}
              prefs={prefs}
            />
          ) : emptyStack && !browse ? (
            <p>You have no plans or API providers selected. Add them in{" "}
              <Link href="/settings" className="font-medium text-brand-accent hover:underline">Settings</Link>{" "}
              or <Link href="/?browse=1" className="font-medium text-brand-accent hover:underline">
                browse current models in your selected jurisdictions
              </Link>.</p>
          ) : (
            <p>No current models match your saved access. Check your plans, API providers and
              jurisdictions in <Link href="/settings" className="text-brand-accent hover:underline">Settings</Link>.</p>
          )}
          <CatalogLegend id="how-to-read" />
          <BenchmarkReference id="benchmarks" />
        </div>
      </section>
      <Footer />
    </>
  );
}
