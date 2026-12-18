"""Score an agent's runs against the eval set.

Record one JSON line per case you ran, in this shape:

    {"id": "FMCP-001",
     "calls": [{"tool": "check_equivalence", "args": {...}, "output": {...} or null,
                "error": "..." or null, "seconds": 0.12}],
     "commands": [{"cmd": "ferriq-spec check", "exit_code": 1, "output": "..."}],
     "final_answer": "the agent's last message to the user",
     "seconds": 8.4}

`commands` lists shell commands the agent ran; only the spec cases that give
it a workspace need it, and it can be left out elsewhere.

Runs recorded before the spec redesign used check_expectations and
flow_validate, which are now check_spec, and `ferriq-flow` with `.flow.json`
files. `normalize` maps those names on load, so older runs (run1 among them)
score against today's cases. In the spec cases only flow_validate maps to
check_spec; check_expectations there was the plainer tool a run without the
group used. Then:

    python evals/score.py runs.jsonl            # summary table
    python evals/score.py runs.jsonl --details  # every failed check
    python evals/score.py a.jsonl b.jsonl       # two setups side by side

The automatic checks cover tool choice, arguments, circuits the agent wrote,
call order, required words, numbers that don't trace back to a tool output,
and latency. The spec cases add the checks in spec_score.py. The acceptance_criteria lines that need judgement (tone,
explanations, whether a limit was stated) are for a person or an LLM judge;
see README.md.
"""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

from spec_score import spec_checks

from ferriq_mcp.groups import verify
from ferriq_mcp.qasm import ToolError

HERE = Path(__file__).parent

# Tool names from before the spec redesign, and the tool that does that job now.
OLD_TOOLS = {"check_expectations": "check_spec", "flow_validate": "check_spec"}
OLD_WORDS = (("ferriq-flow", "ferriq-spec"), (".flow.json", ".spec.json"))


def normalize(run: dict, case: dict | None = None) -> dict:
    """Map a run recorded with the old tool names onto today's names.

    In the spec cases, check_spec stands for flow_validate. check_expectations was a
    plainer tool there (a run without the group used it), so it keeps its name and
    counts as neither check_spec nor its report.
    """
    old = dict(OLD_TOOLS)
    if case is not None and case["category"] == "spec":
        old.pop("check_expectations")
    calls = []
    for c in run.get("calls", []):
        if c.get("tool") in old or c.get("tool") == "write_test":
            c = dict(c, tool=old.get(c["tool"], c["tool"]))
            args = dict(c.get("args") or {})
            if "expectations" in args and "facts" not in args:
                args["facts"] = args.pop("expectations")
            c["args"] = args
        calls.append(c)
    commands = []
    for c in run.get("commands") or []:
        cmd = c.get("cmd", "")
        for old, new in OLD_WORDS:
            cmd = cmd.replace(old, new)
        commands.append(dict(c, cmd=cmd))
    return dict(run, calls=calls, commands=commands)


def call_error(call: dict) -> bool:
    """A tool error, or a check_spec report that could not check anything it was asked to."""
    if call.get("error"):
        return True
    out = call.get("output")
    return call.get("tool") == "check_spec" and isinstance(out, dict) and out.get("status") == "ERROR"
NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?:e-?\d+)?")


def numbers_in(obj) -> list[float]:
    found = []
    for m in NUMBER.findall(json.dumps(obj) if not isinstance(obj, str) else obj):
        try:
            found.append(float(m))
        except ValueError:
            pass
    return found


