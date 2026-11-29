"""Every setting for PulseOps Lite lives in this one file.

Secrets and anything machine specific come from the .env file (see .env.example).
"""
import os
from pathlib import Path

# Project root = the folder this file sits in
ROOT = Path(__file__).resolve().parent


def _load_env(path):
    """Tiny .env reader, so we don't need the python-dotenv package."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        # skip blank lines, comments and anything that is not KEY=VALUE
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        # a variable that is already set in the shell wins over the file
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_env(ROOT / ".env")

# ---- LLM settings (from .env) ----
# "auto" = try the real LLM, fall back to the mock if it is unreachable
# "ollama" = real LLM only, "mock" = mock only
BACKEND = os.getenv("LLM_BACKEND", "auto").lower()
BASE_URL = os.getenv("OLLAMA_BASE_URL", "https://searchvsapi2.chetu.com").rstrip("/")
API_KEY = os.getenv("LLM_API_KEY", "")
MODEL = os.getenv("LLM_MODEL", "gpt-oss:latest")

# ---- LLM behaviour ----
TEMPERATURE = 0.0      # 0 keeps runs as repeatable as possible
SEED = 42
LLM_TIMEOUT = 120      # seconds to wait for one LLM reply
LLM_RETRIES = 2        # extra tries when the LLM service hiccups

# ---- Agent loop ----
MAX_STEPS = 8          # hard cap on LLM turns per question
MAX_CALL_ATTEMPTS = 3  # the same tool call (same arguments) may run this many times

# ---- Evaluation and improvement ----
RUNS_PER_TASK = int(os.getenv("RUNS_PER_TASK", "3"))  # repeat each task, LLMs are noisy
WORKERS = int(os.getenv("WORKERS", "4"))              # runs executed in parallel
IMPROVE_ITERATIONS = 2                                # how many new versions to create
RULES_PER_ITERATION = 3                               # mock improver: rules added per version
COST_PER_1K_TOKENS = 0.0                              # local model, so free

# ---- Folders ----
DATA_DIR = ROOT / "data"
TASKS_DIR = ROOT / "tasks"
ARTIFACTS_DIR = ROOT / "artifacts"
RESULTS_DIR = ROOT / "results"
LOG_DIR = ROOT / "logs"
