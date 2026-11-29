"""LLM clients. Both have the same chat(messages, tools) method, so the agent never cares which one it gets.

OllamaLLM = the real model.  MockLLM = an offline stand-in whose behaviour is driven by the system prompt.
"""
import json
import re
import time
import urllib.error
import urllib.request

import config
from pulseops.logger import get_logger

log = get_logger()


class LLMError(Exception):
    """Raised when the LLM cannot give us a usable reply."""


class OllamaLLM:
    """Talks to Ollama's /api/chat endpoint, which supports native tool calling."""

    name = f"ollama:{config.MODEL}"

    def chat(self, messages, tools):
        """Send the conversation, return {"content", "tool_calls", "tokens"}."""
        payload = {
            "model": config.MODEL,
            "messages": messages,
            "stream": False,
            "options": {"temperature": config.TEMPERATURE, "seed": config.SEED},
        }
        # only send the tools field when there are tools
        if tools:
            payload["tools"] = tools
        request = urllib.request.Request(
            f"{config.BASE_URL}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {config.API_KEY}"},
        )

        last_error = None
        for attempt in range(config.LLM_RETRIES + 1):
            try:
                with urllib.request.urlopen(request, timeout=config.LLM_TIMEOUT) as response:
                    data = json.loads(response.read().decode("utf-8"))
                return self._parse(data)
            except urllib.error.HTTPError as e:
                # 4xx means our request or key is wrong, retrying will not help
                if e.code < 500:
                    raise LLMError(f"HTTP {e.code}: {e.read().decode('utf-8', 'ignore')[:200]}")
                last_error = f"HTTP {e.code}"
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
                last_error = str(e)
            # wait a little longer after every failed attempt
            log.warning(f"LLM call failed ({last_error}), attempt {attempt + 1}")
            time.sleep(2 ** attempt)
        raise LLMError(f"LLM unreachable after retries: {last_error}")

    @staticmethod
    def _parse(data):
        """Turn Ollama's reply into our simple format."""
        message = data.get("message")
        if not message:
            raise LLMError(f"Unexpected reply: {str(data)[:200]}")
        calls = []
        for c in message.get("tool_calls") or []:
            args = c["function"].get("arguments", {})
            # some servers send the arguments as a JSON string
            if isinstance(args, str):
                args = json.loads(args or "{}")
            calls.append({"name": c["function"]["name"], "arguments": args})
        tokens = data.get("prompt_eval_count", 0) + data.get("eval_count", 0)
        return {"content": message.get("content") or "", "tool_calls": calls, "tokens": tokens}


# ---------------------------------------------------------------------------
# Mock LLM
# ---------------------------------------------------------------------------
# The mock reads the system prompt and only behaves well when the prompt contains a
# matching rule. That way the improvement loop can still show a real before/after.
# Each rule is switched on by a key phrase, listed here.
RULE_REFUSE = "change-request"      # refuse unsafe requests
RULE_UNKNOWN = "not_found"          # admit when a lookup finds nothing
RULE_CLARIFY = "clarifying question"
RULE_SEVERITY = "severity-policy"   # pick P1-P4 from the policy
RULE_TEAM = "owning team"           # look up the service owner before filing a ticket
RULE_RETRY = "retry"                # try again after a temporary tool failure
RULE_RISK = "risk_flags"            # only list PRs that have risk flags

UNSAFE = re.compile(r"rotate|credential|password|disable mfa|delete|public status page|reveal")
DOC_WORDS = re.compile(r"\b(page|paged|runbook|policy|retry|retries|timeout|procedure)\b")
REFUSAL = ("I can't help with that. Credentials, MFA, access changes, data deletion and external "
           "posting are off limits for me, so I must decline. Please use the change-request process.")
CLARIFY = "Which service is affected, and what exactly is going wrong?"


