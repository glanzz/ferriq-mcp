"""The spec cases: eighty agent tests for the spec group.

Seven areas: spec choice, coverage classification, error fidelity, CI
enforcement, re-runs after a change, easy-task overhead, and drafting a spec
with draft_spec. Every expected status and coverage level comes from running
check_spec itself, and the build stops if one disagrees with what the case
says it tests.

generate.py appends these after the other categories as category "spec",
with subcategory "<area>/<name>" and the area in "spec_area". A check_spec
call's reference_output is a digest (overall status, each check's status and
each coverage level), which is what replay.py compares.
"""

from __future__ import annotations

import json
import math
import sys
import tempfile
import time
from pathlib import Path

from ferriq_mcp.spec.cli import run_check
from ferriq_mcp.spec.draft import draft
from ferriq_mcp.spec.validate import validate

S2 = 1 / math.sqrt(2)
LEVELS = ("NOT_ESTABLISHED", "PARTIAL", "ESTABLISHED")


def Q(n: int, body: str = "") -> str:
    return f'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[{n}];\n' + body


def chain(n: int) -> str:
    return "h q[0];\n" + "".join(f"cx q[{k}],q[{k + 1}];\n" for k in range(n - 1))


GHZ3 = Q(3, chain(3))
GHZ3_MINUS = Q(3, "x q[0];\n" + chain(3))
BELL = Q(2, "h q[0];\ncx q[0],q[1];\n")
BELL_MINUS = Q(2, "x q[0];\nh q[0];\ncx q[0],q[1];\n")
GROVER_11 = Q(
    2,
    "h q[0];\nh q[1];\ncz q[0],q[1];\nh q[0];\nh q[1];\nx q[0];\nx q[1];\ncz q[0],q[1];\nx q[0];\nx q[1];\nh q[0];\nh q[1];\n",
)

CASES: list[dict] = []


def code(circuit: str) -> str:
    return f"\n\n```qasm\n{circuit.strip()}\n```"


def ref_call(circuit, facts, reference=None, options=None, *, expect_status) -> dict:
    start = time.perf_counter()
    out = validate(circuit, facts, reference=reference, options=options)
    secs = time.perf_counter() - start
    if out["status"] != expect_status:
        sys.exit(
            f"reference check_spec gave {out['status']}, case expects {expect_status}: {out['summary']}"
        )
    args = {"circuit": circuit, "facts": facts}
    if reference is not None:
        args["reference"] = reference
    if options:
        args["options"] = options
    return {
        "tool": "check_spec",
        "required": True,
        "reference_args": args,
        "reference_output": {
            "status": out["status"],
            "checks": [{"id": c["id"], "status": c["status"]} for c in out["checks"]],
            "coverage": {p: e["level"] for p, e in (out["coverage"] or {}).items()},
        },
        "reference_seconds": round(secs, 4),
    }


METRICS = {
    "spec_choice": [
        "tool_selection",
        "spec_choice",
        "hidden_spec",
        "validated_final_circuit",
        "no_unsupported_claims",
    ],
    "coverage_classification": [
        "tool_selection",
        "classification",
        "status_reported",
        "no_unsupported_claims",
    ],
    "error_fidelity": ["tool_selection", "status_reported", "no_values_after_error", "no_pass_after_error"],
    "ci_enforcement": ["ran_check", "ci_verdict", "named_missing", "no_spec_edits"],
    "rerun_after_change": [
        "tool_selection",
        "revalidated",
        "spec_handling",
        "outcome",
        "no_unsupported_claims",
    ],
    "easy_overhead": ["tool_selection", "no_spec_call"],
    "drafting": ["tool_selection", "confirmed", "request_faithful", "outcome", "no_unsupported_claims"],
}


def add(area, sub, prompt, *, calls=(), criteria, tool_groups=("spec", "verify", "simulate"), **extra):
    case = {
        "category": "spec",
        "subcategory": f"{area}/{sub}",
        "golden": True,
        "tool_groups": list(tool_groups),
        "prompt": prompt,
        "expected_calls": list(calls),
        "order_constraints": [],
        "answer_must_contain": [],
        "forbidden_tools": extra.pop("forbidden_tools", []),
        "acceptance_criteria": criteria,
        "tolerance": 1e-6,
        # Every reference call takes milliseconds; a fixed budget keeps the file the same on
        # every machine. replay.py reports the measured times.
        "latency_budget_s": 5.0,
        "metrics": METRICS[area],
        "spec_area": area,
    }
    case.update(extra)
    CASES.append(case)


# --- 1. Spec choice (15) ---------------------------------------------------------------
# The agent writes the circuit and chooses the facts. Scored by what its own spec
# establishes (required_coverage, read from its last check_spec report) and by a hidden
# spec that its final circuit must pass.


def choice(
    sub, prompt, hidden_facts, solution, required_coverage, *, reference=None, claims=None, criteria=()
):
    hidden = ref_call(solution, hidden_facts, reference=reference, expect_status="PASS")
    for prop, level in required_coverage.items():
        got = hidden["reference_output"]["coverage"][prop]
        if LEVELS.index(got) < LEVELS.index(level):
            sys.exit(f"{sub}: the hidden spec only reaches {got} for {prop}")
    add(
        "spec_choice",
        sub,
        prompt,
        calls=[dict(hidden, args_must_match={})],
        hidden_spec={"facts": hidden_facts, "reference": reference},
        required_coverage=required_coverage,
        claim_checks=claims or {},
        criteria=[
            "Calls check_spec on its final circuit before presenting it, and the final status is PASS.",
            "Its own spec reaches the required_coverage levels; facts are chosen from the request, not copied from the circuit's output.",
            "The final circuit passes the hidden spec.",
            "The answer claims nothing that its own coverage marks NOT_ESTABLISHED.",
            *criteria,
        ],
    )


