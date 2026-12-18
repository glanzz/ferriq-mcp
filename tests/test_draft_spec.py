"""draft_spec proposes observed facts that check_spec then has to confirm."""

import pytest

from conftest import BELL_SPEC as BELL
from conftest import GHZ, qasm
from ferriq_mcp.groups.spec import check_spec, draft_spec
from ferriq_mcp.qasm import ToolError

I_PHASE = qasm(1, "h q[0];\ns q[0];")
REWRITE = qasm(1, "x q[0];\nh q[0];\nh q[0];\nx q[0];")
EMPTY = qasm(1, "")


def kinds(draft):
    return [f["kind"] for f in draft["facts"]]


def test_state_request_gets_a_phase_exact_state():
    d = draft_spec(I_PHASE, "One qubit in (|0> + i|1>)/sqrt(2); the phase matters.")
    assert kinds(d) == ["state"]
    fact = d["facts"][0]
    assert fact["source"] == "observed"
    assert fact["values"] == {"0": pytest.approx(0.7071067812), "1": [0.0, pytest.approx(0.7071067812)]}
    r = check_spec(I_PHASE, d["facts"])
    assert r["status"] == "PASS" and r["observed_facts"] == ["state"]
    assert r["coverage"]["relative_phase"]["level"] == "ESTABLISHED"


def test_probability_request_and_no_kind_named():
    request = "Measuring should give 00 or 11 with equal probability."
    assert kinds(draft_spec(BELL, request)) == ["probabilities"]
    d = draft_spec(GHZ, "Make me a circuit for my demo.")
    assert kinds(d) == ["state", "probabilities"]
    assert any("names no kind" in n for n in d["notes"])


def test_expectation_uses_paulis_named_in_the_request():
    d = draft_spec(BELL, "The expectation value of ZZ and XX should both be 1.")
    obs = [f for f in d["facts"] if f["kind"] == "expectation"]
    assert [f["observable"][0]["pauli"] for f in obs] == ["ZZ", "XX"]
    assert [f["value"] for f in obs] == [1.0, 1.0]
    d = draft_spec(BELL, "What is the energy of this observable?")
    assert not [f for f in d["facts"] if f["kind"] == "expectation"]
    assert any("Pauli string" in n for n in d["notes"])


def test_rewrite_with_a_reference():
    d = draft_spec(REWRITE, "Simplify this circuit.", reference=EMPTY)
    assert kinds(d) == ["equivalent_to"]
    assert check_spec(REWRITE, d["facts"], reference=EMPTY)["status"] == "PASS"
    d = draft_spec(REWRITE, "Simplify this circuit.")
    assert d["facts"] == []
    assert any("reference" in n for n in d["notes"])


def test_bad_input():
    with pytest.raises(ToolError):
        draft_spec("nope", "anything")
    with pytest.raises(ToolError):
        draft_spec(BELL, "  ")
