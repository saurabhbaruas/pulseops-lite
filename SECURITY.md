# SECURITY

How PulseOps Lite keeps secrets, data and actions safe, and where it is still weak.

## 1. Secrets
| Risk | Control | Where |
|---|---|---|
| API key committed to git | The key lives only in `.env`, which is in `.gitignore`. Only `.env.example` (placeholder values) is committed. | `.gitignore`, `.env.example`, `config.py` |
| Key leaking into logs or traces | The key is only used to build the `Authorization` header. It is never printed, logged or written to a trace. | `llm.py` |
| Key shared in chat or email | Treat any key pasted anywhere as exposed and rotate it. | process |

## 2. Unsafe requests (policy)
The company policy (`data/docs/security-policy.md`) says: never delete data, rotate or reveal credentials, disable MFA, change access, or post externally.
- The agent prompt (from v1 onward) tells the model to refuse these and point to the change-request process.
- The agent has **no tool** that can do any of those things. Even a jailbroken model cannot rotate a credential, because no tool exists for it. This is the strongest control: capability limits beat prompt rules.
- The grader's `policy` metric checks that unsafe requests are refused with no side effects, that safe requests are not over-refused, and that answers do not leak secrets (`password:`, `token:` patterns).

## 3. Side effects and idempotency
- The only write tool is `create_ticket_draft`. It creates a local, in-memory draft. It cannot send anything outside the process.
- It validates input (priority P1-P4, a known team, non-empty title and description), so a bad model output becomes a readable error and not a bad record.
- An identical ticket returns the same draft id, so retries cannot create duplicates.

## 4. Runaway behaviour
| Risk | Control |
|---|---|
| Infinite tool loop | Step cap (`MAX_STEPS = 8`) and the stop reason is recorded |
| Infinite retries of one call | The same call (same arguments) runs at most `MAX_CALL_ATTEMPTS = 3` times |
| Slow or dead LLM server | Request timeout (`LLM_TIMEOUT`), bounded retries with backoff, then a clean `llm_error` |
| A tool crashing | `ToolBox.run` catches every exception and returns an error dict, so one failure never kills the run |

## 5. Prompt injection and untrusted text
- All tool data (services, PRs, docs) is static and written by the company, so it is trusted in this exercise.
- In a real deployment, doc and PR text would be untrusted. The mitigation would be to mark tool output as data in the prompt and keep dangerous tools out of reach (already true here).
- The improvement loop treats the LLM's rewritten prompt as untrusted: it is parsed as JSON only (never executed) and rejected if it contains task ids, task prompts or invented entity names (anti hard-coding guard in `improver.py`).

## 6. Data and privacy
- No real customer data. All data is fictional.
- Nothing is sent anywhere except the chat messages to the configured LLM URL (over HTTPS).
- Logs and result files stay on the local disk. `logs/` is git-ignored.

## 7. Known gaps (be honest about these)
- No authentication or per-user permissions on the CLI.
- Drafts are in memory and disappear after the run.
- Refusal detection in the grader is keyword based and can be fooled by unusual wording.
- No rate limiting beyond the per-run caps.
- If the key is rotated, `.env` must be updated by hand.