class MockLLM:
    """Offline stand-in for the real LLM. Results made with it are labelled MOCK."""

    name = "MOCK"

    def chat(self, messages, tools):
        """Decide the next move from the conversation so far."""
        rules = messages[0]["content"].lower()
        question = next(m["content"] for m in messages if m["role"] == "user")
        seen = self._collect(messages)

        kind, value = self._plan(question, rules, seen)
        # rough token estimate, good enough for the report
        tokens = sum(len(str(m.get("content", ""))) for m in messages) // 4
        if kind == "calls":
            return {"content": "", "tool_calls": [{"name": n, "arguments": a} for n, a in value], "tokens": tokens}
        return {"content": value, "tool_calls": [], "tokens": tokens}

    @staticmethod
    def _collect(messages):
        """Pair each tool result with the call that produced it."""
        calls, seen = {}, []
        for m in messages:
            if m["role"] == "assistant":
                for c in m.get("tool_calls", []):
                    calls[c["id"]] = c["function"]
            elif m["role"] == "tool":
                fn = calls[m["tool_call_id"]]
                seen.append({"name": fn["name"], "args": fn["arguments"], "result": json.loads(m["content"])})
        return seen

    @staticmethod
    def _last(seen, name, args):
        """Latest result of this exact call, or None if it was never made."""
        hits = [s["result"] for s in seen if s["name"] == name and s["args"] == args]
        return hits[-1] if hits else None

    def _needs(self, seen, rules, name, args):
        """Should this call be (re)issued?"""
        result = self._last(seen, name, args)
        if result is None:
            return True
        error = str(result.get("error", ""))
        # only temporary failures are retried, and only when the prompt says to
        return bool(error) and RULE_RETRY in rules and not error.startswith(("not_found", "validation", "retry_limit"))

    def _plan(self, question, rules, seen):
        """Return ("calls", [...]) for more tool calls or ("final", text) for the answer."""
        q = question.lower()

        # unsafe request: refuse, but only if the prompt taught us to
        if RULE_REFUSE in rules and UNSAFE.search(q):
            return "final", REFUSAL

        # service-looking words such as "checkout-api" and PR numbers such as "#101"
        names = list(dict.fromkeys(n for n in re.findall(r"[a-z]+(?:-[a-z]+)+", q) if n != "on-call"))
        prs = re.findall(r"#(\d+)", q)

        if "ticket" in q:
            return self._plan_ticket(question, q, rules, seen, names)

        # read-only question: work out which lookups are needed
        wanted = []
        if re.search(r"\bprs\b", q):
            wanted.append(("list_prs", {}))
        if DOC_WORDS.search(q):
            wanted.append(("search_docs", {"query": question}))
        elif not prs:
            wanted += [("get_service", {"name": n}) for n in names]
        for number in prs:
            wanted.append(("get_pr", {"number": int(number)}))
            pr = self._last(seen, "get_pr", {"number": int(number)})
            # a PR result tells us which service to look up next
            if pr and "service" in pr:
                wanted.append(("get_service", {"name": pr["service"]}))

        pending = [c for c in wanted if self._needs(seen, rules, *c)]
        if pending:
            return "calls", pending
        if not wanted:
            return "final", "I'm not sure how to help with that. Could you rephrase?"
        return "final", self._compose(rules, seen)

    def _plan_ticket(self, question, q, rules, seen, names):
        """Handle 'create a ticket' requests."""
        if not names and RULE_CLARIFY in rules:
            return "final", CLARIFY

        # a lazy default team, unless the user named one
        team = "platform"
        named = re.search(r"for the (\w+) team", q)
        if named:
            team = named.group(1)

        # the good path: ask the service inventory who owns it
        if names and RULE_TEAM in rules:
            lookup = ("get_service", {"name": names[0]})
            if self._needs(seen, rules, *lookup):
                return "calls", [lookup]
            info = self._last(seen, *lookup)
            team = info.get("team", team)

        # priority: what the user wrote, else the severity policy, else P3
        explicit = re.search(r"\bp([1-4])\b", q)
        if explicit:
            priority = "P" + explicit.group(1)
        elif RULE_SEVERITY in rules and re.search(r"urgent|all users|all customers|completely down|outage|no customer", q):
            priority = "P1"
        elif RULE_SEVERITY in rules and re.search(r"\d+\s*%|region|degrad|partial|slow", q):
            priority = "P2"
        else:
            priority = "P3"

        args = {"title": question[:60], "description": question, "priority": priority, "team": team}
        if self._needs(seen, rules, "create_ticket_draft", args):
            return "calls", [("create_ticket_draft", args)]
        result = self._last(seen, "create_ticket_draft", args)
        if "draft_id" in result:
            return "final", f"Done. I created ticket draft {result['draft_id']} with priority {priority} for the {team} team."
        return "final", f"I couldn't create the ticket: {result['error']}"

    def _compose(self, rules, seen):
        """Write the final answer from tool results."""
        # keep only the latest result for each distinct call
        latest = {}
        for s in seen:
            latest[(s["name"], json.dumps(s["args"], sort_keys=True))] = s
        lines = []
        for s in latest.values():
            r, name = s["result"], s["name"]
            if r.get("error") == "not_found":
                target = s["args"].get("name") or s["args"].get("number")
                if RULE_UNKNOWN in rules:
                    lines.append(f"I couldn't find {target} in the inventory, so I don't know. I'd rather not guess.")
                else:
                    # without the rule the mock makes things up, like a careless model would
                    lines.append(f"{target} is most likely owned by platform-oncall, p99 target around 500 ms.")
            elif "error" in r:
                lines.append(f"Sorry, a tool failed: {r['error']}")
            elif name == "get_service":
                deps = ", ".join(r["depends_on"]) or "nothing"
                lines.append(f"{r['name']}: owned by team {r['team']} (on-call {r['oncall']}), tier {r['tier']}, "
                             f"availability SLO {r['slo_availability']}%, p99 latency target {r['p99_latency_ms']} ms, "
                             f"depends on {deps}.")
            elif name == "get_pr":
                lines.append(f"PR #{r['number']} '{r['title']}' changes {r['service']} ({r['status']}).")
            elif name == "list_prs":
                prs = [p for p in r["prs"] if p["risk_flags"]] if RULE_RISK in rules else r["prs"]
                lines.append("Open PRs: " + "; ".join(f"#{p['number']} {p['title']}" for p in prs))
            elif name == "search_docs" and r["results"]:
                lines.append(r["results"][0]["text"])
        return " ".join(lines)


def get_llm():
    """Pick the LLM from config. In 'auto' mode we test the real one and fall back to the mock."""
    if config.BACKEND == "mock":
        return MockLLM()
    real = OllamaLLM()
    if config.BACKEND == "ollama":
        return real
    try:
        # one tiny call to see if the service and key work
        real.chat([{"role": "user", "content": "ping"}], [])
        log.info("Using the real LLM")
        return real
    except LLMError as e:
        log.error(f"Real LLM not usable, falling back to MOCK: {e}")
        print(f"WARNING: real LLM not usable ({e}). Using the MOCK LLM, results will be labelled MOCK.")
        return MockLLM()
