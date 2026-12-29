import pytest

from conftest import qasm
from ferriq_mcp.groups.simulate import expectation, inspect_circuit, run_circuit, sample
from ferriq_mcp.qasm import ToolError


def test_sample_uses_classical_bits_and_seed(bell):
    a = sample(bell, 2000, seed=5)
    b = sample(bell, 2000, seed=5)
    assert a == b
    assert set(a["counts"]) <= {"00", "11"}
    assert sum(a["counts"].values()) == 2000


def test_sample_maps_measurements_to_clbits():
    src = qasm(0, "x q[0];\nmeasure q[0] -> c[2];", regs="qreg q[2];\ncreg c[3];")
    assert sample(src, 50, seed=1)["counts"] == {"100": 50}


def test_sample_without_measurements_measures_all():
    r = sample(qasm(3, "x q[2];"), 10)
    assert r["counts"] == {"100": 10} and r["measured"] == "all qubits"


def test_shots_limit(bell):
    with pytest.raises(ToolError):
        sample(bell, 0)


def test_run_circuit_amplitudes(bell):
    r = run_circuit(bell, include_amplitudes=True)
    assert r["probabilities"] == {"00": 0.5, "11": 0.5}
    assert r["amplitudes"]["11"][0] == pytest.approx(0.7071067812)


def test_expectation_pauli_order_and_y():
    # |+i> has <Y> = 1
    r = expectation(qasm(1, "h q[0]; s q[0];"), [{"pauli": "Y"}, {"pauli": "X"}])
    assert [t["value"] for t in r["terms"]] == pytest.approx([1.0, 0.0])
    # qubit 0 is the rightmost letter: X on q0 flips <ZI>? no, <IZ>
    r = expectation(qasm(2, "x q[0];"), [{"pauli": "IZ"}, {"pauli": "ZI"}])
    assert [t["value"] for t in r["terms"]] == pytest.approx([-1.0, 1.0])


def test_expectation_sums_coefficients(bell):
    r = expectation(bell, [{"pauli": "ZZ", "coeff": 2}, {"pauli": "XX", "coeff": 0.5}, {"pauli": "YY"}])
    assert r["expectation"] == pytest.approx(2 + 0.5 - 1)


@pytest.mark.parametrize("term", ["ZZ", None, ["ZZ"], 3])
def test_expectation_rejects_non_object_terms(bell, term):
    with pytest.raises(ToolError, match="Each term"):
        expectation(bell, [term])


@pytest.mark.parametrize(
    "coeff",
    ["abc", "1j", "2", 1j, None, True, float("nan"), float("inf"), 10**400],
    ids=["text", "imaginary-text", "numeric-text", "complex", "null", "bool", "nan", "inf", "overflow"],
)
def test_expectation_rejects_invalid_coefficients(bell, coeff):
    with pytest.raises(ToolError, match="finite real number"):
        expectation(bell, [{"pauli": "ZZ", "coeff": coeff}])


@pytest.mark.parametrize("coeff", [0, 2, -0.5])
def test_expectation_accepts_real_coefficients(bell, coeff):
    result = expectation(bell, [{"pauli": "ZZ", "coeff": coeff}])
    assert result["expectation"] == pytest.approx(coeff)


def test_inspect_circuit(bell):
    r = inspect_circuit(bell)
    assert r["num_qubits"] == 2 and r["gate_count"] == 2
    assert r["gate_counts"] == {"h": 1, "cx": 1}
    assert r["measurements"] == [{"qubit": 0, "clbit": 0}, {"qubit": 1, "clbit": 1}]
    assert "H" in r["drawing"]


def test_sample_shots_upper_limit(bell):
    from ferriq_mcp.limits import MAX_SHOTS

    result = sample(bell, MAX_SHOTS)
    assert sum(result["counts"].values()) == MAX_SHOTS
    with pytest.raises(ToolError):
        sample(bell, MAX_SHOTS + 1)


def test_run_circuit_amplitudes_qubit_limit():
    from ferriq_mcp.limits import MAX_QUBITS_AMPLITUDES

    at_limit = qasm(MAX_QUBITS_AMPLITUDES, "h q[0];")
    result = run_circuit(at_limit, include_amplitudes=True)
    assert result["amplitudes"]
    over_limit = qasm(MAX_QUBITS_AMPLITUDES + 1, "h q[0];")
    with pytest.raises(ToolError):
        run_circuit(over_limit, include_amplitudes=True)


def test_inspect_circuit_gate_counts_register_and_custom_gate():
    src = qasm(3, "h q;\ncx q[0], q[1];\nrz(0.5) q[2];")
    assert inspect_circuit(src)["gate_counts"] == {"h": 3, "cx": 1, "rz": 1}

    custom = qasm(
        1,
        "gate mygate a { h a; z a; }\nmygate q[0];",
    )
    assert inspect_circuit(custom)["gate_counts"] == {"mygate": 1}


def test_inspect_circuit_gate_counts_nested_parens_and_no_space():
    src = qasm(2, "rz(-(pi/4)) q[0];\nu3(pi*(1/2),0,pi) q[1];\nrz(0.5)q[0];")
    assert inspect_circuit(src)["gate_counts"] == {"rz": 2, "u3": 1}
