# Changelog

## [0.2.0] - Unreleased

### Added

- A `spec` tool group, not loaded by default (`--tools spec,...` or
  `--tools all`):
  - `draft_spec` simulates a circuit and proposes facts for a request,
    each marked `"source": "observed"` until it is compared with the request.
  - `check_spec` checks a circuit against a list of facts, reports each as
    PASS, FAIL, ERROR or SKIPPED, says which of five properties the passing
    facts establish, flags facts still marked observed, and returns a spec
    that can be saved as `<name>.spec.json`.
  - `write_test` moves here from the unit-tests group and takes the same
    `facts` list.
- The `ferriq-spec` command (`validate`, `check`) to re-run specs in CI,
  a pre-commit hook, an opt-in pytest plugin (`pytest --ferriq-spec`), and
  `ferriq_mcp.spec.testing.assert_spec`.
- The spec JSON Schema (`spec-v1`), example specs, a `ferriq-spec` skill,
  docs, and the mutation-study and overhead scripts in `bench/`.
- 80 eval cases for the spec group (FMCP-201 to FMCP-280), 10 of them for
  `draft_spec`, their checks in
  the scorer, `ferriq-spec check` replay, and a scorer self-test.

### Changed

- The unit-tests group is now the spec group. `--tools unit-tests` stops
  with a message that names the new group.
- `write_test` takes `facts` instead of `expectations`.
- The eval cases that used `check_expectations` now use `check_spec`, with
  the same prompts. `score.py` maps the old tool names in recorded runs, so
  earlier runs still score.
- `grounding/no_tool_needed` also forbids `check_spec`.
- `score.py` takes several runs files and prints them side by side.
- The build, fix and optimise workflow cases accept `check_spec` in place of
  `check_state` or `check_equivalence` (`also_accept` in the case file).
- The easy-question spec cases forbid `draft_spec` and `write_test` as well as
  `check_spec`. The coverage-question cases check the circuit passed to
  `check_spec`, not the exact facts.

### Removed

- `check_expectations`. `check_spec` takes the same facts and reports more.
- The `ferriq-unit-tests` skill; the `ferriq-spec` skill covers its steps.

## [0.1.0] - 2026-12-16

### Added

- First version: an MCP server with 12 tools in five groups (verify,
  simulate, hardware, tutor, unit-tests), and one skill per group.
- An evaluation set in `evals/`: 200 agent test cases with acceptance
  criteria, 158 of them with exact expected values, plus scripts to replay
  them against the server and to score an agent's runs.
- An agent harness in `evals/agent-harness/` that runs an assistant through
  the cases and grades its answers with an LLM judge.
- Releases publish to PyPI and the MCP Registry from a `v*` tag.
