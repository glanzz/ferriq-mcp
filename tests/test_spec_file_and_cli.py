import json
import subprocess
import sys

import pytest

from conftest import GHZ, GHZ_MINUS, S2
from ferriq_mcp.spec.cli import main, run_check
from ferriq_mcp.spec.specfile import SpecError, load_spec, run_spec

STATE = {"kind": "state", "values": {"000": S2, "111": S2}}


def run_cli(*args) -> int:
    with pytest.raises(SystemExit) as e:
        main(list(args))
    return e.value.code


def test_load_and_run(write_spec):
    path = write_spec("ghz", GHZ, [STATE], intent="GHZ")
    c = load_spec(path)
    assert c.circuit_path.name == "ghz.qasm"
    r = run_spec(c)
    assert r["status"] == "PASS"
    assert r["intent"] == "GHZ"
    assert "spec" not in r  # a report is not a spec


@pytest.mark.parametrize(
    "body, message",
    [
        ({"schema_version": 2, "circuit": "a.qasm", "facts": [STATE]}, "schema_version"),
        ({"schema_version": 1, "facts": [STATE]}, "'circuit'"),
        ({"schema_version": 1, "circuit": "a.qasm", "facts": []}, "facts"),
        ({"schema_version": 1, "circuit": "a.qasm", "facts": [STATE], "seed": 3}, "unknown field"),
        ({"schema_version": 1, "circuit": "a.qasm", "expectations": [STATE]}, "unknown field"),
        ({"schema_version": 1, "circuit": "a.qasm", "facts": [STATE], "options": {"x": 1}}, "options"),
    ],
)
def test_invalid_specs(tmp_path, body, message):
    path = tmp_path / "a.spec.json"
    path.write_text(json.dumps(body))
    with pytest.raises(SpecError, match=message):
        load_spec(path)


def test_not_json(tmp_path):
    path = tmp_path / "a.spec.json"
    path.write_text("{")
    with pytest.raises(SpecError, match="not valid JSON"):
        load_spec(path)


def test_missing_circuit_file_is_error(write_spec):
    path = write_spec("ghz", GHZ, [STATE])
    path.with_name("ghz.qasm").unlink()
    r = run_spec(load_spec(path))
    assert r["status"] == "ERROR"
    assert "does not exist" in r["error"]


def test_reference_and_options(write_spec, tmp_path):
    (tmp_path / "ref.qasm").write_text(GHZ)
    path = write_spec(
        "ghz",
        GHZ + "x q[1];\nx q[1];\n",
        [{"kind": "equivalent_to"}],
        reference="ref.qasm",
        options={"tolerance": 1e-9},
    )
    assert run_spec(load_spec(path))["status"] == "PASS"
    (tmp_path / "ref.qasm").write_text(GHZ_MINUS)
    assert run_spec(load_spec(path))["status"] == "FAIL"


def test_check_finds_failures_and_missing_specs(tmp_path, write_spec):
    (tmp_path / "pyproject.toml").write_text(
        '[tool.ferriq-spec]\ngoverned = ["circuits/**/*.qasm"]\nexclude = ["circuits/scratch/**"]\n'
    )
    write_spec("circuits/ghz", GHZ, [STATE])
    (tmp_path / "circuits" / "orphan.qasm").write_text(GHZ)
    (tmp_path / "circuits" / "scratch").mkdir()
    (tmp_path / "circuits" / "scratch" / "try.qasm").write_text(GHZ)
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes" / "ungoverned.qasm").write_text(GHZ)

    s = run_check([tmp_path])
    assert s["specs"] == 1
    assert [p.endswith("orphan.qasm") for p in s["missing_specs"]] == [True]
    assert s["status"] == "FAIL"

    (tmp_path / "circuits" / "orphan.qasm").unlink()
    assert run_check([tmp_path])["status"] == "PASS"

    (tmp_path / "circuits" / "ghz.qasm").write_text(GHZ_MINUS)  # a change breaks the spec
    s = run_check([tmp_path])
    assert s["status"] == "FAIL" and s["by_status"] == {"FAIL": 1}


def test_check_with_ferriq_spec_toml_and_invalid_spec(tmp_path, write_spec):
    (tmp_path / "ferriq-spec.toml").write_text('governed = ["*.qasm"]\n')
    write_spec("ghz", GHZ, [STATE])
    (tmp_path / "bad.spec.json").write_text('{"schema_version": 1}')
    s = run_check([tmp_path])
    assert s["status"] == "ERROR"
    assert s["by_status"] == {"PASS": 1, "ERROR": 1}


def test_check_skips_hidden_and_env_folders(tmp_path, write_spec):
    write_spec(".venv/pkg/x", GHZ_MINUS, [STATE])
    write_spec("node_modules/x", GHZ_MINUS, [STATE])
    write_spec("ok", GHZ, [STATE])
    assert run_check([tmp_path])["specs"] == 1


def test_bad_config(tmp_path):
    (tmp_path / "ferriq-spec.toml").write_text('governed = "*.qasm"\n')
    assert run_cli("check", str(tmp_path)) == 2


def test_cli_exit_codes_and_report(tmp_path, write_spec, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = write_spec("ghz", GHZ, [STATE])
    assert run_cli("check") == 0
    assert "1 PASS" in capsys.readouterr().out
    assert run_cli("validate", "--spec", str(path)) == 0
    (tmp_path / "minus.qasm").write_text(GHZ_MINUS)
    assert run_cli("validate", "minus.qasm", "--spec", str(path)) == 1  # same spec, changed circuit
    assert "FAIL" in capsys.readouterr().out
    assert run_cli("validate", "minus.qasm", "--facts", '[{"kind": "never", "bitstrings": ["010"]}]') == 0
    assert run_cli("validate", "minus.qasm") == 2
    assert run_cli("check", "missing-folder") == 2

    (tmp_path / "ghz.qasm").write_text(GHZ_MINUS)
    assert run_cli("check", "--report", "report.json") == 1
    report = json.loads((tmp_path / "report.json").read_text())
    assert report["status"] == "FAIL"
    assert report["results"][0]["checks"][0]["status"] == "FAIL"
    capsys.readouterr()
    assert run_cli("check", "--json") == 1
    assert json.loads(capsys.readouterr().out)["status"] == "FAIL"


def test_check_never_edits_specs(tmp_path, write_spec):
    path = write_spec("ghz", GHZ_MINUS, [STATE])
    before = path.read_bytes()
    run_check([tmp_path])
    assert path.read_bytes() == before


def test_command_line_entry_point():
    out = subprocess.run(
        [sys.executable, "-m", "ferriq_mcp.spec", "--version"], capture_output=True, text=True
    )
    assert out.stdout.startswith("ferriq-spec ")


def test_repository_examples_pass():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    s = run_check([root / "examples" / "spec"])
    assert s["status"] == "PASS", s
    assert s["specs"] >= 5
