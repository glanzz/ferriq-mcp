# Running circuit specs in CI

Installing ferriq-mcp also installs the `ferriq-spec` command.
`ferriq-spec check` finds every `*.spec.json` under the given folders (default
`.`), runs each against its circuit, and lists governed circuits that have no
spec. It exits 0 when everything passes and 1 otherwise (2 for a usage or
configuration error). The spec format is in
[spec-format.md](spec-format.md).

## Which circuits must have a spec

Add to `pyproject.toml`:

```toml
[tool.ferriq-spec]
governed = ["circuits/**/*.qasm"]
exclude = ["circuits/scratch/**"]
```

or the same keys, without the table header, in `ferriq-spec.toml`. The file
is found by walking up from the current folder, stopping at the repository
root. Without it, only existing specs are checked. On Python 3.10,
reading the file needs `tomli`: install `ferriq-mcp[spec]`.

## What CI does not catch

`ferriq-spec check` re-runs the specs that are in the repository. If a
change weakens a spec or deletes it together with its circuit, the check
still passes; a governed circuit only fails the check when its spec is
missing and the circuit is not. Review changes to `*.spec.json` files like
any other change to tests.

## GitHub Actions

```yaml
- uses: actions/setup-python@v5
  with:
    python-version: "3.13"
- run: pip install ferriq-mcp
- run: ferriq-spec check --report spec-report.json
- uses: actions/upload-artifact@v4
  if: always()
  with:
    name: spec-report
    path: spec-report.json
```

## pre-commit

```yaml
- repo: https://github.com/glanzz/ferriq-mcp
  rev: v0.2.0
  hooks:
    - id: ferriq-spec-check
```

## pytest

The plugin is opt-in, so installing ferriq-mcp never adds tests to a project
by surprise. With `pytest --ferriq-spec`, or `ferriq_spec = true` under
`[tool.pytest.ini_options]`, every `*.spec.json` in the test paths is
collected as a test that fails, with the report, unless the spec passes.
In your own tests:

```python
from ferriq_mcp.spec.testing import assert_spec

def test_ghz():
    assert_spec("circuits/ghz.spec.json")
```