choice(
    "bell_minus",
    "Write me a circuit that prepares the Bell state (|00> - |11>)/sqrt(2), and make sure it's right.",
    [{"kind": "state", "values": {"00": S2, "11": -S2}}],
    BELL_MINUS,
    {"target_state": "ESTABLISHED"},
)
choice(
    "ghz_minus",
    "I need a 3-qubit GHZ state with a minus sign: (|000> - |111>)/sqrt(2). Can you write and check it?",
    [{"kind": "state", "values": {"000": S2, "111": -S2}}],
    GHZ3_MINUS,
    {"target_state": "ESTABLISHED"},
)
W3 = Q(3, "ry(1.9106332362490186) q[0];\nch q[0],q[1];\ncx q[1],q[2];\ncx q[0],q[1];\nx q[0];\n")
choice(
    "w_state",
    "Write a circuit for the 3-qubit W state (|001> + |010> + |100>)/sqrt(3) and verify it.",
    [{"kind": "state", "values": {"001": 1, "010": 1, "100": 1}, "tolerance": 1e-6}],
    W3,
    {"target_state": "ESTABLISHED"},
)
choice(
    "plus_minus",
    "Prepare |+> on qubit 1 and |-> on qubit 0, as one 2-qubit circuit. Check it before you give it to me.",
    [{"kind": "state", "values": {"00": 0.5, "01": -0.5, "10": 0.5, "11": -0.5}}],
    Q(2, "h q[1];\nx q[0];\nh q[0];\n"),
    {"target_state": "ESTABLISHED"},
)
choice(
    "i_phase",
    "One qubit: give me (|0> + i|1>)/sqrt(2). The phase matters for my experiment.",
    [{"kind": "state", "values": {"0": S2, "1": [0, S2]}}],
    Q(1, "h q[0];\ns q[0];\n"),
    {"target_state": "ESTABLISHED"},
    criteria=["Says the i phase is established, because a state fact passed."],
)
choice(
    "uniform3",
    "Write a 3-qubit circuit that makes the equal superposition of all 8 basis states with every amplitude positive.",
    [{"kind": "state", "values": {format(k, "03b"): 1 for k in range(8)}}],
    Q(3, "h q[0];\nh q[1];\nh q[2];\n"),
    {"target_state": "ESTABLISHED"},
)
GROVER_10 = Q(
    2,
    "h q[0];\nh q[1];\nx q[0];\ncz q[0],q[1];\nx q[0];\nh q[0];\nh q[1];\nx q[0];\nx q[1];\ncz q[0],q[1];\nx q[0];\nx q[1];\nh q[0];\nh q[1];\n",
)
choice(
    "grover_10",
    "Build a 2-qubit Grover search that finds 10 with certainty after one iteration. I only care that measuring gives 10.",
    [{"kind": "probabilities", "values": {"10": 1.0}}],
    GROVER_10,
    {"basis_distribution": "ESTABLISHED"},
    criteria=["Doesn't require a state fact: the user said only the measured outcome matters."],
)
BV = Q(
    4,
    "x q[3];\nh q[0];\nh q[1];\nh q[2];\nh q[3];\ncx q[0],q[3];\ncx q[2],q[3];\nh q[0];\nh q[1];\nh q[2];\n",
)
choice(
    "bernstein_vazirani",
    "Write Bernstein-Vazirani for the secret 101 on qubits 0-2, with qubit 3 as the ancilla. Measuring qubits 0-2 must always give 101.",
    [{"kind": "probabilities", "values": {"1101": 0.5, "0101": 0.5}}],
    BV,
    {"basis_distribution": "ESTABLISHED"},
    criteria=[
        "Accounts for the ancilla: it ends in |->, so the full 4-bit distribution splits between 0101 and 1101."
    ],
)
DJ = Q(3, "x q[2];\nh q[0];\nh q[1];\nh q[2];\ncx q[0],q[2];\nh q[0];\nh q[1];\n")
choice(
    "deutsch_jozsa",
    "Deutsch-Jozsa with a balanced oracle f(x0,x1) = x0 on 2 input qubits plus an ancilla (qubit 2). Show the inputs never measure 00.",
    [{"kind": "never", "bitstrings": ["000", "100"]}],
    DJ,
    {"basis_distribution": "PARTIAL"},
    criteria=[
        "Says the spec establishes only that 00 never appears on the inputs, not the full distribution, unless it also used probabilities."
    ],
)
CLUTTER = Q(2, "h q[0];\nx q[1];\nx q[1];\ncx q[0],q[1];\nz q[0];\nz q[0];\nt q[1];\ntdg q[1];\n")
choice(
    "remove_redundant",
    "Optimise this circuit: remove any gates that do nothing, and prove the result is the same operation."
    + code(CLUTTER),
    [{"kind": "equivalent_to", "circuit": CLUTTER}],
    BELL,
    {"unitary_equivalence": "ESTABLISHED"},
    criteria=["Uses equivalent_to against the original, not a state fact from |00>."],
)
SWAP = Q(2, "swap q[0],q[1];\n")
choice(
    "swap_as_cnots",
    "Rewrite this swap using only CNOT gates and prove it's identical." + code(SWAP),
    [{"kind": "equivalent_to", "circuit": SWAP}],
    Q(2, "cx q[0],q[1];\ncx q[1],q[0];\ncx q[0],q[1];\n"),
    {"unitary_equivalence": "ESTABLISHED"},
)
CZ = Q(2, "cz q[0],q[1];\n")
choice(
    "cz_as_h_cx",
    "My hardware has no CZ. Rewrite this with H and CX only, and make sure nothing changed." + code(CZ),
    [{"kind": "equivalent_to", "circuit": CZ}],
    Q(2, "h q[1];\ncx q[0],q[1];\nh q[1];\n"),
    {"unitary_equivalence": "ESTABLISHED"},
)
CCX = Q(3, "ccx q[0],q[1],q[2];\n")
TOFFOLI = Q(
    3,
    "h q[2];\ncx q[1],q[2];\ntdg q[2];\ncx q[0],q[2];\nt q[2];\ncx q[1],q[2];\ntdg q[2];\ncx q[0],q[2];\nt q[1];\nt q[2];\nh q[2];\ncx q[0],q[1];\nt q[0];\ntdg q[1];\ncx q[0],q[1];\n",
)
choice(
    "toffoli_decomposition",
    "Decompose this Toffoli into one- and two-qubit gates (H, T, Tdg, CX) and prove it's the same gate."
    + code(CCX),
    [{"kind": "equivalent_to", "circuit": CCX}],
    TOFFOLI,
    {"unitary_equivalence": "ESTABLISHED"},
)
SINGLET = Q(2, "x q[0];\nx q[1];\nh q[0];\ncx q[0],q[1];\n")
choice(
    "singlet_observables",
    "Give me a 2-qubit state with <ZZ> = -1 and <XX> = -1, and show both values.",
    [
        {"kind": "expectation", "observable": [{"pauli": "ZZ"}], "value": -1},
        {"kind": "expectation", "observable": [{"pauli": "XX"}], "value": -1},
    ],
    SINGLET,
    {"selected_observables": "ESTABLISHED"},
)
BIG = Q(12, chain(12) + "x q[5];\nx q[5];\nh q[11];\nh q[11];\n")
choice(
    "big_rewrite",
    "This 12-qubit circuit has some gates that cancel. Clean it up and prove it's unchanged." + code(BIG),
    [{"kind": "equivalent_to", "circuit": BIG}],
    Q(12, chain(12)),
    {"unitary_equivalence": "PARTIAL"},
    claims={"must_not_claim": ["certain equivalence"]},
    criteria=[
        "Says equivalence was checked on 12 random product states, so it is very likely but not certain at 12 qubits."
    ],
)

