# Vision and long-context accuracy on roadmodel.ai

**Records v1** measures how accurately a model uses information in long synthetic logs.
The Long ctx grade card also lists the largest context window reported by OpenRouter.
A platform can impose a smaller limit. Changing a window size never changes a letter.

## Progressive tests

The website starts at level 0, the original Vision and Records v1 tests below.
[The progressive snapshot](progressive.json) records the active level for each
category and separates pilots from published results. The catalog uses only
the active level for direct grades. A complete pilot can appear separately
in a grade card. It has zero weight until promotion.

[The generator](../update/benchmark_forms.py) makes two independent forms, A and B,
at each of four harder levels. The seed depends on the test, level, form and,
for logs, input size. Every model at a level receives the same bytes. The runner
checks a digest of prompts, answer keys and images before combining results.
Changing a stimulus requires a new version. A model's score never changes
the questions it receives within a level.

| Level | Chart markers down | Register and map steps | Log links | Writes per updated key |
| --- | ---: | ---: | ---: | ---: |
| 1 | 1 | 2 | 3 | 4 |
| 2 | 2 | 3 | 4 | 5 |
| 3 | 3 | 4 | 5 | 6 |
| 4 | 4 | 5 | 6 | 7 |

**Vision** has 12 integer answers per form. Four questions track a chart
marker to a different week, four follow row references and four navigate
arrows. The chart, register and map grow denser. The level 1 images
[form A](../web/public/vision-1-a.png) and [form B](../web/public/vision-1-b.png)
are frozen at the bytes used in the first pilot. Higher levels use the
built-in bitmap renderer, with no installed fonts or imaging library needed. Every exact answer earns one
point. Add both form totals and divide by 24. These tasks test diagram and
document reading. They say little about photographs and video.

**Long ctx** has two logs per form, near 4,096 and 32,768 tokens. The first
four questions per log follow links. The other four require choosing the last
update at every step. Earlier values lead to dead ends. The two lengths and two
forms contribute eight points each. Add the four log scores and divide by 32.
The S, A, B and C minima are 31, 28, 23 and 16 correct. A test with more links
requires more reasoning as well as retrieval. It cannot measure a model's
maximum usable context.

### When harder tests replace grades

[The measurement job](../update/measure_progressive.py) fills missing active
results first. It checks each category across current models with complete
results. With ten or more such models, at least 25% perfect triggers a trial.
At most one harder level per category runs per cycle. Promotion requires all
of the following on the same group.

- Every member completed both new forms, with valid model IDs, token counts and responses.
- Fewer models score perfectly and at least two letter bands occur.
- At least one formerly perfect pair has the same strict ordering on both forms.
- At least 20% of all pairs have distinct scores on both forms. Of these pairs,
  at least 75% put the same model ahead on both.

These are operational thresholds for checking consistency. They do not
establish statistical significance. A complete trial that still has too many
perfect scores can trigger a harder one on the next cycle. If the results
disagree without hitting that ceiling, the existing grades stand. At the last
level the job preserves ties. It never makes an image unreadable, invents a
score or quietly switches a single row to an easier test.

### Reproduce the forms offline

Run from the checkout with the project's development dependencies installed.
The default command reports the next trial without reading credentials or
contacting any provider. The export writes prompts, separate answer keys and
PNGs for all levels. No model receives the keys.

```sh
python update/measure_progressive.py
python update/measure_progressive.py --export /tmp/roadmodel-forms
```

The [offline tests](../tests/test_progressive.py) independently reconstruct the
answers and exercise the funding limit, incomplete runs and automatic promotion.

## Vision

The [visual test](../web/public/vision-sheet.png) uses a single 864 × 768 PNG.
Each model receives identical image bytes and questions. We ask for 24 integers in
order and check them individually. Each of these three parts carries eight points.

- Read the eight bar heights in alphabetical order.
- Locate the requested cells by row and column in a four-by-four table.
- Count four types of shapes and four colors, including rotated squares as diamonds.

The runner accepts a single list of 24 answers or three groups of eight. It rejects
incomplete, ambiguous and truncated answers. We pin the image digest and check
the key against an independent fixture in the offline tests. The [snapshot](vision.json)
reports the correct counts per part. We use the same accuracy bands as Long ctx.
For 24 questions the minima are 23 for S, 21 for A, 17 for B and 12 for C.

