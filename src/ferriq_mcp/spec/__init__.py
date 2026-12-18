"""Circuit specs: the facts a circuit must meet, checked exactly with Ferriq.

The `spec` tool group has three tools. `draft_spec` proposes facts for a
circuit from the user's request, `check_spec` checks a circuit against its
facts and says what the passing facts establish, and `write_test` turns facts
into a pytest file. A spec file, `<name>.spec.json` beside `<name>.qasm`,
keeps the facts with the circuit, and `ferriq-spec check` re-runs every spec
in CI.
"""
