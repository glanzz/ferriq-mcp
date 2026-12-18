---
name: ferriq-spec
description: Write, change or ship a quantum circuit with a spec that shows what it does, and turn the spec into a pytest file. Use whenever you write or edit OpenQASM for a user, rewrite or optimise an existing circuit, are asked whether a circuit is correct, or are asked for tests of circuit code. Needs the ferriq MCP server with the spec tools (`--tools spec` or `--tools all`). Not for questions that only ask what a gate or circuit does.
---

# Writing circuits with a spec

You may write the circuit, but your own claim that it is correct is not
evidence. The spec is: a short list of facts that `check_spec` checks
exactly, which the repository's CI re-runs on every change.

Skip this skill for plain questions ("what does H do?", "what is a Bell
state?"). Use the ordinary tools for those.

## The steps

1. Work out the behaviour the user asked for. If it's ambiguous in a way
   that changes the facts (which sign of a GHZ state, which qubit is most
   significant), ask.
2. Write or change the OpenQASM 2.0.
3. Call `draft_spec` with the circuit and the user's request (and the
   original circuit as `reference` for a rewrite). It proposes facts filled
   in from what the circuit does, each marked `"source": "observed"`.
4. Compare each proposed fact with the request. Drop the ones the request
   doesn't ask for, correct any value that differs from what was asked, add
   any the request needs that the draft missed (see below), and set
   `"source": "request"` on each fact you keep. A draft fact is only what
   the circuit does; it says nothing about whether that is what was asked.
5. Call `check_spec` once with the circuit and all the facts.
6. On FAIL, fix the circuit, not the facts, and call again. Change a fact
   only if the fact was wrong about the request, and tell the user you did.
7. On ERROR, say what couldn't be checked and why. Never report a value you
   worked out yourself in its place, and never call an ERROR a pass.
8. If the user keeps circuits in a repository, save the report's `spec`
   as `<name>.spec.json` beside `<name>.qasm`, with `circuit` set to the
   file name. Pass `options.circuit_path` and `options.intent` to have
   them filled in.
9. If the user wants tests in their own pytest suite, call `write_test`
   with the same facts (every kind but `equivalent_to`). It returns a file
   that needs only `ferriq` and `numpy`; save it in the project's tests
   folder and run the project's test command.
10. Tell the user the status, what the coverage establishes, what it does
    not, and where the spec or test file is.

You can skip `draft_spec` when the user has already stated the facts
exactly; write them yourself and go to step 5.

## Choosing facts

| The user wants | Use | Why |
| --- | --- | --- |
| A specific state | `state` | Fixes every amplitude up to global phase, signs included |
| A rewrite or optimisation of a circuit | `equivalent_to` with the original | Same action on every input, not just from 0...0 |
| A distribution, like a search succeeding | `probabilities` | Exactly what was asked; phases don't matter |
| Some outcomes ruled out | `never` | |
| An energy or a correlation | `expectation` | X or Y terms also pin some phases |

`probabilities` alone can't tell (|000>+|111>)/sqrt(2) from
(|000>-|111>)/sqrt(2). If the sign matters, use `state`, or add an
`expectation` of XXX (+1 for the plus sign, -1 for the minus sign).

Two circuits can prepare the same state from 0...0 and still be different
operations. For a rewrite, `state` is not enough: use `equivalent_to`.

## Reading the report

- If the summary says facts are still marked observed, go back to step 4:
  the report then shows what the circuit does, not that it was asked for.
- `status` is PASS only if every required fact passed. FAIL means a fact
  was checked and is false. ERROR means something couldn't be checked.
  INCOMPLETE means a required fact was skipped.
- `coverage` has five properties: basis_distribution, selected_observables,
  relative_phase, target_state, unitary_equivalence. Each is ESTABLISHED,
  PARTIAL or NOT_ESTABLISHED.
- Claim only what is ESTABLISHED. If relative_phase is NOT_ESTABLISHED, don't
  say the circuit prepares the state; say it gives the right outcome
  probabilities. If unitary_equivalence is PARTIAL (11 to 20 qubits), say the
  circuits agreed on 12 random inputs, which makes equivalence very likely
  but not certain.
- Quote `does_not_establish` when the user asks whether the circuit is
  "correct".

## In CI

`ferriq-spec check` re-runs every `*.spec.json` in the repository and fails
on FAIL, ERROR, INCOMPLETE, or a governed circuit with no spec. Governed
folders are set under `[tool.ferriq-spec]` in pyproject.toml. Run it before
you say the work is done, if the project has it.

## Tips

- Qubit 0 is the rightmost bit in every bit string and Pauli string.
- Facts are checked on the state just before measurement, over all qubits.
- The default tolerance is 1e-6; exact simulation is good to about 1e-12.
- A typo in a fact's field is an ERROR, not ignored. Fix it.
- Test the property the user cares about, not every amplitude. A Grover
  search should be checked on the marked item's probability, not the whole
  state.
