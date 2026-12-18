"""Spec adequacy: which kinds of spec catch which kinds of mistake.

For each small reference circuit, six specs are written from the reference
itself, one per style:

    P     probabilities of every outcome
    N     `never` on every outcome the reference can't produce
    E_Z   expectations of every Z_i and Z_i Z_j
    E_XY  expectations of every X_i and Y_i, and of X on all qubits
    S     the full state, amplitudes and signs
    U     equivalent_to the reference circuit

Every single-edit mutant of the reference is then validated against each
spec. Ground truth comes from a separate numpy simulator in this file, not
from ferriq, so the study does not grade the tool with itself. Each mutant is
put in one class:

    unitary-equivalent   same unitary up to global phase (nothing should fail)
    same state           same output state, different unitary
    phase only           same outcome distribution, different state
    distribution         different outcome distribution

Two things are measured:

  * detection: the share of mutants in each class that each style FAILs;
  * coverage soundness: whenever a spec PASSes a mutant, every property its
    report marks ESTABLISHED must really be unchanged in that mutant. Any
    violation is printed and makes the script exit 1.

    python bench/mutation_study.py            # writes bench/results/mutation_study.json
"""

from __future__ import annotations

import itertools
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

from ferriq_mcp.spec.validate import validate

HERE = Path(__file__).parent
TOL = 1e-6
HEADER = 'OPENQASM 2.0;\ninclude "qelib1.inc";\n'

# --- Reference circuits: (name, qubits, gates) -----------------------------------------------
FAMILIES = [
    ("bell", 2, ["h 0", "cx 0 1"]),
    ("bell_minus", 2, ["x 0", "h 0", "cx 0 1"]),
    ("ghz3", 3, ["h 0", "cx 0 1", "cx 1 2"]),
    ("ghz4", 4, ["h 0", "cx 0 1", "cx 1 2", "cx 2 3"]),
    ("uniform3", 3, ["h 0", "h 1", "h 2"]),
    ("i_phase", 1, ["h 0", "s 0"]),
    (
        "qft3_on_1",
        3,
        [
            "x 0",
            "h 2",
            "cp 1.5707963267948966 1 2",
            "cp 0.7853981633974483 0 2",
            "h 1",
            "cp 1.5707963267948966 0 1",
            "h 0",
            "swap 0 2",
        ],
    ),
    (
        "grover2_11",
        2,
        ["h 0", "h 1", "cz 0 1", "h 0", "h 1", "x 0", "x 1", "cz 0 1", "x 0", "x 1", "h 0", "h 1"],
    ),
    ("bv3_101", 4, ["x 3", "h 0", "h 1", "h 2", "h 3", "cx 0 3", "cx 2 3", "h 0", "h 1", "h 2"]),
    (
        "dj3_balanced",
        4,
        ["x 3", "h 0", "h 1", "h 2", "h 3", "cx 0 3", "cx 1 3", "cx 2 3", "h 0", "h 1", "h 2"],
    ),
    ("rotations3", 3, ["ry 0.7 0", "cx 0 1", "rz 1.1 1", "ry 0.4 2", "cx 1 2", "t 2"]),
]

# --- An independent simulator for ground truth ---------------------------------------------
S2 = 1 / math.sqrt(2)
ONE = {
    "h": np.array([[S2, S2], [S2, -S2]]),
    "x": np.array([[0, 1], [1, 0]]),
    "y": np.array([[0, -1j], [1j, 0]]),
    "z": np.diag([1, -1]),
    "s": np.diag([1, 1j]),
    "sdg": np.diag([1, -1j]),
    "t": np.diag([1, np.exp(1j * math.pi / 4)]),
    "tdg": np.diag([1, np.exp(-1j * math.pi / 4)]),
}


def one_qubit(name: str, angle: float | None) -> np.ndarray:
    if name in ONE:
        return ONE[name].astype(complex)
    c, s = math.cos(angle / 2), math.sin(angle / 2)
    if name == "rx":
        return np.array([[c, -1j * s], [-1j * s, c]])
    if name == "ry":
        return np.array([[c, -s], [s, c]], dtype=complex)
    if name == "rz":
        return np.diag([np.exp(-1j * angle / 2), np.exp(1j * angle / 2)])
    if name == "p":
        return np.diag([1, np.exp(1j * angle)])
    raise ValueError(name)


def parse(gate: str) -> tuple[str, float | None, list[int]]:
    parts = gate.split()
    name = parts[0]
    if name in ("rx", "ry", "rz", "p", "cp"):
        return name, float(parts[1]), [int(q) for q in parts[2:]]
    return name, None, [int(q) for q in parts[1:]]


