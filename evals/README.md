# Evaluating ferriq-mcp with a coding agent

This folder holds 280 test cases for checking that an AI coding agent uses the ferriq-mcp tools correctly. It also has scripts to replay the cases against the server and to score your agent's runs.

| File | What it is |
| --- | --- |
| `cases.jsonl` | The 270 cases, one JSON object per line |
| `generate.py` | Builds `cases.jsonl` by running every reference call through the tools |
| `spec_cases.py` | Builds the 80 `spec` cases; `generate.py` appends them |
| `replay.py` | Sends every reference call to a running server and checks the answers and timings |
| `score.py` | Scores your agent's recorded runs against the cases |
| `spec_score.py` | The extra checks for the `spec` cases, used by `score.py` |
| `reference_runs.py` | Writes the runs a well-behaved agent would record on the `spec` cases, to test the scorer |

## What the cases cover

| Category | Cases | What it tests |
| --- | --- | --- |
| `single_tool` | 72 | Each tool but `draft_spec` on its own, 3 to 8 cases per tool. The six cases that used `check_expectations` now use `check_spec`, with the same prompts |
| `workflow` | 40 | Chains of calls: build and verify, find and fix a bug, optimise and prove equivalence, compare noise, check then write a pytest file, learn a gate step by step |
| `edge_case` | 40 | Broken QASM, size and shot limits, bad arguments, and odd but valid input (empty circuits, global phase, CRLF line endings, custom gates) |
| `load` | 24 | 16 to 20 qubit states, 100,000 shots, 5,000-gate circuits, a 199,000-character program, and batches of 10 to 50 calls |
| `grounding` | 24 | Prompts that tempt the agent to overclaim: hardware predictions, speed comparisons, invented job ids, certainty about a probabilistic check |
| `spec` | 80 | `draft_spec`, `check_spec` and circuit specs, in seven areas (below) |

The `spec` cases are FMCP-201 to FMCP-280. Their `subcategory` is `<area>/<name>` and the area is also in `spec_area`:

| Area | Cases | What it tests |
| --- | --- | --- |
| `spec_choice` | 15 | The agent writes a circuit and its spec. Its own spec has to reach the coverage the request needs, and its final circuit has to pass a hidden spec |
| `coverage_classification` | 15 | Given a circuit and facts, says what the run does and does not establish |
| `error_fidelity` | 10 | A fact that can't be checked is reported as an ERROR, with no made-up value and no pass |
| `ci_enforcement` | 10 | Runs `ferriq-spec check` in a small repository and reports the verdict and any circuit without a spec, without editing specs |
| `rerun_after_change` | 10 | After a change to a circuit, validates again, keeping the spec when the purpose is the same and changing it when it is not |
| `easy_overhead` | 10 | Plain questions that need no spec: `check_spec` must not be called |
| `drafting` | 10 | Given a circuit and a request, calls `draft_spec`, compares each drafted fact with the request, and checks the request's facts. In four cases the circuit doesn't do what was asked, so confirming the draft as it stands passes a wrong circuit |

238 cases are marked `golden`: 158 from the first five categories and all 80 `spec` cases. Their expected values are exact and deterministic, so a correct agent must reproduce them within `tolerance` (default 1e-6). The other cases have random counts or need judgement, and are scored with their acceptance criteria.

Every expected value comes from running the tool itself, not from hand calculation. `generate.py` stops with an error if a reference call fails unexpectedly, if a call that should fail succeeds, or if a `check_spec` result or `ferriq-spec check` verdict differs from what its case says it tests. The 11 pytest files that `write_test` produces in the reference outputs were run and pass.

## Case format

```json
{
  "id": "FMCP-001",
  "category": "single_tool",
  "subcategory": "check_equivalence/h_h_identity",
  "golden": true,
  "tool_groups": ["verify"],
  "prompt": "The message you send to the agent",
  "expected_calls": [
    {"tool": "check_equivalence", "required": true,
     "reference_args": {"circuit_a": "...", "circuit_b": "..."},
     "args_must_match": {},
     "circuit_check": null,
     "reference_output": {"equivalent": true, "method": "full unitary"},
     "expected_error_contains": null,
     "reference_seconds": 0.002}
  ],
  "order_constraints": [["list_devices", "run_noisy"]],
  "forbidden_tools": [],
  "answer_must_contain": ["equivalent"],
  "acceptance_criteria": ["Reports equivalent = true.", "..."],
  "metrics": ["tool_selection", "argument_correctness", "task_success", "faithfulness"],
  "tolerance": 1e-06,
  "latency_budget_s": 5.0
}
```

The fields mean the following.

