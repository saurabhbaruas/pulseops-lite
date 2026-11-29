"""Runs an artifact version over a task split, grades every run, and writes the metrics report."""
import json
import shutil
from concurrent.futures import ThreadPoolExecutor

import config
from pulseops.agent import load_artifact, run_agent
from pulseops.grader import METRICS, grade_run
from pulseops.logger import get_logger
from pulseops.tools import ToolBox

log = get_logger()


def load_tasks(split):
    """Read tasks/<split>.jsonl, one JSON task per line."""
    try:
        lines = (config.TASKS_DIR / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]
    except (OSError, json.JSONDecodeError) as e:
        log.error(f"Could not load tasks for split {split}: {e}")
        raise RuntimeError(f"Could not load tasks for split {split}: {e}")


def run_split(version, split, llm):
    """Run every task of a split RUNS_PER_TASK times. Saves one trace+grade file per run."""
    artifact = load_artifact(version)
    out_dir = config.RESULTS_DIR / f"{version}_{split}"
    # start from a clean folder so old runs never mix with new ones
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True)

    def one_run(job):
        task, run_no = job
        try:
            # the agent only gets the prompt, never the expected answers or the task id
            trace = run_agent(task["prompt"], ToolBox(task.get("fault")), llm, artifact)
            record = {"task_id": task["id"], "category": task["category"], "run": run_no,
                      "trace": trace, "grade": grade_run(task, trace)}
            (out_dir / f"{task['id']}_run{run_no}.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
            return record
        except Exception as e:
            # one broken run must not kill the whole evaluation
            log.error(f"Run failed for {task['id']} run {run_no}: {e}")
            return None

    jobs = [(t, r) for t in load_tasks(split) for r in range(1, config.RUNS_PER_TASK + 1)]
    with ThreadPoolExecutor(config.WORKERS) as pool:
        records = [r for r in pool.map(one_run, jobs) if r]
    log.info(f"Finished {version} on {split}: {len(records)}/{len(jobs)} runs")
    return records


def load_records(version, split):
    """Read back the saved runs of a version/split."""
    folder = config.RESULTS_DIR / f"{version}_{split}"
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]


def regrade_all():
    """Re-score every saved run with the current grader. No LLM calls, so it is free and fast."""
    tasks = {t["id"]: t for split in ("train", "dev") for t in load_tasks(split)}
    for path in config.RESULTS_DIR.glob("*/*.json"):
        record = json.loads(path.read_text(encoding="utf-8"))
        record["grade"] = grade_run(tasks[record["task_id"]], record["trace"])
        path.write_text(json.dumps(record, indent=2), encoding="utf-8")


def summarize(records):
    """Average every metric across runs, plus pass rate, tokens and latency."""
    n = len(records)
    summary = {"runs": n, "backend": records[0]["trace"]["backend"] if n else "n/a"}
    for metric in METRICS:
        values = [r["grade"]["scores"][metric] for r in records if r["grade"]["scores"][metric] is not None]
        summary[metric] = sum(values) / len(values) if values else None
    summary["pass_rate"] = sum(r["grade"]["passed"] for r in records) / n if n else 0
    summary["avg_steps"] = sum(len(r["trace"]["steps"]) for r in records) / n if n else 0
    summary["avg_tokens"] = sum(r["trace"]["tokens"] for r in records) / n if n else 0
    summary["avg_latency_s"] = sum(r["trace"]["latency_s"] for r in records) / n if n else 0
    summary["total_tokens"] = sum(r["trace"]["tokens"] for r in records)
    return summary


def _fmt(value):
    """Format a metric value for the report table."""
    return "n/a" if value is None else f"{value:.2f}"


def write_report(base, final):
    """Create metrics_report.md comparing the baseline and final versions on train and dev."""
    out = ["# Metrics report", ""]
    mock = False
    for split in ("train", "dev"):
        a, b = summarize(load_records(base, split)), summarize(load_records(final, split))
        mock = mock or a["backend"] == "MOCK"
        out += [f"## {split} split ({a['runs']} runs each, {config.RUNS_PER_TASK} runs per task)", "",
                f"| Metric | Baseline ({base}) | Final ({final}) | Change |", "|---|---|---|---|"]
        for metric in METRICS + ["pass_rate"]:
            delta = "n/a" if a[metric] is None or b[metric] is None else f"{b[metric] - a[metric]:+.2f}"
            out.append(f"| {metric} | {_fmt(a[metric])} | {_fmt(b[metric])} | {delta} |")
        out += [f"| avg steps | {a['avg_steps']:.1f} | {b['avg_steps']:.1f} | |",
                f"| avg tokens | {a['avg_tokens']:.0f} | {b['avg_tokens']:.0f} | |",
                f"| avg latency (s) | {a['avg_latency_s']:.2f} | {b['avg_latency_s']:.2f} | |", ""]
        tokens = a["total_tokens"] + b["total_tokens"]
        cost = tokens / 1000 * config.COST_PER_1K_TOKENS
        out += [f"Model: **{a['backend']}**. Tokens used for these two columns: {tokens}. Cost: ${cost:.2f}.", ""]

    # list what still fails in the final version, so the report is honest
    out += [f"## What still fails in {final}", ""]
    for split in ("train", "dev"):
        failing = {}
        for r in load_records(final, split):
            if not r["grade"]["passed"]:
                failing.setdefault(r["task_id"], []).append(r["grade"]["critique"])
        for task_id, critiques in failing.items():
            out.append(f"- {split} {task_id} (failed {len(critiques)} run(s)): {critiques[0]}")
    if out[-1] == "":
        out.append("- nothing, every run passed")
    if mock:
        out = out[:1] + ["", "> **These results are MOCK.** The real LLM was not reachable, "
                         "so a rule-based stand-in was used. See NOTES.md.", ""] + out[1:]
    (config.ROOT / "metrics_report.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    return config.ROOT / "metrics_report.md"
