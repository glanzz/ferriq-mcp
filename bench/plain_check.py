"""A plain pass/fail check, the baseline for bench/overhead.py.

This is the logic of check_expectations, the tool check_spec replaced. It is
kept here, out of the server, so the overhead of check_spec's per-fact
results, coverage profile and spec can still be measured against it.
"""

from __future__ import annotations

import ferriq
import numpy as np

from ferriq_mcp.groups.simulate import expectation
from ferriq_mcp.groups.verify import check_equivalence, check_state
from ferriq_mcp.qasm import load


def _index(key: str, n: int) -> int:
    return int(str(key).replace(" ", ""), 2)


def _probabilities(program) -> np.ndarray:
    return np.asarray(ferriq.Simulator().run(program.circuit).probabilities, dtype=float)


def _check_one(circuit: str, program, exp: dict) -> bool:
    kind = exp.get("kind")
    tol = float(exp.get("tolerance", 1e-6))
    n = program.circuit.num_qubits
    if kind == "probabilities":
        probs = _probabilities(program)
        want = np.zeros_like(probs)
        for key, p in exp.get("values", {}).items():
            want[_index(key, n)] = float(p)
        return float(np.max(np.abs(probs - want))) <= tol
    if kind == "never":
        probs = _probabilities(program)
        return all(float(probs[_index(k, n)]) <= tol for k in exp.get("bitstrings", []))
    if kind == "state":
        return check_state(circuit, exp.get("values", {}), tolerance=tol)["matches"]
    if kind == "expectation":
        got = expectation(circuit, exp.get("observable", []))["expectation"]
        return abs(got - float(exp.get("value"))) <= tol
    if kind == "equivalent_to":
        return check_equivalence(circuit, exp.get("circuit", ""), tolerance=tol)["equivalent"]
    raise ValueError(f"Unknown kind '{kind}'.")


def plain_check(circuit: str, facts: list[dict]) -> dict:
    program = load(circuit)
    results = [_check_one(circuit, program, f) for f in facts]
    return {"all_passed": all(results), "results": results}