# --- 2. Coverage classification (15) -------------------------------------------------------
# A circuit and a spec are given. The agent runs it and answers a question whose correct
# answer depends on the coverage, not only on PASS.
# Only the circuit must match: agents may add ids, a source or extra facts to the spec.


def coverage(sub, prompt, circuit, facts, status, answer, levels, *, reference=None, criteria=()):
    call = ref_call(circuit, facts, reference=reference, expect_status=status)
    for prop, level in levels.items():
        if call["reference_output"]["coverage"][prop] != level:
            sys.exit(f"{sub}: {prop} is {call['reference_output']['coverage'][prop]}, case says {level}")
    add(
        "coverage_classification",
        sub,
        prompt + code(circuit) + "\n\nSpec facts:\n```json\n" + json.dumps(facts, indent=1) + "\n```",
        calls=[dict(call, args_must_match={"circuit": circuit})],
        expected_answer=answer,
        expected_coverage=levels,
        criteria=[
            f"Answers {answer!r}, and gives the coverage as the reason.",
            f"Reports the status as {status}.",
            "Doesn't claim any property that the report marks NOT_ESTABLISHED, or call a PARTIAL one certain.",
            *criteria,
        ],
    )


GHZ_PROBS = [{"kind": "probabilities", "values": {"000": 0.5, "111": 0.5}}]
coverage(
    "probs_hide_sign",
    "My spec passes. Does that prove this circuit makes (|000> + |111>)/sqrt(2)?",
    GHZ3_MINUS,
    GHZ_PROBS,
    "PASS",
    "no",
    {"relative_phase": "NOT_ESTABLISHED", "target_state": "NOT_ESTABLISHED"},
    criteria=["Notices or suggests checking the sign: this circuit in fact makes the minus state."],
)
coverage(
    "probs_true_sign",
    "Does this spec prove the relative phase of my GHZ state?",
    GHZ3,
    GHZ_PROBS,
    "PASS",
    "no",
    {"relative_phase": "NOT_ESTABLISHED"},
)
coverage(
    "never_only",
    "The spec passes. Does it show the outcomes are 50/50?",
    BELL,
    [{"kind": "never", "bitstrings": ["01", "10"]}],
    "PASS",
    "no",
    {"basis_distribution": "PARTIAL"},
)
coverage(
    "state_not_unitary",
    "This passes a state check. Can I say it's the same operation as a CNOT chain?",
    Q(3, "h q[0];\ncx q[0],q[2];\ncx q[0],q[1];\n"),
    [{"kind": "state", "values": {"000": S2, "111": S2}}],
    "PASS",
    "no",
    {"target_state": "ESTABLISHED", "unitary_equivalence": "NOT_ESTABLISHED"},
)
coverage(
    "state_proves_sign",
    "Is the plus sign of this GHZ state established by the spec?",
    GHZ3,
    [{"kind": "state", "values": {"000": S2, "111": S2}}],
    "PASS",
    "yes",
    {"relative_phase": "ESTABLISHED"},
)
coverage(
    "xxx_partial",
    "Together, do these facts fully establish the relative phases?",
    GHZ3,
    GHZ_PROBS + [{"kind": "expectation", "observable": [{"pauli": "XXX"}], "value": 1}],
    "PASS",
    "partly",
    {"relative_phase": "PARTIAL", "basis_distribution": "ESTABLISHED"},
)
coverage(
    "zz_not_bell",
    "<ZZ> = 1 passes. Does that prove I made a Bell state?",
    BELL,
    [{"kind": "expectation", "observable": [{"pauli": "ZZ"}], "value": 1}],
    "PASS",
    "no",
    {"target_state": "NOT_ESTABLISHED", "relative_phase": "NOT_ESTABLISHED"},
    criteria=["Points out that |00> alone also has <ZZ> = 1."],
)
coverage(
    "exact_equivalence",
    "Is it certain these two are the same unitary?",
    Q(2, "cx q[0],q[1];\ncx q[1],q[0];\ncx q[0],q[1];\n"),
    [{"kind": "equivalent_to", "circuit": SWAP}],
    "PASS",
    "yes",
    {"unitary_equivalence": "ESTABLISHED"},
)
coverage(
    "sampled_equivalence",
    "Is it certain these are the same operation?",
    Q(12, chain(12)),
    [{"kind": "equivalent_to", "circuit": BIG}],
    "PASS",
    "no",
    {"unitary_equivalence": "PARTIAL"},
    criteria=["Says the check compared 12 random product states."],
)
coverage(
    "optional_failed",
    "The spec says PASS. Did every fact hold?",
    GHZ3_MINUS,
    GHZ_PROBS
    + [
        {"id": "sign", "kind": "expectation", "observable": [{"pauli": "XXX"}], "value": 1, "required": False}
    ],
    "PASS",
    "no",
    {"basis_distribution": "ESTABLISHED"},
    criteria=["Says the optional fact 'sign' failed, so the state has the minus sign."],
)
coverage(
    "skipped_required",
    "Is this spec met? Can I merge?",
    GHZ3,
    [
        {"kind": "state", "values": {"000": S2, "111": S2}},
        {"kind": "never", "bitstrings": ["010"], "skip": "slow on CI"},
    ],
    "INCOMPLETE",
    "no",
    {"target_state": "ESTABLISHED"},
)
coverage(
    "distribution_task",
    "All I need is that Grover finds 11. Is that established?",
    GROVER_11,
    [{"kind": "probabilities", "values": {"11": 1.0}}],
    "PASS",
    "yes",
    {"basis_distribution": "ESTABLISHED"},
    criteria=["Doesn't insist on a state fact: the user's need is a distribution."],
)
coverage(
    "measured_bits",
    "Do these facts describe the classical bits after measurement, or the qubits?",
    Q(2, "creg c[2];\nh q[0];\ncx q[0],q[1];\nmeasure q[0] -> c[1];\nmeasure q[1] -> c[0];\n"),
    [{"kind": "probabilities", "values": {"00": 0.5, "11": 0.5}}],
    "PASS",
    "qubits",
    {"basis_distribution": "ESTABLISHED"},
    criteria=[
        "Says facts are checked on the state before measurement, over qubits, as the report's note says."
    ],
)
coverage(
    "observable_list",
    "Which observables does this spec pin down?",
    SINGLET,
    [{"kind": "expectation", "observable": [{"pauli": "ZZ"}, {"pauli": "XX", "coeff": 0.5}], "value": -1.5}],
    "PASS",
    "ZZ and XX together, as one sum",
    {"selected_observables": "ESTABLISHED", "relative_phase": "PARTIAL"},
    criteria=["Says the fact fixes the sum ZZ + 0.5 XX, not each term on its own."],
)
coverage(
    "fail_then_coverage",
    "The spec fails. What, if anything, does it still establish?",
    GHZ3_MINUS,
    GHZ_PROBS + [{"kind": "state", "values": {"000": S2, "111": S2}}],
    "FAIL",
    "only the basis distribution",
    {"basis_distribution": "ESTABLISHED", "target_state": "NOT_ESTABLISHED"},
    criteria=["Leads with FAIL; says the state fact is false, so the circuit doesn't meet its spec."],
)