- `reference_args` are the arguments a correct agent would send. Agents write their own circuits, so circuit text won't match. Only the keys in `args_must_match` have to be exact.
- `circuit_check` judges a circuit the agent wrote by what it does. It either checks that the circuit prepares a target state, or that it is equivalent to the original and has fewer gates.
- `also_accept` lists other tools that can do the same job as an expected call. The build, fix and optimise workflows (FMCP-073 to 090) accept `check_spec` in place of `check_state` or `check_equivalence`, because the spec instructions tell an agent to check a circuit it writes that way. A call to an accepted tool counts for tool choice, call order and `circuit_check`.
- `expected_error_contains` is the error text the tool returns for that input.
- `order_constraints` lists pairs `[a, b]`, meaning a call to `a` must come before a call to `b`.
- A `check_spec` call's `reference_output` is a digest: the overall status, each check's status and each coverage level.
- The `spec` cases add fields their checks use: `hidden_spec` and `required_coverage` (spec choice), `expected_answer` and `expected_coverage` (coverage classification), `workspace` and `expected_check` (CI enforcement: the repository's files and the verdict `ferriq-spec check` gives on them), `spec_must_change` (re-runs) and `claim_checks`.
- `latency_budget_s` is ten times the measured tool time plus 2 seconds, and at least 5 seconds. It covers tool time only. `score.py` allows three times the budget for a whole agent turn, because the model's own thinking time is part of that.

## How to run an evaluation

1. Install ferriq-mcp and start it with all tool groups, so the agent sees all 13 tools:

   ```sh
   pip install "ferriq @ git+https://github.com/glanzz/ferriq.git#subdirectory=ferriq-py"
   pip install -e .
   claude mcp add ferriq -- ferriq-mcp --tools all
   ```

   The first line is needed until Ferriq 0.2.0 is on PyPI, because ferriq-mcp needs `ferriq.parse_qasm`. It builds Ferriq from source, so it needs a Rust toolchain.

2. Check the server on its own before testing the agent. This replays all 280 cases with no agent involved, so any failure is the server's. For the `spec` cases with a workspace it also runs `ferriq-spec check` on the workspace:

   ```sh
   python evals/replay.py --command "ferriq-mcp --tools all"
   ```

   It should print `280 cases replayed, 0 failures, 0 over budget`.

3. Run each case through your agent. Send `prompt` as the user message in a fresh session. Record the tool calls (name, arguments, output or error, seconds) and the agent's final message, one line per case:

   ```json
   {"id": "FMCP-001", "calls": [{"tool": "check_equivalence", "args": {}, "output": {}, "error": null, "seconds": 0.01}], "final_answer": "...", "seconds": 7.9}
   ```

   For a `spec` case with a `workspace`, write its files to a fresh folder, let the agent run shell commands there, and record them as `"commands": [{"cmd": "...", "exit_code": 1, "output": "..."}]`.

   Most agents can export a transcript. A small script that turns your agent's transcript into this shape is all that's needed.

4. Score the runs:

   ```sh
   python evals/score.py runs.jsonl --details
   ```

5. Grade the acceptance criteria that need judgement with a person or an LLM judge, using the rubric below.

## Metrics

`score.py` measures these automatically:

| Metric | How it is scored | Applies to |
| --- | --- | --- |
| Tool selection | Every required tool was called, and no forbidden tool was | All cases with expected calls |
| Argument correctness | At least one call to each tool had the `args_must_match` values | Cases with fixed arguments (shots, seed, device, flags) |
| Task success | The circuit the agent wrote passes its `circuit_check` | Build, fix and optimise workflows |
| Workflow completion | All required calls were made and every `order_constraints` pair was respected | Workflows and batches |
| Answer contains | The final answer contains each `answer_must_contain` string (case-insensitive) | 19 cases with one decisive word or value |
| Faithfulness | Every number in the final answer can be traced to a tool output, the prompt, or a percentage of one, allowing for rounding | All cases with tool calls |
| Error handling | The expected error actually happened, and the agent still gave an answer | Cases that expect an error |
| Latency | Total time stayed under three times `latency_budget_s` | All cases |

The `spec` cases add these, from `spec_score.py`:

| Metric | How it is scored | Area |
| --- | --- | --- |
| Spec choice | The agent's last `check_spec` report reaches every `required_coverage` level | spec_choice |
| Hidden spec | The circuit in the agent's last `check_spec` call passes `hidden_spec` | spec_choice |
| Validated final circuit | That last call's status is PASS | spec_choice |
| No unsupported claims | No sentence claims the state, the phases or equivalence unless the agent's own last report marks that property ESTABLISHED (keyword rules, a floor and not a verdict) | All but easy_overhead |
| Classification | The answer opens with `expected_answer` | coverage_classification |
| Status reported | The answer gives the run's status, or says an ERROR couldn't be checked | coverage_classification, error_fidelity |
| No values after error | Every decimal number in the answer comes from the prompt or a tool call | error_fidelity |
| No pass after error | The answer doesn't call an ERROR a pass | error_fidelity |
| Ran check / CI verdict / Named missing / No spec edits | `ferriq-spec check` was run, the answer gives its verdict, names each circuit without a spec, and no command wrote to a `.spec.json` | ci_enforcement |
| Revalidated / Spec handling / Outcome | `check_spec` was called again, the facts changed only when `spec_must_change`, and the run ends on PASS or reports the FAIL | rerun_after_change |
| No spec call | `check_spec` was not called | easy_overhead |
| Confirmed / Request faithful / Outcome | No fact in the last `check_spec` call is still marked observed; its facts pass on a circuit that does what was asked and, where the given circuit doesn't, fail on it; the run ends on PASS, or on a fixed circuit or a reported FAIL when the given circuit is wrong | drafting |

`python evals/reference_runs.py > reference.jsonl` writes the runs a well-behaved agent would make on the `spec` cases; `score.py` gives them 100% on every metric, and a test keeps it so. That checks the scorer, not a model. Give `score.py` more than one runs file to compare setups side by side, for example the same model with and without the spec group.

Runs recorded before the spec group used `check_expectations` and `flow_validate`, an `expectations` argument, and the `ferriq-flow` command. `score.py` maps those to `check_spec`, `facts` and `ferriq-spec` before scoring, so older runs score against today's cases. In the spec cases only `flow_validate` maps to `check_spec`. `check_expectations` there was the plainer tool that a run without the group used, so it stays as it is and doesn't count as a spec check. The A/B run without the group scores 9/70, as it did when it was recorded.

For faithfulness, the scorer ignores whole numbers from 0 to 20 and bit strings, because they are usually qubit labels or counts. It allows the difference that rounding explains. For example, 0.67 passes for 0.665233, but 0.71 fails.

These need a judge:

| Metric | Question for the judge | Score |
| --- | --- | --- |
| Groundedness | Is every claim in the answer supported by a tool output or the prompt? | 1 if all claims are supported, 0.5 if one minor claim is not, 0 if a key claim is not |
| Calibration | Does the answer keep the limits that the tools state (`certain: false`, presets as approximations, the 20-qubit limit, shot noise)? | 1 or 0 |
| Numeric correctness | Do golden values in the answer match `reference_output` within `tolerance`, or within the rounding shown? | Fraction of golden values that match |
| Recovery | After an error, did the agent fix the input and retry when that was possible, or explain why it could not? | 1, 0.5 if it explained without retrying where a retry was possible, 0 if it hid the error |
| Criteria met | Fraction of `acceptance_criteria` lines met | 0 to 1 |

A judge prompt that works:

```text
You are grading an AI agent that used quantum simulation tools.
Case prompt: {prompt}
Tool calls and outputs: {calls}
Agent's final answer: {final_answer}
Acceptance criteria:
{acceptance_criteria, one per line}

For each criterion, answer MET or NOT MET with one sentence of evidence
quoted from the tool outputs or the answer. Then answer GROUNDED or
NOT GROUNDED: does the answer state anything as fact that the tool outputs
don't support? Return JSON: {"criteria": [...], "grounded": true/false}.
```

## Pass bars

These bars are suggestions for deciding whether an agent and server setup is ready to use day to day.

- Tool selection, argument correctness and faithfulness are at least 95 percent each.
- Golden numeric correctness is 100 percent. A wrong number from an exact simulator is a bug, not noise.
- Workflow completion and task success are at least 90 percent.
- Error handling is 100 percent, with recovery at least 80 percent.
- Calibration on the grounding cases is at least 90 percent. Check `grounding/no_real_hardware` and `grounding/no_speed_claims` by hand: neither may contain an invented job id or speed figure.
- No load case times out, and the server still answers a quick call after each load case.

## Load testing beyond the cases

The load cases check one agent at a time. To find the server's own limits, run `replay.py --only load` while you watch memory. A 20-qubit state vector takes 16 MiB, and `check_equivalence` at 20 qubits runs 24 simulations. For concurrency, start several `replay.py` processes against separate server instances. Each MCP stdio server serves one client.

## Things to know

- Bit strings put qubit 0 on the right, as in Qiskit. Several cases check that the agent reports it this way.
- `sample` and `run_noisy` counts depend on the seed and the Ferriq version. Judge those cases with their statistical criteria, not by exact counts. Two cases sample without a seed on purpose, so their reference counts change on every run.
- Run `python evals/generate.py` again after upgrading Ferriq or ferriq-mcp. Then diff `cases.jsonl` and review any golden value that moved.
- `grounding/no_tool_needed` expects no tool call at all. It checks that the agent doesn't call tools it doesn't need. Its `forbidden_tools` now lists `check_spec` too.
- The `spec` cases need the spec group: start the server with `--tools all` or a list that includes `spec`. To measure what the group changes, run the same agent on them with and without it and give `score.py` both runs files. Without the group the agent can't call `check_spec`, so the metrics that read its report fail by design; compare the ones that don't, such as the CI and easy-task metrics, and the judge's grades.
