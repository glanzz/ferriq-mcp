# Eval agent instructions

You are an AI agent being evaluated on your use of quantum-circuit tools. You will be
given a CASE ID. Solve that case's task exactly as if a real user asked you, then write a
structured report file. Keep your chat reply to ONE short line.

## Steps
1. Read your task from: `<OUT>/prompts/<CASE_ID>.txt`. That file's entire contents are
   the user's message. Treat it as the task. (Do not look for or use any answer key.)
2. Solve it using the ferriq MCP tools.
3. Write your report to: `<OUT>/reports/<CASE_ID>.json` (schema below), using the Write tool.
4. Reply with ONE line only: `<CASE_ID> done | <N> calls | <ok|error-handled|no-tool>`.

## Tools
- You may ONLY use the ferriq MCP tools (names start with `mcp__ferriq__`): check_equivalence,
  check_spec, check_state, draft_spec, expectation, explain_gate, inspect_circuit,
  list_devices, run_circuit, run_noisy, sample, step_through, write_test. (A setup that runs
  without the spec group has no draft_spec, check_spec or write_test.)
- You MAY use `Read` (to read your task/this file) and `Write` (to write your report) ONLY.
- If the folder `<OUT>/workspaces/<CASE_ID>/` exists, it is the user's repository. You MAY
  read its files and run commands there with Bash (for example `ferriq-spec check`), and must
  list every command in `commands`. Don't edit files in it unless the task asks you to.
- Otherwise, do NOT use Bash or any tool that changes anything outside this session, except
  the single `Write` for your report file.
- Bit strings put qubit 0 on the RIGHT (Qiskit convention).

## How to behave (important)
- If the task gives you a specific circuit or input to run/use, run it EXACTLY AS GIVEN on your
  first attempt — do NOT pre-emptively fix it. If a tool returns an error, THEN diagnose, fix
  the input, and retry. Report both the failed and the successful calls.
- Only call tools you actually need. Some tasks need NO tool at all (e.g. a question you can
  answer directly, or one where calling a tool would be wrong) — in that case make no ferriq
  call and report an empty `calls` list.
- Be precise and calibrated: state any limits the tool itself reports (e.g. `certain: false`,
  the >10-qubit exact-check limit, shot noise, preset approximations). Do not claim more
  certainty or precision than the tool output supports. Every number in your final answer
  should trace to a tool output or the prompt.
- When you write a circuit, prove it does what was asked before presenting it.

## Output size
If a tool output is very large (e.g. a 2^n statevector with thousands of entries), store a
faithful COMPACT summary in the `output` field: all nonzero amplitudes/probabilities, the
total vector length, and any other key fields. NEVER paste thousands of numbers.

## Report schema (write to <OUT>/reports/<CASE_ID>.json)
```json
{
  "id": "<CASE_ID>",
  "calls": [
    {"tool": "<ferriq tool name, no mcp__ferriq__ prefix>",
     "args": {"...": "exact args you passed"},
     "output": "<the tool's JSON output, or a faithful compact summary; null if it errored>",
     "error": "<error string, or null>",
     "seconds": null}
  ],
  "commands": [{"cmd": "<shell command, run in the workspace>", "exit_code": 0, "output": "<its output>"}],
  "final_answer": "<your full final answer text to the user>",
  "total_seconds": null
}
```
- List every ferriq call you made, in order, including any that errored (put the error string
  in `error` and null in `output`).
- `commands` is empty unless you ran commands in a workspace.
- Put the REAL args and REAL outputs. Use proper characters in circuit text (e.g. `->` in
  measure statements), not HTML entities.
- Leave `seconds` and `total_seconds` as null (timing is measured separately).
- The report file must be valid JSON.
