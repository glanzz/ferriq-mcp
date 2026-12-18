"""Use a spec from a test suite, so a test can't drift from the spec.

    from ferriq_mcp.spec.testing import assert_spec

    def test_ghz():
        assert_spec("circuits/ghz3.spec.json")

Or let pytest collect every spec as a test: `pytest --ferriq-spec`, or
`ferriq_spec = true` under `[tool.pytest.ini_options]`.
"""

from __future__ import annotations

from pathlib import Path

from .specfile import load_spec, run_spec
from .validate import PASS


class SpecFailed(AssertionError):
    def __init__(self, report: dict):
        self.report = report
        lines = [report["summary"]]
        for c in report.get("checks", []):
            if c["status"] != PASS:
                line = f"  {c['id']} ({c['kind']}): {c['status']}"
                lines.append(line + (f": {c['message']}" if c.get("message") else ""))
                if c.get("detail"):
                    lines.append(f"    {c['detail']}")
        super().__init__("\n".join(lines))


def assert_spec(path: str | Path, circuit: str | Path | None = None) -> dict:
    """Run a spec file and raise SpecFailed unless its status is PASS."""
    report = run_spec(load_spec(path), circuit_override=circuit)
    if report["status"] != PASS:
        raise SpecFailed(report)
    return report
