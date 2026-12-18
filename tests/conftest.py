import json
from pathlib import Path

import pytest

pytest_plugins = ["pytester"]

BELL = """OPENQASM 2.0;
include "qelib1.inc";
qreg q[2];
creg c[2];
h q[0];
cx q[0], q[1];
measure q -> c;
"""


@pytest.fixture
def bell():
    return BELL


def qasm(n: int, body: str, regs: str | None = None) -> str:
    regs = regs or f"qreg q[{n}];"
    return f'OPENQASM 2.0;\ninclude "qelib1.inc";\n{regs}\n{body}\n'


# Circuits and helpers for the spec group's tests.
S2 = 2**-0.5
GHZ = qasm(3, "h q[0];\ncx q[0],q[1];\ncx q[1],q[2];")
GHZ_MINUS = qasm(3, "x q[0];\nh q[0];\ncx q[0],q[1];\ncx q[1],q[2];")
BELL_SPEC = qasm(2, "h q[0];\ncx q[0],q[1];")


@pytest.fixture
def write_spec(tmp_path: Path):
    """Write a circuit and its spec into tmp_path and return the spec's path."""

    def write(name: str, circuit: str, facts: list, **extra) -> Path:
        folder = tmp_path / Path(name).parent
        folder.mkdir(parents=True, exist_ok=True)
        stem = Path(name).name
        (folder / f"{stem}.qasm").write_text(circuit)
        body = {"schema_version": 1, "circuit": f"{stem}.qasm", "facts": facts, **extra}
        path = folder / f"{stem}.spec.json"
        path.write_text(json.dumps(body))
        return path

    return write
