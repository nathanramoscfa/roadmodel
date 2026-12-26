// web/app/docs/page.tsx
import { BenchmarkReference } from "@/components/BenchmarkReference";
import { RatingScale } from "@/components/RatingScale";

export const metadata = {
  title: "Docs — roadmodel",
  description:
    "How roadmodel recommends a model, the S→D rating scale, and the benchmarks it cites.",
};

export default function DocsPage() {
  return (
    <section className="mx-auto max-w-3xl px-6 py-12 sm:py-16">
      <header className="max-w-2xl">
        <p className="text-sm font-semibold uppercase tracking-wide text-brand-accent">
          roadmodel
        </p>
        <h1 className="mt-2 text-3xl font-bold tracking-tight text-brand-slate-900 dark:text-brand-slate-50 sm:text-4xl">
          Documentation
        </h1>
        <p className="mt-3 text-brand-slate-600 dark:text-brand-slate-300">
          How roadmodel turns a prompt into a recommendation, the rating scale
          behind it, and the benchmarks it cites.
        </p>
      </header>

      <div className="mt-12 space-y-12">
        <section aria-labelledby="how-heading" className="scroll-mt-20">
          <h2
            id="how-heading"
            className="text-xl font-semibold tracking-tight text-brand-slate-900 dark:text-brand-slate-50"
          >
            How roadmodel works
          </h2>
          <div className="mt-2 space-y-3 text-brand-slate-600 dark:text-brand-slate-300">
            <p>
              Describe a task and roadmodel recommends three picks: the cheapest model
              that does the job (<strong>Cost</strong>), the best value (
              <strong>Balanced</strong>) and the strongest (<strong>Quality</strong>).
              Each names the <strong>model</strong>, the <strong>platform</strong> to run
              it on, the <strong>level</strong> to set there (reasoning effort, with
              Max Mode where the platform has it) and what it{" "}
              <strong>costs</strong> you, with a plain-English rationale. Each pick is
              ranked three deep: a <strong>runner-up</strong> and a{" "}
              <strong>backup</strong> from other makers, each with its own platform and
              level, for when the pick&rsquo;s usage limit is reached or its provider is
              down.
            </p>
            <p>
              The picks are read from your <strong>cost/quality frontier</strong>: the
              models you can run, each at every effort level, placed by its price there
              and its Epoch Capabilities Index (ECI) there. A model is on the
              frontier when it scores higher than every other at its price or less. Your
              task&rsquo;s category and complexity set the bar a pick must meet, from each
              model&rsquo;s <strong>per-category rating</strong> (below) and the public
              benchmarks behind it. Cost is the cheapest point on the frontier that meets
              the bar, Quality the strongest, and Balanced the best value between them. Where no
              model on the frontier meets the bar, Cost and Balanced are read from the
              models that do.
            </p>
            <p>
              Recommendations are produced by a fast free-tier engine, or a
              higher-quality frontier engine for signed-in users. That engine is named
              under each result &mdash; it is what generated the analysis, not the
              recommended model itself.
            </p>
            <p>
              Two filters run before quality ever enters: a{" "}
              <strong>jurisdiction</strong> filter (drop providers outside your allowed
              regions) and an <strong>availability</strong> filter (never recommend a
              model whose provider has pulled or restricted access &mdash; checked
              automatically every day).
            </p>
          </div>
        </section>

        <section aria-labelledby="effort-heading" className="scroll-mt-20">
          <h2
            id="effort-heading"
            className="text-xl font-semibold tracking-tight text-brand-slate-900 dark:text-brand-slate-50"
          >
            Reasoning effort
          </h2>
          <div className="mt-2 space-y-3 text-brand-slate-600 dark:text-brand-slate-300">
            <p>
              How hard a model <em>thinks</em> is a separate dial from which model you
              pick. A bigger model and more reasoning effort are two different levers
              &mdash; and effort is only worth turning down when it actually costs you
              something: pay-per-token spend, a usage limit you can hit, or latency you
              care about.
            </p>
            <p>
              On a flat subscription the thing being spent is your weekly usage pool,
              and it is metered by <em>both</em> levers: a bigger model draws it down
              faster, and so does a higher effort level. So by default roadmodel
              calibrates effort to the task &mdash; routine steps at a moderate level,
              hard problems at the top &mdash; and reserves &ldquo;maximum effort on
              everything&rdquo; for users who tell it they never hit their limits. Each of
              the three picks &mdash; Cost, Balanced, Quality &mdash; then differs by model
              and by effort, and the pool lasts the week.
            </p>
            <p>
              You control this under <strong>Settings &rarr; Reasoning effort</strong>:
            </p>
            <ul className="ml-5 list-disc space-y-1">
              <li>
                <strong>Automatic</strong> &mdash; match effort and model to the task.
                Routine work runs at a lower effort on a smaller model where that is
                enough, hard problems at the top, so a weekly usage limit does not run
                out early.
              </li>
              <li>
                <strong>Always maximum effort</strong> &mdash; if you never hit your
                usage limits, keep reasoning maxed on every pick regardless of task and
                hold the strongest funded model too (the picks may then converge). This
                is the fastest way to burn a weekly limit, so opt in deliberately.
              </li>
              <li>
                <strong>Scale effort to save budget</strong> &mdash; you hit or get close
                to your limits. Today this is the same task calibration as Automatic,
                stated explicitly.
              </li>
            </ul>
            <p>
              The calibrated postures let the ordinary Cost/Balanced/Quality model ladder
              apply on a flat plan; &ldquo;Always maximum effort&rdquo; is what lets a
              flat plan hold the frontier model on every pick. The{" "}
              <strong>runner-up</strong> and the <strong>backup</strong> follow the same
              setting, each shown with its own platform and level.
            </p>
          </div>
        </section>

        <RatingScale id="ratings" />
        <BenchmarkReference id="benchmarks" />
      </div>
    </section>
  );
}
