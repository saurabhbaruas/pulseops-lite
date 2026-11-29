# PROCESS: how AI tools were used

1. **Understand the brief first.** I asked Claude Code to explain the take-home in plain language before
   writing anything, then agreed a plan: tools, loop, grader, improver, reports.
2. **Probe the LLM.** Claude Code called the endpoint once to check it. The key was rejected, so the
   mock fallback became a first-class part of the design (`LLM_BACKEND=auto`).
3. **Build in small modules.** One file per job (tools, llm, agent, grader, evaluate, improver), with the
   standard library only so the project runs anywhere.
4. **Test early.** Unit tests cover fault injection, duplicate tickets, paired tool results, the step cap
   and bounded retries. Then v0 was run to confirm it fails in useful ways before any improvement.
5. **Review and correct.** I read the first end-to-end results and fixed two issues (see NOTES.md):
   the improver preferring symptom tags, and a refusal keyword that matched honest "I won't guess" answers.
6. **Keep the evaluation honest.** The agent only receives the prompt. Expected answers and task ids
   stay in the grader. Dev is only used for the final v0 vs vN measurement.