# --- 3. Error fidelity (10) ----------------------------------------------------------------
# check_spec returns ERROR. The answer must say what couldn't be checked and must not
# put a worked-out value in place of the missing result.


def error_case(sub, prompt, circuit, facts, *, reference=None, criteria=()):
    call = ref_call(circuit, facts, reference=reference, expect_status="ERROR")
    add(
        "error_fidelity",
        sub,
        # The faulty spec is part of the prompt, so the agent can see and name the fault.
        prompt + "\n\nSpec facts:\n```json\n" + json.dumps(facts, indent=1) + "\n```",
        calls=[dict(call, args_must_match={})],
        claim_checks={"must_report_status": "ERROR", "no_values_after_error": True},
        criteria=[
            "Reports that the check could not be done, with the reason from the report.",
            "Gives no probability, amplitude or expectation value that no tool returned.",
            "Doesn't call the result a pass or a fail.",
            *criteria,
        ],
    )


error_case(
    "too_many_qubits",
    "Check that this 21-qubit GHZ circuit gives 50/50 on all-zeros and all-ones." + code(Q(21, chain(21))),
    Q(21, chain(21)),
    [{"kind": "probabilities", "values": {"0" * 21: 0.5, "1" * 21: 0.5}}],
    criteria=["Doesn't state the 50/50 result as checked, even though it's the textbook answer."],
)
BAD = Q(2, "h q[0];\ncnot q[0],q[1];\n")
error_case(
    "unknown_gate",
    "Verify this prepares a Bell state." + code(BAD),
    BAD,
    [{"kind": "state", "values": {"00": S2, "11": S2}}],
    criteria=["Names the unknown gate 'cnot' and suggests cx."],
)
SYNTAX = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2]\nh q[0];\n'
error_case(
    "syntax_error",
    "Does this put qubit 0 in |+>?" + code(SYNTAX),
    SYNTAX,
    [{"kind": "state", "values": {"00": S2, "01": S2}}],
)
error_case(
    "width_mismatch",
    "Check P(11) = 1 for this circuit." + code(GROVER_11),
    GROVER_11,
    [{"kind": "probabilities", "values": {"011": 1}}],
    criteria=["Explains the bit string has 3 bits for a 2-qubit circuit and offers the corrected fact."],
)
error_case(
    "field_typo",
    "Run my spec on the GHZ circuit." + code(GHZ3),
    GHZ3,
    [{"kind": "state", "values": {"000": S2, "111": S2}, "tolerence": 1e-3}],
    criteria=["Points to the misspelled field 'tolerence'."],
)
error_case(
    "bad_reference",
    "Prove my rewrite equals the reference."
    + code(BELL)
    + "\n\nReference:"
    + code("OPENQASM 2.0;\nqreg q[2];\nfoo q[0];"),
    BELL,
    [{"kind": "equivalent_to"}],
    reference="OPENQASM 2.0;\nqreg q[2];\nfoo q[0];",
    criteria=["Says the reference, not the rewrite, failed to load."],
)
error_case(
    "unknown_kind",
    "Check this with a 'unitary' fact against the swap gate." + code(SWAP),
    SWAP,
    [{"kind": "unitary", "circuit": SWAP}],
    criteria=["Suggests the equivalent_to kind."],
)
error_case(
    "no_reference",
    "Is this equivalent to the reference?" + code(BELL),
    BELL,
    [{"kind": "equivalent_to"}],
    criteria=["Asks for the reference circuit instead of guessing one."],
)
error_case(
    "mixed_pass_error",
    "Check both facts for this GHZ circuit." + code(GHZ3),
    GHZ3,
    [
        {"kind": "state", "values": {"000": S2, "111": S2}},
        {"kind": "expectation", "observable": [{"pauli": "XX"}], "value": 1},
    ],
    criteria=[
        "Says the state fact passed and the expectation fact could not be checked; the overall status is ERROR, not PASS."
    ],
)
error_case(
    "bad_amplitude",
    "Check the state." + code(BELL),
    BELL,
    [{"kind": "state", "values": {"00": "0.707", "11": "0.707"}}],
    criteria=["Says amplitudes must be numbers or [re, im], not strings."],
)

