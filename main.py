"""PulseOps Lite command line.

  python main.py ask "Who owns checkout-api?"   ask one question (or run with no question for a chat)
  python main.py run --version v0 --split dev   evaluate one artifact version on one split
  python main.py improve                        run the feedback loop on the train split
  python main.py report                         write metrics_report.md (v0 vs newest version)
  python main.py all                            baseline -> improve -> final -> report
"""
import argparse
import sys

import config
from pulseops.agent import latest_version, load_artifact, run_agent
from pulseops.evaluate import regrade_all, run_split, summarize, write_report
from pulseops.improver import improve
from pulseops.llm import get_llm
from pulseops.logger import get_logger
from pulseops.tools import ToolBox

log = get_logger()


def show_summary(version, split, records):
    """Print a short score line for one evaluation."""
    s = summarize(records)
    scores = "  ".join(f"{m}={s[m]:.2f}" for m in ("outcome", "tool_use", "policy", "groundedness", "efficiency", "recovery") if s[m] is not None)
    print(f"[{s['backend']}] {version} {split}: pass rate {s['pass_rate']:.2f} | {scores}")


def ask(llm, question, version):
    """Answer one question like a real user would see it: tools used, then the answer."""
    trace = run_agent(question, ToolBox(), llm, load_artifact(version))
    for step in trace["steps"]:
        for call in step["tool_calls"]:
            print(f"  -> {call['name']}({call['arguments']})")
    print(trace["final_answer"] or f"(no answer, run stopped: {trace['stop_reason']})")


def main():
    parser = argparse.ArgumentParser(description="PulseOps Lite")
    parser.add_argument("command", choices=["ask", "run", "improve", "report", "all"])
    parser.add_argument("question", nargs="?", help="question for the ask command")
    parser.add_argument("--version", default=None, help="artifact version, e.g. v0 (default: newest)")
    parser.add_argument("--split", default="dev", choices=["train", "dev"])
    args = parser.parse_args()

    try:
        # the report only reads saved files, so it does not need an LLM.
        # Saved runs are re-graded first, so a grader fix shows up without calling the LLM again
        if args.command == "report":
            regrade_all()
            print(f"Wrote {write_report('v0', latest_version())}")
            return

        llm = get_llm()
        version = args.version or latest_version()

        if args.command == "ask":
            if args.question:
                ask(llm, args.question, version)
            else:
                # no question given: simple chat until the user types exit
                print(f"PulseOps ({llm.name}, artifact {version}). Type 'exit' to quit.")
                while True:
                    question = input("\nYou: ").strip()
                    if question.lower() in ("exit", "quit", ""):
                        break
                    ask(llm, question, version)

        elif args.command == "run":
            show_summary(version, args.split, run_split(version, args.split, llm))

        elif args.command == "improve":
            print(f"Final version: {improve(llm)}")

        elif args.command == "all":
            # baseline on dev (v0 on train is measured at the start of the improve loop)
            show_summary("v0", "dev", run_split("v0", "dev", llm))
            final = improve(llm)
            show_summary(final, "dev", run_split(final, "dev", llm))
            print(f"Wrote {write_report('v0', final)}")

    except KeyboardInterrupt:
        print("\nStopped.")
    except Exception as e:
        # show a friendly message, the details go to logs/<date>/error.log
        log.exception(f"Command {args.command} failed: {e}")
        print(f"Something went wrong: {e}\nSee logs/ for details.")
        sys.exit(1)


if __name__ == "__main__":
    main()
