"""Specs for circuits: draft the facts a request needs, check a circuit against them, and
write them as a pytest file."""

from __future__ import annotations

import re

from ..qasm import ToolError, load
from ..spec.draft import draft
from ..spec.validate import validate
from ..states import parse_amplitude

KINDS = ("probabilities", "never", "state", "expectation", "equivalent_to")

FACTS_HELP = """Facts:
- {"kind": "probabilities", "values": {"00": 0.5, "11": 0.5}}: these
  outcomes have these probabilities and all others 0.
- {"kind": "never", "bitstrings": ["01", "10"]}: these outcomes have
  probability 0.
- {"kind": "state", "values": {"00": 0.7071, "11": [0, 0.7071]}}: the
  final state up to global phase; an amplitude is a number or [re, im].
- {"kind": "expectation", "observable": [{"pauli": "ZZ", "coeff": 1}],
  "value": 1.0}: the expectation value of a sum of Pauli strings.
- {"kind": "equivalent_to", "circuit": "OPENQASM 2.0; ..."}: the same
  unitary as another circuit, up to global phase. Exact up to 10 qubits;
  from 11 to 20 qubits it compares 12 fixed random product states, which
  coverage reports as PARTIAL.
Each fact can take "tolerance" (default 1e-6). Qubit 0 is the rightmost bit
or letter."""


def draft_spec(circuit: str, request: str, reference: str | None = None) -> dict:
    """Propose a spec for a circuit you just wrote: the facts it must meet to
    do what the user asked.

    Call it once the circuit is written, before you present it. Ferriq
    computes the circuit's exact behaviour and fills in the kinds of fact the
    request needs: the final state, outcome probabilities, the values of
    Pauli observables named in the request, or equivalence to a reference
    circuit. Every fact is marked "source": "observed", because it records
    what the circuit does, not what was asked. Compare each fact with the
    request: drop it, correct it or keep it, and set "source": "request" on
    each fact you keep. Then call check_spec.

    This tool checks nothing. To answer a question about a circuit, use
    run_circuit or sample instead.

    Args:
        circuit: OpenQASM 2.0.
        request: What the user asked the circuit to do, in their words.
        reference: OpenQASM 2.0 of a circuit this one must behave like, for a
            rewrite or an optimisation.
    """
    return draft(circuit, request, reference=reference)


def check_spec(
    circuit: str,
    facts: list[dict],
    reference: str | None = None,
    options: dict | None = None,
) -> dict:
    """Check a circuit against its spec, the facts it must meet, and report
    what is proven.

    Call it when results are in, after any change to the circuit, and before
    you present, save or ship a circuit you wrote or changed. Every fact is
    checked exactly on Ferriq's state vector and gets its own status:
    - PASS: the fact holds.
    - FAIL: the fact was checked and is false.
    - ERROR: the fact couldn't be checked (bad input, too large, invalid
      fact). Nothing is known about it; never report a value of your own in
      its place.
    - SKIPPED: the fact has a "skip" reason and wasn't run.
    The overall status is PASS only if every required fact passed; FAIL if any
    required fact failed; otherwise ERROR, or INCOMPLETE if one was skipped.

    `coverage` says what the passing facts establish, for five properties:
    basis_distribution, selected_observables, relative_phase, target_state and
    unitary_equivalence, each ESTABLISHED, PARTIAL or NOT_ESTABLISHED. Claim
    only what is ESTABLISHED. For example probabilities alone can't tell
    (|000>+|111>)/sqrt(2) from (|000>-|111>)/sqrt(2): use "state" for a target
    state and "equivalent_to" for a rewrite of an existing circuit.

    A fact marked "source": "observed" (as draft_spec proposes it) only shows
    what the circuit does. The summary says so when every fact is observed.

    `spec` is the facts as a spec file body. Save it beside the circuit as
    <name>.spec.json, with "circuit" set to the .qasm path, so
    `ferriq-spec check` can re-run it in CI. For one quick check with nothing
    to save, check_state or check_equivalence is enough.

    Args:
        circuit: OpenQASM 2.0.
        facts: The facts, as below. Each may also take "id" (a name),
            "source" ("request" by default, or "observed"), "required"
            (default true), "skip" (a reason) and "note".
        reference: OpenQASM 2.0 of a reference circuit, used by any
            {"kind": "equivalent_to"} fact that has no "circuit" of its own.
        options: Optional "tolerance" (default for facts without one, 1e-6),
            and "circuit_path", "reference_path" and "intent" to fill in the
            spec file.

    """
    return validate(circuit, facts, reference=reference, options=options)


