# Contributing to ferriq-mcp

Thanks for helping. Bug reports, documentation and code are all welcome.

## Claim an issue

Comment on the issue before you start, so two people don't do the same work. One pull request should close one issue. For something new, open an issue first.

## Set up

You need Python 3.10 or later. On Linux and Windows, `pip` installs a ready-built `ferriq` wheel. On macOS, `ferriq` currently builds from source, so [install Rust](https://rustup.rs) first.

```bash
git clone https://github.com/glanzz/ferriq-mcp.git
cd ferriq-mcp
pip install -e ".[test]" ruff
pytest -q
```

If you plan to open a pull request, clone your fork instead.

## Before you push

CI runs these on Python 3.10 and 3.13:

```bash
ruff check src tests
ruff format --check src tests
pytest -q
```

`ruff format src tests` fixes the formatting.

## Add a tool

1. Pick the group in `src/ferriq_mcp/groups/`: `verify`, `simulate`, `hardware`, `tutor` or `unit_tests`.
2. Write a function with type hints. Read circuits with `load` from `qasm.py`, and raise `ToolError` with a message that says how to fix the input.
3. Write the docstring for the assistant, because that is what it reads. Say what the tool returns, its limits, and each argument under `Args:`. `ferriq-mcp --list-tools` prints the first line.
4. Register it in the module's `register(server)` function. The server calls that function for each group it loads.
5. Add tests in `tests/`.
6. Update the tool table in the [README](README.md#tool-groups) and the group's `SKILL.md` under `skills/`.

## Conventions

- Circuits are OpenQASM 2.0 text.
- Qubit 0 is the rightmost character in bit strings and Pauli strings, as in Qiskit.
- Size limits are in `src/ferriq_mcp/limits.py`. Use them instead of new numbers.
- Tools treat circuits as data and never run code from a request.

## Evals

`evals/` has 200 cases with expected results. If you change what a tool accepts or returns, replay them against the server:

```bash
python evals/replay.py --command "ferriq-mcp --tools all"
```

It should report 0 failures. No assistant is involved. If a result changed on purpose, say so in the pull request. [evals/README.md](evals/README.md) explains the case format.

## Open a pull request

Fill in the template: the issue it closes, what changed and how you tested it. If you couldn't run a check, say which one.

Contributions are licensed under MIT or Apache-2.0, like the project.
