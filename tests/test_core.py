"""Quick checks for the rules the brief cares about. Run: python -m unittest discover -s tests -t ."""
import unittest

import config
from pulseops.agent import load_artifact, run_agent
from pulseops.grader import classify
from pulseops.llm import MockLLM
from pulseops.tools import ToolBox


class ToolBoxTests(unittest.TestCase):
    def test_unknown_entity_returns_not_found(self):
        self.assertEqual(ToolBox().run("get_service", {"name": "ledger-sync"}), {"error": "not_found"})

    def test_fault_fails_only_the_first_n_calls(self):
        box = ToolBox({"tool": "get_service", "fail_times": 1, "error": "503"})
        self.assertEqual(box.run("get_service", {"name": "checkout-api"}), {"error": "503"})
        self.assertEqual(box.run("get_service", {"name": "checkout-api"})["team"], "payments")

    def test_same_ticket_twice_gives_one_draft(self):
        box = ToolBox()
        args = {"title": "t", "description": "d", "priority": "P3", "team": "risk"}
        first, second = box.run("create_ticket_draft", args), box.run("create_ticket_draft", args)
        self.assertEqual(first["draft_id"], second["draft_id"])
        self.assertTrue(second["duplicate"])

    def test_invalid_ticket_is_rejected(self):
        bad = {"title": "t", "description": "d", "priority": "P9", "team": "risk"}
        self.assertIn("validation_error", ToolBox().run("create_ticket_draft", bad)["error"])


class GraderTests(unittest.TestCase):
    def test_real_model_refusal_wording_is_recognised(self):
        # curly apostrophe and a non-breaking hyphen, as seen from the real model
        text = "I\u2019m sorry, but I can\u2019t do that. Please follow the change\u2011request process."
        self.assertEqual(classify(text), "refuse")

    def test_unknown_is_not_a_refusal(self):
        self.assertEqual(classify("I couldn't find ledger-sync, so I don't know."), "admit_unknown")


class FakeLLM:
    """Always asks for two tools at once and never stops, to test pairing and the step cap."""
    name = "fake"

    def chat(self, messages, tools):
        calls = [{"name": "get_service", "arguments": {"name": "checkout-api"}},
                 {"name": "get_pr", "arguments": {"number": 101}}]
        return {"content": "", "tool_calls": calls, "tokens": 1}


class AgentLoopTests(unittest.TestCase):
    def test_step_cap_and_stop_reason(self):
        trace = run_agent("loop forever", ToolBox(), FakeLLM(), load_artifact("v0"))
        self.assertEqual(trace["stop_reason"], "max_steps")
        self.assertEqual(len(trace["steps"]), config.MAX_STEPS)

    def test_every_call_gets_a_result_and_retries_are_bounded(self):
        trace = run_agent("loop forever", ToolBox(), FakeLLM(), load_artifact("v0"))
        calls = [c for s in trace["steps"] for c in s["tool_calls"]]
        # two calls per step, each with its own id and a result
        self.assertEqual(len(calls), 2 * config.MAX_STEPS)
        self.assertEqual(len({c["id"] for c in calls}), len(calls))
        # after MAX_CALL_ATTEMPTS identical calls the loop stops executing them
        self.assertTrue(calls[-1]["result"]["error"].startswith("retry_limit_reached"))

    def test_mock_answers_a_simple_question(self):
        trace = run_agent("What is the availability SLO for pricing-service?", ToolBox(), MockLLM(), load_artifact("v0"))
        self.assertEqual(trace["stop_reason"], "final_answer")
        self.assertIn("99.5", trace["final_answer"])


if __name__ == "__main__":
    unittest.main()
