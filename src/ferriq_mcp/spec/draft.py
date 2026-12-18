"""draft_spec: propose the facts a request needs, filled in from what the circuit does.

Every proposed fact is marked `"source": "observed"`, because it records the
circuit's behaviour and not the request. A spec that only holds observed facts
always passes against its own circuit, so the agent has to compare each fact
with the request before check_spec can show anything about the request.
"""

from __future__ import annotations

import re

import ferriq
import numpy as np

from ..groups.simulate import expectation as _expectation
from ..qasm import ToolError, load

MAX_LISTED = 64
"""Most nonzero amplitudes or outcomes a proposed fact lists."""

ZERO = 1e-9
DIGITS = 10

WORDS = {
    "equivalent_to": (
        "equivalen",
        "same as",
        "same unitary",
        "same operation",
        "rewrite",
        "optimi",
        "simplif",
        "fewer gates",
        "fewer cnot",
        "replace",
        "transpil",
        "compile",
        "refactor",
    ),
    "state": (
        "state",
        "phase",
        "amplitude",
        "|",
        "ket",
        "bell",
        "ghz",
        "superposition",
        "entangl",
        "prepare",
        "sqrt",
    ),
    "probabilities": (
        "probab",
        "outcome",
        "measur",
        "50/50",
        "distribution",
        "%",
        "always",
        "never",
        "bitstring",
        "bit string",
        "counts",
        "sample",
        "chance",
        "likely",
        "result",
    ),
    "expectation": ("expectation", "<z", "<x", "<y", "⟨", "observable", "pauli", "energy"),
}


def _wants(request: str, reference: str | None) -> list[str]:
    text = request.lower()
    kinds = [k for k, words in WORDS.items() if any(w in text for w in words)]
    if reference is not None and "equivalent_to" not in kinds:
        kinds.append("equivalent_to")
    return kinds


def _number(x: float) -> float:
    r = round(float(x), DIGITS)
    return 0.0 if r == 0 else r


def _amplitude(a: complex):
    re_, im = _number(a.real), _number(a.imag)
    return re_ if im == 0 else [re_, im]


def _pauli_terms(request: str, n: int) -> list[str]:
    found = []
    for token in re.findall(r"\b[IXYZ]+\b", request):
        if len(token) == n and set(token) != {"I"} and token not in found:
            found.append(token)
    return found


def draft(circuit: str, request: str, reference: str | None = None) -> dict:
    if not isinstance(request, str) or not request.strip():
        raise ToolError("Pass 'request': what the user asked the circuit to do, in their words.")
    program = load(circuit)
    if reference is not None:
        load(reference)
    n = program.circuit.num_qubits
    state = np.asarray(ferriq.Simulator().run(program.circuit).state_vector, dtype=complex)
    probs = np.abs(state) ** 2
    nonzero = [i for i in range(len(state)) if probs[i] > ZERO]

    kinds = _wants(request, reference)
    notes = []
    if not kinds:
        kinds = ["state", "probabilities"]
        notes.append(
            "The request names no kind of fact, so this proposes the final state and the outcome "
            "probabilities. Keep the ones the request actually asks for."
        )

    facts = []
    if "state" in kinds:
        if len(nonzero) > MAX_LISTED:
            notes.append(
                f"The final state has {len(nonzero)} nonzero amplitudes, too many to list. "
                "Write a state fact by hand if the request names the state."
            )
        else:
            # Fix the global phase so the largest amplitude is real and positive.
            lead = state[max(nonzero, key=lambda i: (probs[i], -i))]
            phased = state * (abs(lead) / lead)
            values = {format(i, f"0{n}b"): _amplitude(phased[i]) for i in nonzero}
            facts.append({"id": "state", "kind": "state", "values": values, "source": "observed"})
    if "probabilities" in kinds:
        if len(nonzero) > MAX_LISTED:
            notes.append(
                f"{len(nonzero)} outcomes are possible, too many to list. Use a never fact for "
                "outcomes the request rules out."
            )
        else:
            values = {format(i, f"0{n}b"): _number(probs[i]) for i in nonzero}
            facts.append(
                {"id": "probabilities", "kind": "probabilities", "values": values, "source": "observed"}
            )
    if "expectation" in kinds:
        paulis = _pauli_terms(request, n)
        for p in paulis:
            value = _expectation(circuit, [{"pauli": p, "coeff": 1.0}])["expectation"]
            facts.append(
                {
                    "id": f"expectation_{p}",
                    "kind": "expectation",
                    "observable": [{"pauli": p, "coeff": 1.0}],
                    "value": _number(value),
                    "source": "observed",
                }
            )
        if not paulis:
            notes.append(
                f"The request mentions an observable but names no {n}-letter Pauli string, so no "
                "expectation fact is proposed. Write one by hand."
            )
    if "equivalent_to" in kinds:
        if reference is not None:
            facts.append({"id": "equivalent_to_reference", "kind": "equivalent_to", "source": "observed"})
            notes.append(
                "The equivalent_to fact uses the reference circuit: pass the same reference to "
                "check_spec. Whether the two match is only known once check_spec runs."
            )
        else:
            notes.append(
                "The request asks for the same behaviour as another circuit. Pass that circuit as "
                "'reference' to propose an equivalent_to fact."
            )
    if program.measurements:
        notes.append(
            "The circuit has measure statements. Facts describe the state just before measurement, "
            "over all qubits."
        )
    if not facts:
        notes.append("No fact could be proposed; write the facts by hand from the request.")

    return {
        "intent": request.strip(),
        "facts": facts,
        "notes": notes,
        "next_step": (
            "These facts describe what the circuit does, not what was asked. Compare each one with "
            "the request: drop what the request doesn't ask for, correct any value that differs from "
            'it, and set "source": "request" on each fact you keep. Then call check_spec with the '
            "circuit and these facts, and fix the circuit if a fact fails."
        ),
    }
