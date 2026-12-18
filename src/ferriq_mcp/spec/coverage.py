"""What a set of passing facts establishes about a circuit.

The profile is mechanical: it follows from which kinds of fact passed and
how they were checked, never from a model's judgement. Each property is
ESTABLISHED, PARTIAL or NOT_ESTABLISHED.
"""

from __future__ import annotations

from .facts import PASS, Check

ESTABLISHED, PARTIAL, NOT_ESTABLISHED = "ESTABLISHED", "PARTIAL", "NOT_ESTABLISHED"

PROPERTIES = (
    "basis_distribution",
    "selected_observables",
    "relative_phase",
    "target_state",
    "unitary_equivalence",
)

DESCRIPTIONS = {
    "basis_distribution": "the probability of every outcome when all qubits are measured from |0...0>",
    "selected_observables": "the values of the observables named in the spec",
    "relative_phase": "the relative phases between the amplitudes of the final state",
    "target_state": "the exact final state from |0...0>, up to global phase",
    "unitary_equivalence": "the circuit's action on every input, compared with a reference circuit",
}


def profile(checks: list[Check], facts: list[dict]) -> dict:
    """Coverage for the facts whose checks passed."""
    passed = [(c, f) for c, f in zip(checks, facts, strict=True) if c.status == PASS and f is not None]
    by = {p: [] for p in PROPERTIES}
    level = {p: NOT_ESTABLISHED for p in PROPERTIES}
    notes = {p: [] for p in PROPERTIES}

    def raise_to(prop: str, new: str, cid: str) -> None:
        order = (NOT_ESTABLISHED, PARTIAL, ESTABLISHED)
        if order.index(new) > order.index(level[prop]):
            level[prop] = new
        if cid not in by[prop]:
            by[prop].append(cid)

    observables = []
    for c, f in passed:
        kind = f["kind"]
        if kind == "probabilities":
            raise_to("basis_distribution", ESTABLISHED, c.id)
        elif kind == "never":
            raise_to("basis_distribution", PARTIAL, c.id)
            notes["basis_distribution"].append(f"{c.id}: only that the listed outcomes have probability 0")
        elif kind == "state":
            for prop in ("basis_distribution", "selected_observables", "relative_phase", "target_state"):
                raise_to(prop, ESTABLISHED, c.id)
        elif kind == "expectation":
            raise_to("selected_observables", ESTABLISHED, c.id)
            observables += [t["pauli"] for t in f["observable"]]
            if c.phase_sensitive:
                raise_to("relative_phase", PARTIAL, c.id)
                notes["relative_phase"].append(f"{c.id}: X or Y terms constrain some phases, not all")
        elif kind == "equivalent_to":
            if c.method == "full unitary":
                raise_to("unitary_equivalence", ESTABLISHED, c.id)
            else:
                raise_to("unitary_equivalence", PARTIAL, c.id)
                notes["unitary_equivalence"].append(
                    f"{c.id}: agreed on {c.method}; very likely, but not certain, to be equivalent"
                )

    out = {}
    for p in PROPERTIES:
        entry = {"level": level[p], "by": by[p]}
        if p == "selected_observables" and observables:
            entry["observables"] = sorted(set(observables))
        if notes[p]:
            entry["notes"] = notes[p]
        out[p] = entry
    return out


def does_not_establish(cov: dict) -> list[str]:
    """Plain sentences for every property that is not fully established."""
    out = []
    for p in PROPERTIES:
        if cov[p]["level"] == ESTABLISHED:
            continue
        prefix = "Only partly: " if cov[p]["level"] == PARTIAL else ""
        out.append(f"{prefix}{DESCRIPTIONS[p]} ({p}).")
    return out


def establishes(cov: dict) -> list[str]:
    return [p for p in PROPERTIES if cov[p]["level"] == ESTABLISHED]
