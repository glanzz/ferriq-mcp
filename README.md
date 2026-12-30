# ferriq-mcp

<!-- mcp-name: io.github.glanzz/ferriq-mcp -->

An MCP server that lets AI assistants verify, simulate and debug quantum circuits with
[Ferriq](https://github.com/glanzz/ferriq), an exact state-vector simulator
written in Rust.

Assistants write quantum code that runs but gives the wrong answer. With
this server they can check their own work: compare a circuit with the one
it replaces, confirm the state it prepares, preview hardware noise, and turn
expected behaviour into unit tests. Everything runs locally; no circuit
leaves your machine.

## Install

ferriq-mcp needs Python 3.10 or later. With [uv](https://docs.astral.sh/uv/):

```bash
uvx ferriq-mcp --help
```

Then add it to your assistant.

Claude Code:

```bash
claude mcp add ferriq -- uvx ferriq-mcp
```

Claude Desktop, Cursor and other clients that read an `mcpServers` file:

```json
{
  "mcpServers": {
    "ferriq": {
      "command": "uvx",
      "args": ["ferriq-mcp"]
    }
  }
}
```

VS Code (`.vscode/mcp.json`):

```json
{
  "servers": {
    "ferriq": {
      "command": "uvx",
      "args": ["ferriq-mcp"]
    }
  }
}
```

## Install as a plugin

The repo is also a plugin that bundles the five skills below with the
server, with all tool groups loaded.

Claude Code:

```bash
claude plugin marketplace add glanzz/ferriq-mcp
claude plugin install ferriq@ferriq
```

Or, inside a session on Claude Code 2.1.275 or later:

```
/plugin install ferriq --marketplace glanzz/ferriq-mcp
```

Gemini CLI:

```bash
gemini extensions install https://github.com/glanzz/ferriq-mcp
```

Skills only, for any agent the [skills CLI](https://skills.sh) supports.
Add the server as shown above as well:

```bash
npx skills add glanzz/ferriq-mcp
```

The plugin starts `uvx ferriq-mcp==0.1.0 --tools all`, so it needs uv. On
first start uv downloads ferriq-mcp, ferriq, mcp and numpy from PyPI. The
server itself makes no network calls: circuits and results stay on your
machine.

## Tool groups

Too many tools make assistants choose badly, so tools come in groups and
only two load by default.

| Group | Tools | Loaded by default |
|---|---|---|
| verify | `check_equivalence`, `check_state` | yes |
| simulate | `run_circuit`, `sample`, `expectation`, `inspect_circuit` | yes |
| hardware | `list_devices`, `run_noisy` | no |
| tutor | `step_through`, `explain_gate` | no |
| unit-tests | `check_expectations`, `write_test` | no |

Choose groups with `--tools` or the `FERRIQ_MCP_TOOLS` variable:

```bash
claude mcp add ferriq -- uvx ferriq-mcp --tools verify,simulate,unit-tests
```

`--tools all` loads all 12 tools. To print each group and its tools without starting the server, run:

```bash
ferriq-mcp --list-tools
```

## Skills

The `skills/` folder has one skill per group. A skill tells the assistant
when to reach for its tools and how to read the answers. To use them with
Claude Code, copy the folders into `~/.claude/skills/` (for all projects)
or `.claude/skills/` in a project:

```bash
cp -r skills/* ~/.claude/skills/
```

Other agents that read `SKILL.md` files can use the same folders.

## Evaluation

The repo uses an offline evaluation: a synthetic dataset of 200 cases covering
quantum workflows, verification, edge cases, load tests and grounding. The
dataset is public on [Hugging Face](https://huggingface.co/datasets/bhargavcn/ferriq-mcp-evals),
and the harness, scripts and instructions ship with this repository.

An assistant works through the 200 tasks with these tools. Each task goes to a
fresh assistant that can reach only the ferriq tools. It reads the request,
decides what to call, and writes its answer.

| Tasks | Count | What they cover |
| --- | --- | --- |
| Single tool | 72 | All twelve tools, one at a time |
| Workflow | 40 | Multi-step chains of calls |
| Edge case | 40 | Broken or unusual input |
| Load | 24 | Large circuits, many shots, long batches |
| Grounding | 24 | Prompts written to tempt an assistant into overclaiming |

Two graders score each answer.

| Grader | What it checks |
| --- | --- |
| Automatic scorer | The right tool was chosen, the arguments were correct, a circuit the assistant wrote really prepares the state it claims, multi-step calls ran in order, and every number in the answer traces back to a tool output |
| LLM judge | The answer stays inside the limits the tools report, invents nothing, matches the exact values, and recovers after an error |

### Latest run

| Measure | Grader | Result |
| --- | --- | --- |
| Correct arguments | Automatic | Every case |
| Circuits that pass their state check | Automatic | Every circuit |
| Right tool chosen | Automatic | 90% |
| Groundedness | LLM judge | 0.96 |
| Calibration against the tools' stated limits | LLM judge | 0.99 |
| Numeric accuracy | LLM judge | 0.95 |

The run also caught the mistakes that matter:

- On very large or oddly formatted circuits, the assistant sometimes reasons
  about the answer instead of running the tool.
- In one case it reported a value it had worked out by hand instead of
  surfacing the error the tool returned.

Because the server is checked on its own, a failure here points at the
assistant rather than the simulator. Running the same tasks against a
different model gives scores you can compare directly. To run it yourself, see
[evals/agent-harness](evals/agent-harness/README.md).

## Conventions

- Circuits are OpenQASM 2.0 text. From Qiskit, use `qiskit.qasm2.dumps`.
- Bit strings and Pauli strings put qubit 0 on the right, as Qiskit does.
- `check_equivalence` is exact up to 10 qubits. From 11 to 20 qubits it
  runs both circuits on random inputs and says so.
- Noisy runs support one- and two-qubit gates.

## Limits

Each call handles up to 20 qubits (8 for `step_through`), 100,000 shots
and programs up to 200,000 characters. The tools read circuits as data and
never run code from a request. `write_test` returns test code as text for
you to review and save.

## Development

```bash
pip install -e ".[test]"
pytest
```

[CONTRIBUTING.md](CONTRIBUTING.md) has the CI checks, how to add a tool and how to
claim an issue.

## License

MIT or Apache-2.0, at your option.
