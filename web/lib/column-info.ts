// web/lib/column-info.ts
//
// What each (i) beside a /models column header says, as parts a reader can
// scan rather than one paragraph: a title, a one- or two-sentence lead (the
// FieldDef / BenchColumn `definition`), then short labelled sections that
// components/InfoCard.tsx lays out as term + meaning rows.
//
// Anything that moves with the data (letter rules, evidence benchmarks, the
// Artificial Analysis snapshot, the Score fit) is built here from the same
// constants the table uses, or passed in by the header as a live section;
// tests/test_web_definitions_fresh.py refuses a typed-in figure.
import {
  CATEGORY_FIGURE,
  COMPOSITE_DERIVATION,
  DERIVED_CATEGORIES,
  ESTIMATE_CEILING,
  evidenceLabel,
  GAP_DERIVATION,
  GRID_COLUMN_BY_KEY,
  POINT_SCALES,
  RANK_DERIVATION,
  RANK_OUT_OF,
  type BenchColumn,
  SPEED_BANDS,
} from "@/lib/benchmark-grid";
import {
  CATEGORY_DEFS,
  CATEGORY_ORDER,
  COST_TIER_DEFS,
  FIELD_DEFS,
  type Category,
  type CostTier,
  type FieldKey,
  type Rating,
  type RatingBasis,
} from "@/lib/catalog-fields";

// The mark a row explains, drawn as the table draws it.
export type InfoMark =
  | { kind: "tier"; tier: CostTier }
  | { kind: "letter"; rating: Rating; basis?: RatingBasis }
  | { kind: "score"; band: "high" | "middle" | "low" }
  | { kind: "frontier" };

// One row: a mark or a term on the left, its meaning on the right. A row with
// neither runs the full width.
export interface InfoItem {
  mark?: InfoMark;
  term?: string;
  text: string;
}

export interface InfoSection {
  heading?: string;
  // A formula set on its own line above the rows.
  formula?: string;
  items: InfoItem[];
}

export interface ColumnInfo {
  title: string;
  lead: string;
  sections: InfoSection[];
  url?: string;
}

const TIER_ITEMS: InfoItem[] = (["low", "medium", "high", "very-high"] as const).map((tier) => ({
  mark: { kind: "tier", tier },
  text: COST_TIER_DEFS[tier].range,
}));

