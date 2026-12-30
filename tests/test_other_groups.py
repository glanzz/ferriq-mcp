import pytest

from conftest import qasm
from ferriq_mcp.groups.hardware import list_devices, run_noisy
from ferriq_mcp.groups.tutor import explain_gate, step_through
from ferriq_mcp.groups.unit_tests import check_expectations, write_test
from ferriq_mcp.qasm import ToolError


def test_list_devices():
    info = list_devices()
    names = {d["name"] for d in info["devices"]}
    assert {"ibm_falcon_5q", "ibm_washington"} <= names

    metrics = (
        "readout_error",
        "depolarizing_single_gate",
        "amplitude_damping_single_gate",
        "phase_damping_single_gate",
    )
    for noise in [*(d["noise"] for d in info["devices"]), info["generic_noise"]]:
        assert isinstance(noise["idle_noise_enabled"], bool)
        assert isinstance(noise["crosstalk_enabled"], bool)
        for metric in metrics:
            s = noise[metric]
            assert 0.0 <= s["min"] <= s["mean"] <= s["max"] <= 1.0
    assert info["generic_noise"]["num_qubits"] == 5
    assert "5-qubit" in info["generic_noise"]["note"]


def test_run_noisy_adds_errors(bell):
    r = run_noisy(bell, "ibm_falcon_5q", 4000, seed=3)
    assert set(r["ideal_counts"]) == {"00", "11"}
    assert r["total_variation_distance"] > 0
    assert run_noisy(bell, "ibm_falcon_5q", 4000, seed=3) == r
    falcon = next(d for d in list_devices()["devices"] if d["name"] == "ibm_falcon_5q")
    assert r["noise"] == falcon["noise"]


def test_run_noisy_generic_includes_noise_summary(bell):
    r = run_noisy(bell, "generic", 200, seed=3)
    assert "readout_error" in r["noise"]
    assert isinstance(r["noise"]["idle_noise_enabled"], bool)
    assert isinstance(r["noise"]["crosstalk_enabled"], bool)


def test_run_noisy_device_too_small():
    with pytest.raises(ToolError, match="5 qubits"):
        run_noisy(qasm(6, "x q[5];"), "ibm_falcon_5q", 10)


def test_run_noisy_three_qubit_gate_message():
    with pytest.raises(ToolError, match="ccx"):
        run_noisy(qasm(3, "ccx q[0], q[1], q[2];"), "generic", 10)


def test_unknown_device(bell):
    with pytest.raises(ToolError, match="list_devices"):
        run_noisy(bell, "nope", 10)


def test_step_through(bell):
    steps = step_through(bell)["steps"]
    assert [s["statement"] for s in steps] == ["start", "h q[0];", "cx q[0], q[1];"]
    assert steps[1]["probabilities"] == {"00": 0.5, "01": 0.5}
    assert steps[2]["probabilities"] == {"00": 0.5, "11": 0.5}


def test_step_through_skips_gate_definitions_and_comments():
    src = qasm(1, "// make a NOT from two hadamards and a z\ngate mynot a { h a; z a; h a; }\nmynot q[0];")
    steps = step_through(src)["steps"]
    assert len(steps) == 2 and steps[1]["probabilities"] == {"1": 1.0}


def test_explain_gate():
    assert explain_gate("CX")["name"] == "CNOT"
    with pytest.raises(ToolError):
        explain_gate("warp")


def test_check_expectations(bell):
    r = check_expectations(
        bell,
        [
            {"kind": "probabilities", "values": {"00": 0.5, "11": 0.5}},
            {"kind": "never", "bitstrings": ["01", "10"]},
            {"kind": "state", "values": {"00": 1, "11": 1}},
            {"kind": "expectation", "observable": [{"pauli": "ZZ"}], "value": 1},
        ],
    )
    assert r["all_passed"]
    r = check_expectations(bell, [{"kind": "probabilities", "values": {"00": 1}}])
    assert not r["all_passed"]


def test_write_test_runs(tmp_path, bell):
    out = write_test(
        bell,
        [
            {"kind": "probabilities", "values": {"00": 0.5, "11": 0.5}},
            {"kind": "state", "values": {"00": 1, "11": [1, 0]}},
            {"kind": "expectation", "observable": [{"pauli": "XX"}], "value": 1},
            {"kind": "never", "bitstrings": ["01"]},
        ],
        test_name="bell pair",
    )
    assert out["filename"] == "test_bell_pair.py"
    namespace = {}
    exec(compile(out["code"], out["filename"], "exec"), namespace)
    namespace["test_bell_pair"]()


def test_write_test_catches_wrong_circuit(bell):
    out = write_test(bell, [{"kind": "probabilities", "values": {"01": 1}}])
    namespace = {}
    exec(compile(out["code"], out["filename"], "exec"), namespace)
    with pytest.raises(AssertionError):
        namespace["test_circuit"]()


def test_step_through_tutor_qubit_limit():
    from ferriq_mcp.groups.tutor import MAX_TUTOR_QUBITS

    assert step_through(qasm(MAX_TUTOR_QUBITS, "h q[0];"))["num_qubits"] == MAX_TUTOR_QUBITS
    src = qasm(MAX_TUTOR_QUBITS + 1, "h q[0];")
    with pytest.raises(ToolError):
        step_through(src)


def test_step_through_stops_at_max_steps():
    from ferriq_mcp.limits import MAX_STEPS

    exact = step_through(qasm(1, "x q[0];" * MAX_STEPS), max_steps=MAX_STEPS)
    assert len(exact["steps"]) == MAX_STEPS + 1 and "note" not in exact

    src = qasm(1, "x q[0];" * 70)
    result = step_through(src, max_steps=100)
    assert len(result["steps"]) == MAX_STEPS + 1
    assert "Stopped" in str(result.get("note"))
