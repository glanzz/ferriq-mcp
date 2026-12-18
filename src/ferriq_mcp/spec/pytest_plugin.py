"""Collect *.spec.json specs as pytest tests, when asked to.

Turn it on with `pytest --ferriq-spec`, or with `ferriq_spec = true` in the
pytest configuration. Off by default, so installing ferriq-mcp never adds
tests to a suite by surprise. Nothing beyond pytest is imported until the
plugin is turned on, so it costs other test suites nothing.
"""

from __future__ import annotations

import pytest

SUFFIX = ".spec.json"


def pytest_addoption(parser):
    parser.addoption("--ferriq-spec", action="store_true", help="run every *.spec.json spec as a test")
    parser.addini("ferriq_spec", "run every *.spec.json spec as a test", type="bool", default=False)


def _enabled(config) -> bool:
    return bool(config.getoption("--ferriq-spec") or config.getini("ferriq_spec"))


def pytest_collect_file(parent, file_path):
    if file_path.name.endswith(SUFFIX) and _enabled(parent.config):
        return SpecFile.from_parent(parent, path=file_path)
    return None


class SpecFile(pytest.File):
    def collect(self):
        yield SpecItem.from_parent(self, name="spec")


class SpecItem(pytest.Item):
    def runtest(self):
        from .specfile import SpecError, load_spec, run_spec  # noqa: PLC0415
        from .testing import SpecFailed  # noqa: PLC0415
        from .validate import PASS  # noqa: PLC0415

        try:
            spec = load_spec(self.path)
        except SpecError as e:
            raise SpecFailed({"summary": f"ERROR: invalid spec: {e}", "checks": []}) from None
        report = run_spec(spec)
        if report["status"] != PASS:
            raise SpecFailed(report)

    def repr_failure(self, excinfo):
        from .testing import SpecFailed  # noqa: PLC0415

        if isinstance(excinfo.value, SpecFailed):
            return str(excinfo.value)
        return super().repr_failure(excinfo)

    def reportinfo(self):
        return self.path, None, f"ferriq-spec spec {self.path.name}"
