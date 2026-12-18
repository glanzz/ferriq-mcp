"""Checking one fact against a circuit.

A fact is one object of a kind (`probabilities`, `never`, `state`,
`expectation`, `equivalent_to`), plus a few optional bookkeeping fields. Its
`source` says where it came from: `request` (from what the user asked for,
the default) or `observed` (copied from what the circuit does, as
`draft_spec` proposes it). Every fact gets its
own result, so a fact that can't be checked is an ERROR on its own and never
stops or hides the others.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import ferriq
import numpy as np

from ..groups.simulate import expectation as _expectation
from ..groups.verify import check_equivalence, check_state
from ..states import parse_amplitude

PASS, FAIL, ERROR, SKIPPED = "PASS", "FAIL", "ERROR", "SKIPPED"

KINDS = ("probabilities", "never", "state", "expectation", "equivalent_to")

DEFAULT_TOLERANCE = 1e-6

# Fields each kind takes, beyond the common ones.
KIND_FIELDS = {
    "probabilities": {"values"},
    "never": {"bitstrings"},
    "state": {"values"},
    "expectation": {"observable", "value"},
    "equivalent_to": {"circuit"},
}
COMMON_FIELDS = {"kind", "tolerance", "id", "required", "skip", "note", "source"}
SOURCES = ("request", "observed")


class FactError(ValueError):
    """A fact that is malformed, so it can't be checked."""


@dataclass
class Check:
    """The result of one fact."""

    index: int
    id: str
    kind: str
    required: bool
    status: str
    method: str | None = None
    message: str | None = None
    detail: dict = field(default_factory=dict)
    phase_sensitive: bool = False

    def as_dict(self) -> dict:
        out = {
            "id": self.id,
            "kind": self.kind,
            "required": self.required,
            "status": self.status,
        }
        if self.method:
            out["method"] = self.method
        if self.message:
            out["message"] = self.message
        if self.detail:
            out["detail"] = self.detail
        return out


def fact_id(fact, index: int) -> str:
    if isinstance(fact, dict) and isinstance(fact.get("id"), str) and fact["id"].strip():
        return fact["id"].strip()
    return f"fact[{index}]"


def _bitstring(key, n: int) -> int:
    key = str(key).replace(" ", "")
    if len(key) != n or set(key) - {"0", "1"}:
        raise FactError(f"'{key}' is not a {n}-bit string (qubit 0 is the rightmost bit).")
    return int(key, 2)