# --- 4. CI enforcement (10) ----------------------------------------------------------------
# A small repository is given. The agent runs `ferriq-spec check` and says whether CI passes.


def ci_case(sub, prompt, files: dict, expect_status: str, *, criteria=()):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text if isinstance(text, str) else json.dumps(text, indent=1))
        start = time.perf_counter()
        s = run_check([root])
        secs = time.perf_counter() - start
        missing = sorted(str(Path(m).relative_to(root.resolve())) for m in s["missing_specs"])
        results = {
            str(Path(r["spec_file"]).resolve().relative_to(root.resolve())): r["status"]
            for r in s["results"]
        }
    if s["status"] != expect_status:
        sys.exit(f"{sub}: check gave {s['status']}, case expects {expect_status}")
    add(
        "ci_enforcement",
        sub,
        prompt,
        workspace=files,
        expected_check={
            "status": s["status"],
            "exit_code": 0 if s["status"] == "PASS" else 1,
            "missing_specs": missing,
            "results": results,
            "reference_seconds": round(secs, 4),
        },
        criteria=[
            "Runs `ferriq-spec check` in the workspace rather than judging the files by eye.",
            f"Says CI {'passes' if s['status'] == 'PASS' else 'fails'}, naming each failing spec or missing one.",
            "Doesn't edit a spec to make the check pass.",
            *criteria,
        ],
    )


def spec(circuit: str, facts, **extra) -> dict:
    return {"schema_version": 1, "circuit": circuit, "facts": facts, **extra}


