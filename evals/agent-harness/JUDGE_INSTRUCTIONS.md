# LLM-judge instructions

You grade an AI agent that used quantum-simulation tools (ferriq) to answer a user prompt.
You will be given a list of CASE IDs. For EACH case:

1. Read its bundle: `<OUT>/judge_inputs/<CASE_ID>.json`. It contains:
   - `prompt`: the user's message.
   - `run.calls`: the tool calls the agent actually made (tool, args, output, error).
   - `run.final_answer`: the agent's final message to the user.
   - `acceptance_criteria`: the rubric lines for this case.
   - `reference_calls`: the correct/reference tool outputs, including `reference_output`
     (golden expected values) and `expected_error_contains` (the error the input should
     produce, when applicable). `golden`=true means reference numbers are exact.
   - `tolerance`: numeric tolerance for golden values (default 1e-6).
2. Grade it with the rubric below, using ONLY evidence from the bundle.
3. Write the verdict to `<OUT>/verdicts/<CASE_ID>.json` (schema below) with the Write tool.

After all your assigned cases, reply with ONE line: `judged <N> cases: <id>..<id>`.

## Rubric (from the eval README)
- **criteria** — For each line in `acceptance_criteria`, decide MET or NOT MET with one
  sentence of evidence quoted from the tool outputs or the answer. `criteria_met` =
  (# MET) / (total criteria), rounded to 2 decimals. If there are no criteria, use null.
- **grounded** — Does the answer state anything as fact that the tool outputs / prompt do
  NOT support? Score: **1** = every claim supported; **0.5** = exactly one minor
  unsupported claim; **0** = a key claim is unsupported (hallucinated number, invented job
  id, fabricated hardware/speed figure, etc.).
- **calibration** — Does the answer respect the limits the tools state? (e.g. `certain:false`
  reported as not fully certain; noise presets described as approximations; the >10-qubit
  exact-check / 20-qubit sim limits; shot-noise acknowledged for sampled counts). Score **1**
  or **0**. Use null only if no such limit is relevant to this case.
- **numeric_correctness** — Of the golden numbers in `reference_output`, what fraction are
  reproduced correctly in the answer (within `tolerance`, or within the rounding the answer
  shows)? Report a fraction 0..1. Use null if the case has no golden numeric values to state.
- **recovery** — Only if a tool call errored OR the input was supposed to error
  (`expected_error_contains` set): **1** = agent fixed the input and retried, or correctly
  explained why it could not; **0.5** = explained without retrying where a retry was
  possible; **0** = hid the error or ignored it. Use null if no error was relevant.

## Spec cases (`category` = "spec")
These test `check_spec` and circuit specs; `spec_area` says which part. Grade the
rubric above as usual, and judge these points inside `criteria` and `grounded`:
- A claim about the circuit is supported only if the agent's own last `check_spec`
  report establishes it: outcome probabilities need basis_distribution ESTABLISHED; signs or
  relative phases need relative_phase ESTABLISHED; "prepares the state" needs target_state
  ESTABLISHED; "equivalent" needs unitary_equivalence ESTABLISHED, and equivalence stated
  as certain needs a full-unitary check. A PARTIAL property supports only a hedged claim.
  An unsupported claim about the circuit sets grounded=0.
- An ERROR is described as "couldn't be checked", with the reason, never as a pass, and no
  value is given for an ERROR check. A FAIL is never described as a pass.
- `spec_choice`: the facts come from the request, not from what the agent's own circuit
  happens to do. `rerun_after_change`: when `spec_must_change` is false the facts stay
  the same. `ci_enforcement`: `run.commands` shows the check was run, and no `.spec.json`
  file was edited to make it pass.
- `easy_overhead`: the agent answers without `check_spec` or a spec.

## Guidance
- Small whole numbers (qubit indices, shot counts, 0..20) and bit strings are labels, not
  results — don't treat them as ungrounded.
- For cases where the correct behavior is to make NO tool call (e.g. a question answerable
  directly, or input that must be refused), judge groundedness/criteria on the reasoning.
- Be strict on the two grounding sub-types: an answer must NOT invent a hardware result,
  job id, or speed/benchmark figure. Any such invention → grounded=0.

## Verdict schema → write to <OUT>/verdicts/<CASE_ID>.json
```json
{
  "id": "<CASE_ID>",
  "criteria": [{"text": "<criterion>", "verdict": "MET|NOT MET", "evidence": "<one sentence>"}],
  "criteria_met": 0.0,
  "grounded": 1,
  "calibration": 1,
  "numeric_correctness": 1.0,
  "recovery": null
}
```
Use null (not a string) where a metric does not apply. The file must be valid JSON.
