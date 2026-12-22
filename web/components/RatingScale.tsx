// web/components/RatingScale.tsx
import Link from "next/link";
import { ACCURACY_RULE } from "@/lib/test-grades";

import {
  DERIVATION_BANDS,
  DERIVED_CATEGORIES,
  ESTIMATE_CEILING,
  evidenceLabel,
  RANK_DERIVATION,
  rankRuleText,
  SPEED_RULE,
} from "@/lib/benchmark-grid";
import { CATEGORY_ORDER } from "@/lib/catalog-fields";
import { RATING_SCALE } from "@/lib/glossary";

// The derivation in words, from the constants the letters are derived with,
// so this page cannot state a rule the data no longer follows.
const DERIVED = CATEGORY_ORDER.filter((c) => DERIVED_CATEGORIES.has(c));

const COUNT = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven"][DERIVED.length];
const EVIDENCE = DERIVED.map((c) => evidenceLabel(c)).join(", ");
const GAP = DERIVED.filter((c) => !RANK_DERIVATION[c] && c !== "speed").join(", ");
const BANDS = DERIVATION_BANDS.map((b) => `${b.letter} within ${b.max}`).join(", ");
const RANKED = DERIVED.filter((c) => RANK_DERIVATION[c])
  .map((c) => `${c[0].toUpperCase() + c.slice(1)} uses rank (${rankRuleText(RANK_DERIVATION[c]!)})`)
  .join(". ");

// The S→D per-category rating scale, rendered from the glossary's RATING_SCALE
// (the same source as the rationale's tier popovers). `id` lets the rationale's
// tier links anchor here (the glossary points "S-tier" etc. at /docs#ratings).
// `compact` is the dense S–D list for the /recommend reference panel.
export function RatingScale({ id, compact = false }: { id?: string; compact?: boolean }) {
  if (compact) {
    return (
      <dl className="space-y-1.5">
        {RATING_SCALE.map((row) => (
          <div key={row.rating} className="flex gap-2 text-xs">
            <dt className="w-4 shrink-0 font-bold text-brand-accent">{row.rating}</dt>
            <dd className="text-brand-slate-600 dark:text-brand-slate-300">{row.meaning}</dd>
          </div>
        ))}
      </dl>
    );
  }
  return (
    <section id={id} aria-labelledby="rating-scale-heading" className="scroll-mt-20">
      <h2
        id="rating-scale-heading"
        className="text-xl font-semibold tracking-tight text-brand-slate-900 dark:text-brand-slate-50"
      >
        Rating scale
      </h2>
      <p className="mt-2 text-brand-slate-600 dark:text-brand-slate-300">
        The <Link href="/" className="text-brand-accent hover:underline">model catalog</Link> rates
        seven categories from S (highest) through A, B, C and D. Multiple models can share a grade.
        {" "}{COUNT} categories ({DERIVED.join(", ")}) use public benchmarks and first-party speed
        measurements ({EVIDENCE}). For {GAP}, the distance to the leader sets the grade ({BANDS}
        points, else D). {RANKED}. Speed uses output throughput ({SPEED_RULE}).
        Where measurements are missing in these five categories, a dashed outline marks an estimate.
        Estimates without supporting benchmarks are capped at {ESTIMATE_CEILING}.
      </p>
      <p className="mt-2 text-brand-slate-600 dark:text-brand-slate-300">
        Vision measures 24 answers on charts, tables and visual details. Long ctx measures
        48 answers on six baseline logs or 32 on four harder logs. A harder level must
        cover the comparison group and distinguish tied models on both forms before
        it can set grades. Pilot scores carry no weight. Both categories use {ACCURACY_RULE}. For a model missing
        the visual test, Arena Vision Elo can supply a grade using the coding rank bands.
        N/A marks text-only routes. A dash indicates an incomplete or unavailable test. The task selector uses its own broader eligibility criteria for
        multimodal and long-context work.
      </p>
      <dl className="mt-4 divide-y divide-brand-slate-200 dark:divide-brand-slate-700 rounded-lg border border-brand-slate-200 dark:border-brand-slate-700">
        {RATING_SCALE.map((row) => (
          <div key={row.rating} className="flex gap-4 px-4 py-3">
            <dt className="w-8 shrink-0 text-lg font-bold text-brand-accent">
              {row.rating}
            </dt>
            <dd className="text-sm text-brand-slate-700 dark:text-brand-slate-200">
              {row.meaning}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