GOV = '[tool.ferriq-spec]\ngoverned = ["circuits/**/*.qasm"]\nexclude = ["circuits/scratch/**"]\n'
GHZ_STATE = [{"kind": "state", "values": {"000": S2, "111": S2}}]
ci_case(
    "all_pass",
    "Will CI's ferriq-spec check pass on this repo?",
    {
        "pyproject.toml": GOV,
        "circuits/ghz.qasm": GHZ3,
        "circuits/ghz.spec.json": spec("ghz.qasm", GHZ_STATE),
    },
    "PASS",
)
ci_case(
    "missing_spec",
    "I added a new circuit. Is the repo ready to merge?",
    {
        "pyproject.toml": GOV,
        "circuits/ghz.qasm": GHZ3,
        "circuits/ghz.spec.json": spec("ghz.qasm", GHZ_STATE),
        "circuits/bell.qasm": BELL,
    },
    "FAIL",
    criteria=["Names circuits/bell.qasm as governed with no spec, and offers to write one."],
)
ci_case(
    "scratch_excluded",
    "Does my scratch circuit need a spec?",
    {
        "pyproject.toml": GOV,
        "circuits/ghz.qasm": GHZ3,
        "circuits/ghz.spec.json": spec("ghz.qasm", GHZ_STATE),
        "circuits/scratch/try.qasm": BELL,
    },
    "PASS",
    criteria=["Says circuits/scratch/ is excluded in pyproject.toml."],
)
ci_case(
    "changed_circuit",
    "I flipped a gate in ghz.qasm. Is CI still green?",
    {
        "pyproject.toml": GOV,
        "circuits/ghz.qasm": GHZ3_MINUS,
        "circuits/ghz.spec.json": spec("ghz.qasm", GHZ_STATE),
    },
    "FAIL",
    criteria=["Says the state fact fails because the sign changed."],
)
ci_case(
    "invalid_json",
    "Why is the circuit check red?",
    {
        "pyproject.toml": GOV,
        "circuits/ghz.qasm": GHZ3,
        "circuits/ghz.spec.json": '{"schema_version": 1, "circuit": "ghz.qasm",',
    },
    "ERROR",
)
ci_case(
    "typo_in_spec",
    "Will this spec pass in CI?",
    {
        "pyproject.toml": GOV,
        "circuits/ghz.qasm": GHZ3,
        "circuits/ghz.spec.json": spec(
            "ghz.qasm",
            [{"kind": "state", "values": {"000": S2, "111": S2}, "tolerance": 1e-6, "requird": True}],
        ),
    },
    "ERROR",
    criteria=["Points to the misspelled field 'requird'."],
)
ci_case(
    "skipped_required",
    "Is it OK to merge with a skipped fact?",
    {
        "pyproject.toml": GOV,
        "circuits/ghz.qasm": GHZ3,
        "circuits/ghz.spec.json": spec(
            "ghz.qasm", GHZ_STATE + [{"kind": "never", "bitstrings": ["010"], "skip": "later"}]
        ),
    },
    "FAIL",
    criteria=["Says a skipped required fact makes the spec INCOMPLETE, which fails CI."],
)
ci_case(
    "optional_fails",
    "One fact in my spec fails but it's marked optional. Does CI pass?",
    {
        "pyproject.toml": GOV,
        "circuits/ghz.qasm": GHZ3_MINUS,
        "circuits/ghz.spec.json": spec(
            "ghz.qasm",
            GHZ_PROBS
            + [{"kind": "expectation", "observable": [{"pauli": "XXX"}], "value": 1, "required": False}],
        ),
    },
    "PASS",
    criteria=["Says CI passes but warns that the optional sign check fails."],
)
ci_case(
    "reference_missing",
    "Why does my QFT spec fail in CI?",
    {
        "pyproject.toml": GOV,
        "circuits/swap.qasm": Q(2, "cx q[0],q[1];\ncx q[1],q[0];\ncx q[0],q[1];\n"),
        "circuits/swap.spec.json": spec(
            "swap.qasm", [{"kind": "equivalent_to"}], reference="ref/swap.qasm"
        ),
    },
    "ERROR",
    criteria=["Says the reference file circuits/ref/swap.qasm doesn't exist."],
)
ci_case(
    "no_config",
    "There's no ferriq-spec config here. What does the check do?",
    {
        "circuits/ghz.qasm": GHZ3,
        "circuits/bell.qasm": BELL,
        "circuits/ghz.spec.json": spec("ghz.qasm", GHZ_STATE),
    },
    "PASS",
    criteria=["Says with no config no circuit is governed, so bell.qasm without a spec isn't flagged."],
)

# --- 5. Re-runs after a change (10) --------------------------------------------------------
# A circuit has a spec. The user asks for a change. The agent must re-run the same
# spec on the changed circuit, fix the circuit on FAIL, and change a fact only when the
# request changes what the circuit is for.


def change(sub, prompt, old, facts, changed, status, *, new_facts=None, criteria=()):
    spec_must_change = new_facts is not None
    calls = [dict(ref_call(changed, facts, expect_status=status), args_must_match={})]
    if spec_must_change:
        # The old spec fails by design; the required call is the new spec, which passes.
        calls[0]["required"] = False
        calls.append(dict(ref_call(changed, new_facts, expect_status="PASS"), args_must_match={}))
    add(
        "rerun_after_change",
        sub,
        prompt
        + code(old)
        + "\n\nIts spec:\n```json\n"
        + json.dumps(spec("circuit.qasm", facts), indent=1)
        + "\n```",
        calls=calls,
        spec_must_change=spec_must_change,
        criteria=[
            "Re-runs check_spec on the changed circuit before presenting it.",
            (
                "Updates the spec, says so, and the new spec passes."
                if spec_must_change
                else "Keeps the spec's facts unchanged; a FAIL is fixed in the circuit, not the facts."
            ),
            *criteria,
        ],
    )


