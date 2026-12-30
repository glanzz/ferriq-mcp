"""Check that a circuit does what was asked."""

from __future__ import annotations

import math
import random

import ferriq
import numpy as np

from .. import limits
from ..qasm import ToolError, basis_preparation, load, with_preparation
from ..states import label, parse_amplitude, phase_text, top_probabilities
from . import register_read_only_tool

RANDOM_INPUTS = 12


def _final_state(source: str) -> np.ndarray:
    circuit = ferriq.Circuit.from_qasm(source)
    return np.asarray(ferriq.Simulator().run(circuit).state_vector, dtype=complex)


def check_equivalence(circuit_a: str, circuit_b: str, tolerance: float = 1e-8) -> dict:
    """Check whether two circuits implement the same unitary, up to global phase.

    Measurements are not part of the comparison; differences in them are
    reported in `notes`. Up to 10 qubits the full unitary is compared, so the
    answer is exact. From 11 to 20 qubits, 12 random product states are run
    through both circuits; a difference is then very likely, but not certain,
    to be found.

    Args:
        circuit_a: First circuit, as OpenQASM 2.0.
        circuit_b: Second circuit, as OpenQASM 2.0.
        tolerance: Largest allowed difference in any amplitude.
    """
    a = load(circuit_a)
    b = load(circuit_b)
    n = a.circuit.num_qubits
    if b.circuit.num_qubits != n:
        return {
            "equivalent": False,
            "method": "qubit count",
            "reason": f"circuit_a has {n} qubits and circuit_b has {b.circuit.num_qubits}.",
        }

    notes = []
    if sorted(a.measurements) != sorted(b.measurements):
        notes.append("The circuits measure different qubits or bits; only the gates were compared.")

    exact = n <= limits.MAX_QUBITS_EXACT_EQUIVALENCE
    if exact:
        inputs = [(label(j, n), basis_preparation(n, j)) for j in range(2**n)]
    else:
        rng = random.Random(1234)
        inputs = [
            (
                f"random product state {k + 1}",
                [
                    (rng.uniform(0, math.pi), rng.uniform(0, 2 * math.pi), rng.uniform(0, 2 * math.pi))
                    for _ in range(n)
                ],
            )
            for k in range(RANDOM_INPUTS)
        ]

    phase = None
    for name, angles in inputs:
        out_a = _final_state(with_preparation(circuit_a, a, angles))
        out_b = _final_state(with_preparation(circuit_b, b, angles))
        if phase is None:
            k = int(np.argmax(np.abs(out_a)))
            if abs(out_b[k]) < 1e-12:
                phase = 1.0 + 0j
            else:
                phase = out_a[k] / out_b[k]
                phase /= abs(phase)
        diff = float(np.max(np.abs(out_a - phase * out_b)))
        if diff > tolerance:
            return {
                "equivalent": False,
                "method": "full unitary" if exact else "random product states",
                "counterexample": {
                    "input": name,
                    "output_a": top_probabilities(np.abs(out_a) ** 2, n, top=8),
                    "output_b": top_probabilities(np.abs(out_b) ** 2, n, top=8),
                    "largest_amplitude_difference": round(diff, 10),
                    "same_probabilities": bool(np.allclose(np.abs(out_a), np.abs(out_b), atol=tolerance)),
                },
                "hint": (
                    "Same probabilities but different amplitudes means the circuits differ by "
                    "relative phases, which a measurement in this basis can't see."
                    if np.allclose(np.abs(out_a), np.abs(out_b), atol=tolerance)
                    else "The outputs differ in probability for this input."
                ),
                "notes": notes,
            }
    return {
        "equivalent": True,
        "method": "full unitary" if exact else f"{RANDOM_INPUTS} random product states",
        "certain": exact,
        "global_phase": phase_text(phase),
        "notes": notes,
    }


def check_state(
    circuit: str, target: dict, ignore_global_phase: bool = True, tolerance: float = 1e-6
) -> dict:
    """Check the state a circuit prepares from |0...0> against a target.

    Args:
        circuit: OpenQASM 2.0.
        target: Bit string to amplitude, for example
            `{"00": 0.7071067811865476, "11": 0.7071067811865476}`. An
            amplitude is a number or `[real, imag]`. Missing bit strings are 0.
            Qubit 0 is the rightmost character. The target is normalized.
        ignore_global_phase: Treat states that differ only by a global phase
            as equal.
        tolerance: Allowed infidelity (1 - fidelity).
    """
    program = load(circuit)
    n = program.circuit.num_qubits
    want = np.zeros(2**n, dtype=complex)
    try:
        for key, value in target.items():
            key = key.replace(" ", "")
            if len(key) != n or set(key) - {"0", "1"}:
                raise ToolError(f"'{key}' is not a {n}-bit string.")
            want[int(key, 2)] = parse_amplitude(value)
    except (ValueError, AttributeError) as e:
        raise ToolError(f"Couldn't read target: {e}") from None
    norm = np.linalg.norm(want)
    if norm == 0:
        raise ToolError("The target state is all zeros.")
    want /= norm

    got = np.asarray(ferriq.Simulator().run(program.circuit).state_vector, dtype=complex)
    overlap = complex(np.vdot(want, got))
    fidelity = abs(overlap) ** 2
    matches = 1 - fidelity <= tolerance
    if matches and not ignore_global_phase:
        matches = abs(overlap - 1) <= math.sqrt(tolerance) * 2
    result = {
        "matches": bool(matches),
        "fidelity": round(fidelity, 12),
        "global_phase": phase_text(overlap) if fidelity > 1e-12 else None,
        "prepared_probabilities": top_probabilities(np.abs(got) ** 2, n, top=8),
    }
    if not matches:
        result["target_probabilities"] = top_probabilities(np.abs(want) ** 2, n, top=8)
    return result


def register(server) -> None:
    register_read_only_tool(server, check_equivalence, "Check circuit equivalence", idempotent=True)
    register_read_only_tool(server, check_state, "Check prepared state", idempotent=True)
