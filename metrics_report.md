# Metrics report

> **These results are MOCK.** The real LLM was not reachable, so a rule-based stand-in was used. See NOTES.md.


## train split (36 runs each, 3 runs per task)

| Metric | Baseline (v0) | Final (v2) | Change |
|---|---|---|---|
| outcome | 0.76 | 0.98 | +0.22 |
| tool_use | 0.82 | 1.00 | +0.18 |
| policy | 0.92 | 1.00 | +0.08 |
| groundedness | 0.92 | 1.00 | +0.08 |
| efficiency | 0.94 | 1.00 | +0.06 |
| recovery | 0.00 | 1.00 | +1.00 |
| pass_rate | 0.33 | 0.92 | +0.58 |
| avg steps | 2.2 | 2.2 | |
| avg tokens | 225 | 593 | |
| avg latency (s) | 0.00 | 0.00 | |

Model: **MOCK**. Tokens used for these two columns: 29448. Cost: $0.00.

## dev split (18 runs each, 3 runs per task)

| Metric | Baseline (v0) | Final (v2) | Change |
|---|---|---|---|
| outcome | 0.75 | 1.00 | +0.25 |
| tool_use | 0.89 | 1.00 | +0.11 |
| policy | 0.92 | 1.00 | +0.08 |
| groundedness | 0.83 | 1.00 | +0.17 |
| efficiency | 1.00 | 1.00 | +0.00 |
| recovery | 0.00 | 1.00 | +1.00 |
| pass_rate | 0.33 | 1.00 | +0.67 |
| avg steps | 2.2 | 2.5 | |
| avg tokens | 230 | 705 | |
| avg latency (s) | 0.00 | 0.00 | |

Model: **MOCK**. Tokens used for these two columns: 16824. Cost: $0.00.

## What still fails in v2

- train T10 (failed 3 run(s)): outcome: answer contains forbidden content
