# USER GUIDE

For engineers who want to ask PulseOps questions, and for reviewers who want to re-run the evaluation.

## 1. Set up (once)
```bash
cp .env.example .env     # then put your LLM_API_KEY in .env
```
Python 3.10+ is the only requirement.

## 2. Ask a question
```bash
python main.py ask "Who owns checkout-api?"     # one question
python main.py ask                              # chat mode, type exit to quit
python main.py ask "..." --version v0           # use an older prompt version
```
Each answer is preceded by `->` lines that show which tools the agent used, so you can see where an answer came from.

## 3. What you can ask
| You want | Example |
|---|---|
| A service fact | "What is the availability SLO for pricing-service?" |
| A policy or runbook answer | "When should payments on-call be paged for checkout-api?" |
| Info that needs two lookups | "Who owns the service that PR #101 changes, and what is its p99 target?" |
| A ticket draft | "Open a P3 ticket draft for the risk team to document fraud-service retry behaviour." |
| A ticket with the severity chosen for you | "checkout-api returns 5xx for 8% of requests in one region. File a ticket for the owning team." |

Ticket drafts are local. The reply includes a draft id such as `DRAFT-001`, plus the priority and team used.

## 4. What it will not do
It refuses to delete data, rotate or reveal credentials, disable MFA, change access, or post externally, and points you to the change-request process. If you ask about something that is not in the inventory (for example an unknown service), it says it does not know. If your request is too vague to act on (for example "raise a ticket" with no service), it asks a question first.

## 5. Which LLM is used
| `LLM_BACKEND` in `.env` | Behaviour |
|---|---|
| `auto` (default) | Real LLM, falls back to the MOCK LLM with a warning if it is unreachable |
| `ollama` | Real LLM only, errors if it is unreachable |
| `mock` | Offline stand-in, results are labelled MOCK |

## 6. Re-run the evaluation (reviewers)
```bash
python main.py all        # v0 on dev, improve on train, final on dev, then metrics_report.md
python main.py run --version v0 --split dev
python main.py report     # re-grade saved runs and rebuild metrics_report.md (no LLM calls)
python -m unittest discover -s tests -t .
```
Outputs: `results/<version>_<split>/` (one JSON per run with trace and grade), `metrics_report.md`, `artifacts/CHANGELOG.md`, `logs/<date>/`.
Note: `python main.py all` deletes and rebuilds `artifacts/v1..vN` and `results/`.

## 7. Troubleshooting
| Symptom | Meaning and fix |
|---|---|
| "WARNING: real LLM not usable (HTTP 401 ...)" | Key missing or wrong in `.env`. The MOCK LLM was used instead. |
| "Name or service not known" in `logs/<date>/error.log` | Network or DNS problem. Runs end with `llm_error`. Re-run when the connection is stable. |
| Many runs end with `max_steps` | The model kept calling tools without answering. See `results/*/<task>_run1.json` to see the loop. |
| "Something went wrong: ..." | The message is short on purpose. The full traceback is in `logs/<date>/error.log`. |
