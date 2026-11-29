# PulseOps Lite

A small tool-calling assistant for the fictional company Northstar, plus a grader and a loop that
improves its prompt from the grader's feedback. The agent loop is hand-written (no framework).

## Setup

Needs Python 3.10+ and nothing else (standard library only).

```bash
python -m venv venv && source venv/bin/activate   # optional
pip install -r requirements.txt                   # installs nothing, standard library only
cp .env.example .env                              # then put your LLM_API_KEY in .env
```

| Setting in `.env` | Meaning |
|---|---|
| `LLM_API_KEY`, `OLLAMA_BASE_URL`, `LLM_MODEL` | the real LLM (Ollama `/api/chat`, native tool calling) |
| `LLM_BACKEND` | `auto` (real LLM, falls back to MOCK if unreachable), `ollama`, or `mock` |
| `RUNS_PER_TASK`, `WORKERS` | repeats per task (default 3) and parallel runs (default 4) |

All other settings (step cap, retries, folders) are in `config.py`.

## Commands

```bash
python main.py ask "Who owns checkout-api?"   # ask one question (no question = interactive chat)
python main.py all                            # baseline -> improve -> final -> metrics_report.md
python main.py run --version v0 --split dev   # score one artifact version on one split
python main.py improve                        # only the feedback loop (train split)
python main.py report                         # rebuild metrics_report.md from saved results
python -m unittest discover -s tests -t .     # unit tests
```

`LLM_BACKEND=mock python main.py all` reproduces everything offline. MOCK results are labelled MOCK.

## How it fits together

```
main.py            command line
config.py          every setting
pulseops/
  agent.py         the tool-calling loop + artifact loader
  tools.py         5 tools, fault injection, no-duplicate ticket drafts
  llm.py           real Ollama client and the MOCK client (same interface)
  grader.py        6 separate metrics + critique per run
  evaluate.py      run a split, save traces, write metrics_report.md
  improver.py      grader feedback -> new artifact version + change log
artifacts/v0..vN   system_prompt.md, tools.json, fewshots.json, CHANGELOG.md
data/ tasks/       the starter data and the 12 train / 6 dev tasks
results/           one JSON (trace + grade) per run, per version and split
logs/<date>/       info.log and error.log
```

## Output files

- `results/v0_train`, `v0_dev`, `vN_train`, `vN_dev`: baseline and final traces with grades
- `metrics_report.md`: per-metric baseline vs final on train and dev
- `artifacts/CHANGELOG.md`: what each version changed and why, with the prompt diff
- `NOTES.md`, `PROCESS.md`: design notes and how AI tools were used
- `SECURITY.md`: secrets, unsafe requests, runaway limits and known gaps
- `USER_GUIDE.md`: how to ask questions, what it refuses, troubleshooting