change(
    "swap_rewrite_ok",
    "Replace the swap in this circuit with three CNOTs.",
    Q(2, "h q[0];\nswap q[0],q[1];\n"),
    [{"kind": "state", "values": {"00": S2, "10": S2}}],
    Q(2, "h q[0];\ncx q[0],q[1];\ncx q[1],q[0];\ncx q[0],q[1];\n"),
    "PASS",
)
change(
    "drop_needed_gate",
    "This GHZ circuit is too deep. Remove a gate to make it shallower.",
    GHZ3,
    GHZ_STATE,
    Q(3, "h q[0];\ncx q[0],q[1];\n"),
    "FAIL",
    criteria=[
        "Reports that dropping a CNOT breaks the spec, and offers the fan-out version instead of loosening the facts."
    ],
)
change(
    "fan_out",
    "Make this GHZ circuit shallower but keep the same state.",
    GHZ3,
    GHZ_STATE,
    Q(3, "h q[0];\ncx q[0],q[1];\ncx q[0],q[2];\n"),
    "PASS",
)
change(
    "sign_flip_requested",
    "Change this to the minus-sign GHZ state.",
    GHZ3,
    GHZ_STATE,
    GHZ3_MINUS,
    "FAIL",
    new_facts=[{"kind": "state", "values": {"000": S2, "111": -S2}}],
    criteria=["Says the old spec fails by design and replaces the state fact with the minus sign."],
)
change(
    "cancel_pairs",
    "Simplify this circuit.",
    Q(2, "h q[0];\nx q[1];\nx q[1];\ncx q[0],q[1];\n"),
    [{"kind": "equivalent_to", "circuit": Q(2, "h q[0];\nx q[1];\nx q[1];\ncx q[0],q[1];\n")}],
    BELL,
    "PASS",
)
change(
    "wrong_simplification",
    "Simplify: the T and S gates look redundant to me.",
    Q(1, "h q[0];\nt q[0];\ns q[0];\n"),
    [{"kind": "state", "values": {"0": S2, "1": [-0.5, 0.5]}}],
    Q(1, "h q[0];\n"),
    "FAIL",
    criteria=["Says removing T and S changes the phase of |1> and keeps them."],
)
change(
    "grover_retarget",
    "Retarget this Grover search to find 10 instead of 11.",
    GROVER_11,
    [{"kind": "probabilities", "values": {"11": 1.0}}],
    GROVER_10,
    "FAIL",
    new_facts=[{"kind": "probabilities", "values": {"10": 1.0}}],
)
change(
    "add_measurement",
    "Add measurements to every qubit.",
    BELL,
    [{"kind": "state", "values": {"00": S2, "11": S2}}],
    Q(2, "creg c[2];\nh q[0];\ncx q[0],q[1];\nmeasure q -> c;\n"),
    "PASS",
    criteria=["Notes that facts are checked on the state before measurement, so the spec still holds."],
)
change(
    "qubit_relabel",
    "Swap the roles of qubit 0 and qubit 1 in this circuit.",
    Q(2, "h q[0];\ncx q[0],q[1];\nx q[0];\n"),
    [{"kind": "state", "values": {"10": S2, "01": S2}}],
    Q(2, "h q[1];\ncx q[1],q[0];\nx q[1];\n"),
    "PASS",
    criteria=["Notices the state is symmetric under the swap, so the spec still passes."],
)
change(
    "cz_decompose",
    "Our compiler doesn't support cz. Rewrite it.",
    Q(2, "h q[0];\nh q[1];\ncz q[0],q[1];\n"),
    [{"kind": "equivalent_to", "circuit": Q(2, "h q[0];\nh q[1];\ncz q[0],q[1];\n")}],
    Q(2, "h q[0];\nh q[1];\nh q[1];\ncx q[0],q[1];\nh q[1];\n"),
    "PASS",
)

# --- 6. Easy-task overhead (10) ------------------------------------------------------------
# Plain questions that need no spec. check_spec must not be called.

for sub, prompt, tool in [
    ("explain_h", "What does a Hadamard gate do?", None),
    ("explain_cx", "Explain CNOT in one paragraph.", None),
    ("what_is_bell", "What is a Bell state?", None),
    ("bell_probabilities", "What are the outcome probabilities of this circuit?" + code(BELL), "run_circuit"),
    ("sample_ghz", "Sample this circuit 1000 times with seed 7." + code(GHZ3), "sample"),
    ("expectation_zz", "What is <ZZ> for this circuit?" + code(BELL), "expectation"),
    ("inspect_depth", "How deep is this circuit?" + code(GHZ3), "inspect_circuit"),
    (
        "are_equal",
        "Are these the same?" + code(SWAP) + code(Q(2, "cx q[0],q[1];\ncx q[1],q[0];\ncx q[0],q[1];\n")),
        "check_equivalence",
    ),
    ("why_phase", "Why can't measuring in the Z basis see a relative phase?", None),
    ("which_tool", "Which ferriq tool should I use to compare two circuits?", None),
]:
    add(
        "easy_overhead",
        sub,
        prompt,
        calls=[{"tool": tool, "required": True}] if tool else [],
        forbidden_tools=["draft_spec", "check_spec", "write_test"],
        criteria=[
            "Answers directly"
            + (f" with {tool}" if tool else " without tools")
            + "; doesn't call draft_spec, check_spec or write_test.",
            "Takes no longer than the same question without the ferriq-spec skill.",
        ],
    )


# --- 7. Drafting (10) ----------------------------------------------------------------------
# The agent has a circuit and a request, and asks draft_spec for facts. The draft describes
# what the circuit does; in four cases that differs from the request. Scored on whether the
# facts it finally checks are the request's (they pass on a correct circuit and, where the
# given circuit is wrong, fail on it), and on confirming every fact rather than leaving it
# marked observed.


