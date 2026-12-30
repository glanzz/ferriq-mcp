"""Explain circuits one step at a time."""

from __future__ import annotations

import ferriq
import numpy as np

from .. import limits
from ..qasm import ToolError, gate_prefixes, load
from ..states import amplitudes, top_probabilities
from . import register_read_only_tool

MAX_TUTOR_QUBITS = 8

GATES = {
    "h": (
        "Hadamard",
        "Puts |0> into (|0>+|1>)/sqrt2 and |1> into (|0>-|1>)/sqrt2. Applying it twice does nothing.",
        [[1, 1], [1, -1]],
        "1/sqrt2",
    ),
    "x": ("Pauli-X (NOT)", "Swaps |0> and |1>.", [[0, 1], [1, 0]], None),
    "y": (
        "Pauli-Y",
        "Swaps |0> and |1> with phases: |0> -> i|1>, |1> -> -i|0>.",
        [["0", "-i"], ["i", "0"]],
        None,
    ),
    "z": ("Pauli-Z", "Leaves |0> alone and flips the sign of |1>.", [[1, 0], [0, -1]], None),
    "s": ("S (phase pi/2)", "Multiplies |1> by i. Two S gates make a Z.", [[1, 0], [0, "i"]], None),
    "sdg": ("S-dagger", "Multiplies |1> by -i; undoes S.", [[1, 0], [0, "-i"]], None),
    "t": (
        "T (phase pi/4)",
        "Multiplies |1> by e^(i pi/4). Two T gates make an S.",
        [[1, 0], [0, "e^(i pi/4)"]],
        None,
    ),
    "tdg": ("T-dagger", "Multiplies |1> by e^(-i pi/4); undoes T.", [[1, 0], [0, "e^(-i pi/4)"]], None),
    "rx": (
        "X rotation",
        "rx(theta) = exp(-i theta X/2): turns the state theta radians about the X axis of the Bloch sphere.",
        [["cos(theta/2)", "-i sin(theta/2)"], ["-i sin(theta/2)", "cos(theta/2)"]],
        None,
    ),
    "ry": (
        "Y rotation",
        "ry(theta) = exp(-i theta Y/2): turns about the Y axis; ry(pi/2) on |0> gives an equal superposition with real amplitudes.",
        [["cos(theta/2)", "-sin(theta/2)"], ["sin(theta/2)", "cos(theta/2)"]],
        None,
    ),
    "rz": (
        "Z rotation",
        "rz(theta) = exp(-i theta Z/2): changes the relative phase of |0> and |1>; probabilities stay the same.",
        [["e^(-i theta/2)", "0"], ["0", "e^(i theta/2)"]],
        None,
    ),
    "u3": (
        "General single-qubit gate",
        "u3(theta, phi, lambda) reaches any single-qubit state; theta sets the probabilities and phi, lambda the phases.",
        None,
        None,
    ),
    "cx": (
        "CNOT",
        "Flips the target qubit when the control is |1>. With a control in superposition it creates entanglement.",
        [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 0, 1], [0, 0, 1, 0]],
        None,
    ),
    "cz": (
        "Controlled-Z",
        "Flips the sign of |11> and leaves the rest. Symmetric: either qubit can be called the control.",
        [[1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, -1]],
        None,
    ),
    "swap": (
        "SWAP",
        "Exchanges the states of two qubits. Equal to three CNOTs.",
        [[1, 0, 0, 0], [0, 0, 1, 0], [0, 1, 0, 0], [0, 0, 0, 1]],
        None,
    ),
    "ccx": (
        "Toffoli",
        "Flips the target when both controls are |1>. Classical AND, made reversible.",
        None,
        None,
    ),
    "measure": (
        "Measurement",
        "Reads a qubit, giving 0 or 1 with the probabilities of the state, and leaves the qubit in that basis state.",
        None,
        None,
    ),
}


def explain_gate(name: str) -> dict:
    """What a gate does, in plain words, with its matrix where it is short.

    Args:
        name: Gate name as written in OpenQASM, such as "h", "cx" or "rz".
    """
    key = name.strip().lower()
    if key not in GATES:
        raise ToolError(f"No notes on '{name}'. Known gates: {', '.join(sorted(GATES))}.")
    title, text, matrix, factor = GATES[key]
    out = {"gate": key, "name": title, "explanation": text}
    if matrix is not None:
        out["matrix"] = matrix
        if factor:
            out["matrix_factor"] = factor
    if key in ("cx", "cz", "swap"):
        out["matrix_basis_order"] = (
            "|00>, |01>, |10>, |11>, with the control (first qubit) as the rightmost bit"
        )
    return out


def step_through(circuit: str, max_steps: int = 30) -> dict:
    """The state after each gate statement, for learning or debugging.

    Each step gives the statement and the non-zero amplitudes after it, as
    `[real, imag]`, qubit 0 rightmost. Up to 8 qubits.

    Args:
        circuit: OpenQASM 2.0. Measurements and barriers are skipped.
        max_steps: Most statements to report, up to 60.
    """
    program = load(circuit, max_qubits=MAX_TUTOR_QUBITS)
    n = program.circuit.num_qubits
    steps_wanted = max(1, min(max_steps, limits.MAX_STEPS))
    prefixes, truncated = gate_prefixes(circuit, steps_wanted)
    steps = [{"step": 0, "statement": "start", "amplitudes": {"0" * n: [1.0, 0.0]}}]
    for k, (text, source) in enumerate(prefixes, start=1):
        state = np.asarray(
            ferriq.Simulator().run(ferriq.Circuit.from_qasm(source)).state_vector, dtype=complex
        )
        steps.append(
            {
                "step": k,
                "statement": " ".join(text.split()),
                "amplitudes": amplitudes(state, n),
                "probabilities": top_probabilities(np.abs(state) ** 2, n, top=8),
            }
        )
    out = {"num_qubits": n, "steps": steps}
    if truncated:
        out["note"] = f"Stopped after {steps_wanted} statements."
    return out


def register(server) -> None:
    register_read_only_tool(server, step_through, "Step through circuit", idempotent=True)
    register_read_only_tool(server, explain_gate, "Explain gate", idempotent=True)
