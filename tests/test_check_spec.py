import json

import pytest

from conftest import BELL_SPEC as BELL
from conftest import GHZ, GHZ_MINUS, S2, qasm
from ferriq_mcp.spec.coverage import ESTABLISHED, NOT_ESTABLISHED, PARTIAL
from ferriq_mcp.spec.validate import validate

GHZ_STATE = {"kind": "state", "values": {"000": S2, "111": S2}}
GHZ_PROBS = {"kind": "probabilities", "values": {"000": 0.5, "111": 0.5}}
XXX = {"kind": "expectation", "observable": [{"pauli": "XXX"}], "value": 1.0}


def levels(report):
    return {p: e["level"] for p, e in report["coverage"].items()}


def test_pass_with_state_establishes_the_state():
    r = validate(GHZ, [GHZ_STATE])
    assert r["status"] == "PASS"
    cov = levels(r)
    assert cov["target_state"] == ESTABLISHED
    assert cov["relative_phase"] == ESTABLISHED
    assert cov["basis_distribution"] == ESTABLISHED
    assert cov["unitary_equivalence"] == NOT_ESTABLISHED
    assert "unitary_equivalence" in r["summary"]


def test_probabilities_cannot_see_the_sign_of_ghz():
    """The blind spot the coverage report exists for."""
    for circuit in (GHZ, GHZ_MINUS):
        r = validate(circuit, [GHZ_PROBS])
        assert r["status"] == "PASS"
        assert levels(r)["relative_phase"] == NOT_ESTABLISHED
        assert levels(r)["target_state"] == NOT_ESTABLISHED
        assert any("relative phases" in s for s in r["does_not_establish"])
    assert validate(GHZ_MINUS, [GHZ_STATE])["status"] == "FAIL"
    assert validate(GHZ_MINUS, [XXX])["status"] == "FAIL"


def test_xy_expectation_is_partial_phase_coverage():
    r = validate(GHZ, [GHZ_PROBS, XXX])
    assert r["status"] == "PASS"
    assert levels(r)["relative_phase"] == PARTIAL
    assert r["coverage"]["selected_observables"]["observables"] == ["XXX"]
    z_only = validate(GHZ, [{"kind": "expectation", "observable": [{"pauli": "ZZI"}], "value": 1}])
    assert levels(z_only)["relative_phase"] == NOT_ESTABLISHED


def test_never_is_partial_distribution():
    r = validate(BELL, [{"kind": "never", "bitstrings": ["01", "10"]}])
    assert r["status"] == "PASS"
    assert levels(r)["basis_distribution"] == PARTIAL


def test_equivalence_exact_and_sampled():
    rewritten = GHZ + "x q[2];\nx q[2];\n"
    r = validate(rewritten, [{"kind": "equivalent_to"}], reference=GHZ)
    assert r["status"] == "PASS"
    assert r["checks"][0]["method"] == "full unitary"
    assert levels(r)["unitary_equivalence"] == ESTABLISHED

    n = 11
    body = "h q[0];\n" + "".join(f"cx q[{k}],q[{k + 1}];\n" for k in range(n - 1))
    big = qasm(n, body)
    r = validate(big, [{"kind": "equivalent_to", "circuit": big}])
    assert r["status"] == "PASS"
    assert "random product states" in r["checks"][0]["method"]
    assert levels(r)["unitary_equivalence"] == PARTIAL


def test_same_state_is_not_same_unitary():
    fan_out = qasm(3, "h q[0];\ncx q[0],q[2];\ncx q[0],q[1];")
    assert validate(fan_out, [GHZ_STATE])["status"] == "PASS"
    r = validate(fan_out, [{"kind": "equivalent_to"}], reference=GHZ)
    assert r["status"] == "FAIL"
    assert "counterexample" in r["checks"][0]["detail"]


def test_not_equivalent_is_fail():
    r = validate(GHZ_MINUS, [{"kind": "equivalent_to", "circuit": GHZ}])
    assert r["status"] == "FAIL"
    assert r["checks"][0]["status"] == "FAIL"


def test_error_never_collapses_into_fail_or_pass():
    facts = [
        GHZ_STATE,
        {"kind": "probabilities", "values": {"0000": 1}},  # wrong width
        {"kind": "expectation", "observable": [{"pauli": "XX"}], "value": 1},  # wrong width
        {"kind": "states", "values": {}},  # unknown kind
        {"kind": "state", "values": {"000": 1}, "tolerence": 1e-3},  # typo in a field
    ]
    r = validate(GHZ, facts)
    assert [c["status"] for c in r["checks"]] == ["PASS", "ERROR", "ERROR", "ERROR", "ERROR"]
    assert r["status"] == "ERROR"
    assert "tolerence" in r["checks"][4]["message"]
    assert r["spec"] is None  # a spec with invalid facts is never offered for saving


def test_fail_outranks_error():
    r = validate(GHZ_MINUS, [GHZ_STATE, {"kind": "nope"}])
    assert r["status"] == "FAIL"
    assert "fact[1] could not be checked" in r["summary"]


def test_unloadable_circuit_is_error_for_every_fact():
    r = validate("OPENQASM 2.0;\nqreg q[1];\nfoo q[0];", [GHZ_STATE, XXX])
    assert r["status"] == "ERROR"
    assert all(c["status"] == "ERROR" for c in r["checks"])
    assert "could not be loaded" in r["error"]
    assert all(e["level"] == NOT_ESTABLISHED for e in r["coverage"].values())


