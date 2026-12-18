"""Run the agent and judge steps of the harness with the Claude Code CLI.

Each case gets a fresh `claude -p` agent with only the ferriq MCP server attached, following
AGENT_INSTRUCTIONS.md; each judge batch gets a fresh agent following JUDGE_INSTRUCTIONS.md.
Run gen_scaffold.py first and gen_judge.py before `judge`. Cases that already have a report
(or verdict) are skipped, so an interrupted run can be resumed by running it again.

    python run_claude.py solve --model claude-sonnet-5 --tools all --ids FMCP-001:FMCP-200
    python run_claude.py judge --model claude-sonnet-5 --ids FMCP-001:FMCP-200

Needs `claude` on PATH and signed in, and ferriq-mcp installed in this Python.
"""

import argparse
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

from _paths import CASES, HERE, OUT, PROMPTS, REPORTS, VERDICTS, WORKSPACES

LOGS = os.path.join(OUT, "logs")


def case_ids(spec):
    ids = [json.loads(line)["id"] for line in open(CASES)]
    if not spec:
        return ids
    lo, _, hi = spec.partition(":")
    hi = hi or lo
    return [i for i in ids if lo <= i <= hi]


def instructions(name):
    with open(os.path.join(HERE, name)) as f:
        return f.read().replace("<OUT>", OUT)


def run(prompt, model, allowed, disallowed, log_name, mcp_config=None, timeout=1800):
    cmd = ["claude", "-p", prompt, "--model", model, "--allowedTools", *allowed]
    if disallowed:
        cmd += ["--disallowedTools", *disallowed]
    if mcp_config:
        cmd += ["--mcp-config", mcp_config, "--strict-mcp-config"]
    else:
        cmd += ["--strict-mcp-config"]
    try:
        p = subprocess.run(cmd, cwd=OUT, capture_output=True, text=True, timeout=timeout)
        text = p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        text = "TIMEOUT"
    with open(os.path.join(LOGS, log_name), "w") as f:
        f.write(text)
    return text.strip().splitlines()[-1] if text.strip() else "(no output)"


def solve(args):
    config = os.path.join(OUT, f"mcp-{args.tools.replace(',', '_')}.json")
    server = {"command": sys.executable, "args": ["-m", "ferriq_mcp", "--tools", args.tools]}
    with open(config, "w") as f:
        json.dump({"mcpServers": {"ferriq": server}}, f, indent=2)
    base = instructions("AGENT_INSTRUCTIONS.md")

    def one(cid):
        if os.path.exists(os.path.join(REPORTS, cid + ".json")):
            return f"{cid} skipped (report exists)"
        has_repo = os.path.isdir(os.path.join(WORKSPACES, cid))
        allowed = ["mcp__ferriq", "Read", "Write"] + (["Bash"] if has_repo else [])
        disallowed = ["WebFetch", "WebSearch", "Task", "Agent"] + ([] if has_repo else ["Bash"])
        prompt = f"{base}\n\nYour CASE ID: {cid}"
        return f"{cid}: " + run(prompt, args.model, allowed, disallowed, cid + ".solve.txt", config)

    todo = case_ids(args.ids)
    missing = [c for c in todo if not os.path.exists(os.path.join(PROMPTS, c + ".txt"))]
    if missing:
        sys.exit(f"no prompt files for {missing[0]}..; run gen_scaffold.py first")
    with ThreadPoolExecutor(args.jobs) as pool:
        for line in pool.map(one, todo):
            print(line, flush=True)


def judge(args):
    base = instructions("JUDGE_INSTRUCTIONS.md")
    todo = [c for c in case_ids(args.ids) if not os.path.exists(os.path.join(VERDICTS, c + ".json"))]
    batches = [todo[i : i + args.batch] for i in range(0, len(todo), args.batch)]

    def one(batch):
        prompt = f"{base}\n\nYour CASE IDs: {' '.join(batch)}"
        log = f"judge-{batch[0]}-{batch[-1]}.txt"
        return f"{batch[0]}..{batch[-1]}: " + run(
            prompt, args.model, ["Read", "Write"], ["Bash", "WebFetch", "WebSearch"], log
        )

    with ThreadPoolExecutor(args.jobs) as pool:
        for line in pool.map(one, batches):
            print(line, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="step", required=True)
    s = sub.add_parser("solve", help="run one agent per case")
    s.add_argument(
        "--tools",
        default="all",
        help="ferriq-mcp tool groups (default: all 13 tools; for example verify,simulate,hardware,tutor leaves out the spec group)",
    )
    j = sub.add_parser("judge", help="run the judge over the agent reports")
    j.add_argument("--batch", type=int, default=10, help="cases per judge agent")
    for q in (s, j):
        q.add_argument("--model", required=True, help="model passed to claude --model")
        q.add_argument("--ids", help="case range like FMCP-001:FMCP-200 (default: all cases)")
        q.add_argument("--jobs", type=int, default=4, help="agents run in parallel")
    args = p.parse_args()
    for d in (OUT, LOGS, REPORTS, VERDICTS):
        os.makedirs(d, exist_ok=True)
    {"solve": solve, "judge": judge}[args.step](args)


if __name__ == "__main__":
    main()
