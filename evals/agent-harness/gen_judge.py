"""Build one judge-input bundle per case for the LLM-judge pass.

Each bundle pairs the prompt, the agent's run (from $OUT/runs.jsonl), the acceptance
criteria, and the reference outputs the judge grades against. Writes
$OUT/judge_inputs/<id>.json. The judge reads a bundle and writes $OUT/verdicts/<id>.json
per JUDGE_INSTRUCTIONS.md.
"""
import json, os
from _paths import CASES, RUNS, JUDGE_INPUTS, VERDICTS

os.makedirs(JUDGE_INPUTS, exist_ok=True)
os.makedirs(VERDICTS, exist_ok=True)

cases = {c["id"]: c for c in map(json.loads, open(CASES))}
runs = {r["id"]: r for r in map(json.loads, open(RUNS))}

for cid in sorted(cases):
    c = cases[cid]; r = runs.get(cid, {"calls": [], "final_answer": ""})
    ref = [{
        "tool": e.get("tool"),
        "required": e.get("required"),
        "reference_output": e.get("reference_output"),
        "expected_error_contains": e.get("expected_error_contains"),
        "args_must_match": e.get("args_must_match") or {},
    } for e in c.get("expected_calls", [])]
    bundle = {
        "id": cid, "category": c["category"], "subcategory": c["subcategory"],
        "golden": c.get("golden", False), "tolerance": c.get("tolerance", 1e-6),
        "forbidden_tools": c.get("forbidden_tools", []),
        "prompt": c["prompt"], "acceptance_criteria": c.get("acceptance_criteria", []),
        "reference_calls": ref,
        # spec cases: what their extra checks are graded against
        **{k: c[k] for k in ("spec_area", "required_coverage", "hidden_spec", "claim_checks",
                             "expected_answer", "expected_check", "spec_must_change") if k in c},
        "run": {"calls": r.get("calls", []), "commands": r.get("commands", []),
                "final_answer": r.get("final_answer", "")},
    }
    with open(os.path.join(JUDGE_INPUTS, cid + ".json"), "w") as f:
        json.dump(bundle, f, indent=2)

print(f"wrote {len(cases)} judge-input bundles to {JUDGE_INPUTS}")
