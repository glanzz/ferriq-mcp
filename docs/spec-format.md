# Spec format (schema version 1)

A spec is a JSON file named `<name>.spec.json`, kept beside the circuit it
governs. The JSON Schema is `schema/spec-v1.schema.json`.

```json
{
  "schema_version": 1,
  "circuit": "ghz3.qasm",
  "intent": "GHZ state (|000> + |111>)/sqrt(2), with a plus sign",
  "options": {"tolerance": 1e-6},
  "facts": [
    {"id": "ghz-state", "kind": "state", "values": {"000": 0.7071067811865476, "111": 0.7071067811865476}},
    {"id": "xxx-parity", "kind": "expectation", "observable": [{"pauli": "XXX", "coeff": 1}], "value": 1.0}
  ]
}
```

## Top-level fields

| Field | Required | Meaning |
| --- | --- | --- |
| `schema_version` | yes | Always `1` |
| `circuit` | yes | Path to the OpenQASM 2.0 file, relative to the spec file |
| `facts` | yes | A non-empty list of facts |
| `reference` | no | Path to a reference circuit, used by `equivalent_to` facts that give no `circuit` |
| `intent` | no | One line: what the circuit is for |
| `options` | no | Only `tolerance` (default 1e-6), applied to facts that don't set their own |

Unknown fields are an error, so a typo such as `"tolerence"` is caught rather
than ignored.

## Facts

Every fact has a `kind`. `draft_spec`, `check_spec` and `write_test` all take
these kinds (`write_test` takes every kind but `equivalent_to`):

| Kind | Fields | Checks |
| --- | --- | --- |
| `probabilities` | `values`: bitstring to probability; missing outcomes are 0 | The whole outcome distribution |
| `never` | `bitstrings`: list | Those outcomes have probability 0 |
| `state` | `values`: bitstring to amplitude (a number or `[re, im]`) | The state, up to global phase |
| `expectation` | `observable`: `[{"pauli": "ZZ", "coeff": 1}]`, `value` | One expectation value |
| `equivalent_to` | `circuit` (QASM text), or none to use the spec's `reference` | Same unitary up to global phase |

Bitstrings and Pauli strings put qubit 0 rightmost. Facts are checked on the
state before any measurement.

Every fact may also have:

| Field | Meaning |
| --- | --- |
| `id` | A name for the check in reports (default `fact[i]`) |
| `tolerance` | Overrides the spec's tolerance for this fact |
| `required` | `false` makes the fact informational: its result is reported but doesn't change the overall status |
| `skip` | A reason string; the fact is reported SKIPPED and not run |
| `note` | Free text for readers |
| `source` | `request` (default): the fact comes from what was asked. `observed`: it was read off the circuit, as `draft_spec` marks its facts, and nobody has yet compared it with the request |

## Results

Each fact gets PASS, FAIL, ERROR (couldn't be checked, with the reason) or
SKIPPED. The overall status, over required facts only:

1. FAIL if any required fact failed;
2. else ERROR if any required fact couldn't be checked;
3. else INCOMPLETE if any required fact was skipped;
4. else PASS.

A spec with no required facts is an ERROR.

## Coverage

Every report says, for five properties, whether the passing facts establish
them:

| Property | ESTABLISHED by | PARTIAL from |
| --- | --- | --- |
| `basis_distribution` | `probabilities`, `state` | `never` |
| `selected_observables` | `expectation`, `state` | |
| `relative_phase` | `state` | `expectation` with an X or Y term |
| `target_state` | `state` | |
| `unitary_equivalence` | `equivalent_to` checked on the full unitary (up to 10 qubits) | `equivalent_to` checked on random product states (11 to 20 qubits) |

Only passing required facts count. `does_not_establish` lists, in plain
words, what the run leaves unproven.

A fact marked `"source": "observed"` still counts toward coverage, because
it was checked, but the report lists it under `observed_facts` and the
summary says that it shows what the circuit does, not that this is what was
asked.
