import json

from conftest import GHZ, GHZ_MINUS, S2
from ferriq_mcp.spec.testing import SpecFailed, assert_spec

STATE = {"kind": "state", "values": {"000": S2, "111": S2}}


def _spec(folder, name, circuit):
    (folder / f"{name}.qasm").write_text(circuit)
    path = folder / f"{name}.spec.json"
    path.write_text(json.dumps({"schema_version": 1, "circuit": f"{name}.qasm", "facts": [STATE]}))
    return path


def test_assert_spec(tmp_path):
    assert assert_spec(_spec(tmp_path, "ok", GHZ))["status"] == "PASS"
    try:
        assert_spec(_spec(tmp_path, "bad", GHZ_MINUS))
    except SpecFailed as e:
        assert "FAIL" in str(e) and e.report["status"] == "FAIL"
    else:
        raise AssertionError("expected SpecFailed")


def test_plugin_is_off_by_default(pytester):
    _spec(pytester.path, "bad", GHZ_MINUS)
    pytester.makepyfile("def test_nothing():\n    pass\n")
    pytester.runpytest().assert_outcomes(passed=1)


def test_plugin_collects_specs(pytester):
    _spec(pytester.path, "ok", GHZ)
    _spec(pytester.path, "bad", GHZ_MINUS)
    result = pytester.runpytest("--ferriq-spec")
    result.assert_outcomes(passed=1, failed=1)
    result.stdout.fnmatch_lines(["*FAIL: fact?0? disproved*"])


def test_plugin_ini(pytester):
    _spec(pytester.path, "ok", GHZ)
    pytester.makeini("[pytest]\nferriq_spec = true\n")
    pytester.runpytest().assert_outcomes(passed=1)