def unitary(n: int, gates: list[str]) -> np.ndarray:
    """Full unitary. Basis index bit k is qubit k (qubit 0 is the rightmost bitstring letter)."""
    dim = 2**n
    u = np.eye(dim, dtype=complex)
    for g in gates:
        name, angle, qs = parse(g)
        m = np.zeros((dim, dim), dtype=complex)
        for col in range(dim):
            bits = [(col >> k) & 1 for k in range(n)]
            if len(qs) == 1:
                q = qs[0]
                a = one_qubit(name, angle)
                for b in (0, 1):
                    nb = bits.copy()
                    nb[q] = b
                    m[sum(v << k for k, v in enumerate(nb)), col] += a[b, bits[q]]
            elif name == "cx":
                nb = bits.copy()
                if bits[qs[0]]:
                    nb[qs[1]] ^= 1
                m[sum(v << k for k, v in enumerate(nb)), col] = 1
            elif name in ("cz", "cp"):
                phase = (-1 if name == "cz" else np.exp(1j * angle)) if bits[qs[0]] and bits[qs[1]] else 1
                m[col, col] = phase
            elif name == "swap":
                nb = bits.copy()
                nb[qs[0]], nb[qs[1]] = bits[qs[1]], bits[qs[0]]
                m[sum(v << k for k, v in enumerate(nb)), col] = 1
            else:
                raise ValueError(name)
        u = m @ u
    return u


def same_up_to_phase(a: np.ndarray, b: np.ndarray) -> bool:
    flat_a, flat_b = a.ravel(), b.ravel()
    k = int(np.argmax(np.abs(flat_a)))
    if abs(flat_b[k]) < 1e-12:
        return False
    phase = flat_b[k] / flat_a[k]
    return abs(abs(phase) - 1) < 1e-9 and np.allclose(a * phase, b, atol=1e-8)


def qasm(n: int, gates: list[str]) -> str:
    lines = [HEADER + f"qreg q[{n}];"]
    for g in gates:
        name, angle, qs = parse(g)
        args = ",".join(f"q[{q}]" for q in qs)
        lines.append(f"{name}({angle!r}) {args};" if angle is not None else f"{name} {args};")
    return "\n".join(lines) + "\n"


def pauli_value(state: np.ndarray, n: int, pauli: str) -> float:
    """<psi|P|psi> for a string with qubit 0 rightmost."""
    ops = {"I": np.eye(2), "X": ONE["x"], "Y": ONE["y"], "Z": ONE["z"]}
    m = np.array([[1]], dtype=complex)
    for letter in pauli:  # leftmost letter is the highest qubit, which is the most significant bit
        m = np.kron(m, ops[letter])
    return float(np.real(np.conj(state) @ m @ state))


# --- Specs -------------------------------------------------------------------------------
def key(i: int, n: int) -> str:
    return format(i, f"0{n}b")


def specs(n: int, gates: list[str]) -> dict[str, list[dict]]:
    state = unitary(n, gates)[:, 0]
    probs = np.abs(state) ** 2
    r = lambda v: round(float(v), 12)  # noqa: E731
    out: dict[str, list[dict]] = {}
    out["P"] = [
        {"kind": "probabilities", "values": {key(i, n): r(p) for i, p in enumerate(probs) if p > 1e-12}}
    ]
    zeros = [key(i, n) for i, p in enumerate(probs) if p <= 1e-12]
    out["N"] = [{"kind": "never", "bitstrings": zeros}] if zeros else []

    def pstr(letters: dict[int, str]) -> str:
        return "".join(letters.get(q, "I") for q in reversed(range(n)))

    def exp_fact(letters):
        p = pstr(letters)
        return {
            "kind": "expectation",
            "observable": [{"pauli": p, "coeff": 1.0}],
            "value": r(pauli_value(state, n, p)),
        }

    out["E_Z"] = [exp_fact({q: "Z"}) for q in range(n)] + [
        exp_fact({a: "Z", b: "Z"}) for a, b in itertools.combinations(range(n), 2)
    ]
    out["E_XY"] = [exp_fact({q: L}) for q in range(n) for L in "XY"] + (
        [exp_fact(dict.fromkeys(range(n), "X"))] if n > 1 else []
    )
    amps = {}
    for i, a in enumerate(state):
        if abs(a) > 1e-12:
            amps[key(i, n)] = r(a.real) if abs(a.imag) < 1e-12 else [r(a.real), r(a.imag)]
    out["S"] = [{"kind": "state", "values": amps}]
    out["U"] = [{"kind": "equivalent_to", "circuit": qasm(n, gates)}]
    return out


# --- Mutants -------------------------------------------------------------------------------
REPLACE = {
    "h": "x",
    "x": "h",
    "s": "sdg",
    "sdg": "s",
    "t": "tdg",
    "tdg": "t",
    "cx": "cz",
    "cz": "cx",
    "y": "x",
    "z": "s",
    "swap": "cx",
}


