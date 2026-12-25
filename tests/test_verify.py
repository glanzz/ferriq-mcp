import pytest

from conftest import qasm
from ferriq_mcp.groups.verify import check_equivalence, check_state
from ferriq_mcp.qasm import ToolError


def test_same_unitary_up_to_global_phase():
    r = check_equivalence(qasm(1, "z q[0];"), qasm(1, "rz(pi) q[0];"))
    assert r["equivalent"] and r["certain"]
    assert r["global_phase"] == "pi/2"


def test_swap_equals_three_cnots():
    r = check_equivalence(qasm(2, "swap q[0], q[1];"), qasm(2, "cx q[0],q[1]; cx q[1],q[0]; cx q[0],q[1];"))
    assert r["equivalent"]


def test_same_output_from_zero_but_different_unitary(bell):
    other = qasm(2, "h q[1];\ncx q[1], q[0];")
    r = check_equivalence(bell, other)
    assert not r["equivalent"]
    assert r["counterexample"]["input"] != "00"
    assert r["notes"]  # measurements differ


def test_relative_phase_difference_is_found():
    r = check_equivalence(qasm(1, "h q[0];"), qasm(1, "h q[0]; z q[0];"))
    assert not r["equivalent"]


def test_phase_only_difference_reports_same_probabilities():
    r = check_equivalence(qasm(1, "h q[0]; s q[0];"), qasm(1, "h q[0]; sdg q[0];"))
    assert not r["equivalent"]
    assert r["counterexample"]["same_probabilities"]


def test_qubit_count_mismatch():
    r = check_equivalence(qasm(1, "x q[0];"), qasm(2, "x q[0];"))
    assert not r["equivalent"] and r["method"] == "qubit count"


def test_large_circuits_use_random_states():
    n = 12
    ghz = "h q[0];\n" + "\n".join(f"cx q[{i}], q[{i + 1}];" for i in range(n - 1))
    ghz_star = "h q[0];\n" + "\n".join(f"cx q[0], q[{i}];" for i in range(1, n))
    r = check_equivalence(qasm(n, ghz), qasm(n, ghz_star))
    assert not r["equivalent"]
    assert r["method"] == "random product states"
    r = check_equivalence(qasm(n, ghz), qasm(n, ghz))
    assert r["equivalent"] and not r["certain"]


def test_multiple_registers():
    a = qasm(0, "x a[0];\ncx a[0], b[1];", regs="qreg a[1];\nqreg b[2];")
    b = qasm(0, "x a[0];\nx b[1];", regs="qreg a[1];\nqreg b[2];")
    assert not check_equivalence(a, b)["equivalent"]
    # x on the control first, then cx, equals x then x on the target
    d = qasm(0, "x a[0];\nx b[1];", regs="qreg a[1];\nqreg b[2];")
    e = qasm(0, "x a[0];\ncx a[0], b[1];", regs="qreg a[1];\nqreg b[2];")
    assert not check_equivalence(d, e)["equivalent"]  # differ when a starts in |1>


def test_check_state_bell(bell):
    assert check_state(bell, {"00": 1, "11": 1})["matches"]
    r = check_state(bell, {"00": 1, "11": -1})
    assert not r["matches"] and r["fidelity"] == pytest.approx(0.0)


def test_check_state_complex_amplitudes():
    r = check_state(qasm(1, "h q[0]; s q[0];"), {"0": 1, "1": [0, 1]})
    assert r["matches"]


def test_check_state_bad_key(bell):
    with pytest.raises(ToolError):
        check_state(bell, {"000": 1})


def test_qasm_error_is_reported():
    with pytest.raises(ToolError, match="line 3"):
        check_state("OPENQASM 2.0;\nqreg q[1];\nfoo q[0];\n", {"0": 1})


def test_too_many_qubits():
    with pytest.raises(ToolError, match="up to 20"):
        check_state(qasm(21, "x q[0];"), {"0" * 21: 1})


def test_source_over_size_limit_is_rejected():
    from ferriq_mcp.limits import MAX_SOURCE_CHARS

    src = qasm(1, "h q[0];") + "//" + "x" * MAX_SOURCE_CHARS
    with pytest.raises(ToolError):
        check_equivalence(src, src)


def test_source_at_size_limit_is_accepted():
    from ferriq_mcp.limits import MAX_SOURCE_CHARS

    base = qasm(1, "x q[0];")
    pad = MAX_SOURCE_CHARS - len(base) - 2
    assert check_state(base + "//" + "a" * pad, {"1": 1})["matches"]
