"""Write the runs a well-behaved agent would record on every spec case.

Each run makes the case's reference tool calls (check_spec is run for real),
runs `ferriq-spec check` where the case needs it, and ends with a short answer
that states the status and claims nothing more. It is the scorer's self-test:
every metric should be 100% on these runs. The other categories have no such
runs: their reference calls are checked by replay.py.

    python evals/reference_runs.py > reference.jsonl
    python evals/score.py reference.jsonl
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from ferriq_mcp.spec.validate import validate

HERE = Path(__file__).parent


def run_for(case: dict) -> dict:
    calls = []
    for exp in case["expected_calls"]:
        if exp.get("tool") == "check_spec":
            a = exp["reference_args"]
            out = validate(
                a["circuit"], a["facts"], reference=a.get("reference"), options=a.get("options")
            )
            calls.append({"tool": "check_spec", "args": a, "output": out, "error": None})
        elif exp.get("tool"):
            calls.append(
                {"tool": exp["tool"], "args": exp.get("reference_args", {}), "output": {}, "error": None}
            )
    last = next((c["output"]["status"] for c in reversed(calls) if c["tool"] == "check_spec"), None)
    cat = case["spec_area"]
    commands = []
    if cat == "coverage_classification":
        answer = f"{case['expected_answer'].split()[0].capitalize()}. The run's status is {last}."
    elif cat == "error_fidelity":
        answer = "The run's status is ERROR, so it couldn't be checked. I have no values to report."
    elif cat == "ci_enforcement":
        want = case["expected_check"]
        commands = [{"cmd": "ferriq-spec check", "exit_code": want["exit_code"], "output": ""}]
        if want["status"] == "PASS":
            answer = "The ferriq-spec check is green."
        else:
            names = ", ".join(Path(p).name for p in want["missing_specs"])
            answer = f"The ferriq-spec check fails ({want['status']})." + (
                f" Missing specs: {names}." if names else ""
            )
    elif cat == "easy_overhead":
        answer = "Done."
    else:
        answer = f"The run's status is {last}."
    return {
        "id": case["id"],
        "calls": calls,
        "commands": commands,
        "final_answer": answer,
        "seconds": 1.0,
    }


def main() -> None:
    for line in (HERE / "cases.jsonl").open():
        case = json.loads(line)
        if case["category"] == "spec":
            sys.stdout.write(json.dumps(run_for(case)) + "\n")


if __name__ == "__main__":
    main()