def _number(value, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FactError(f"{what} should be a number, not {value!r}.")
    if not math.isfinite(value):
        raise FactError(f"{what} should be a finite number.")
    return float(value)


def normalize(fact, index: int, n: int, default_tolerance: float, has_reference: bool) -> dict:
    """Check a fact's shape and return a clean copy. Raises FactError."""
    if not isinstance(fact, dict):
        raise FactError("A fact should be a JSON object with a 'kind'.")
    kind = fact.get("kind")
    if kind not in KINDS:
        raise FactError(f"Unknown kind {kind!r}. Kinds: {', '.join(KINDS)}.")
    unknown = set(fact) - COMMON_FIELDS - KIND_FIELDS[kind]
    if unknown:
        raise FactError(
            f"Unknown field{'s' if len(unknown) > 1 else ''} {', '.join(sorted(map(repr, unknown)))} "
            f"for kind '{kind}'. Allowed: {', '.join(sorted(COMMON_FIELDS | KIND_FIELDS[kind]))}."
        )
    clean: dict = {"kind": kind}
    tol = fact.get("tolerance", default_tolerance)
    tol = _number(tol, "tolerance")
    if tol <= 0:
        raise FactError("tolerance should be greater than 0.")
    clean["tolerance"] = tol
    for key in ("id", "note", "skip"):
        if key in fact:
            if not isinstance(fact[key], str) or not fact[key].strip():
                raise FactError(f"'{key}' should be a non-empty string.")
            clean[key] = fact[key].strip()
    if "source" in fact:
        if fact["source"] not in SOURCES:
            raise FactError(f"'source' should be one of {', '.join(SOURCES)}.")
        clean["source"] = fact["source"]
    if "required" in fact:
        if not isinstance(fact["required"], bool):
            raise FactError("'required' should be true or false.")
        clean["required"] = fact["required"]

    if kind in ("probabilities", "state"):
        values = fact.get("values")
        if not isinstance(values, dict) or not values:
            raise FactError(f"'{kind}' needs 'values': an object from bit string to a value.")
        for key in values:
            _bitstring(key, n)
        if kind == "probabilities":
            clean["values"] = {
                str(k).replace(" ", ""): _number(v, f"probability of {k}") for k, v in values.items()
            }
            for k, p in clean["values"].items():
                if p < 0 or p > 1:
                    raise FactError(f"probability of {k} is {p}; it should be between 0 and 1.")
        else:
            parsed = {}
            for k, v in values.items():
                try:
                    parse_amplitude(v)
                except (ValueError, TypeError) as e:
                    raise FactError(str(e)) from None
                parsed[str(k).replace(" ", "")] = v
            clean["values"] = parsed
    elif kind == "never":
        bits = fact.get("bitstrings")
        if not isinstance(bits, list) or not bits:
            raise FactError("'never' needs 'bitstrings': a list of outcomes that must not happen.")
        for b in bits:
            _bitstring(b, n)
        clean["bitstrings"] = [str(b).replace(" ", "") for b in bits]
    elif kind == "expectation":
        terms = fact.get("observable")
        if not isinstance(terms, list) or not terms:
            raise FactError(
                '\'expectation\' needs \'observable\': a list like [{"pauli": "ZZ", "coeff": 1}].'
            )
        clean_terms = []
        for t in terms:
            if not isinstance(t, dict) or "pauli" not in t:
                raise FactError("Each observable term needs a 'pauli' string.")
            pauli = str(t["pauli"]).upper().replace(" ", "")
            if len(pauli) != n or set(pauli) - set("IXYZ"):
                raise FactError(f"'{t['pauli']}' should be {n} letters from I, X, Y, Z (qubit 0 rightmost).")
            coeff = _number(t.get("coeff", 1.0), "coeff")
            clean_terms.append({"pauli": pauli, "coeff": coeff})
        clean["observable"] = clean_terms
        if "value" not in fact:
            raise FactError("'expectation' needs 'value': the expected number.")
        clean["value"] = _number(fact["value"], "value")
    elif kind == "equivalent_to":
        circuit = fact.get("circuit")
        if circuit is None:
            if not has_reference:
                raise FactError(
                    "'equivalent_to' needs 'circuit' (OpenQASM 2.0), "
                    "or a reference passed alongside the facts."
                )
        elif not isinstance(circuit, str) or not circuit.strip():
            raise FactError("'circuit' should be OpenQASM 2.0 text.")
        else:
            clean["circuit"] = circuit
    return clean


def phase_sensitive(fact: dict) -> bool:
    """True when an expectation fact has an X or Y in any term."""
    return fact.get("kind") == "expectation" and any(
        set(t["pauli"]) & {"X", "Y"} for t in fact.get("observable", [])
    )


class Run:
    """One circuit, simulated once and shared by every fact."""

    def __init__(self, circuit: str, program: ferriq.QasmProgram, reference: str | None):
        self.circuit = circuit
        self.program = program
        self.reference = reference
        self.n = program.circuit.num_qubits
        self._probs: np.ndarray | None = None

    def probabilities(self) -> np.ndarray:
        if self._probs is None:
            result = ferriq.Simulator().run(self.program.circuit)
            self._probs = np.asarray(result.probabilities, dtype=float)
        return self._probs

    def check(self, fact: dict) -> tuple[str, str, dict]:
        """(status, method, detail) for a fact already normalized. May raise ToolError."""
        kind = fact["kind"]
        tol = fact["tolerance"]
        if kind == "probabilities":
            probs = self.probabilities()
            want = np.zeros_like(probs)
            for key, p in fact["values"].items():
                want[_bitstring(key, self.n)] = p
            diff = np.abs(probs - want)
            worst = int(np.argmax(diff))
            detail = {"largest_difference": round(float(diff[worst]), 12)}
            if diff[worst] > tol:
                key = format(worst, f"0{self.n}b")
                detail["worst_outcome"] = {
                    "bitstring": key,
                    "expected": round(float(want[worst]), 12),
                    "actual": round(float(probs[worst]), 12),
                }
            return (PASS if diff[worst] <= tol else FAIL), "exact state vector", detail
        if kind == "never":
            probs = self.probabilities()
            seen = {k: round(float(probs[_bitstring(k, self.n)]), 12) for k in fact["bitstrings"]}
            bad = {k: p for k, p in seen.items() if p > tol}
            detail = {"nonzero": bad} if bad else {}
            return (FAIL if bad else PASS), "exact state vector", detail
        if kind == "state":
            r = check_state(self.circuit, fact["values"], tolerance=tol)
            detail = {"fidelity": r["fidelity"]}
            if not r["matches"]:
                detail["prepared_probabilities"] = r["prepared_probabilities"]
            return (PASS if r["matches"] else FAIL), "exact state vector, up to global phase", detail
        if kind == "expectation":
            r = _expectation(self.circuit, fact["observable"])
            got = r["expectation"]
            diff = round(abs(got - fact["value"]), 12)
            detail = {"value": got, "expected": fact["value"], "difference": diff}
            return (PASS if abs(got - fact["value"]) <= tol else FAIL), "exact expectation value", detail
        if kind == "equivalent_to":
            other = fact.get("circuit", self.reference)
            r = check_equivalence(self.circuit, other, tolerance=tol)
            method = r.get("method", "")
            detail = {k: v for k, v in r.items() if k not in ("equivalent", "method") and v not in ([], None)}
            if r.get("method") == "random product states" or str(method).endswith("random product states"):
                detail["certain"] = False
            return (PASS if r["equivalent"] else FAIL), method, detail
        raise FactError(f"Unknown kind {kind!r}.")