def test_too_large_is_error():
    big = qasm(21, "h q[0];")
    r = validate(big, [{"kind": "never", "bitstrings": ["1" * 21]}])
    assert r["status"] == "ERROR"
    assert "20" in r["checks"][0]["message"]


def test_bad_reference_is_error_only_for_facts_that_use_it():
    r = validate(GHZ, [GHZ_STATE, {"kind": "equivalent_to"}], reference="not qasm")
    assert [c["status"] for c in r["checks"]] == ["PASS", "ERROR"]
    assert r["status"] == "ERROR"


def test_unused_reference_is_noted():
    r = validate(GHZ, [GHZ_STATE], reference=GHZ)
    assert any("reference" in n for n in r["notes"])


def test_skipped_and_optional_facts():
    r = validate(GHZ, [GHZ_STATE, dict(XXX, skip="too slow on CI")])
    assert r["status"] == "INCOMPLETE"
    assert r["checks"][1]["status"] == "SKIPPED"
    r = validate(GHZ, [GHZ_STATE, dict(XXX, skip="not needed", required=False)])
    assert r["status"] == "PASS"
    r = validate(GHZ_MINUS, [dict(GHZ_PROBS), dict(XXX, required=False)])
    assert r["status"] == "PASS"
    assert r["checks"][1]["status"] == "FAIL"
    r = validate(GHZ, [dict(XXX, required=False)])
    assert r["status"] == "ERROR"  # nothing required: nothing to pass


def test_tolerance_default_and_per_fact():
    approx = {"kind": "probabilities", "values": {"000": 0.4999, "111": 0.5001}}
    assert validate(GHZ, [approx])["status"] == "FAIL"
    assert validate(GHZ, [dict(approx, tolerance=1e-3)])["status"] == "PASS"
    assert validate(GHZ, [approx], options={"tolerance": 1e-3})["status"] == "PASS"
    assert validate(GHZ, [approx], options={"tolerance": -1})["status"] == "ERROR"
    assert validate(GHZ, [approx], options={"bogus": 1})["status"] == "ERROR"


def test_empty_or_wrong_facts():
    assert validate(GHZ, [])["status"] == "ERROR"
    assert validate(GHZ, "nope")["status"] == "ERROR"


def test_measurements_are_noted():
    measured = BELL.replace("qreg q[2];", "qreg q[2];\ncreg c[2];") + "measure q -> c;\n"
    r = validate(measured, [{"kind": "state", "values": {"00": 1, "11": 1}}])
    assert r["status"] == "PASS"
    assert r["circuit"]["has_measurements"] is True
    assert any("measure" in n for n in r["notes"])


def test_spec_body_is_ready_to_save():
    r = validate(
        GHZ,
        [GHZ_STATE, dict(XXX, tolerance=1e-9)],
        options={"circuit_path": "ghz3.qasm", "intent": "GHZ"},
    )
    c = r["spec"]
    assert c["schema_version"] == 1 and c["circuit"] == "ghz3.qasm" and c["intent"] == "GHZ"
    assert "tolerance" not in c["facts"][0]
    assert c["facts"][1]["tolerance"] == 1e-9
    assert validate(GHZ, c["facts"])["status"] == "PASS"
    assert validate(GHZ, c)["status"] == "PASS"  # a whole spec body works too
    json.dumps(r)  # the whole report is JSON


def test_observed_facts_are_flagged():
    observed = dict(GHZ_STATE, source="observed")
    r = validate(GHZ, [observed])
    assert r["status"] == "PASS"
    assert r["observed_facts"] == ["fact[0]"]
    assert r["checks"][0]["source"] == "observed"
    assert "nothing shows that this is what was asked" in r["summary"]
    r = validate(GHZ, [observed, dict(XXX, source="request")])
    assert r["observed_facts"] == ["fact[0]"]
    assert "still marked observed" in r["summary"]
    assert r["checks"][1]["source"] == "request"
    r = validate(GHZ, [GHZ_STATE])
    assert "observed_facts" not in r and "observed" not in r["summary"]
    assert validate(GHZ, [dict(GHZ_STATE, source="guess")])["checks"][0]["status"] == "ERROR"


@pytest.mark.parametrize(
    "fact",
    [
        {"kind": "probabilities", "values": {"000": 1.5}},
        {"kind": "probabilities", "values": {}},
        {"kind": "never", "bitstrings": []},
        {"kind": "state", "values": {"000": "big"}},
        {"kind": "expectation", "observable": [{"pauli": "ZZZ"}]},
        {"kind": "expectation", "observable": [{"pauli": "ZZZ", "coeff": "x"}], "value": 1},
        {"kind": "state", "values": {"000": 1}, "required": "yes"},
        {"kind": "state", "values": {"000": 1}, "tolerance": 0},
        "a string",
    ],
)
def test_malformed_facts_are_errors(fact):
    r = validate(GHZ, [fact])
    assert r["status"] == "ERROR"
    assert r["checks"][0]["message"].startswith("Invalid fact")


def test_versions_are_reported():
    v = validate(GHZ, [GHZ_STATE])["versions"]
    assert set(v) == {"ferriq", "ferriq_mcp"}