def mutants(n: int, gates: list[str]):
    seen = set()

    def emit(op, new):
        k = tuple(new)
        if k != tuple(gates) and k not in seen:
            seen.add(k)
            yield op, new

    for i in range(len(gates) + 1):
        for q in range(n):
            for g in ("z", "s", "t", "x"):
                yield from emit(f"insert_{g}", gates[:i] + [f"{g} {q}"] + gates[i:])
        for a, b in itertools.combinations(range(n), 2):
            yield from emit("insert_cz", gates[:i] + [f"cz {a} {b}"] + gates[i:])
    for i, g in enumerate(gates):
        name, angle, qs = parse(g)
        yield from emit("delete", gates[:i] + gates[i + 1 :])
        if name == "cx":
            yield from emit("swap_control_target", gates[:i] + [f"cx {qs[1]} {qs[0]}"] + gates[i + 1 :])
        if name in REPLACE:
            yield from emit(
                "replace", gates[:i] + [f"{REPLACE[name]} " + " ".join(map(str, qs))] + gates[i + 1 :]
            )
        if angle is not None:
            for na in (angle + 0.1, -angle):
                yield from emit(
                    "change_angle", gates[:i] + [f"{name} {na!r} " + " ".join(map(str, qs))] + gates[i + 1 :]
                )
        if i + 1 < len(gates):
            yield from emit("swap_adjacent", gates[:i] + [gates[i + 1], g] + gates[i + 2 :])


def classify(n, ref_u, gates):
    u = unitary(n, gates)
    if same_up_to_phase(ref_u, u):
        return "unitary-equivalent", u
    if same_up_to_phase(ref_u[:, 0], u[:, 0]):
        return "same state", u
    if np.allclose(np.abs(ref_u[:, 0]) ** 2, np.abs(u[:, 0]) ** 2, atol=1e-9):
        return "phase only", u
    return "distribution", u


def truly_same(prop: str, cls: str) -> bool:
    """Is the property unchanged in a mutant of this class?"""
    if prop == "unitary_equivalence":
        return cls == "unitary-equivalent"
    if prop in ("target_state", "relative_phase"):
        return cls in ("unitary-equivalent", "same state")
    if prop == "basis_distribution":
        return cls != "distribution"
    return True  # selected_observables: the passing facts are those observables


CLASSES = ("unitary-equivalent", "same state", "phase only", "distribution")
STYLES = ("P", "N", "E_Z", "E_XY", "S", "U")


def main() -> int:
    detect = {s: {c: [0, 0] for c in CLASSES} for s in STYLES}
    per_family = {}
    violations = []
    partial_passes = defaultdict(int)
    for name, n, gates in FAMILIES:
        ref_u = unitary(n, gates)
        cs = specs(n, gates)
        for style, facts in cs.items():
            if facts:
                rep = validate(qasm(n, gates), facts)
                if rep["status"] != "PASS":
                    sys.exit(f"{name} {style}: the reference fails its own spec: {rep['summary']}")
        fam = {c: 0 for c in CLASSES}
        for op, mg in mutants(n, gates):
            cls, _ = classify(n, ref_u, mg)
            fam[cls] += 1
            for style, facts in cs.items():
                if not facts:
                    continue
                rep = validate(qasm(n, mg), facts)
                detect[style][cls][1] += 1
                if rep["status"] == "FAIL":
                    detect[style][cls][0] += 1
                elif rep["status"] == "PASS":
                    for prop, entry in rep["coverage"].items():
                        if entry["level"] == "ESTABLISHED" and not truly_same(prop, cls):
                            violations.append(
                                {
                                    "family": name,
                                    "style": style,
                                    "op": op,
                                    "class": cls,
                                    "property": prop,
                                    "mutant": mg,
                                }
                            )
                        if entry["level"] == "PARTIAL" and not truly_same(prop, cls):
                            partial_passes[f"{style}:{prop}"] += 1
                else:
                    violations.append({"family": name, "style": style, "op": op, "status": rep["status"]})
        per_family[name] = fam
    total = sum(sum(f.values()) for f in per_family.values())
    result = {
        "families": len(FAMILIES),
        "mutants": total,
        "mutants_by_class": {c: sum(f[c] for f in per_family.values()) for c in CLASSES},
        "per_family": per_family,
        "detection": {
            s: {
                c: {"failed": d[0], "of": d[1], "rate": round(d[0] / d[1], 4) if d[1] else None}
                for c, d in detect[s].items()
            }
            for s in STYLES
        },
        "soundness_violations": violations,
        "passes_where_partial_property_differed": dict(partial_passes),
        "styles_with_no_facts": {
            name: [s for s, f in specs(n, g).items() if not f] for name, n, g in FAMILIES
        },
    }
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "mutation_study.json").write_text(json.dumps(result, indent=1) + "\n")
    print(
        f"{len(FAMILIES)} reference circuits, {total} mutants: "
        + ", ".join(f"{v} {k}" for k, v in result["mutants_by_class"].items())
    )
    print(f"{'style':6}" + "".join(f"{c:>22}" for c in CLASSES))
    for s in STYLES:
        row = f"{s:6}"
        for c in CLASSES:
            d = detect[s][c]
            row += f"{(f'{d[0]}/{d[1]} ({100 * d[0] / d[1]:.0f}%)' if d[1] else '-'):>22}"
        print(row)
    print(f"soundness violations: {len(violations)}")
    for v in violations[:10]:
        print("  ", v)
    print("passes where a PARTIAL property differed:", dict(partial_passes) or "none")
    return 1 if violations else 0


if __name__ == "__main__":
    sys.exit(main())
