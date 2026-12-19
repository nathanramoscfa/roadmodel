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
  DERIVATION_BANDS,
  DERIVED_CATEGORIES,
  ESTIMATE_CEILING,
  evidenceLabel,
  GRID_COLUMN_BY_KEY,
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
} from "@/lib/catalog-fields";

// The mark a row explains, drawn as the table draws it.
export type InfoMark =
  | { kind: "tier"; tier: CostTier }
  | { kind: "letter"; rating: Rating; estimated?: boolean }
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
          text: "Also counts how many output tokens the model draws. The cost tier, the Score, the charts and the frontier use that column.",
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
          text: "Output tokens the model draws at that Effort, relative to a standard answer. Expand a row to see it.",
        },
        {
          term: "Why",
          text: "A model that thinks at length pays for its extra output, so two models with the same list prices can differ.",
        },
      ],
    },
    { heading: "The dot: cost tier", items: TIER_ITEMS },
    { heading: "Used by", items: [{ text: "The Score, the charts and the frontier ring." }] },
  ],
  tier_cost: [{ items: TIER_ITEMS }],
  aa_index: [
    {
      heading: "In this column",
      items: [
        {
          term: "≈",
          text: "roadmodel's estimate, for a model AA has yet to measure. AA's own figure replaces it once published.",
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
          text: "From the model's launch benchmarks, set beside those of models AA has measured and corrected for how far that maker's earlier launches ran ahead of AA.",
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
          text: "Compares the model's AA Index, token draw and Adj. price at each level, with each platform's default.",
        },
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
          text: "Beside AA Index: compares models outright. The Score compares each one with the market at its price.",
        },
      ],
    },
    {
      heading: "How it is worked out",
      items: [
        {
          term: "Line",
          text: "A Huber regression, where outliers count less, of AA Index on log10(Adj. price) and release age.",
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
  const last = DERIVATION_BANDS[DERIVATION_BANDS.length - 1];
  return {
    heading: "Letter by gap to the category leader",
    items: [
      ...DERIVATION_BANDS.map(
        (b): InfoItem => ({
          mark: { kind: "letter", rating: b.letter as Rating },
          text: `Within ${b.max} points`,
        }),
      ),
      { mark: { kind: "letter", rating: "D" }, text: `More than ${last.max} points` },
    ],
  };
}

export function categoryInfo(cat: Category): ColumnInfo {
  const def = CATEGORY_DEFS[cat];
  const figureKey = CATEGORY_FIGURE[cat];
  const figure = figureKey ? GRID_COLUMN_BY_KEY[figureKey] : null;
  const label = evidenceLabel(cat);
  const estimatedMark: InfoMark = { kind: "letter", rating: "A", estimated: true };
  let sections: InfoSection[];
  if (label && DERIVED_CATEGORIES.has(cat)) {
    const averaged = COMPOSITE_DERIVATION[cat] ? ", averaging its rank on each" : "";
    sections = [
      {
        heading: "Filled or dashed",
        items: [
          {
            mark: { kind: "letter", rating: "A" },
            text: `Measured: set by the model's ${label} result${averaged}.`,
          },
          {
            mark: estimatedMark,
            text: "Estimated: Artificial Analysis has yet to publish that result.",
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
                : "roadmodel places the model's launch benchmarks on the same scale and applies the same rule.",
          },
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
    sections = [
      {
        items: [
          {
            mark: estimatedMark,
            text: figure
              ? "Estimated by the daily catalog automation."
              : "Estimated by the daily catalog automation from each provider's published results.",
          },
          ...(figure
            ? [
                {
                  term: "For reference",
                  text: `The ${figure.label} column in the Benchmark scores view gives the throughput of the provider's first-party API.`,
                },
              ]
            : []),
        ],
      },
    ];
  }
  return { title: def.fullName, lead: def.definition, sections, url: figure ? figure.url : def.url };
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
  items.push({ term: "Measured by", text: "Artificial Analysis" });
  return { title: col.label, lead: col.definition, sections: [{ items }], url: col.url };
}
