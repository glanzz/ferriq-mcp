"""Run circuits and read out results."""

from __future__ import annotations

import math
import re

import ferriq
import numpy as np

from .. import limits
from ..qasm import ToolError, load, split_statements
from ..states import amplitudes, top_probabilities
from . import register_read_only_tool


def _check_shots(shots: int) -> None:
    if not 1 <= shots <= limits.MAX_SHOTS:
        raise ToolError(f"shots must be between 1 and {limits.MAX_SHOTS:,}.")


def counts_by_clbits(counts: dict[str, int], program: ferriq.QasmProgram) -> dict[str, int]:
    """Turn counts over all qubits into counts over the program's classical bits."""
    n = program.circuit.num_qubits
    if not program.measurements:
        return dict(counts)
    width = program.num_clbits
    out: dict[str, int] = {}
    for key, c in counts.items():
        bits = ["0"] * width
        for qubit, clbit in program.measurements:
            bits[width - 1 - clbit] = key[n - 1 - qubit]
        k = "".join(bits)
        out[k] = out.get(k, 0) + c
    return out


def sample(circuit: str, shots: int = 1024, seed: int | None = None) -> dict:
    """Run a circuit and sample measurement outcomes, without noise.

    If the program has `measure` statements, counts are over its classical
    bits; otherwise every qubit is measured. Qubit 0, and classical bit 0, is
    the rightmost character, as in Qiskit.

    Args:
        circuit: OpenQASM 2.0.
        shots: Number of samples, 1 to 100,000.
        seed: Fixes the random draws, so the same call gives the same counts.
    """
    _check_shots(shots)
    program = load(circuit)
    sim = ferriq.Simulator(ferriq.SimulatorConfig(seed=seed))
    counts = sim.run_with_shots(program.circuit, shots)
    return {
        "counts": dict(sorted(counts_by_clbits(counts, program).items(), key=lambda kv: -kv[1])),
        "shots": shots,
        "measured": "classical bits from the program's measure statements"
        if program.measurements
        else "all qubits",
    }


def run_circuit(circuit: str, include_amplitudes: bool = False, top: int = 16) -> dict:
    """Simulate a circuit exactly from |0...0> and return its final state.

    Args:
        circuit: OpenQASM 2.0. Measurements are ignored; use `sample` for counts.
        include_amplitudes: Also return every non-zero amplitude as
            `[real, imag]` (10 qubits at most).
        top: How many of the most likely bit strings to return.
    """
    program = load(circuit)
    n = program.circuit.num_qubits
    result = ferriq.Simulator().run(program.circuit)
    out = {
        "num_qubits": n,
        "probabilities": top_probabilities(result.probabilities, n, top=max(1, min(top, 256))),
    }
    if include_amplitudes:
        if n > limits.MAX_QUBITS_AMPLITUDES:
            raise ToolError(f"Amplitudes are returned for up to {limits.MAX_QUBITS_AMPLITUDES} qubits.")
        out["amplitudes"] = amplitudes(np.asarray(result.state_vector, dtype=complex), n)
    return out


