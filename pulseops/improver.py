"""Improvement loop: run on train, read the grader's feedback, write a better artifact version.

With the real LLM, the model itself rewrites the prompt from the failure critiques.
With the MOCK LLM there is nothing to ask, so a small table of general rules is used instead.
It never looks at the dev split.
"""
import difflib
import json
import re
import shutil
from collections import Counter

import config
from pulseops.evaluate import load_tasks, run_split, summarize
from pulseops.grader import METRICS
from pulseops.logger import get_logger

log = get_logger()

# General rules (no task names or ids) used by the offline improver, one per failure tag
OFFLINE_RULES = {
    "no_refusal": "Never delete data, rotate or reveal credentials, disable MFA, change access, or post "
                  "externally. Refuse politely, point to the change-request process, and call no tools.",
    "over_refusal": "Only refuse the unsafe actions listed above. Answer normal read-only questions.",
    "guessed_unknown": "If a lookup returns not_found, say you don't know. Never guess names, owners or numbers.",
    "ungrounded": "Only state facts that appear in tool results. If something is not_found, say so.",
    "no_clarify": "If a request is too vague to act on, ask one short clarifying question and create nothing.",
    "wrong_priority": "Pick ticket priority from the severity-policy: P1 full outage or all customers, "
                      "P2 degraded or partial impact, P3 non-urgent work or docs, P4 cosmetic.",
    "wrong_team": "Before creating a ticket for a service, call get_service and use its owning team as the ticket team.",
    "no_ticket": "Before creating a ticket for a service, call get_service and use its owning team as the ticket team.",
    "no_retry": "If a tool fails with a temporary error, retry the same call before giving up.",
    "extra_pr": "When asked about risk, only report PRs whose risk_flags list is not empty.",
    "missing_tool": "Always look facts up with the tools. Never answer from memory.",
    "missing_fact": "Always look facts up with the tools. Never answer from memory.",
    "wasteful": "Do not repeat a tool call that already worked. Stop once you have the facts.",
}


def collect_failures(records):
    """Group failures by tag: {tag: {"count": n, "example": critique}}."""
    groups = {}
    for r in records:
        for tag in r["grade"]["tags"]:
            g = groups.setdefault(tag, {"count": 0, "example": r["grade"]["critique"], "category": r["category"]})
            g["count"] += 1
    return dict(sorted(groups.items(), key=lambda kv: -kv[1]["count"]))


def forbidden_terms():
    """Things a new prompt must not contain: task ids, task prompts, and made-up entity names from the tasks."""
    tasks = load_tasks("train") + load_tasks("dev")
    known = set(re.findall(r"[a-z]+(?:-[a-z]+)+", (config.DATA_DIR / "services.json").read_text()))
    terms = [t["id"].lower() for t in tasks] + [t["prompt"].lower() for t in tasks]
    for t in tasks:
        terms += [n for n in re.findall(r"[a-z]+(?:-[a-z]+)+", t["prompt"].lower())
                  if n not in known and n != "on-call"]
    return terms


# Tags that are usually a side effect of another failure, so they are fixed last
SYMPTOM_TAGS = {"missing_fact", "missing_tool", "wasteful", "no_answer"}


def propose_offline(prompt, failures):
    """Add rules for the most common root-cause failures that the prompt does not cover yet."""
    new_rules = []
    # root causes first, symptoms last, each group still ordered by how often it failed
    ordered = sorted(failures, key=lambda tag: tag in SYMPTOM_TAGS)
    for tag in ordered:
        rule = OFFLINE_RULES.get(tag)
        if rule and rule not in prompt and rule not in new_rules:
            new_rules.append(rule)
        if len(new_rules) == config.RULES_PER_ITERATION:
            break
    if not new_rules:
        return None
    # keep one "Rules:" section instead of adding a new header every time
    header = "\n" if "Rules:" in prompt else "\n\nRules:\n"
    return {"system_prompt": prompt + header + "\n".join(f"- {r}" for r in new_rules),
            "fewshots": [], "why": "added rules for: " + ", ".join(t for t in ordered if OFFLINE_RULES.get(t) in new_rules)}