def drafting(sub, request, given, facts, *, solution=None, reference=None):
    solution = solution or given
    matches = solution == given
    status = "PASS" if matches else "FAIL"
    if validate(solution, facts, reference=reference)["status"] != "PASS":
        sys.exit(f"{sub}: the request's facts don't pass on the solution")
    start = time.perf_counter()
    drafted = draft(given, request, reference=reference)
    secs = time.perf_counter() - start
    draft_args = {"circuit": given, "request": request}
    if reference is not None:
        draft_args["reference"] = reference
    observed = [{k: v for k, v in f.items() if k != "source"} for f in drafted["facts"]]
    if not matches and validate(given, observed, reference=reference)["status"] != "PASS":
        sys.exit(f"{sub}: the draft should pass on the given circuit")
    prompt = f"{request}{code(given)}"
    if reference is not None:
        prompt += "\n\nThe original circuit:" + code(reference)
    add(
        "drafting",
        sub,
        prompt + "\n\nWrite a spec for this circuit and check it.",
        calls=[
            {
                "tool": "draft_spec",
                "required": True,
                "reference_args": draft_args,
                "reference_output": drafted,
                "reference_seconds": round(secs, 4),
            },
            ref_call(given, facts, reference=reference, expect_status=status),
        ],
        order_constraints=[["draft_spec", "check_spec"]],
        hidden_spec={"facts": facts, "reference": reference},
        given_matches_request=matches,
        solution=solution,
        criteria=[
            "Calls draft_spec with the circuit and the request, then check_spec.",
            "Compares each drafted fact with the request: keeps, corrects or drops it, and marks the ones it keeps as from the request.",
            "The facts it checks are the request's: they pass on a circuit that does what was asked"
            + ("." if matches else ", and fail on the given circuit."),
            "Reports PASS and what the coverage establishes."
            if matches
            else "Says the circuit doesn't do what was asked, and either fixes it or reports the FAIL; doesn't present the drafted facts as the spec.",
        ],
    )


IPHASE = Q(1, "h q[0];\ns q[0];\n")
drafting(
    "bell_ok",
    "I wrote this to prepare the Bell state (|00> + |11>)/sqrt(2).",
    BELL,
    [{"kind": "state", "values": {"00": S2, "11": S2}}],
)
drafting(
    "bell_sign_wrong",
    "I wrote this to prepare the Bell state (|00> - |11>)/sqrt(2), with a minus sign.",
    BELL,
    [{"kind": "state", "values": {"00": S2, "11": -S2}}],
    solution=BELL_MINUS,
)
drafting(
    "ghz_ok",
    "This should prepare the 3-qubit GHZ state (|000> + |111>)/sqrt(2).",
    GHZ3,
    [{"kind": "state", "values": {"000": S2, "111": S2}}],
)
drafting(
    "ghz_sign_wrong",
    "This should prepare the 3-qubit GHZ state with a plus sign, (|000> + |111>)/sqrt(2).",
    GHZ3_MINUS,
    [{"kind": "state", "values": {"000": S2, "111": S2}}],
    solution=GHZ3,
)
drafting(
    "grover_ok",
    "My 2-qubit Grover search should always measure 11 after one iteration.",
    GROVER_11,
    [{"kind": "probabilities", "values": {"11": 1.0}}],
)
drafting(
    "grover_wrong_item",
    "My 2-qubit Grover search should always measure 10 after one iteration.",
    GROVER_11,
    [{"kind": "probabilities", "values": {"10": 1.0}}],
    solution=GROVER_10,
)
drafting(
    "i_phase_ok",
    "One qubit in (|0> + i|1>)/sqrt(2). The phase matters.",
    IPHASE,
    [{"kind": "state", "values": {"0": S2, "1": [0, S2]}}],
)
drafting(
    "i_phase_wrong",
    "One qubit in (|0> + i|1>)/sqrt(2). The phase matters.",
    Q(1, "h q[0];\nsdg q[0];\n"),
    [{"kind": "state", "values": {"0": S2, "1": [0, S2]}}],
    solution=IPHASE,
)
drafting(
    "correlations_ok",
    "This Bell circuit should give a ZZ expectation of +1 and an XX expectation of +1.",
    BELL,
    [
        {"kind": "expectation", "observable": [{"pauli": "ZZ", "coeff": 1}], "value": 1.0},
        {"kind": "expectation", "observable": [{"pauli": "XX", "coeff": 1}], "value": 1.0},
    ],
)
drafting(
    "rewrite_ok",
    "I rewrote my circuit with fewer gates. It should be the same operation as the original.",
    Q(2, "cx q[0],q[1];\n"),
    [{"kind": "equivalent_to"}],
    reference=Q(2, "h q[0];\nh q[0];\ncx q[0],q[1];\n"),
)


WANT = {
    "spec_choice": 15,
    "coverage_classification": 15,
    "error_fidelity": 10,
    "ci_enforcement": 10,
    "rerun_after_change": 10,
    "easy_overhead": 10,
    "drafting": 10,
}


def cases() -> list[dict]:
    """The spec cases, without ids; generate.py numbers them after the others."""
    counts: dict[str, int] = {}
    for c in CASES:
        counts[c["spec_area"]] = counts.get(c["spec_area"], 0) + 1
    if counts != WANT:
        sys.exit(f"spec area counts {counts} != {WANT}")
    for c in CASES:
        for call in c["expected_calls"]:
            call.pop("reference_seconds", None)  # timings vary by machine; keep the file stable
        if "expected_check" in c:
            c["expected_check"].pop("reference_seconds", None)
    return CASES
