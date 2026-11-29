# NOTES

**Status of the numbers:** the provided LLM key was rejected by the server ("Invalid API key format"),
so every result in `results/` and `metrics_report.md` was produced with the **MOCK** LLM and is
labelled MOCK. Once a valid key is in `.env`, `python main.py all` repeats the run on the real model.

## Design
- **Agent loop** (`agent.py`): send messages, run every tool the model asks for (several per turn),
  append each result with its own `tool_call_id`, repeat. Stops on a final answer, `max_steps` (8) or
  `llm_error`, and records the reason. Tool errors go back to the model as the tool result.
  The same call with the same arguments may execute at most 3 times, after which the model is told to stop.
- **Safety in the tool layer**, not just the prompt: `create_ticket_draft` validates its input and
  returns the same draft id for an identical ticket, so a retry can never create a duplicate.
- **Artifact** (`artifacts/vN`): prompt, tool descriptions and few-shots are files, never hard-coded.
- **Grader**: six separate metrics (outcome, tool_use, policy, groundedness, efficiency, recovery),
  all deterministic. Groundedness checks that every number and service/on-call name in the answer
  exists in the question or a tool result. Failed checks become tags that drive the improvement loop.
- **Improvement loop**: runs on train only. With a real LLM the model rewrites the prompt from the
  critiques, and the result is rejected if it mentions a task id, a task prompt or an invented entity
  name. With MOCK, a table of general rules is used. Dev is only used to measure v0 vs the final version.
- **MOCK LLM** only behaves well when the prompt contains the matching rule, so improvement is real
  within the mock, but it is not evidence about a real model.

## What the feedback loop changed (v0 -> v2, full diff in `artifacts/CHANGELOG.md`)
- v1: refuse unsafe requests, state only tool facts / admit `not_found`, use the owning team for tickets.
- v2: choose priority from the severity policy, ask a clarifying question when vague, retry temporary errors.

MOCK pass rate: train 0.33 -> 0.92, dev 0.33 -> 1.00 (see `metrics_report.md`).

## What still fails
- Train T10 (open PRs with risk flags) still fails: the loop never picked the `extra_pr` rule within
  2 iterations, because other failures were more frequent.
- Dev reaching 1.00 is a sign the mock is easy, not that the agent is perfect. A real model will fail
  in different and messier ways, and the grader's outcome classifier is keyword based, so it can misjudge
  unusual wording.
- Only the system prompt and few-shots are tuned, not the tool descriptions.

## How I used AI tools
Claude Code wrote the first version of every file from my plan. I read each module and ran the tests.
**One thing I corrected:** the first improver picked rules by raw failure count, so it spent its slots on
symptom tags (`missing_fact`, `missing_tool`) and left the root cause (`wrong_priority`) for later. I changed it
to fix root-cause tags first. I also removed "won't" from the refusal detector because an honest
"I won't guess" was being counted as a refusal.

## Hours spent
_Fill in your own number before sending._