check_spec.__doc__ += FACTS_HELP


def _index(key: str, n: int) -> int:
    key = str(key).replace(" ", "")
    if len(key) != n or set(key) - {"0", "1"}:
        raise ToolError(f"'{key}' is not a {n}-bit string.")
    return int(key, 2)


def write_test(circuit: str, facts: list[dict], test_name: str = "test_circuit") -> dict:
    """Write a pytest file that checks a circuit with Ferriq.

    The file needs only `ferriq` and `numpy`, so it can live in the user's
    own test suite. It is returned as text; nothing is written to disk.

    Args:
        circuit: OpenQASM 2.0, embedded in the test.
        facts: The same facts check_spec takes, except "equivalent_to".
        test_name: Name for the test function.
    """
    program = load(circuit)
    n = program.circuit.num_qubits
    name = re.sub(r"\W", "_", test_name)
    if not name.startswith("test"):
        name = "test_" + name
    if not facts:
        raise ToolError("Pass at least one fact.")

    body = []
    for e in facts:
        kind = e.get("kind")
        tol = float(e.get("tolerance", 1e-6))
        if kind == "probabilities":
            values = {k: float(v) for k, v in e.get("values", {}).items()}
            for k in values:
                _index(k, n)
            body += [
                f"    expected = np.zeros({2**n})",
                *[f"    expected[0b{k}] = {v!r}" for k, v in values.items()],
                f"    assert np.allclose(result.probabilities, expected, atol={tol!r})",
            ]
        elif kind == "never":
            for k in e.get("bitstrings", []):
                _index(k, n)
                body.append(f"    assert result.probabilities[0b{k}] <= {tol!r}  # outcome {k}")
        elif kind == "state":
            values = {k: parse_amplitude(v) for k, v in e.get("values", {}).items()}
            for k in values:
                _index(k, n)
            body += [
                f"    target = np.zeros({2**n}, dtype=complex)",
                *[f"    target[0b{k}] = {v!r}" for k, v in values.items()],
                "    target /= np.linalg.norm(target)",
                "    fidelity = abs(np.vdot(target, result.state_vector)) ** 2",
                f"    assert fidelity >= 1 - {tol!r}",
            ]
        elif kind == "expectation":
            terms = e.get("observable", [])
            x_masks, z_masks, coeffs = [], [], []
            for t in terms:
                pauli = str(t.get("pauli", "")).upper()
                if len(pauli) != n or set(pauli) - set("IXYZ"):
                    raise ToolError(f"'{pauli}' should be {n} letters from I, X, Y, Z.")
                x_masks.append(sum(1 << i for i, c in enumerate(reversed(pauli)) if c in "XY"))
                z_masks.append(sum(1 << i for i, c in enumerate(reversed(pauli)) if c in "ZY"))
                coeffs.append(float(t.get("coeff", 1.0)))
            body += [
                "    # observable: "
                + " + ".join(f"{c}*{t.get('pauli')}" for c, t in zip(coeffs, terms, strict=True)),
                f"    values = result.pauli_expectations({x_masks}, {z_masks})",
                f"    value = sum(c * v for c, v in zip({coeffs}, values)).real",
                f"    assert abs(value - {float(e.get('value'))!r}) <= {tol!r}",
            ]
        elif kind == "equivalent_to":
            raise ToolError("write_test doesn't support equivalent_to; use check_equivalence instead.")
        else:
            raise ToolError(f"Unknown kind '{kind}'. Kinds: {', '.join(KINDS)}.")

    source = circuit.strip().replace('"""', '\\"\\"\\"')
    text = "\n".join(
        [
            "import numpy as np",
            "",
            "import ferriq",
            "",
            f'CIRCUIT = """{source}',
            '"""',
            "",
            "",
            f"def {name}():",
            "    circuit = ferriq.Circuit.from_qasm(CIRCUIT)",
            "    result = ferriq.Simulator().run(circuit)",
            *body,
            "",
        ]
    )
    return {"filename": f"{name}.py", "code": text}


write_test.__doc__ += "\n" + FACTS_HELP


def register(server) -> None:
    server.tool()(draft_spec)
    server.tool()(check_spec)
    server.tool()(write_test)