These results cover one image. Many models can tie, and the score says little
about photography, video or general multimodal reasoning. Where present, the
[Arena Vision](https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset)
rating provides separate evidence of human preferences. It sets the grade only
when the visual test is unavailable. OpenRouter metadata identifies text-only
routes. [Cursor describes Composer 2.5 as text only](https://forum.cursor.com/t/composer-2-5-forcing-me-to-use-a-higher-paying-model-due-to-an-error/164684/5).
A test that requires image input does not apply to them.

## What we test

The retrieval and variable-tracking tasks in [NVIDIA RULER](https://github.com/NVIDIA/RULER)
inspired this smaller, independent test. Roadmodel generates its own prompts. These
scores cannot be compared with the full RULER leaderboard.

Every model receives the same six English prompts. Each contains a log of two-word
keys and values followed by eight queries. The shorter logs contain 659 entries,
the longer ones 5,438. We spread the queries across eight parts of the input
before shuffling their order. Tokenizers differ, so the grade card gives the
provider's actual input count for each log.

| Task | What counts as correct | Short log | Long log |
| --- | --- | ---: | ---: |
| Lookup | Return the value for the requested key | 8 | 8 |
| Trace | Follow one value as a key and return the second value | 8 | 8 |
| Latest | Find the last of three updates to the requested key | 8 | 8 |

The test uses OpenRouter text chat without tools, with low reasoning effort when
offered, then reasoning off if supported, otherwise the route's default. The
published snapshot records the route, requested effort and completion date in UTC.
The catalog's Effort column describes the headline model setting. The test has
its own setting, shown on the Long ctx card.

We ask for eight strings in order. We accept one JSON array, even inside a fence or short explanation, or a single
numbered list in order. We compare each value at its position, ignoring capitalization and repeated
whitespace. An incorrect value or “unknown” earns zero. Each correct answer
earns one point. We divide the sum by 48 and use the unrounded fraction.

| Grade | Minimum accuracy | Correct answers |
| --- | ---: | ---: |
| S | 95% | 46–48 |
| A | 85% | 41–45 |
| B | 70% | 34–40 |
| C | 50% | 24–33 |
| D | Below 50% | 0–23 |

These bands are roadmodel's display policy. A missing, truncated or malformed
response leaves the grade empty until every task has a usable result.
We also verify the returned model, completion status and reported token counts.
The two input ranges are 80–150% of 4,096 and 32,768 tokens, respectively.
Each size has three different logs. The 48 answers share six prompts, so a
one-answer difference is weak evidence. Perfect scores can tie. The test does
not establish performance near the edge of a million-token window, on long
documents in general, or on multistep coding tasks.

## Reproducing a measurement

[The runner](../update/measure_long_context.py) generates the prompts deterministically.
[The offline tests](../tests/test_measure_long_context.py) reconstruct the answers
and pin the combined prompt digest. Change the protocol version before changing
the inputs, scoring rules or inference policy.

Run from the repository root in the project Python environment. The default command
reads the public route list and reports missing model IDs and current rates.
It sends no inference requests.

```sh
PYTHONPATH=src python update/measure_long_context.py
PYTHONPATH=src python update/measure_long_context.py --vision
```

For an authorized paid run, pass the desired catalog IDs, `--execute` and
`--max-usd` with a cumulative dollar limit. Omitting IDs selects all current
routable models missing from the snapshot. The live runner uses a POSIX file
lock and reads the existing OpenRouter credential from the environment or macOS
Keychain. These flags apply to the original standalone runner.

The existing [Mac job](../scripts/measure-weekly.sh) checks every two hours.
It invokes the progressive runner with `--execute` only when a local cumulative
grant exists at `~/.cache/roadmodel/records-v1/progressive-budget.json`.
The grant records the preapproved ledger total in `opening_usd` and funding in
`additional_usd`, at most $10. It covers both categories, baseline recovery,
harder trials, retries and new models. Dates and restarts never renew it.
Missing ledger history blocks execution. A depleted balance pauses requests
until credit becomes available. No job purchases credits. This allowance is
independent of the effort-token budget.

A failed prompt leaves other prompts eligible. The scheduled job makes one
bounded recovery pass. It reuses every accepted answer, including wrong ones.
The harder image tests allow 2,048 output tokens and up to 12,288 after
truncation. The first harder log pilot hit its 1,024-token limit. New log
trials start at 4,096 and allow up to 32,768 after truncation. If that recovery
also ends at the output limit, the next cycle can make one final attempt at
32,768 tokens for images and baseline logs or 65,536 for harder logs. This
last attempt requires confirmed truncation. A completed answer, a timeout
or a format error cannot trigger it. A 32,768-token truncated baseline
can also recover once at 65,536. Every retry
requires a new reservation. Interrupted calls retain their reservation.

The initial output limits are 1,024 tokens for log tests and 2,048 for the image
test. The initial image pilot used 1,024. Mistral Large 4 uses its native default
after the advertised reasoning-off setting returned HTTP 400, with 4,096 output
tokens for logs. The runner never resubmits a complete result. For rejected
responses, a later run can request a retry with `--retry-incomplete` (4,096 tokens),
then `--recover` (up to 12,288 for truncation). The optional `--extended` flag
allows up to 32,768 output tokens for unfinished or truncated log prompts.
A further extended run can allow 65,536 only after a truncation at 32,768.
All attempts share one ledger. Every correct or incorrect answer from a complete
response is retained. Model comparisons can be sensitive to reasoning settings
and output limits.

We send [per-route price limits](https://openrouter.ai/docs/guides/routing/provider-selection)
and reserve the input byte count plus 512 tokens of framing and the maximum output
at the route's current prices before each call. Image requests reserve 4,096
input tokens, an additional $0.005 for the image and the maximum output. Grok has reported output above its requested limit, so its reservation
uses the full advertised context length for output. This does not relax the
scoring limits. Providers report actual usage costs. Missing cost records keep
the full reservation. Unexpected higher charges are recorded before the batch
stops.

The local ledger at `~/.cache/roadmodel/records-v1/usage.json` tracks the cumulative
limit across restarts. The original standalone command caps the cumulative ledger
at $6.74. A separate local grant can authorize the incremental amount above.
The progressive job fixes one ceiling for the entire cycle from the ledger,
available key limit and account balance less a $4 reserve. This allows normal
usage to reach an account's $5 auto top-up threshold. OpenRouter controls
automatic purchases. Fresh credits only become available in a later cycle and
never increase the cumulative grant. Each batch and request also checks current
headroom. This accounts for delayed balance
updates across batches. Other users or jobs can spend from the same
account. The local ledger cannot cap their spending.

Only aggregate measurements go into the catalog refresh. Run the offline
tests before publishing. The snapshot contains no request bodies,
model output text or credentials. Web builds import the snapshot alongside
context-window sizes. A new model needs its own evidence to earn a grade.