const FIELD_SECTIONS: Partial<Record<FieldKey, InfoSection[]>> = {
  name: [
    {
      items: [
        { term: "Click", text: "Opens the provider's documentation for its models." },
        {
          term: "Expand",
          text: "Shows what the model is best for, its full pricing and the benchmarks cited.",
        },
      ],
    },
  ],
  provider: [
    {
      items: [
        {
          term: "Open weights",
          text: "Listed under the host that serves them here: gpt-oss is under Groq.",
        },
      ],
    },
  ],
  jurisdiction: [
    {
      items: [
        { term: "Hover", text: "Names the region behind a code." },
        { term: "Filter", text: "The recommender can keep to the regions you allow." },
      ],
    },
  ],
  input_price_per_1m: [
    { items: [{ term: "Source", text: "Each provider's own pricing page, or Cursor's pool." }] },
  ],
  output_price_per_1m: [
    {
      items: [
        {
          term: "Adj. price",
          text: "Also counts how many output tokens the model draws. The cost tier, the Score, the chart and the frontier use that column.",
        },
      ],
    },
  ],
  effort_price: [
    {
      heading: "How it is worked out",
      formula: "(3 × input + m × output) ÷ 4",
      items: [
        {
          term: "m",
          text: "Average output tokens per task divided by the High reference. Hover a price for the numbers.",
        },
        {
          term: "Why",
          text: "A model that thinks at length pays for its extra output, so two models with the same list prices can differ.",
        },
      ],
    },
    { heading: "The dot: cost tier", items: TIER_ITEMS },
    { heading: "Used by", items: [{ text: "The Score, the chart and the frontier ring." }] },
  ],
  tier_cost: [{ items: TIER_ITEMS }],
  aa_index: [
    {
      heading: "In this column",
      items: [
        {
          term: "≈",
          text: "roadmodel's estimate, for a model Epoch AI has yet to score. Epoch's own ECI replaces it once published.",
        },
        {
          mark: { kind: "frontier" },
          text: "On the cost/quality frontier: it scores higher than every other model at its Adj. price or less.",
        },
        { term: "Hover", text: "Shows the top score at that model's price." },
      ],
    },
    {
      heading: "How ≈ is estimated",
      items: [
        {
          term: "First",
          text: "From the model's launch benchmarks, set beside those of models Epoch AI has measured and corrected for how far that maker's earlier launches ran ahead of ECI.",
        },
        {
          term: "Otherwise",
          text: "From comparable launch tables, its measured earlier version, or models at a similar price.",
        },
      ],
    },
  ],
  effort: [
    {
      items: [
        { term: "Levels", text: "Minimal, Low, Medium, High, Extra high, Max." },
        {
          term: "Hover",
          text: "Shows how output tokens set the price at each effort, alongside the ECI.",
        },
        { term: "Default", text: "The catalog has no named benchmark level for this row. Pricing uses the standard output weight." },
        { term: "Expand", text: "Adds a row for each other level, in the table's own columns." },
      ],
    },
  ],
  value: [
    {
      heading: "What the colours mean",
      items: [
        { mark: { kind: "score", band: "high" }, text: "Top quartile, above today's line." },
        { mark: { kind: "score", band: "middle" }, text: "Near the line." },
        {
          mark: { kind: "score", band: "low" },
          text: "Bottom quartile, or an older generation.",
        },
        {
          mark: { kind: "frontier" },
          text: "Beside ECI: compares models outright. The Score compares each one with the market at its price.",
        },
      ],
    },
    {
      heading: "How it is worked out",
      items: [
        {
          term: "Line",
          text: "A Huber regression, where outliers count less, of ECI on log10(Adj. price) and release age.",
        },
        {
          term: "Spread",
          text: "Each gap is scaled by the local spread: narrower at high prices, wider at low ones, with a floor for benchmark noise.",
        },
      ],
    },
  ],
};

// A column header's card, with the header's live section (today's fit, the
// snapshot this page carries) last.
export function fieldInfo(field: FieldKey, live?: InfoSection): ColumnInfo {
  const def = FIELD_DEFS[field];
  return {
    title: def.fullName,
    lead: def.definition,
    sections: [...(FIELD_SECTIONS[field] ?? []), ...(live ? [live] : [])],
    url: def.url,
  };
}

// The rule that turns a category's benchmark into a letter, one row a letter.
function letterRule(cat: Category): InfoSection {
  if (cat === "speed") {
    return {
      heading: "Letter by output tokens per second",
      items: [
        ...SPEED_BANDS.map(
          (b): InfoItem => ({ mark: { kind: "letter", rating: b.letter }, text: `${b.least} or more` }),
        ),
        { mark: { kind: "letter", rating: "D" }, text: `Under ${SPEED_BANDS[SPEED_BANDS.length - 1].least}` },
      ],
    };
  }
  const shares = RANK_DERIVATION[cat];
  if (shares) {
    return {
      heading: `Letter by rank, per ${RANK_OUT_OF} measured models`,
      items: [
        ...shares.map(
          (s, i): InfoItem => ({
            mark: { kind: "letter", rating: s.letter },
            text: i === 0 ? `Top ${s.count}` : `Next ${s.count}`,
          }),
        ),
        { mark: { kind: "letter", rating: "D" }, text: "The rest" },
      ],
    };
  }
  const bands = GAP_DERIVATION[cat] ?? [];
  return {
    heading: "Letter by gap to the category leader",
    items: [
      ...bands.map(
        (b): InfoItem => ({
          mark: { kind: "letter", rating: b.letter },
          text: `Within ${b.max} points`,
        }),
      ),
      { mark: { kind: "letter", rating: "D" }, text: `More than ${bands[bands.length - 1]?.max} points` },
      {
        term: "Point",
        text: cat === "planning" ? "One point of ECI."
          : `One point of LMArena Agent, or ${1 / POINT_SCALES.lmarena_webdev!} of LMArena WebDev's Elo rating.`,
      },
    ],
  };
}

