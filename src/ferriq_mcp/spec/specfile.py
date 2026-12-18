"""Spec files: the facts a circuit must meet, saved beside it.

A spec is a small JSON file, by convention `<name>.spec.json` next to
`<name>.qasm`:

    {
      "schema_version": 1,
      "circuit": "ghz3.qasm",
      "intent": "Three-qubit GHZ state (|000> + |111>)/sqrt(2)",
      "facts": [
        {"kind": "state", "values": {"000": 0.70710678, "111": 0.70710678}}
      ]
    }

Paths are relative to the spec file. The spec is the source of
truth: a report from running it is evidence for that run only, so nothing is
cached or signed and a Ferriq upgrade simply re-runs it.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path

from .validate import error_report, validate

SUFFIX = ".spec.json"
SCHEMA_VERSION = 1
TOP_LEVEL = {
    "$schema",
    "schema_version",
    "circuit",
    "intent",
    "facts",
    "reference",
    "options",
}
OPTIONS = {"tolerance"}


class SpecError(ValueError):
    """A spec file that can't be read or doesn't follow the format."""


@dataclass
class Spec:
    path: Path
    circuit_path: Path
    facts: list
    intent: str | None = None
    reference_path: Path | None = None
    tolerance: float | None = None

    def circuit_text(self) -> str:
        return _read(self.circuit_path, "circuit")

    def reference_text(self) -> str | None:
        return _read(self.reference_path, "reference") if self.reference_path else None


def _read(path: Path, what: str) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise SpecError(f"The {what} file {path} does not exist.") from None
    except OSError as e:
        raise SpecError(f"Couldn't read the {what} file {path}: {e}") from None


def load_spec(path: str | Path) -> Spec:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SpecError(f"{path} does not exist.") from None
    except json.JSONDecodeError as e:
        raise SpecError(f"{path} is not valid JSON: {e}") from None
    if not isinstance(data, dict):
        raise SpecError(f"{path}: a spec should be a JSON object.")
    unknown = set(data) - TOP_LEVEL
    if unknown:
        raise SpecError(
            f"{path}: unknown field {', '.join(sorted(map(repr, unknown)))}. "
            f"Fields: {', '.join(sorted(TOP_LEVEL - {'$schema'}))}."
        )
    if data.get("schema_version") != SCHEMA_VERSION:
        raise SpecError(f"{path}: schema_version should be {SCHEMA_VERSION}.")
    circuit = data.get("circuit")
    if not isinstance(circuit, str) or not circuit.strip():
        raise SpecError(f"{path}: 'circuit' should be the .qasm file's path, relative to the spec.")
    facts = data.get("facts")
    if not isinstance(facts, list) or not facts:
        raise SpecError(f"{path}: 'facts' should be a non-empty list of facts.")
    intent = data.get("intent")
    if intent is not None and not isinstance(intent, str):
        raise SpecError(f"{path}: 'intent' should be a string.")
    options = data.get("options", {})
    if not isinstance(options, dict) or set(options) - OPTIONS:
        raise SpecError(f"{path}: 'options' takes only {', '.join(sorted(OPTIONS))}.")
    reference = data.get("reference")
    if reference is not None and (not isinstance(reference, str) or not reference.strip()):
        raise SpecError(f"{path}: 'reference' should be the path of a .qasm file.")
    base = path.parent
    return Spec(
        path=path,
        circuit_path=(base / circuit).resolve(),
        facts=facts,
        intent=intent,
        reference_path=(base / reference).resolve() if reference else None,
        tolerance=options.get("tolerance"),
    )


def run_spec(spec: Spec, circuit_override: str | Path | None = None) -> dict:
    """Run a spec. A problem with the files becomes an ERROR report, not an exception."""
    started = time.perf_counter()
    try:
        circuit_path = Path(circuit_override).resolve() if circuit_override else spec.circuit_path
        circuit = _read(circuit_path, "circuit")
        reference = spec.reference_text()
    except SpecError as e:
        report = error_report(str(e), started)
    else:
        options = {}
        if spec.tolerance is not None:
            options["tolerance"] = spec.tolerance
        report = validate(circuit, spec.facts, reference=reference, options=options)
        report.pop("spec", None)
    report["spec_file"] = str(spec.path)
    report["circuit_file"] = str(circuit_override or spec.circuit_path)
    if spec.intent:
        report["intent"] = spec.intent
    return report
