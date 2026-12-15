// web/components/InfoCard.tsx
//
// The body of a /models column header's (i) card (lib/column-info.ts): title,
// a short lead, then sections of term + meaning rows in the same grey panels
// the cell cards use (ScoreCards.tsx). Marks are drawn as the table draws
// them, so a reader matches the card to the column by sight.
import type { ReactNode } from "react";

import { VALUE_HIGH, VALUE_LOW } from "@/lib/benchmark-grid";
import {
  COST_TIER_DEFS,
  COST_TIER_DOT,
  ESTIMATED_BADGE,
  RATING_COLORS,
  RATING_OUTLINE_COLORS,
} from "@/lib/catalog-fields";
import type { ColumnInfo, InfoMark, InfoSection } from "@/lib/column-info";

const MUTED = "text-brand-slate-500 dark:text-brand-slate-400";
const STRONG = "text-brand-slate-900 dark:text-brand-slate-50";

const SCORE_MARK = {
  high: { text: `${VALUE_HIGH}%+`, className: "font-semibold text-emerald-700 dark:text-emerald-300" },
  middle: { text: `${VALUE_LOW + 1}–${VALUE_HIGH - 1}%`, className: "font-semibold " + STRONG },
  low: { text: `≤${VALUE_LOW}%`, className: "text-brand-slate-400 dark:text-brand-slate-500" },
} as const;

function Mark({ mark }: { mark: InfoMark }): ReactNode {
  switch (mark.kind) {
    case "tier":
      return (
        <span className={"inline-flex items-center gap-1.5 font-semibold " + STRONG}>
          <span
            aria-hidden
            className={"inline-block h-2 w-2 shrink-0 rounded-full " + COST_TIER_DOT[mark.tier]}
          />
          {COST_TIER_DEFS[mark.tier].label}
        </span>
      );
    case "letter":
      return (
        <span
          className={
            "inline-flex min-w-[1.5rem] items-center justify-center rounded px-1.5 text-xs font-semibold " +
            (mark.estimated
              ? `${ESTIMATED_BADGE} ${RATING_OUTLINE_COLORS[mark.rating]}`
              : RATING_COLORS[mark.rating])
          }
        >
          {mark.rating}
        </span>
      );
    case "score":
      return <span className={SCORE_MARK[mark.band].className}>{SCORE_MARK[mark.band].text}</span>;
    case "frontier":
      return (
        <>
          <span
            aria-hidden
            className="mt-[3px] inline-block h-3 w-3 rounded-full border-2 border-emerald-500"
          />
          <span className="sr-only">Green ring</span>
        </>
      );
  }
}

function Section({ section: s }: { section: InfoSection }) {
  return (
    <div
      className="mt-2.5 rounded-md bg-brand-slate-50 px-3 py-2 text-xs leading-[1.125rem] dark:bg-brand-slate-900/70"
      data-testid="info-section"
    >
      {s.heading && (
        <p className={"mb-1.5 text-[11px] font-semibold uppercase tracking-wide " + MUTED}>
          {s.heading}
        </p>
      )}
      {s.formula && (
        <p className={"mb-1.5 text-[13px] font-semibold tabular-nums " + STRONG}>{s.formula}</p>
      )}
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-1.5">
        {s.items.map((item) =>
          item.mark || item.term ? (
            <div key={item.text} className="contents">
              <dt className={"max-w-[6rem] font-semibold " + STRONG}>
                {item.mark ? <Mark mark={item.mark} /> : item.term}
              </dt>
              <dd>{item.text}</dd>
            </div>
          ) : (
            <dd key={item.text} className="col-span-2">
              {item.text}
            </dd>
          ),
        )}
      </dl>
    </div>
  );
}

export function InfoCard({ info }: { info: ColumnInfo }) {
  return (
    <div data-testid="info-card-body">
      <p className={"text-sm font-semibold " + STRONG}>{info.title}</p>
      <p className="mt-1 text-[13px] leading-5">{info.lead}</p>
      {info.sections.map((s, i) => (
        <Section key={s.heading ?? i} section={s} />
      ))}
    </div>
  );
}