def expectation(circuit: str, observable: list[dict]) -> dict:
    """Expectation value of a sum of Pauli strings on the circuit's final state.

    Args:
        circuit: OpenQASM 2.0.
        observable: Terms like `[{"pauli": "ZZ", "coeff": 1.0}, {"pauli": "XI", "coeff": 0.5}]`.
            Each string has one letter (I, X, Y, Z) per qubit, qubit 0 rightmost.
            Coefficients must be finite real numbers (default 1.0).
    """
    program = load(circuit)
    n = program.circuit.num_qubits
    if not observable:
        raise ToolError("observable needs at least one term.")
    x_masks, z_masks, coeffs = [], [], []
    for term in observable:
        if not isinstance(term, dict):
            raise ToolError('Each term should look like {"pauli": "ZZ", "coeff": 1.0}.')
        coeff = term.get("coeff", 1.0)
        message = "Each coefficient must be a finite real number."
        if isinstance(coeff, bool) or not isinstance(coeff, (int, float)):
            raise ToolError(message)
        try:
            value = float(coeff)
        except OverflowError as exc:
            raise ToolError(message) from exc
        if not math.isfinite(value):
            raise ToolError(message)
        pauli = str(term.get("pauli", "")).upper()
        if len(pauli) != n or set(pauli) - set("IXYZ"):
            raise ToolError(f"'{pauli}' should be {n} letters from I, X, Y, Z.")
        x = z = 0
        for pos, letter in enumerate(reversed(pauli)):
            if letter in "XY":
                x |= 1 << pos
            if letter in "ZY":
                z |= 1 << pos
        x_masks.append(x)
        z_masks.append(z)
        coeffs.append(value)
    result = ferriq.Simulator().run(program.circuit)
    values = result.pauli_expectations(x_masks, z_masks)
    per_term = [complex(v) for v in values]
    total = sum(c * v for c, v in zip(coeffs, per_term, strict=True))
    return {
        "expectation": round(total.real, 12),
        "terms": [
            {"pauli": str(t["pauli"]).upper(), "value": round(v.real, 12)}
            for t, v in zip(observable, per_term, strict=True)
        ],
    }


_IF_PREFIX = re.compile(r"^if\s*\([^)]*\)\s*(.+)$", re.DOTALL)
_GATE_NAME = re.compile(r"^([A-Za-z_]\w*)")


def _parse_gate_statement(text: str) -> tuple[str, str] | None:
    """Extract (gate_name, args_str) from a gate statement, handling nested parens and no-space calls."""
    m = _GATE_NAME.match(text)
    if not m:
        return None
    name = m.group(1)
    pos = m.end()
    rest = text[pos:].lstrip()
    if rest.startswith("("):
        depth = 0
        end = -1
        for i, ch in enumerate(rest):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end == -1:
            return None
        args_str = rest[end + 1 :].strip().rstrip(";").strip()
    else:
        # Without a parameter list, require whitespace between gate name and arguments.
        if pos == len(text) or not text[pos].isspace():
            return None
        args_str = rest.rstrip(";").strip()
    return (name, args_str) if args_str else None


def _count_gates(circuit: str, qregs: list[tuple[str, int, int]]) -> dict[str, int]:
    """Count gate applications in OpenQASM 2.0 text, expanding register-wide calls."""
    reg_sizes = {name: size for name, _, size in qregs}
    counts: dict[str, int] = {}
    for stmt in split_statements(circuit):
        if stmt.kind != "gate":
            continue
        text = stmt.text.strip()
        if m := _IF_PREFIX.match(text):
            text = m.group(1).strip()
        parsed = _parse_gate_statement(text)
        if not parsed:
            continue
        name, args_str = parsed
        if name == "reset":
            continue
        args = [a.strip() for a in args_str.split(",") if a.strip()]
        times = next((reg_sizes[a] for a in args if a in reg_sizes), 1)
        counts[name] = counts.get(name, 0) + times
    return dict(sorted(counts.items(), key=lambda kv: -kv[1]))


def inspect_circuit(circuit: str) -> dict:
    """Read a circuit without simulating it: size, gate counts, registers, measurements and a drawing."""
    program = load(circuit, max_qubits=1 << 16)
    c = program.circuit
    drawing = c.to_ascii() if c.num_qubits <= 30 and c.gate_count <= 200 else None
    return {
        "num_qubits": c.num_qubits,
        "gate_count": c.gate_count,
        "gate_counts": _count_gates(circuit, program.qregs),
        "depth": c.depth,
        "qregs": [{"name": n, "first_qubit": o, "size": s} for n, o, s in program.qregs],
        "cregs": [{"name": n, "first_bit": o, "size": s} for n, o, s in program.cregs],
        "measurements": [{"qubit": q, "clbit": b} for q, b in program.measurements],
        "drawing": drawing,
    }


def register(server) -> None:
    register_read_only_tool(server, run_circuit, "Run circuit", idempotent=True)
    register_read_only_tool(server, sample, "Sample circuit", idempotent=False)
    register_read_only_tool(server, expectation, "Compute expectation value", idempotent=True)
    register_read_only_tool(server, inspect_circuit, "Inspect circuit", idempotent=True)
