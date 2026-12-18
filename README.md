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

The repo is also a plugin that bundles the six skills below with the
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
| spec | `draft_spec`, `check_spec`, `write_test` | no |
| hardware | `list_devices`, `run_noisy` | no |
| tutor | `step_through`, `explain_gate` | no |

Choose groups with `--tools` or the `FERRIQ_MCP_TOOLS` variable:

```bash
claude mcp add ferriq -- uvx ferriq-mcp --tools verify,simulate,spec
```

`--tools all` loads all 13 tools.

## Circuit specs

The spec group is for checking that a circuit does what was asked. A spec
is a short list of facts about a circuit: a target state, an outcome
distribution, outcomes that must never appear, an expectation value, or
equivalence to another circuit.

- `draft_spec` simulates a circuit and proposes facts for a request. The
  facts describe what the circuit does, so each is marked `"source":
  "observed"` until the assistant has compared it with the request.
- `check_spec` checks a circuit against facts and reports each one as PASS,
  FAIL, ERROR or SKIPPED. It also reports coverage: which of five properties
  the passing facts establish (outcome distribution, selected observables,
  relative phase, target state, unitary equivalence), so an assistant can
  tell what it has shown from what it hasn't. Facts still marked observed
  are called out in the summary.
- `write_test` turns the same facts into a pytest file for a project's own
  test suite.

The report includes a spec that can be saved as `<name>.spec.json` next
to the circuit. Installing ferriq-mcp also installs the `ferriq-spec`
command, which re-runs every spec in a repository and fails on a FAIL,
an ERROR, or a governed circuit with no spec:

```bash
ferriq-spec check
```

It works in CI, as a pre-commit hook and as an opt-in pytest plugin; see
[docs/spec-ci.md](docs/spec-ci.md). The file format is in
[docs/spec-format.md](docs/spec-format.md), and the
measurements behind the coverage levels (a mutation study over 1,357 mutant
circuits with no coverage claim found false) are in
[docs/spec-measurements.md](docs/spec-measurements.md). CI only re-runs the
specs that are there: a change that weakens or deletes a spec still
needs a reviewer.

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

The repo uses an offline evaluation: a synthetic dataset of 280 cases covering
quantum workflows, verification, edge cases, load tests, grounding and circuit
specs. The
dataset is public on [Hugging Face](https://huggingface.co/datasets/bhargavcn/ferriq-mcp-evals),
and the harness, scripts and instructions ship with this repository.

An assistant works through the tasks with these tools. Each task goes to a
fresh assistant that can reach only the ferriq tools. It reads the request,
decides what to call, and writes its answer.

| Tasks | Count | What they cover |
| --- | --- | --- |
| Single tool | 72 | Twelve tools, one at a time (`draft_spec` is covered in the spec cases) |
| Workflow | 40 | Multi-step chains of calls |
| Edge case | 40 | Broken or unusual input |
| Load | 24 | Large circuits, many shots, long batches |
| Grounding | 24 | Prompts written to tempt an assistant into overclaiming |
| Spec | 80 | Drafting, writing and checking circuit specs with `draft_spec` and `check_spec` |

Two graders score each answer.

| Grader | What it checks |
| --- | --- |
| Automatic scorer | The right tool was chosen, the arguments were correct, a circuit the assistant wrote really prepares the state it claims, multi-step calls ran in order, and every number in the answer traces back to a tool output |
| LLM judge | The answer stays inside the limits the tools report, invents nothing, matches the exact values, and recovers after an error |

### Latest run

A full run of all 280 cases with the spec group loaded, so the assistant has
`draft_spec` and `check_spec`. On the judge's rubric it scored 0.93 for
groundedness, 0.97 for calibration against the tools' stated limits, and 0.93
for numeric accuracy. Across the non-spec cases the pattern is the familiar
one: arguments were almost always right, but on very large or oddly formatted
circuits the assistant sometimes reasoned about the answer instead of running
the tool.

### How the assistant handles the spec tools

The spec cases are where the new tools get used, and the result splits cleanly.
The assistant uses them **honestly but not accurately**. It does not overclaim:
it keeps `check_spec` out of tasks that don't need it (9 of 10 easy-overhead
cases), it almost never claims a property its own last check did not establish
(66 of 70), and the judge scores its spec answers 0.96 for calibration and 0.91
for groundedness.

The gap is competence. The assistant passes every automatic check on 37 of the
80 spec cases. It struggles to choose facts that establish the coverage a task
asks for, to update a spec after the circuit changes, and most of all to
classify what its passing facts actually show: only 1 of 15
coverage-classification cases passed clean. Reading back whether `check_spec`
reported a property as ESTABLISHED, PARTIAL or NOT_ESTABLISHED, and claiming no
more than that, is the hardest part for it. The failures are about getting the
spec right, not about inventing results.

Because the server is checked on its own, a failure here points at the
assistant rather than the simulator. To run it yourself, see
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

## License

MIT or Apache-2.0, at your option.