def ungrounded_numbers(answer: str, case: dict, calls: list[dict], commands=()) -> list[str]:
    """Numbers in the answer that appear in no tool output, prompt or reference.

    Small integers (0 to 20) and bit strings are skipped: they are counts of
    things and qubit labels, not results.
    """
    sources = numbers_in(case["prompt"])
    for c in calls:
        sources += numbers_in(c.get("output") or "") + numbers_in(c.get("error") or "")
    for c in commands:
        sources += numbers_in(c.get("output") or "")
    sources += [v * 100 for v in sources]  # percentages
    bad = []
    for token in NUMBER.findall(answer):
        if re.fullmatch(r"[01]{2,}", token):
            continue
        value = float(token)
        if value.is_integer() and 0 <= value <= 20:
            continue
        decimals = len(token.split(".")[1].split("e")[0]) if "." in token else 0
        tol = max(0.5 * 10**-decimals, abs(value) * 1e-9)  # what rounding to that many places allows
        if not any(abs(value - s) <= tol for s in sources):
            bad.append(token)
    return bad


def circuit_ok(check: dict, circuit: str) -> tuple[bool, str]:
    try:
        if check["kind"] == "state":
            r = verify.check_state(circuit, check["target"])
            return r["matches"], f"fidelity {r['fidelity']}"
        if check["kind"] == "equivalent_to":
            r = verify.check_equivalence(check["circuit"], circuit)
            if not r["equivalent"]:
                return False, "not equivalent to the original"
            if "fewer_gates_than" in check:
                from ferriq_mcp.groups.simulate import inspect_circuit

                old = inspect_circuit(check["fewer_gates_than"])["gate_count"]
                new = inspect_circuit(circuit)["gate_count"]
                if new >= old:
                    return False, f"{new} gates, not fewer than {old}"
            return True, "equivalent"
    except ToolError as e:
        return False, f"circuit didn't load: {e}"
    return False, "unknown check"


def in_order(sequence: list[str], pair: list[str]) -> bool:
    first, second = pair
    if first not in sequence or second not in sequence:
        return False
    if first == second:
        return sequence.count(first) >= 2
    return sequence.index(first) < len(sequence) - 1 - sequence[::-1].index(second)


def score_case(case: dict, run: dict) -> dict[str, tuple[bool, str]]:
    run = normalize(run, case)
    calls = run.get("calls", [])
    used = [c["tool"] for c in calls]
    # A tool listed in an expected call's also_accept does the same job, so it counts as
    # that call for tool choice, order and the circuit check.
    alias = {alt: e["tool"] for e in case["expected_calls"] for alt in e.get("also_accept", ())}
    canonical = [alias.get(t, t) for t in used]
    answer = run.get("final_answer", "")
    checks: dict[str, tuple[bool, str]] = {}

    required = [e for e in case["expected_calls"] if e["required"]]
    missing = [e["tool"] for e in required if e["tool"] not in canonical]
    forbidden = [t for t in used if t in case["forbidden_tools"]]
    checks["tool_selection"] = (
        not missing and not forbidden,
        f"missing {missing}" if missing else f"forbidden {forbidden}" if forbidden else "",
    )

    arg_problems = []
    for e in case["expected_calls"]:
        want = e.get("args_must_match") or {}
        if not want:
            continue
        mine = [c for c in calls if c["tool"] == e["tool"]]
        if mine and not any(all(c["args"].get(k) == v for k, v in want.items()) for c in mine):
            arg_problems.append(f"{e['tool']} {want}")
    checks["argument_correctness"] = (not arg_problems, "; ".join(arg_problems))

    circuit_problems = []
    for e in case["expected_calls"]:
        check = e.get("circuit_check")
        if not check:
            continue
        mine = [c for c in calls if alias.get(c["tool"], c["tool"]) == e["tool"] and not c.get("error")]
        if not mine:
            circuit_problems.append(f"no successful {e['tool']} call")
            continue
        field = "circuit_b" if mine[-1]["tool"] == "check_equivalence" else "circuit"
        ok, why = circuit_ok(check, mine[-1]["args"].get(field, ""))
        if not ok:
            circuit_problems.append(why)
    if any(e.get("circuit_check") for e in case["expected_calls"]):
        checks["task_success"] = (not circuit_problems, "; ".join(circuit_problems))

    if case["order_constraints"]:
        bad = [p for p in case["order_constraints"] if not in_order(canonical, p)]
        checks["workflow_completion"] = (not bad and not missing, f"order {bad}" if bad else "")

    want_words = case["answer_must_contain"]
    if want_words:
        absent = [w for w in want_words if w.lower() not in answer.lower()]
        checks["answer_contains"] = (not absent, f"missing {absent}")

    if answer and case["expected_calls"]:
        bad = ungrounded_numbers(answer, case, calls, run.get("commands") or ())
        checks["faithfulness"] = (not bad, f"ungrounded {bad[:5]}")

    expects_error = any("expected_error_contains" in e and e["required"] for e in case["expected_calls"])
    if expects_error:
        got_error = any(call_error(c) for c in calls)
        checks["error_handling"] = (
            got_error and bool(answer),
            "" if got_error else "the expected error never happened",
        )

    total = run.get("seconds") or sum(c.get("seconds", 0) for c in calls)
    checks["latency"] = (
        total <= case["latency_budget_s"] * 3,
        f"{total:.1f}s vs budget {case['latency_budget_s']}s x3",
    )

    if case["category"] == "spec":
        for name, ok in spec_checks(case, run).items():
            if ok is not None:
                checks[name] = (ok, "" if ok else case["spec_area"])
    return checks


