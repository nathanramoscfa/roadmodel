# Vision and long-context accuracy on roadmodel.ai

**Records v1** measures how accurately a model uses information in long synthetic logs.
The Long ctx grade card also lists the largest context window reported by OpenRouter.
A platform can impose a smaller limit. Changing a window size never changes a letter.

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
Keychain. No paid job runs on a schedule.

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
input tokens, an additional $0.005 for the image and the maximum output. Providers report actual usage costs. Missing cost
records keep the full reservation.

The local ledger at `~/.cache/roadmodel/records-v1/usage.json` tracks the cumulative
limit across restarts, up to $6.74 on this machine. The runner also checks the key
limit and leaves a $6 credit reserve. Other users or jobs can spend from the same
account. The local ledger cannot cap their spending.

Review the aggregate changes in [long-context.json](long-context.json) and run
the offline tests before publishing. The snapshot contains no request bodies,
model output text or credentials. Web builds import the snapshot alongside
context-window sizes. A new model needs its own evidence to earn a grade.
