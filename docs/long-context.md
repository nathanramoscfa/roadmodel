# Long-context accuracy on roadmodel.ai

**Records v1** measures how accurately a model uses information in long synthetic logs.
The separate **Window** column lists the largest context window reported by OpenRouter.
A platform can impose a smaller limit. Changing a window size never changes a letter.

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

We ask for eight strings in order. After stripping optional JSON code fences,
we compare each value at its position, ignoring capitalization and repeated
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
response leaves the model **Unmeasured** until every task has a usable result.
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
reads the public route list, reports missing model IDs and estimates the cost.
It sends no inference requests.

```sh
PYTHONPATH=src python update/measure_long_context.py
```

For an authorized paid run, pass the desired catalog IDs, `--execute` and
`--max-usd` with a cumulative dollar limit. Omitting IDs selects all current
routable models missing from the snapshot. The live runner uses a POSIX file
lock and reads the existing OpenRouter credential from the environment or macOS
Keychain. No paid job runs on a schedule.

The first request has a 1,024-token output limit. A later invocation with
`--retry-incomplete` may retry each incomplete request once at 4,096 tokens.
We retain every usable answer, including wrong ones. The snapshot flags retries.
We send [per-route price limits](https://openrouter.ai/docs/guides/routing/provider-selection)
and reserve the input byte count plus 512 tokens of framing and the maximum output
at the route's current prices before each call. The displayed cost estimate uses
the nominal input sizes. Providers report the actual usage cost. Missing cost
records keep the full reservation.

The local ledger at `~/.cache/roadmodel/records-v1/usage.json` tracks the cumulative
limit across restarts, up to $6.74 on this machine. The runner also checks the key
limit and leaves a $6 credit reserve. Other users or jobs can spend from the same
account. The local ledger cannot cap their spending.

Review the aggregate changes in [long-context.json](long-context.json) and run
the offline tests before publishing. The snapshot contains no request bodies,
model output text or credentials. Web builds import the snapshot alongside
context-window sizes. New models stay unmeasured until a complete run lands.