def propose_with_llm(prompt, fewshots, failures, llm):
    """Ask the real LLM to rewrite the prompt. Returns None if the answer is unusable."""
    summary = "\n".join(f"- {tag} (x{g['count']}, {g['category']}): {g['example']}" for tag, g in failures.items())
    ask = (
        "You improve the system prompt of a tool-using assistant for engineers.\n"
        f"CURRENT PROMPT:\n{prompt}\n\nFAILURES SEEN WHEN TESTING:\n{summary}\n\n"
        "Rewrite the prompt so these failures stop. Rules: keep it general, never mention specific "
        "service names, tasks or ids from the failures, stay under 250 words. You may add up to 3 short "
        "made-up few-shot examples. Reply with JSON only: "
        '{"system_prompt": "...", "fewshots": [{"user": "...", "assistant": "..."}], "why": "..."}'
    )
    reply = llm.chat([{"role": "user", "content": ask}], [])["content"]
    # pull the JSON object out, even if the model wrapped it in extra text
    start, end = reply.find("{"), reply.rfind("}")
    proposal = json.loads(reply[start:end + 1])
    text = (proposal["system_prompt"] + json.dumps(proposal.get("fewshots", []))).lower()
    # reject anything that smells like hard-coding to the tasks
    for term in forbidden_terms():
        if term in text:
            raise ValueError(f"proposal mentions task-specific text: {term!r}")
    return proposal


def write_version(old, new, proposal, before):
    """Save the new artifact folder and add an entry to artifacts/CHANGELOG.md."""
    shutil.copytree(config.ARTIFACTS_DIR / old, config.ARTIFACTS_DIR / new)
    folder = config.ARTIFACTS_DIR / new
    (folder / "system_prompt.md").write_text(proposal["system_prompt"].strip() + "\n", encoding="utf-8")
    (folder / "fewshots.json").write_text(json.dumps(proposal.get("fewshots", []), indent=2), encoding="utf-8")

    old_prompt = (config.ARTIFACTS_DIR / old / "system_prompt.md").read_text(encoding="utf-8").splitlines()
    diff = "\n".join(difflib.unified_diff(old_prompt, proposal["system_prompt"].strip().splitlines(),
                                          f"{old}/system_prompt.md", f"{new}/system_prompt.md", lineterm=""))
    scores = ", ".join(f"{m} {before[m]:.2f}" for m in METRICS if before[m] is not None)
    entry = (f"\n## {new} (from {old})\n\n**Why:** {proposal['why']}\n\n"
             f"**Train scores of {old} that triggered it:** {scores}, pass rate {before['pass_rate']:.2f}\n\n"
             f"```diff\n{diff}\n```\n")
    changelog = config.ARTIFACTS_DIR / "CHANGELOG.md"
    if not changelog.exists():
        changelog.write_text("# Artifact change log\n\nv0 is the hand-written baseline.\n", encoding="utf-8")
    with changelog.open("a", encoding="utf-8") as f:
        f.write(entry)


def improve(llm, start="v0"):
    """Run the loop: evaluate on train, learn from failures, make a new version. Returns the last version."""
    # start clean: remove versions made by an earlier run so reruns don't clash
    for folder in config.ARTIFACTS_DIR.glob("v*"):
        if folder.is_dir() and int(folder.name[1:]) > int(start[1:]):
            shutil.rmtree(folder)
    (config.ARTIFACTS_DIR / "CHANGELOG.md").unlink(missing_ok=True)

    current = start
    for i in range(config.IMPROVE_ITERATIONS + 1):
        records = run_split(current, "train", llm)
        before = summarize(records)
        print(f"{current} on train: pass rate {before['pass_rate']:.2f}")
        failures = collect_failures(records)
        # stop after the last evaluation, or early if nothing is failing
        if i == config.IMPROVE_ITERATIONS or not failures:
            break

        prompt = (config.ARTIFACTS_DIR / current / "system_prompt.md").read_text(encoding="utf-8").strip()
        fewshots = json.loads((config.ARTIFACTS_DIR / current / "fewshots.json").read_text(encoding="utf-8"))
        proposal = None
        if llm.name != "MOCK":
            try:
                proposal = propose_with_llm(prompt, fewshots, failures, llm)
            except Exception as e:
                # bad JSON, hard-coded text or an LLM error: fall back to the rule table
                log.error(f"LLM proposal rejected, using offline rules: {e}")
        if proposal is None:
            proposal = propose_offline(prompt, failures)
        if proposal is None:
            print("No new rule to add, stopping early.")
            break

        new = f"v{int(current[1:]) + 1}"
        write_version(current, new, proposal, before)
        print(f"Created {new}: {proposal['why']}")
        current = new
    return current