export function categoryInfo(cat: Category): ColumnInfo {
  const def = CATEGORY_DEFS[cat];
  const figureKey = CATEGORY_FIGURE[cat];
  const figure = figureKey ? GRID_COLUMN_BY_KEY[figureKey] : null;
  const label = evidenceLabel(cat);
  const estimatedMark: InfoMark = { kind: "letter", rating: "A", basis: "estimated" };
  let sections: InfoSection[];
  if (label && DERIVED_CATEGORIES.has(cat)) {
    const averaged = !COMPOSITE_DERIVATION[cat] ? ""
      : RANK_DERIVATION[cat] ? ", averaging its rank on each" : ", averaging the two";
    sections = [
      {
        heading: "Evidence behind the grade",
        items: [
          {
            mark: { kind: "letter", rating: "A" },
            text: `Measured using ${label}${averaged}.`,
          },
          ...(COMPOSITE_DERIVATION[cat] || cat === "speed" ? [{
            mark: { kind: "letter", rating: "A", basis: "partial" } as const,
            text: cat === "speed"
              ? "Partially measured on another host. The catalog host’s speed is estimated."
              : "Partially measured on one component or a related test. The grade still relies on an estimate.",
          }] : []),
          {
            mark: estimatedMark,
            text: "Estimated without a direct result for this category.",
          },
        ],
      },
      letterRule(cat),
      {
        heading: "How an estimate is set",
        items: [
          {
            term: "First",
            text:
              cat === "speed"
                ? "roadmodel applies the same rule to the measured speed of the version the model follows."
                : cat === "planning"
                  ? "roadmodel applies the same rule to its estimate of the model's ECI."
                  : cat === "coding"
                    ? "For a model with no ECI of its own, roadmodel places its launch benchmarks on the LMArena Agent scale and uses the version it follows for LMArena WebDev."
                    : "For a model with no ECI of its own, roadmodel places its launch benchmarks on the same scale.",
          },
          ...(cat === "speed" || cat === "planning"
            ? []
            : [
                {
                  term: "Then",
                  text: "A test still missing is read from the model's ECI: what measured models at that ECI typically score. The same rule then gives the letter.",
                },
              ]),
          {
            term: "Otherwise",
            text: `The daily catalog automation sets the letter, up to ${ESTIMATE_CEILING}.`,
          },
          ...(cat === "speed"
            ? [
                {
                  term: "Open weights",
                  text: "A model served by an outside host (gpt-oss on Groq) is lettered for that host's speed.",
                },
              ]
            : []),
        ],
      },
    ];
  } else {
    sections = [];
  }
  return { title: def.fullName, lead: def.definition, sections, url: figure?.url ?? def.url };
}

export function benchInfo(col: BenchColumn): ColumnInfo {
  // The derived letters this column is evidence for, alone or in a composite.
  const letters = CATEGORY_ORDER.filter(
    (cat) =>
      DERIVED_CATEGORIES.has(cat) &&
      (COMPOSITE_DERIVATION[cat]?.parts.includes(col.key) ?? CATEGORY_FIGURE[cat] === col.key),
  ).map((cat) => CATEGORY_DEFS[cat].label);
  const items: InfoItem[] = [{ term: "Figure", text: col.figure }];
  if (letters.length > 0) {
    items.push({
      term: "Used for",
      text: `The ${letters.join(" and ")} ${letters.length > 1 ? "letters" : "letter"} in the Ratings view.`,
    });
  }
  if (col.note) items.push({ term: "Note", text: col.note });
  items.push({ term: "Measured by", text: col.source });
  return { title: col.label, lead: col.definition, sections: [{ items }], url: col.url };
}