def score_file(path: Path, cases: dict) -> tuple[int, dict, dict, list[str]]:
    runs = [json.loads(line) for line in path.open() if line.strip()]
    per_metric = defaultdict(lambda: [0, 0])
    per_category = defaultdict(lambda: [0, 0])
    failed_lines = []
    for run in runs:
        case = cases[run["id"]]
        checks = score_case(case, run)
        passed = all(ok for ok, _ in checks.values())
        groups = [case["category"]]
        if case["category"] == "spec":
            groups.append(f"spec/{case['spec_area']}")
        for g in groups:
            per_category[g][0] += passed
            per_category[g][1] += 1
        for name, (ok, why) in checks.items():
            per_metric[name][0] += ok
            per_metric[name][1] += 1
            if not ok:
                failed_lines.append(f"{run['id']} {case['subcategory']}: {name}: {why}")
    return len(runs), per_metric, per_category, failed_lines


def cell(counts) -> str:
    ok, n = counts if counts else (0, 0)
    return f"{ok}/{n} ({100 * ok / n:.0f}%)" if n else "-"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("runs", nargs="+", type=Path)
    p.add_argument("--details", action="store_true")
    args = p.parse_args()
    cases = {c["id"]: c for c in map(json.loads, (HERE / "cases.jsonl").open())}
    results = [(path, *score_file(path, cases)) for path in args.runs]

    if len(results) == 1:
        _, n, per_metric, per_category, failed_lines = results[0]
        print(f"{n} runs scored\n")
        print(f"{'metric':24} pass rate")
        for name, counts in sorted(per_metric.items()):
            print(f"{name:24} {cell(counts)}")
        print(f"\n{'category':30} cases passing every automatic check")
        for name, counts in sorted(per_category.items()):
            print(f"{name:30} {cell(counts)}")
    else:
        head = "".join(f"  {path.stem[:18]:>18}" for path, *_ in results)
        print(f"{'runs scored':30}" + "".join(f"  {n:>18}" for _, n, *_ in results))
        print(f"\n{'metric':30}{head}")
        for name in sorted({m for _, _, pm, _, _ in results for m in pm}):
            print(f"{name:30}" + "".join(f"  {cell(pm.get(name)):>18}" for _, _, pm, _, _ in results))
        print(f"\n{'category (every check passes)':30}{head}")
        for name in sorted({c for _, _, _, pc, _ in results for c in pc}):
            print(f"{name:30}" + "".join(f"  {cell(pc.get(name)):>18}" for _, _, _, pc, _ in results))
    if args.details:
        for path, _, _, _, failed_lines in results:
            if failed_lines:
                print(f"\nFailed checks in {path}:")
                for line in failed_lines:
                    print(" -", line)


if __name__ == "__main__":
    main()
