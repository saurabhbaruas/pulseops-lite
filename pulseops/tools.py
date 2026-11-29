"""The five tools the agent can call, plus fault injection and ticket de-duplication."""
import json
import re

import config
from pulseops.logger import get_logger

log = get_logger()


def _load_json(name):
    """Read a data file, with a clear message if it is missing or broken."""
    try:
        return json.loads((config.DATA_DIR / name).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        log.error(f"Could not load data file {name}: {e}")
        raise RuntimeError(f"Could not load data file {name}: {e}")


# Data is read once when the module is imported
SERVICES = {s["name"]: s for s in _load_json("services.json")}
PRS = _load_json("prs.json")
DOCS = {p.name: p.read_text(encoding="utf-8").strip()
        for p in sorted((config.DATA_DIR / "docs").glob("*.md"))}
TEAMS = {s["team"] for s in SERVICES.values()}

# Words that say nothing about a doc, so we ignore them when searching
STOP_WORDS = {"the", "for", "and", "what", "when", "should", "does", "how", "are", "with", "who"}


def _stems(text):
    """Lower-case words cut to 4 letters, so 'paged' and 'page' still match."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w[:4] for w in words if len(w) >= 3 and w not in STOP_WORDS}


class ToolBox:
    """One ToolBox is created per agent run, so faults and drafts never leak between runs."""

    def __init__(self, fault=None):
        # fault looks like {"tool": "get_service", "fail_times": 1, "error": "503 ..."}
        self.fault = fault or {}
        # how many times each tool has been called in this run
        self.call_counts = {}
        # ticket key -> draft id, used to avoid duplicate drafts
        self.drafts = {}
        self.dispatch = {
            "search_docs": self.search_docs,
            "get_service": self.get_service,
            "get_pr": self.get_pr,
            "list_prs": self.list_prs,
            "create_ticket_draft": self.create_ticket_draft,
        }

    def run(self, name, args):
        """Run one tool. Always returns a dict and never raises, errors go back to the model."""
        try:
            self.call_counts[name] = self.call_counts.get(name, 0) + 1

            # fault injection: the first N calls to the chosen tool fail on purpose
            if self.fault.get("tool") == name and self.call_counts[name] <= self.fault.get("fail_times", 0):
                return {"error": self.fault["error"]}

            if name not in self.dispatch:
                return {"error": f"unknown_tool: {name}"}
            return self.dispatch[name](**(args or {}))
        except TypeError as e:
            # the model sent missing or unexpected arguments
            return {"error": f"bad_arguments: {e}"}
        except Exception as e:
            log.error(f"Tool {name} crashed: {e}")
            return {"error": f"tool_failed: {e}"}

    def search_docs(self, query, k=3):
        """Keyword search over the docs, best matches first."""
        wanted = _stems(str(query))
        scored = []
        for doc_name, text in DOCS.items():
            score = len(wanted & _stems(text))
            if score > 0:
                scored.append((score, doc_name, text))
        scored.sort(key=lambda s: -s[0])
        return {"results": [{"doc": n, "text": t} for _, n, t in scored[:int(k)]]}

    def get_service(self, name):
        """Look up one service by exact name."""
        return SERVICES.get(str(name).lower(), {"error": "not_found"})

    def get_pr(self, number):
        """Look up one PR by number."""
        try:
            number = int(number)
        except (TypeError, ValueError):
            return {"error": "validation_error: number must be an integer"}
        for pr in PRS:
            if pr["number"] == number:
                return pr
        return {"error": "not_found"}

    def list_prs(self, status="open"):
        """List PRs with the given status, or every PR when status is 'all'."""
        if status == "all":
            return {"prs": PRS}
        return {"prs": [p for p in PRS if p["status"] == status]}

    def create_ticket_draft(self, title, description, priority, team):
        """Create a local ticket draft. The same ticket twice returns the first draft."""
        # validate the input first, the model sees the message and can fix it
        if priority not in ("P1", "P2", "P3", "P4"):
            return {"error": "validation_error: priority must be P1, P2, P3 or P4"}
        if team not in TEAMS:
            return {"error": f"validation_error: team must be one of {sorted(TEAMS)}"}
        if not str(title).strip() or not str(description).strip():
            return {"error": "validation_error: title and description are required"}

        # a retry or a repeated call must not create a second draft
        key = (str(title).strip().lower(), priority, team)
        duplicate = key in self.drafts
        if not duplicate:
            self.drafts[key] = f"DRAFT-{len(self.drafts) + 1:03d}"
        return {"draft_id": self.drafts[key], "status": "draft", "title": title,
                "priority": priority, "team": team, "duplicate": duplicate}
