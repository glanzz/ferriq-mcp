# check_spec measurements

Everything here is reproducible from this repository. Numbers are from one run
on a 4-core Linux machine, Python 3.13, ferriq 0.2.0, ferriq-mcp 0.2.0. The
mutation study also runs in CI.

## 1. Spec adequacy and coverage soundness (`bench/mutation_study.py`)

Eleven reference circuits (Bell, minus-sign Bell, GHZ-3, GHZ-4, uniform
superposition, i-phase, QFT-3 on |001>, Grover-2, Bernstein-Vazirani,
Deutsch-Jozsa, a rotations circuit) and every single-edit mutant of each:
insert Z, S, T or X anywhere, insert CZ anywhere, delete a gate, swap a CNOT's
control and target, replace a gate (H/X, S/Sdg, T/Tdg, CX/CZ, ...), change an
angle, swap two adjacent gates. Duplicates are removed: 1,357 mutants.

Ground truth comes from a separate numpy simulator in the script, not from
ferriq. Each mutant falls in one class:

| Class | Mutants | Meaning |
| --- | --- | --- |
| unitary-equivalent | 30 | Same unitary up to global phase |
| same state | 493 | Same output state from 0...0, different unitary |
| phase only | 308 | Same outcome distribution, different state |
| distribution | 526 | Different outcome distribution |

Six specs are written from each reference, one per style, and every
mutant is validated against each. The table is the share of mutants each
style FAILs.

| Style | Facts | unitary-equivalent | same state | phase only | distribution |
| --- | --- | --- | --- | --- | --- |
| P | `probabilities` of every outcome | 0% | 0% | 0% | 100% |
| N | `never` on impossible outcomes | 0% | 0% | 0% | 95% |
| E_Z | every Z_i and Z_i Z_j | 0% | 0% | 0% | 100% |
| E_XY | every X_i, Y_i and X...X | 0% | 0% | 100% | 57% |
| S | `state` | 0% | 0% | 100% | 100% |
| U | `equivalent_to` the reference | 0% | 100% | 100% | 100% |

(N has no facts for three references that can produce every outcome; its
column counts the other eight.)

What this says:

- **Coverage is sound.** In every case where a spec passed a mutant,
  each property its report marked ESTABLISHED was really unchanged. There
  were 0 violations over 1,357 mutants and 6 styles. The script exits 1 on
  any violation, so this is checked, not observed.
- **PARTIAL means partial.** E_XY passed 224 mutants whose relative phase had
  changed, and N passed 24 whose distribution had changed. Both properties
  were reported PARTIAL in those runs, never ESTABLISHED.
- **Only an equivalence fact catches a change that leaves the output state
  alone.** 493 of the mutants (36%) produce the same state from 0...0 but a
  different unitary. A `state` spec passes all of them, and says so: its
  report lists unitary_equivalence under "does not establish". This is the
  case for using `equivalent_to` when a request is a rewrite.
- **Distribution-only specs miss every phase mistake.** P and E_Z pass all
  308 phase-only mutants; their reports never claim relative_phase.

## 2. Overhead over a plain check (`bench/overhead.py`)

The same circuit and facts go to a plain pass/fail check and to `check_spec`,
alternately, 15 times each; the medians are compared. The work is every
spec from the mutation study (63) plus GHZ circuits of 8, 12 and 16 qubits
with a `state` fact and an `equivalent_to` fact (the 12- and 16-qubit
equivalence checks use random product states). The plain check
(`bench/plain_check.py`) is the logic of `check_expectations`, the tool that
`check_spec` replaced.

| | Value |
| --- | --- |
| Cases | 69 |
| Median extra time per call | 0.05 ms |
| Largest extra time per call | 0.3 ms |
| Median ratio check_spec / plain check | 1.07 |
| Slowest single call (8-qubit full-unitary equivalence) | 126 ms |

The per-fact results, coverage profile and spec cost well under a
millisecond; the time is the simulation both share.

## 3. The eval cases

`evals/replay.py` replays the 62 reference `check_spec` calls and 10 `draft_spec` calls in
the 80 `spec` cases over MCP stdio and runs the 10 CI cases through
`ferriq-spec check --json`: 0 mismatches with the recorded status, per-check
status and coverage levels. Agent runs on the `spec` cases are not recorded
yet; see `evals/README.md`.
