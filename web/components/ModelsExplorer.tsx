// web/components/ModelsExplorer.tsx
//
// The table and frontier share the same choices within the viewer's catalog.
// The Score and benchmark ranks keep their whole-market reference.
//
// The page remembers them (lib/models-prefs): the server reads the saved
// choices from a cookie and passes them in, so the first render is already
// the visitor's view, and every change here is saved for the next visit.
//
// What each filter changes is set out in lib/catalog-filter: Provider,
// Jurisdiction and Weights choose the pool the frontier is recomputed over; Cost tier
// narrows what is shown; the Score is the whole-catalog fit throughout.
"use client";

import { useMemo, useState } from "react";

import type { BenchRow, ScoreFit } from "@/lib/benchmark-grid";
import type { ModelRow } from "@/lib/catalog-fields";
import {
  allFilters,
  filterSummary,
  inPool,
  jurisdictionCodes,
  poolScope,
  withFrontier,
  type CatalogFilters,
} from "@/lib/catalog-filter";
import {
  filtersFromPrefs,
  prefsFromFilters,
  savePrefs,
  type Grouping,
  type ModelsPrefs,
} from "@/lib/models-prefs";
import { CatalogFilterBar } from "./CatalogFilterBar";
import type { ChartFilter } from "./chart-kit";
import { FrontierChart } from "./FrontierChart";
import { ModelCatalog } from "./ModelCatalog";
import { FrontierScope, YOUR_MODELS } from "./ScoreCards";

export function ModelsExplorer({
  models,
  otherBenchmarks,
  personalized,
  generatedAt,
  benchmarksGeneratedAt,
  measuredCount,
  scoreFit,
  prefs,
}: {
  models: ModelRow[];
  otherBenchmarks: Pick<BenchRow, "values" | "graded">[];
  personalized: boolean;
  generatedAt: string;
  benchmarksGeneratedAt: string;
  measuredCount: number;
  scoreFit: ScoreFit | null;
  // The visitor's saved choices (defaults on a first visit).
  prefs: ModelsPrefs;
}) {
  const jurisdictions = useMemo(() => jurisdictionCodes(models), [models]);
  const [filters, setFilters] = useState<CatalogFilters>(() =>
    filtersFromPrefs(
      prefs,
      models.flatMap((m) => (m.provider ? [m.provider] : [])),
      jurisdictions,
    ),
  );
  function changeFilters(next: CatalogFilters) {
    setFilters(next);
    savePrefs(prefsFromFilters(next, jurisdictions));
  }
  // The Group by choice: the table's header rows, and what the chart marks.
  const [grouping, setGrouping] = useState<Grouping>(prefs.grouping);
  function changeGrouping(next: Grouping) {
    setGrouping(next);
    savePrefs({ grouping: next });
  }

  const filteredScope = poolScope(filters, jurisdictions);
  const scope = filteredScope ?? (personalized ? YOUR_MODELS : null);
  // The frontier's pool. Unnarrowed, the server's marks stand.
  const pool = useMemo(
    () => (filteredScope === null ? models : withFrontier(models.filter((m) => inPool(m, filters)))),
    [models, filters, filteredScope],
  );
  const shown = useMemo(
    () => (filters.cost === "all" ? pool : pool.filter((m) => m.tier_cost === filters.cost)),
    [pool, filters.cost],
  );

  const summary = filterSummary(filters, jurisdictions);
  const clear = () => changeFilters(allFilters(jurisdictions));
  const chartFilter: ChartFilter | null = summary ? { summary, onClear: clear } : null;

  return (
    <FrontierScope.Provider value={scope}>
      <div className="space-y-8">
        <CatalogFilterBar
          models={models}
          filters={filters}
          jurisdictions={jurisdictions}
          onFiltersChange={changeFilters}
        />
        <FrontierChart rows={shown} pool={pool} fit={scoreFit} filter={chartFilter} grouping={grouping} />
        <ModelCatalog
          otherBenchmarks={otherBenchmarks}
          models={models}
          shown={shown}
          filterSummary={summary}
          onClearFilters={clear}
          scope={scope}
          generatedAt={generatedAt}
          benchmarksGeneratedAt={benchmarksGeneratedAt}
          measuredCount={measuredCount}
          scoreFit={scoreFit}
          groupChoice={grouping}
          onGroupChoiceChange={changeGrouping}
          initialView={prefs.view}
        />
      </div>
    </FrontierScope.Provider>
  );
}
