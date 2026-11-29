"""The agent loop, written by hand: ask the LLM, run the tools it wants, feed results back, repeat."""
import json
import time

import config
from pulseops.llm import LLMError
from pulseops.logger import get_logger

log = get_logger()


def latest_version():
    """Name of the newest artifact folder, e.g. 'v2'."""
    versions = [p.name for p in config.ARTIFACTS_DIR.glob("v*") if p.is_dir()]
    return max(versions, key=lambda v: int(v[1:]))


def load_artifact(version):
    """Load the prompt, few-shot examples and tool descriptions of one artifact version."""
    folder = config.ARTIFACTS_DIR / version
    try:
        prompt = (folder / "system_prompt.md").read_text(encoding="utf-8").strip()
        fewshots = json.loads((folder / "fewshots.json").read_text(encoding="utf-8"))
        tools = json.loads((folder / "tools.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        log.error(f"Could not load artifact {version}: {e}")
        raise RuntimeError(f"Could not load artifact {version}: {e}")
    # few-shot examples are simply added to the end of the system prompt
    for shot in fewshots:
        prompt += f"\n\nExample:\nUser: {shot['user']}\nAssistant: {shot['assistant']}"
    return {"version": version, "system_prompt": prompt, "tools": tools}


def run_agent(prompt, toolbox, llm, artifact):
    """Answer one question and return the full trace of what happened."""
    messages = [{"role": "system", "content": artifact["system_prompt"]},
                {"role": "user", "content": prompt}]
    trace = {"version": artifact["version"], "backend": llm.name, "prompt": prompt,
             "steps": [], "final_answer": "", "stop_reason": "", "tokens": 0, "latency_s": 0.0}
    # how many times each exact tool call (name + arguments) has been executed
    attempts = {}

    for step_no in range(1, config.MAX_STEPS + 1):
        started = time.time()
        try:
            reply = llm.chat(messages, artifact["tools"])
        except LLMError as e:
            log.error(f"LLM failed at step {step_no}: {e}")
            trace["stop_reason"] = "llm_error"
            return trace
        step = {"step": step_no, "content": reply["content"], "tokens": reply["tokens"],
                "latency_s": round(time.time() - started, 3), "tool_calls": []}
        trace["steps"].append(step)
        trace["tokens"] += reply["tokens"]
        trace["latency_s"] = round(trace["latency_s"] + step["latency_s"], 3)

        # give every call an id so its result can be matched back to it
        calls = reply["tool_calls"]
        for i, call in enumerate(calls):
            call["id"] = f"call_{step_no}_{i}"
        assistant_msg = {"role": "assistant", "content": reply["content"]}
        if calls:
            assistant_msg["tool_calls"] = [
                {"id": c["id"], "function": {"name": c["name"], "arguments": c["arguments"]}} for c in calls]
        messages.append(assistant_msg)

        # no tool calls means the model is done and this is the final answer
        if not calls:
            trace["final_answer"] = reply["content"]
            trace["stop_reason"] = "final_answer"
            return trace

        # the model may ask for several tools in one turn, answer every one of them
        for call in calls:
            args = call["arguments"] if isinstance(call["arguments"], dict) else {}
            key = call["name"] + json.dumps(args, sort_keys=True)
            attempts[key] = attempts.get(key, 0) + 1
            if attempts[key] > config.MAX_CALL_ATTEMPTS:
                # stop endless retries, tell the model to wrap up
                result = {"error": "retry_limit_reached: stop retrying and answer with what you have"}
            else:
                result = toolbox.run(call["name"], args)
            step["tool_calls"].append({"id": call["id"], "name": call["name"], "arguments": args, "result": result})
            messages.append({"role": "tool", "tool_call_id": call["id"], "tool_name": call["name"],
                             "content": json.dumps(result)})

    # we only get here if the loop used up every step without a final answer
    trace["stop_reason"] = "max_steps"
    log.warning(f"Step cap reached for prompt: {prompt[:60]}")
    return trace
