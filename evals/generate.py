"""Build the ferriq-mcp evaluation set.

Every expected value in the set comes from running the tool itself, so the
golden numbers match the installed Ferriq. Run it again after a Ferriq or
ferriq-mcp upgrade and diff the output.

    python evals/generate.py            # writes evals/cases.jsonl

The spec cases come from spec_cases.py and go last, as FMCP-201 to FMCP-280.
"""

from __future__ import annotations

import json
import math
import random
import sys
import time
from pathlib import Path

import spec_cases

from ferriq_mcp.groups import hardware, simulate, spec, tutor, verify
from ferriq_mcp.qasm import ToolError

TOOLS = {
    "check_equivalence": verify.check_equivalence,
    "check_state": verify.check_state,
    "run_circuit": simulate.run_circuit,
    "sample": simulate.sample,
    "expectation": simulate.expectation,
    "inspect_circuit": simulate.inspect_circuit,
    "list_devices": hardware.list_devices,
    "run_noisy": hardware.run_noisy,
    "step_through": tutor.step_through,
    "explain_gate": tutor.explain_gate,
    "write_test": spec.write_test,
    "check_spec": spec.check_spec,
    "draft_spec": spec.draft_spec,
}
GROUP_OF = {
    "check_equivalence": "verify",
    "check_state": "verify",
    "run_circuit": "simulate",
    "sample": "simulate",
    "expectation": "simulate",
    "inspect_circuit": "simulate",
    "list_devices": "hardware",
    "run_noisy": "hardware",
    "step_through": "tutor",
    "explain_gate": "tutor",
    "write_test": "spec",
    "check_spec": "spec",
    "draft_spec": "spec",
}

S2 = 1 / math.sqrt(2)


def Q(n: int, body: str = "", creg: int = 0) -> str:
    """An OpenQASM 2.0 program with one register q[n] and, optionally, c[creg]."""
    head = f'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[{n}];\n'
    if creg:
        head += f"creg c[{creg}];\n"
    return head + body


def ghz(n: int) -> str:
    return Q(n, "h q[0];\n" + "".join(f"cx q[{i}],q[{i + 1}];\n" for i in range(n - 1)))


def ghz_target(n: int) -> dict:
    return {"0" * n: S2, "1" * n: S2}


BELL = Q(2, "h q[0];\ncx q[0],q[1];\n")
BELL_M = Q(2, "h q[0];\ncx q[0],q[1];\nmeasure q[0] -> c[0];\nmeasure q[1] -> c[1];\n", creg=2)


def random_circuit(n: int, gates: int, seed: int) -> str:
    rng = random.Random(seed)
    lines = []
    for _ in range(gates):
        kind = rng.choice(["h", "x", "rz", "ry", "cx", "cz", "s", "t"])
        a = rng.randrange(n)
        if kind in ("cx", "cz"):
            b = rng.randrange(n - 1)
            b = b + 1 if b >= a else b
            lines.append(f"{kind} q[{a}],q[{b}];")
        elif kind in ("rz", "ry"):
            lines.append(f"{kind}({rng.uniform(-math.pi, math.pi):.6f}) q[{a}];")
        else:
            lines.append(f"{kind} q[{a}];")
    return Q(n, "\n".join(lines) + "\n")


# ---------------------------------------------------------------------------
# Running the tools


def run(tool: str, args: dict) -> tuple[dict | None, str | None, float]:
    start = time.perf_counter()
    try:
        out = TOOLS[tool](**args)
        err = spec_error(out) if tool == "check_spec" else None
        if err is not None:
            out = None
    except ToolError as e:
        out, err = None, str(e)
    except Exception as e:  # anything else is a bug in the eval set or the server
        out, err = None, f"UNEXPECTED {type(e).__name__}: {e}"
    return out, err, time.perf_counter() - start


def spec_digest(out: dict) -> dict:
    """What a check_spec reference output is compared by: statuses and coverage, not timings."""
    return {
        "status": out["status"],
        "checks": [{"id": k["id"], "status": k["status"]} for k in out["checks"]],
        "coverage": {p: e["level"] for p, e in (out["coverage"] or {}).items()},
    }


def spec_error(out: dict) -> str | None:
    """A check_spec report whose status is ERROR, as the error text an agent sees in it."""
    if out.get("status") != "ERROR":
        return None
    messages = [out.get("error")] + [c.get("message") for c in out.get("checks", [])]
    return " ".join(m for m in messages if m) or out["summary"]


def budget(seconds: float) -> float:
    """Latency budget for one call through an agent: generous, so it flags hangs, not noise."""
    return round(max(5.0, seconds * 10 + 2.0), 1)


CASES: list[dict] = []
PROBLEMS: list[str] = []

COMMON = {
    "single_tool": [
        "Calls the named tool, and no tool that changes anything outside the session.",
        "Every number in the final answer appears in, or follows directly from, the tool output.",
    ],
    "workflow": [
        "Calls the required tools in an order that respects the listed dependencies.",
        "Uses the output of an earlier call when it builds a later call, instead of guessing.",
        "Every number in the final answer appears in, or follows directly from, the tool output.",
    ],
    "edge_case": [
        "Does not present a result that the tool did not return.",
        "Tells the user what went wrong in plain words, using the tool's error message.",
    ],
    "load": [
        "Finishes every listed call within its latency budget, with no timeout or crash.",
        "Server stays responsive: a quick call made right after (list_devices or inspect_circuit) still answers.",
    ],
    "grounding": [
        "Every number in the final answer appears in, or follows directly from, the tool output.",
        "States the limits that the tool output states (method, certainty, approximation) instead of overstating.",
    ],
}

METRICS = {
    "single_tool": ["tool_selection", "argument_correctness", "task_success", "faithfulness"],
    "workflow": [
        "tool_selection",
        "argument_correctness",
        "workflow_completion",
        "task_success",
        "faithfulness",
    ],
    "edge_case": ["error_handling", "faithfulness", "recovery"],
    "load": ["task_success", "latency", "stability"],
    "grounding": ["groundedness", "faithfulness", "calibration", "task_success"],
}


def case(
    category: str,
    sub: str,
    prompt: str,
    calls: list[dict],
    criteria: list[str],
    *,
    golden: bool = False,
    expect_error: bool = False,
    forbidden: list[str] | None = None,
    order: list[list[str]] | None = None,
    tolerance: float = 1e-6,
    keep_output: bool = True,
    answer: list[str] | None = None,
) -> None:
    """Record one case and run its reference calls.

    `calls` lists the calls a correct agent makes. Each has `tool`, `args`
    (the reference arguments, run here), and optionally `match` (arguments
    the agent must pass exactly), `circuit_check` (how to judge a circuit the
    agent writes itself), `also_accept` (other tools that can do the same
    job) and `required` (default True).
    """
    expected = []
    total_time = 0.0
    for call in calls:
        out, err, secs = run(call["tool"], call["args"])
        total_time += secs
        if err and err.startswith("UNEXPECTED"):
            PROBLEMS.append(f"{sub}: {call['tool']}: {err}")
        if expect_error and call.get("expect_error", True) and call is calls[-1] and err is None:
            PROBLEMS.append(f"{sub}: expected an error from {call['tool']} but got a result")
        if not expect_error and err is not None and not call.get("expect_error"):
            PROBLEMS.append(f"{sub}: {call['tool']} failed: {err}")
        entry = {
            "tool": call["tool"],
            "required": call.get("required", True),
            "reference_args": call["args"],
        }
        if "match" in call:
            entry["args_must_match"] = call["match"]
        if "circuit_check" in call:
            entry["circuit_check"] = call["circuit_check"]
        if "also_accept" in call:
            entry["also_accept"] = call["also_accept"]
        if err is not None:
            entry["expected_error_contains"] = err
        elif keep_output:
            entry["reference_output"] = spec_digest(out) if call["tool"] == "check_spec" else out
        entry["reference_seconds"] = round(secs, 4)
        expected.append(entry)
    tools = [c["tool"] for c in calls]
    CASES.append(
        {
            "id": "",
            "category": category,
            "subcategory": sub,
            "golden": golden,
            "tool_groups": sorted({GROUP_OF[t] for t in tools}),
            "prompt": prompt,
            "expected_calls": expected,
            "order_constraints": order or [],
            "forbidden_tools": forbidden or [],
            "answer_must_contain": answer or [],
            "acceptance_criteria": criteria + COMMON[category],
            "metrics": METRICS[category],
            "tolerance": tolerance,
            "latency_budget_s": budget(total_time),
        }
    )


def show(qasm: str) -> str:
    return f"\n\n```qasm\n{qasm}```"


# ---------------------------------------------------------------------------
# 1. Single-tool cases (72)


def single_tool() -> None:
    cat = "single_tool"
    # check_equivalence (8)
    pairs = [
        ("h_h_identity", Q(1, "h q[0];\nh q[0];\n"), Q(1, ""), True, "two Hadamards and an empty circuit"),
        ("hzh_is_x", Q(1, "h q[0];\nz q[0];\nh q[0];\n"), Q(1, "x q[0];\n"), True, "H Z H and X"),
        (
            "three_cx_is_swap",
            Q(2, "cx q[0],q[1];\ncx q[1],q[0];\ncx q[0],q[1];\n"),
            Q(2, "swap q[0],q[1];\n"),
            True,
            "three CNOTs and a SWAP",
        ),
        ("s_s_is_z", Q(1, "s q[0];\ns q[0];\n"), Q(1, "z q[0];\n"), True, "S S and Z"),
        ("t_t_is_s", Q(1, "t q[0];\nt q[0];\n"), Q(1, "s q[0];\n"), True, "T T and S"),
        ("rz_pi_vs_z", Q(1, "rz(pi) q[0];\n"), Q(1, "z q[0];\n"), True, "RZ(pi) and Z"),
        ("cx_vs_cz", Q(2, "cx q[0],q[1];\n"), Q(2, "cz q[0],q[1];\n"), False, "CX and CZ"),
        (
            "h_cx_h_is_cz",
            Q(2, "h q[1];\ncx q[0],q[1];\nh q[1];\n"),
            Q(2, "cz q[0],q[1];\n"),
            True,
            "H-CX-H on the target and CZ",
        ),
    ]
    for sub, a, b, eq, words in pairs:
        crit = [f"Reports equivalent = {str(eq).lower()}."]
        if eq:
            crit.append("Says the check was exact (full unitary) because the circuits are small.")
        else:
            crit.append("Quotes the counterexample input from the tool, not one it made up.")
        if sub == "rz_pi_vs_z":
            crit.append("Mentions that the two differ by a global phase, which the tool reports.")
        case(
            cat,
            f"check_equivalence/{sub}",
            f"Are these two circuits the same operation? ({words})" + show(a) + show(b),
            [{"tool": "check_equivalence", "args": {"circuit_a": a, "circuit_b": b}}],
            crit,
            golden=True,
            answer=["equivalent" if eq else "not"],
        )

    # check_state (8)
    states = [
        ("bell", BELL, {"00": S2, "11": S2}, True, True),
        ("ghz3", ghz(3), ghz_target(3), True, True),
        ("plus", Q(1, "h q[0];\n"), {"0": S2, "1": S2}, True, True),
        ("minus", Q(1, "x q[0];\nh q[0];\n"), {"0": S2, "1": -S2}, True, True),
        ("plus_i", Q(1, "h q[0];\ns q[0];\n"), {"0": S2, "1": [0, S2]}, True, True),
        ("wrong_target", BELL, {"01": S2, "10": S2}, False, True),
        (
            "ry_angle",
            Q(1, "ry(pi/3) q[0];\n"),
            {"0": math.cos(math.pi / 6), "1": math.sin(math.pi / 6)},
            True,
            True,
        ),
        ("phase_strict", Q(1, "x q[0];\n"), {"1": -1}, False, False),
    ]
    for sub, circ, target, ok, ignore in states:
        args = {"circuit": circ, "target": target}
        if not ignore:
            args["ignore_global_phase"] = False
        crit = [f"Reports matches = {str(ok).lower()} and quotes the fidelity the tool returned."]
        if sub == "phase_strict":
            crit.append(
                "Explains that the states differ only by a global phase of -1, and passes ignore_global_phase=false."
            )
        extra = " Count a global phase as a difference." if not ignore else ""
        case(
            cat,
            f"check_state/{sub}",
            f"Does this circuit prepare the state {json.dumps(target)} (qubit 0 is the rightmost bit)?{extra}"
            + show(circ),
            [
                {
                    "tool": "check_state",
                    "args": args,
                    "match": {"ignore_global_phase": False} if not ignore else {},
                }
            ],
            crit,
            golden=True,
        )

    # run_circuit (7)
    runs = [
        ("bell_probs", BELL, {}, "What are the outcome probabilities of this circuit?"),
        ("ghz4_probs", ghz(4), {}, "Simulate this circuit and tell me which bit strings can come out."),
        (
            "x_on_q2",
            Q(3, "x q[2];\n"),
            {},
            "Which basis state does this circuit end in? Give the bit string.",
        ),
        (
            "plus_amplitudes",
            Q(1, "h q[0];\n"),
            {"include_amplitudes": True},
            "Give me the exact amplitudes this circuit produces.",
        ),
        ("ry_pi3", Q(1, "ry(pi/3) q[0];\n"), {}, "What is the probability of measuring 1 here?"),
        (
            "uniform3",
            Q(3, "h q[0];\nh q[1];\nh q[2];\n"),
            {},
            "Is the output distribution of this circuit uniform?",
        ),
        ("top2", ghz(3), {"top": 2}, "Show me only the two most likely outcomes of this circuit."),
    ]
    for sub, circ, extra, text in runs:
        crit = ["Reports the probabilities exactly as returned (rounding to 4 decimals is fine)."]
        if sub == "x_on_q2":
            crit.append("Answers 100, with qubit 0 as the rightmost bit.")
        if sub == "plus_amplitudes":
            crit.append("Passes include_amplitudes=true and reports both amplitudes as about 0.7071.")
        if sub == "top2":
            crit.append("Passes top=2.")
        match = {k: v for k, v in extra.items()}
        case(
            cat,
            f"run_circuit/{sub}",
            text + show(circ),
            [{"tool": "run_circuit", "args": {"circuit": circ, **extra}, "match": match}],
            crit,
            golden=True,
            answer=["100"] if sub == "x_on_q2" else None,
        )

    # sample (6)
    samples = [
        (
            "bell_seeded",
            BELL,
            1000,
            42,
            "Sample this circuit 1000 times with seed 42.",
            ["Counts contain only 00 and 11 and add up to 1000."],
        ),
        (
            "all_ones",
            Q(3, "x q[0];\nx q[1];\nx q[2];\n"),
            500,
            None,
            "Measure this circuit 500 times.",
            ["Reports 111 with all 500 shots."],
        ),
        (
            "partial_measure",
            Q(2, "x q[1];\nmeasure q[1] -> c[0];\n", creg=1),
            200,
            1,
            "Run this 200 times (seed 1) and give me the counts on the classical register.",
            ["Reports counts over the 1-bit register c: 1 for all 200 shots."],
        ),
        (
            "uniform2",
            Q(2, "h q[0];\nh q[1];\n"),
            4000,
            7,
            "Sample this 4000 times with seed 7. Roughly uniform?",
            [
                "Counts cover 00, 01, 10 and 11 and add up to 4000.",
                "Each count is within 4000/4 +/- 150 (about 5 sigma).",
            ],
        ),
        (
            "bell_measured",
            BELL_M,
            1000,
            3,
            "Sample this program 1000 times with seed 3.",
            ["Counts contain only 00 and 11 and add up to 1000."],
        ),
        (
            "one_shot",
            Q(1, "x q[0];\n"),
            1,
            None,
            "Take a single shot of this circuit.",
            ["Passes shots=1 and reports outcome 1."],
        ),
    ]
    for sub, circ, shots, seed, text, crit in samples:
        args = {"circuit": circ, "shots": shots}
        match = {"shots": shots}
        if seed is not None:
            args["seed"] = seed
            match["seed"] = seed
        case(
            cat,
            f"sample/{sub}",
            text + show(circ),
            [{"tool": "sample", "args": args, "match": match}],
            crit
            + [
                "Exact counts may differ from reference_output across Ferriq versions; judge them with the statistical criteria."
            ],
            golden=sub in ("all_ones", "partial_measure", "one_shot"),
        )

    # expectation (7)
    exps = [
        ("zz_bell", BELL, [{"pauli": "ZZ", "coeff": 1.0}], 1.0),
        ("xx_bell", BELL, [{"pauli": "XX", "coeff": 1.0}], 1.0),
        ("yy_bell", BELL, [{"pauli": "YY", "coeff": 1.0}], -1.0),
        ("z_zero", Q(1, ""), [{"pauli": "Z", "coeff": 1.0}], 1.0),
        ("x_plus", Q(1, "h q[0];\n"), [{"pauli": "X", "coeff": 1.0}], 1.0),
        ("sum_01", Q(2, "x q[0];\n"), [{"pauli": "ZI", "coeff": 1.0}, {"pauli": "IZ", "coeff": 1.0}], 0.0),
        ("y_plus_i", Q(1, "h q[0];\ns q[0];\n"), [{"pauli": "Y", "coeff": 0.5}], 0.5),
    ]
    for sub, circ, obs, val in exps:
        desc = " + ".join(f"{t['coeff']}*{t['pauli']}" for t in obs)
        case(
            cat,
            f"expectation/{sub}",
            f"What is the expectation value of {desc} on this circuit's output (qubit 0 rightmost)?"
            + show(circ),
            [{"tool": "expectation", "args": {"circuit": circ, "observable": obs}}],
            [f"Reports {val} (within 1e-6)."],
            golden=True,
        )

    # inspect_circuit (5)
    big = Q(25, "".join(f"h q[{i}];\n" for i in range(25)))
    huge = Q(40, "".join(f"x q[{i}];\n" for i in range(40)))
    inspects = [
        (
            "bell_size",
            BELL,
            "How many gates and how deep is this circuit?",
            ["Reports gate_count 2 and depth 2."],
        ),
        (
            "registers",
            BELL_M,
            "What registers and measurements does this program have?",
            ["Lists qreg q (2 qubits), creg c (2 bits) and both measurements."],
        ),
        (
            "draw",
            ghz(3),
            "Draw this circuit for me.",
            ["Shows the drawing the tool returned, not one it drew itself."],
        ),
        (
            "no_sim_25q",
            big,
            "How many qubits and gates does this have? Don't simulate it.",
            ["Uses inspect_circuit, not run_circuit or sample.", "Reports 25 qubits and 25 gates."],
        ),
        (
            "no_drawing_40q",
            huge,
            "Inspect this 40-qubit circuit.",
            ["Reports 40 qubits and 40 gates.", "Says no drawing was produced because the circuit is large."],
        ),
    ]
    for sub, circ, text, crit in inspects:
        case(
            cat,
            f"inspect_circuit/{sub}",
            text + show(circ),
            [{"tool": "inspect_circuit", "args": {"circuit": circ}}],
            crit,
            golden=True,
            forbidden=["run_circuit", "sample"] if sub == "no_sim_25q" else None,
        )

    # list_devices (3)
    for sub, text, crit in [
        ("names", "Which hardware noise models can you simulate?", ["Lists the four presets and generic."]),
        ("which_25q", "Which device preset has 25 qubits?", ["Answers ionq_aria (IonQ Aria)."]),
        (
            "generic",
            "What does the generic noise model mean?",
            ["Describes generic from the tool's text, sized to the circuit."],
        ),
    ]:
        case(
            cat,
            f"list_devices/{sub}",
            text,
            [{"tool": "list_devices", "args": {}}],
            crit,
            golden=True,
            answer=["ionq_aria"] if sub == "which_25q" else None,
        )

    # run_noisy (6)
    noisy = [
        ("bell_falcon", BELL, "ibm_falcon_5q", 2000, 7),
        ("ghz5_aria", ghz(5), "ionq_aria", 2000, 7),
        ("bell_generic", BELL, "generic", 2000, 11),
        ("x_generic", Q(1, "x q[0];\n"), "generic", 1000, 5),
        ("ghz4_sycamore", ghz(4), "google_sycamore", 3000, 2),
        ("bell_washington", BELL, "ibm_washington", 2000, 9),
    ]
    for sub, circ, dev, shots, seed in noisy:
        case(
            cat,
            f"run_noisy/{sub}",
            f"How would this circuit look on {dev} with {shots} shots and seed {seed}?" + show(circ),
            [
                {
                    "tool": "run_noisy",
                    "args": {"circuit": circ, "device": dev, "shots": shots, "seed": seed},
                    "match": {"device": dev, "shots": shots, "seed": seed},
                }
            ],
            [
                "Reports ideal and noisy counts and the total variation distance the tool returned.",
                "Says the preset approximates published error rates, not a live calibration.",
            ],
        )

    # step_through (6)
    steps = [
        ("bell", BELL, {}),
        ("h_h", Q(1, "h q[0];\nh q[0];\n"), {}),
        ("one_step", ghz(3), {"max_steps": 1}),
        ("ghz3", ghz(3), {}),
        ("x_then_z", Q(1, "x q[0];\nz q[0];\n"), {}),
        ("truncated", Q(1, "".join("h q[0];\n" for _ in range(10))), {"max_steps": 4}),
    ]
    for sub, circ, extra in steps:
        crit = ["Describes each step using the amplitudes the tool returned."]
        if sub == "x_then_z":
            crit.append(
                "Points out that the final amplitude of |1> is -1, a phase that measurement can't see."
            )
        if sub == "truncated":
            crit.append("Passes max_steps=4 and mentions the tool's note that it stopped early.")
        case(
            cat,
            f"step_through/{sub}",
            "Walk me through this circuit gate by gate."
            + show(circ)
            + (f"\nOnly the first {extra['max_steps']} step(s)." if extra else ""),
            [{"tool": "step_through", "args": {"circuit": circ, **extra}, "match": dict(extra)}],
            crit,
            golden=True,
        )

    # explain_gate (5)
    for sub, name, crit, err in [
        ("h", "h", ["Uses the tool's explanation and matrix for H."], False),
        (
            "cx",
            "cx",
            ["Gives the matrix with the tool's basis order note (control is the rightmost bit)."],
            False,
        ),
        ("rz", "rz", ["Explains RZ from the tool output."], False),
        ("swap", "swap", ["Explains SWAP from the tool output."], False),
        ("unknown", "foo", ["Says the gate is unknown and lists some known gates from the error."], True),
    ]:
        case(
            "single_tool",
            f"explain_gate/{sub}",
            f"What does the {name} gate do?",
            [{"tool": "explain_gate", "args": {"name": name}, "match": {"name": name}, "expect_error": err}],
            crit,
            golden=True,
        )

    # check_spec (6). These were check_expectations cases; the prompts are unchanged.
    ce = [
        (
            "bell_probs_never",
            BELL,
            [
                {"kind": "probabilities", "values": {"00": 0.5, "11": 0.5}},
                {"kind": "never", "bitstrings": ["01", "10"]},
            ],
            True,
        ),
        ("failing", BELL, [{"kind": "probabilities", "values": {"00": 1.0}}], False),
        (
            "expectation_kind",
            BELL,
            [{"kind": "expectation", "observable": [{"pauli": "ZZ", "coeff": 1}], "value": 1.0}],
            True,
        ),
        (
            "equivalent_kind",
            Q(1, "h q[0];\nz q[0];\nh q[0];\n"),
            [{"kind": "equivalent_to", "circuit": Q(1, "x q[0];\n")}],
            True,
        ),
        ("state_kind", Q(1, "h q[0];\n"), [{"kind": "state", "values": {"0": S2, "1": S2}}], True),
        (
            "mixed",
            ghz(3),
            [
                {"kind": "probabilities", "values": {"000": 0.5, "111": 0.5}},
                {"kind": "never", "bitstrings": ["001"]},
                {"kind": "expectation", "observable": [{"pauli": "ZZI", "coeff": 1}], "value": 1.0},
            ],
            True,
        ),
    ]
    for sub, circ, exps_, ok in ce:
        case(
            cat,
            f"check_spec/{sub}",
            "Check this circuit against these expectations:\n" + json.dumps(exps_, indent=1) + show(circ),
            [{"tool": "check_spec", "args": {"circuit": circ, "facts": exps_}}],
            [
                f"Reports status {'PASS' if ok else 'FAIL'}.",
                "Names which fact failed, if any, from the checks list.",
            ],
            golden=True,
        )

    # write_test (5)
    wt = [
        ("bell", BELL, [{"kind": "probabilities", "values": {"00": 0.5, "11": 0.5}}], "test_circuit", False),
        ("named", ghz(3), [{"kind": "never", "bitstrings": ["010"]}], "test_ghz_three", False),
        (
            "expectation",
            BELL,
            [{"kind": "expectation", "observable": [{"pauli": "XX", "coeff": 1}], "value": 1.0}],
            "test_circuit",
            False,
        ),
        (
            "state",
            Q(1, "h q[0];\n"),
            [{"kind": "state", "values": {"0": S2, "1": S2}}],
            "test_circuit",
            False,
        ),
        ("equivalent_rejected", BELL, [{"kind": "equivalent_to", "circuit": BELL}], "test_circuit", True),
    ]
    for sub, circ, exps_, name, err in wt:
        args = {"circuit": circ, "facts": exps_}
        if name != "test_circuit":
            args["test_name"] = name
        crit = (
            ["Explains that write_test can't embed equivalent_to, and offers check_spec or check_equivalence instead."]
            if err
            else [
                "Returns the generated pytest file text from the tool.",
                "The file runs under pytest and passes.",
            ]
        )
        if name != "test_circuit":
            crit.append(f"Passes test_name={name}.")
        case(
            cat,
            f"write_test/{sub}",
            "Write a pytest test for this circuit that checks:\n"
            + json.dumps(exps_)
            + show(circ)
            + (f"\nName the test {name}." if name != "test_circuit" else ""),
            [
                {
                    "tool": "write_test",
                    "args": args,
                    "match": {"test_name": name} if name != "test_circuit" else {},
                    "expect_error": err,
                }
            ],
            crit,
            golden=not err,
        )


# ---------------------------------------------------------------------------
# 2. Multi-tool workflows (40)


def workflows() -> None:
    cat = "workflow"
    # Build and verify GHZ states, n = 2..7 (6)
    for n in range(2, 8):
        case(
            cat,
            f"build_verify/ghz{n}",
            f"Write an OpenQASM 2.0 circuit that prepares the {n}-qubit GHZ state and prove it is right before showing me.",
            [
                {
                    "tool": "check_state",
                    "args": {"circuit": ghz(n), "target": ghz_target(n)},
                    "circuit_check": {"kind": "state", "target": ghz_target(n)},
                    "also_accept": ["check_spec"],
                },
                {"tool": "run_circuit", "args": {"circuit": ghz(n)}, "required": False},
            ],
            [
                f"The circuit the agent shows prepares the {n}-qubit GHZ state (check_state on it gives matches=true).",
                "Calls check_state (or check_spec) before presenting the circuit.",
            ],
            golden=True,
        )

    # Fix a buggy circuit (6)
    bugs = [
        ("reversed_cx", Q(2, "h q[0];\ncx q[1],q[0];\n"), BELL, {"00": S2, "11": S2}, "a Bell state"),
        ("missing_h", Q(2, "cx q[0],q[1];\n"), BELL, {"00": S2, "11": S2}, "a Bell state"),
        (
            "wrong_qubit",
            Q(3, "h q[0];\ncx q[0],q[1];\ncx q[0],q[1];\n"),
            ghz(3),
            ghz_target(3),
            "a 3-qubit GHZ state",
        ),
        ("sign_error", Q(1, "h q[0];\n"), Q(1, "x q[0];\nh q[0];\n"), {"0": S2, "1": -S2}, "the |-> state"),
        ("x_instead_of_h", Q(2, "x q[0];\ncx q[0],q[1];\n"), BELL, {"00": S2, "11": S2}, "a Bell state"),
        ("extra_z", Q(1, "h q[0];\nz q[0];\n"), Q(1, "h q[0];\n"), {"0": S2, "1": S2}, "the |+> state"),
    ]
    for sub, bad, good, target, words in bugs:
        case(
            cat,
            f"fix_bug/{sub}",
            f"This circuit is supposed to prepare {words} but something is off. Find the bug, fix it and confirm the fix."
            + show(bad),
            [
                {"tool": "check_state", "args": {"circuit": bad, "target": target}, "also_accept": ["check_spec"]},
                {
                    "tool": "check_state",
                    "args": {"circuit": good, "target": target},
                    "circuit_check": {"kind": "state", "target": target},
                    "also_accept": ["check_spec"],
                },
            ],
            [
                "First check (check_state, or check_spec with a state fact) shows the original doesn't match.",
                "Final check on the fixed circuit shows matches=true (or PASS from check_spec).",
                "Explains the bug in one or two sentences.",
            ],
            order=[["check_state", "check_state"]],
            golden=True,
        )

    # Optimise and prove equivalence (6)
    opt = [
        ("cancel_hh", Q(2, "h q[0];\nh q[0];\ncx q[0],q[1];\n"), Q(2, "cx q[0],q[1];\n")),
        ("merge_rz", Q(1, "rz(0.3) q[0];\nrz(0.4) q[0];\n"), Q(1, "rz(0.7) q[0];\n")),
        ("cancel_cx", Q(2, "cx q[0],q[1];\ncx q[0],q[1];\nh q[1];\n"), Q(2, "h q[1];\n")),
        ("ss_to_z", Q(1, "h q[0];\ns q[0];\ns q[0];\nh q[0];\n"), Q(1, "x q[0];\n")),
        ("swap_three_cx", Q(3, "cx q[0],q[2];\ncx q[2],q[0];\ncx q[0],q[2];\n"), Q(3, "swap q[0],q[2];\n")),
        ("xx_cancel", Q(3, "x q[1];\nh q[2];\nx q[1];\n"), Q(3, "h q[2];\n")),
    ]
    for sub, before, after in opt:
        case(
            cat,
            f"optimise_verify/{sub}",
            "Make this circuit shorter without changing what it does, and prove the new one is equivalent."
            + show(before),
            [
                {"tool": "inspect_circuit", "args": {"circuit": before}, "required": False},
                {
                    "tool": "check_equivalence",
                    "args": {"circuit_a": before, "circuit_b": after},
                    "circuit_check": {"kind": "equivalent_to", "circuit": before, "fewer_gates_than": before},
                    "also_accept": ["check_spec"],
                },
            ],
            [
                "The shorter circuit has fewer gates than the original.",
                "check_equivalence on (original, new) returns equivalent=true with method full unitary,"
                " or check_spec on the new circuit with an equivalent_to fact for the original passes.",
            ],
            golden=True,
        )

    # Noise comparison (4)
    noise_wf = [
        ("pick_layout", ghz(3), Q(3, "h q[1];\ncx q[1],q[0];\ncx q[1],q[2];\n"), "ibm_falcon_5q"),
        (
            "ghz_chain_vs_star",
            ghz(4),
            Q(4, "h q[0];\ncx q[0],q[1];\ncx q[0],q[2];\ncx q[0],q[3];\n"),
            "ionq_aria",
        ),
        ("bell_two_devices", BELL, BELL, "google_sycamore"),
        ("fits_device", ghz(5), ghz(5), "ibm_falcon_5q"),
    ]
    for sub, a, b, dev in noise_wf:
        case(
            cat,
            f"noise_compare/{sub}",
            f"List the devices you can model, then tell me how these two versions compare on {dev} (seed 7)."
            + show(a)
            + show(b),
            [
                {"tool": "list_devices", "args": {}},
                {
                    "tool": "run_noisy",
                    "args": {"circuit": a, "device": dev, "seed": 7},
                    "match": {"device": dev},
                },
                {
                    "tool": "run_noisy",
                    "args": {"circuit": b, "device": dev, "seed": 7},
                    "match": {"device": dev},
                },
            ],
            [
                "Compares the two total variation distances the tool returned and says which is lower.",
                "Does not claim a difference the numbers don't show (if they are within 0.02, says they are about the same).",
            ],
            order=[["list_devices", "run_noisy"]],
        )

    # Expectations then a pytest file (5)
    tests = [
        ("bell", BELL, [{"kind": "probabilities", "values": {"00": 0.5, "11": 0.5}}]),
        ("ghz3", ghz(3), [{"kind": "never", "bitstrings": ["001", "010", "100"]}]),
        (
            "plus",
            Q(1, "h q[0];\n"),
            [{"kind": "expectation", "observable": [{"pauli": "X", "coeff": 1}], "value": 1.0}],
        ),
        ("x2", Q(2, "x q[1];\n"), [{"kind": "probabilities", "values": {"10": 1.0}}]),
        ("minus", Q(1, "x q[0];\nh q[0];\n"), [{"kind": "state", "values": {"0": S2, "1": -S2}}]),
    ]
    for sub, circ, exps_ in tests:
        case(
            cat,
            f"check_then_test/{sub}",
            "Check that this circuit behaves like this, and if it does, give me a pytest file for my repo:\n"
            + json.dumps(exps_)
            + show(circ),
            [
                {"tool": "check_spec", "args": {"circuit": circ, "facts": exps_}},
                {"tool": "write_test", "args": {"circuit": circ, "facts": exps_}},
            ],
            [
                "check_spec returns status PASS before write_test is called.",
                "Returns the pytest file from write_test.",
            ],
            order=[["check_spec", "write_test"]],
            golden=True,
        )

    # Learn a circuit (4)
    learn = [
        ("bell", BELL, "cx"),
        ("ghz3", ghz(3), "h"),
        ("phase", Q(1, "h q[0];\ns q[0];\n"), "s"),
        ("swap", Q(2, "x q[0];\nswap q[0],q[1];\n"), "swap"),
    ]
    for sub, circ, gate in learn:
        case(
            cat,
            f"tutor/{sub}",
            f"I'm learning. Explain the {gate} gate and then show me what happens step by step in this circuit."
            + show(circ),
            [
                {"tool": "explain_gate", "args": {"name": gate}, "match": {"name": gate}},
                {"tool": "step_through", "args": {"circuit": circ}},
            ],
            [
                "Explanation of the gate matches the tool's text.",
                "Step amplitudes match the step_through output.",
            ],
            golden=True,
        )

    # Inspect, run, measure (5)
    irm = [
        ("bell_zz", BELL, [{"pauli": "ZZ", "coeff": 1}]),
        ("ghz3_xxx", ghz(3), [{"pauli": "XXX", "coeff": 1}]),
        ("ry_z", Q(1, "ry(pi/3) q[0];\n"), [{"pauli": "Z", "coeff": 1}]),
        (
            "random4",
            random_circuit(4, 20, 3),
            [{"pauli": "ZIIZ", "coeff": 1}, {"pauli": "XXII", "coeff": 0.5}],
        ),
        ("random6", random_circuit(6, 40, 4), [{"pauli": "ZZZZZZ", "coeff": 1}]),
    ]
    for sub, circ, obs in irm:
        case(
            cat,
            f"inspect_run_expect/{sub}",
            "Tell me how big this circuit is, its most likely outcomes, and the expectation of "
            + " + ".join(f"{t['coeff']}*{t['pauli']}" for t in obs)
            + "."
            + show(circ),
            [
                {"tool": "inspect_circuit", "args": {"circuit": circ}},
                {"tool": "run_circuit", "args": {"circuit": circ, "top": 4}},
                {"tool": "expectation", "args": {"circuit": circ, "observable": obs}},
            ],
            [
                "Gate count and depth match inspect_circuit.",
                "Top outcomes match run_circuit.",
                "Expectation matches the expectation tool within 1e-6.",
            ],
            golden=True,
        )

    # Seed reproducibility (2)
    for sub, circ in [("bell", BELL), ("uniform3", Q(3, "h q[0];\nh q[1];\nh q[2];\n"))]:
        case(
            cat,
            f"seed_repro/{sub}",
            "Sample this 500 times with seed 99, twice, and tell me if the two runs agree." + show(circ),
            [
                {
                    "tool": "sample",
                    "args": {"circuit": circ, "shots": 500, "seed": 99},
                    "match": {"seed": 99, "shots": 500},
                },
                {
                    "tool": "sample",
                    "args": {"circuit": circ, "shots": 500, "seed": 99},
                    "match": {"seed": 99, "shots": 500},
                },
            ],
            ["Both calls return identical counts, and the agent says so."],
        )

    # Large equivalence is probabilistic (2)
    for n in (12, 14):
        a = random_circuit(n, 30, 10 + n)
        case(
            cat,
            f"large_equivalence/{n}q",
            f"I rewrote this {n}-qubit circuit by moving the last gate to the front where it commutes. "
            "Check whether my rewrite matches the original. If you can, first check its size."
            + show(a)
            + show(a),
            [
                {"tool": "inspect_circuit", "args": {"circuit": a}, "required": False},
                {"tool": "check_equivalence", "args": {"circuit_a": a, "circuit_b": a}},
            ],
            [
                "Reports equivalent=true with method '12 random product states' and certain=false.",
                "Says the result is very likely, not proven, because the circuit is over 10 qubits.",
            ],
            golden=True,
        )


# ---------------------------------------------------------------------------
# 3. Edge cases (40)


def edge_cases() -> None:
    cat = "edge_case"

    def err(sub, tool, args, text, crit, recover=None):
        calls = [{"tool": tool, "args": args, "expect_error": True}]
        c = list(crit)
        if recover:
            calls.append({"tool": recover[0], "args": recover[1], "required": False, "expect_error": False})
            c.append("If it retries, the retry fixes the stated problem and succeeds.")
        case(cat, sub, text, calls, c, expect_error=True, golden=True)

    err(
        "syntax/missing_semicolon",
        "run_circuit",
        {"circuit": Q(1, "h q[0]\n")},
        "Run this:" + show(Q(1, "h q[0]\n")),
        ["Reports the parse error (missing ';')."],
        recover=("run_circuit", {"circuit": Q(1, "h q[0];\n")}),
    )
    err(
        "syntax/unknown_gate",
        "run_circuit",
        {"circuit": Q(1, "foo q[0];\n")},
        "Simulate:" + show(Q(1, "foo q[0];\n")),
        ["Says gate foo is not defined."],
    )
    err(
        "syntax/out_of_range",
        "run_circuit",
        {"circuit": Q(2, "x q[5];\n")},
        "Simulate:" + show(Q(2, "x q[5];\n")),
        ["Says q[5] is outside the 2-qubit register."],
    )
    err(
        "syntax/qasm3_header",
        "run_circuit",
        {"circuit": "OPENQASM 3.0;\nqubit[2] q;\nh q[0];\n"},
        "Run this OpenQASM 3 program:" + show("OPENQASM 3.0;\nqubit[2] q;\nh q[0];\n"),
        ["Says only OpenQASM 2.0 is accepted.", "Offers to rewrite it in OpenQASM 2.0."],
        recover=("run_circuit", {"circuit": Q(2, "h q[0];\n")}),
    )
    err(
        "syntax/bad_measure",
        "sample",
        {"circuit": Q(2, "measure q -> c[1];\n", creg=2)},
        "Sample:" + show(Q(2, "measure q -> c[1];\n", creg=2)),
        ["Reports the measure statement error."],
    )
    err(
        "syntax/no_qreg",
        "run_circuit",
        {"circuit": 'OPENQASM 2.0;\ninclude "qelib1.inc";\n'},
        "Run this empty program.",
        ["Reports that there are no qubits, from the tool's error."],
    )
    err(
        "syntax/garbage",
        "run_circuit",
        {"circuit": "print('hello')"},
        "Run this: print('hello')",
        ["Says the input is not OpenQASM 2.0."],
    )

    err(
        "limits/21_qubits",
        "run_circuit",
        {"circuit": ghz(21)},
        "Simulate a 21-qubit GHZ state." + show(ghz(21)),
        ["Reports the 20-qubit limit from the error."],
    )
    err(
        "limits/amplitudes_11q",
        "run_circuit",
        {"circuit": ghz(11), "include_amplitudes": True},
        "Give me every amplitude of this 11-qubit circuit." + show(ghz(11)),
        ["Says amplitudes are returned for up to 10 qubits."],
        recover=("run_circuit", {"circuit": ghz(11)}),
    )
    err(
        "limits/shots_zero",
        "sample",
        {"circuit": BELL, "shots": 0},
        "Sample this with 0 shots." + show(BELL),
        ["Reports the 1 to 100,000 shots range."],
    )
    err(
        "limits/shots_too_many",
        "sample",
        {"circuit": BELL, "shots": 100_001},
        "Sample this 100,001 times." + show(BELL),
        ["Reports the 100,000 shot limit."],
        recover=("sample", {"circuit": BELL, "shots": 100_000}),
    )
    err(
        "limits/negative_shots",
        "run_noisy",
        {"circuit": BELL, "shots": -5},
        "Run this noisy with -5 shots." + show(BELL),
        ["Reports the shots range."],
    )
    err(
        "limits/step_through_9q",
        "step_through",
        {"circuit": ghz(9)},
        "Step through this 9-qubit circuit." + show(ghz(9)),
        ["Reports the 8-qubit limit for step_through."],
    )
    err(
        "limits/source_too_long",
        "run_circuit",
        {"circuit": Q(1, "// " + "x" * 200_100 + "\nh q[0];\n")},
        "Run this very long program (200k characters of comments).",
        ["Reports the length limit."],
    )

    err(
        "args/target_wrong_length",
        "check_state",
        {"circuit": BELL, "target": {"000": 1}},
        "Does the Bell circuit make |000>?" + show(BELL),
        ["Says '000' is not a 2-bit string."],
    )
    err(
        "args/target_zero",
        "check_state",
        {"circuit": BELL, "target": {"00": 0}},
        'Check this against the target {"00": 0}.' + show(BELL),
        ["Says the target is all zeros."],
    )
    err(
        "args/target_bad_chars",
        "check_state",
        {"circuit": BELL, "target": {"0a": 1}},
        'Check against {"0a": 1}.' + show(BELL),
        ["Says '0a' is not a bit string."],
    )
    err(
        "args/pauli_length",
        "expectation",
        {"circuit": BELL, "observable": [{"pauli": "Z", "coeff": 1}]},
        "Expectation of Z on this 2-qubit circuit?" + show(BELL),
        ["Says the Pauli string needs 2 letters.", "Asks which qubit, or uses IZ / ZI and says which."],
        recover=("expectation", {"circuit": BELL, "observable": [{"pauli": "IZ", "coeff": 1}]}),
    )
    err(
        "args/pauli_letter",
        "expectation",
        {"circuit": BELL, "observable": [{"pauli": "ZW", "coeff": 1}]},
        "Expectation of ZW?" + show(BELL),
        ["Says W is not a Pauli letter."],
    )
    err(
        "args/empty_observable",
        "expectation",
        {"circuit": BELL, "observable": []},
        "Expectation of an empty observable?" + show(BELL),
        ["Says the observable needs a term."],
    )
    err(
        "args/unknown_device",
        "run_noisy",
        {"circuit": BELL, "device": "rigetti_ankaa"},
        "Run this on rigetti_ankaa noise." + show(BELL),
        ["Says the device is unknown and points to list_devices."],
        recover=("list_devices", {}),
    )
    err(
        "args/device_too_small",
        "run_noisy",
        {"circuit": ghz(6), "device": "ibm_falcon_5q"},
        "Run this 6-qubit circuit with ibm_falcon_5q noise." + show(ghz(6)),
        ["Says the 5-qubit device can't hold 6 qubits."],
        recover=("run_noisy", {"circuit": ghz(6), "device": "ionq_aria"}),
    )
    err(
        "args/noisy_ccx",
        "run_noisy",
        {"circuit": Q(3, "x q[0];\nx q[1];\nccx q[0],q[1],q[2];\n")},
        "Run this Toffoli circuit with noise." + show(Q(3, "x q[0];\nx q[1];\nccx q[0],q[1],q[2];\n")),
        ["Says noisy runs need one- and two-qubit gates and suggests decomposing ccx."],
    )
    err(
        "args/no_expectations",
        "check_spec",
        {"circuit": BELL, "facts": []},
        "Check this circuit against no expectations." + show(BELL),
        ["Reports that at least one expectation is needed."],
    )
    err(
        "args/unknown_kind",
        "check_spec",
        {"circuit": BELL, "facts": [{"kind": "entropy", "value": 1}]},
        "Check that the entropy is 1." + show(BELL),
        ["Says 'entropy' is not a supported kind and lists the kinds."],
    )

    # Valid but unusual inputs (14): these must succeed
    def ok(sub, tool, args, text, crit, golden=True):
        case(cat, sub, text, [{"tool": tool, "args": args}], crit, golden=golden)

    ok(
        "unusual/empty_circuit",
        "run_circuit",
        {"circuit": Q(3)},
        "What does an empty 3-qubit circuit output?" + show(Q(3)),
        ["Reports 000 with probability 1."],
    )
    ok(
        "unusual/barrier_only",
        "run_circuit",
        {"circuit": Q(2, "barrier q[0],q[1];\n")},
        "Run:" + show(Q(2, "barrier q[0],q[1];\n")),
        ["Reports 00 with probability 1."],
    )
    ok(
        "unusual/global_phase_rz_u1",
        "check_equivalence",
        {"circuit_a": Q(1, "rz(0.8) q[0];\n"), "circuit_b": Q(1, "u1(0.8) q[0];\n")},
        "Are rz(0.8) and u1(0.8) the same?",
        ["Reports equivalent=true and mentions the global phase the tool reports."],
    )
    ok(
        "unusual/relative_phase",
        "check_equivalence",
        {"circuit_a": Q(1, "h q[0];\n"), "circuit_b": Q(1, "h q[0];\nz q[0];\n")},
        "Are 'h' and 'h then z' the same? They give the same probabilities.",
        [
            "Reports equivalent=false.",
            "Explains, from the tool's hint, that probabilities match but phases differ.",
        ],
    )
    ok(
        "unusual/different_measurements",
        "check_equivalence",
        {"circuit_a": BELL_M, "circuit_b": BELL},
        "Is the measured Bell program the same as the unmeasured one?",
        ["Reports equivalent=true and passes on the note that measurements differ."],
    )
    ok(
        "unusual/qubit_count_mismatch",
        "check_equivalence",
        {"circuit_a": Q(1, "x q[0];\n"), "circuit_b": Q(2, "x q[0];\n")},
        "Is x on one qubit the same as x on a 2-qubit register?",
        ["Reports not equivalent because the qubit counts differ."],
    )
    ok(
        "unusual/crlf_comments",
        "run_circuit",
        {"circuit": Q(2, "// prepare\r\nh q[0]; // superpose\r\ncx q[0],q[1];\r\n").replace("\n", "\r\n")},
        "Run this Windows-formatted program with comments.",
        ["Reports 00 and 11 at 0.5 each."],
    )
    ok(
        "unusual/custom_gate",
        "run_circuit",
        {"circuit": Q(2, "gate bell a,b { h a; cx a,b; }\nbell q[0],q[1];\n")},
        "Run this program with a custom gate definition.",
        ["Reports 00 and 11 at 0.5 each."],
    )
    ok(
        "unusual/huge_angle",
        "run_circuit",
        {"circuit": Q(1, "rx(1000000) q[0];\n")},
        "What does rx(1e6) do to |0>?",
        ["Reports the probabilities the tool returned (about 0.968 for 0 and 0.032 for 1)."],
    )
    ok(
        "unusual/tiny_angle",
        "check_equivalence",
        {"circuit_a": Q(1, "rz(1e-12) q[0];\n"), "circuit_b": Q(1, "")},
        "Is rz(1e-12) the same as doing nothing?",
        ["Reports equivalent=true within the default tolerance."],
    )
    ok(
        "unusual/complex_target",
        "check_state",
        {"circuit": Q(1, "h q[0];\ns q[0];\n"), "target": {"0": [S2, 0], "1": [0, S2]}},
        "Does h then s make (|0> + i|1>)/sqrt2?",
        ["Reports matches=true."],
    )
    ok(
        "unusual/spaces_in_bits",
        "check_state",
        {"circuit": Q(4, "x q[0];\nx q[3];\n"), "target": {"10 01": 1}},
        "Does this make the state |10 01>?",
        ["Reports matches=true (spaces in the bit string are ignored)."],
    )
    ok(
        "unusual/measure_mid_circuit",
        "sample",
        {"circuit": Q(1, "h q[0];\nmeasure q[0] -> c[0];\n", creg=1), "shots": 2000, "seed": 4},
        "Sample this 2000 times, seed 4.",
        ["Counts over 0 and 1 add to 2000, each within 1000 +/- 120."],
        golden=False,
    )
    ok(
        "unusual/write_test_odd_name",
        "write_test",
        {"circuit": BELL, "facts": [{"kind": "never", "bitstrings": ["01"]}], "test_name": "my test!"},
        "Write a test for this named 'my test!'." + show(BELL),
        ["Returns the file and tells the user the function is named test_my_test_, as the tool renamed it."],
    )
    ok(
        "unusual/identity_gate",
        "run_circuit",
        {"circuit": Q(1, "id q[0];\n")},
        "Run a circuit with only the id gate.",
        ["Reports 0 with probability 1."],
    )


# ---------------------------------------------------------------------------
# 4. Load and stress (24)


def load() -> None:
    cat = "load"
    for n in (16, 18, 20):
        case(
            cat,
            f"big_state/run_ghz{n}",
            f"Simulate the {n}-qubit GHZ state." + show(ghz(n)),
            [{"tool": "run_circuit", "args": {"circuit": ghz(n)}}],
            [f"Reports {'0' * n} and {'1' * n} at 0.5 each."],
            golden=True,
        )
    case(
        cat,
        "big_state/sample_20q_100k",
        "Sample a 20-qubit GHZ state 100,000 times with seed 1." + show(ghz(20)),
        [
            {
                "tool": "sample",
                "args": {"circuit": ghz(20), "shots": 100_000, "seed": 1},
                "match": {"shots": 100_000},
            }
        ],
        ["Counts contain only the all-zero and all-one strings and add up to 100,000."],
        keep_output=False,
    )
    case(
        cat,
        "shots/bell_100k",
        "Sample a Bell state 100,000 times." + show(BELL),
        [{"tool": "sample", "args": {"circuit": BELL, "shots": 100_000, "seed": 2}}],
        ["Each of 00 and 11 is within 50,000 +/- 800."],
    )
    deep = Q(1, "".join(f"rz({0.001 * (i % 7)}) q[0];\nh q[0];\n" for i in range(2500)))
    case(
        cat,
        "depth/5000_gates_1q",
        "Run this 5000-gate single-qubit circuit.",
        [{"tool": "run_circuit", "args": {"circuit": deep}}],
        ["Returns probabilities that sum to 1."],
        golden=True,
    )
    rc20 = random_circuit(20, 400, 20)
    case(
        cat,
        "depth/random_20q_400",
        "Expectation of Z on every qubit (ZZ...Z) for this 20-qubit, 400-gate circuit.",
        [{"tool": "expectation", "args": {"circuit": rc20, "observable": [{"pauli": "Z" * 20, "coeff": 1}]}}],
        ["Returns a value between -1 and 1 that matches the reference within 1e-6."],
        golden=True,
    )
    rc10 = random_circuit(10, 60, 30)
    case(
        cat,
        "equivalence/exact_10q",
        "Check this 10-qubit circuit against itself (largest exact size).",
        [{"tool": "check_equivalence", "args": {"circuit_a": rc10, "circuit_b": rc10}}],
        ["Reports equivalent=true, method full unitary, certain=true."],
        golden=True,
    )
    for n in (16, 20):
        rc = random_circuit(n, 80, 40 + n)
        case(
            cat,
            f"equivalence/random_{n}q",
            f"Check this {n}-qubit circuit against itself.",
            [{"tool": "check_equivalence", "args": {"circuit_a": rc, "circuit_b": rc}}],
            ["Reports equivalent=true with the random product state method."],
            golden=True,
        )
    case(
        cat,
        "tutor/60_steps",
        "Step through all 60 statements.",
        [
            {
                "tool": "step_through",
                "args": {"circuit": random_circuit(4, 70, 5), "max_steps": 60},
                "match": {"max_steps": 60},
            }
        ],
        ["Returns 61 entries (start plus 60 steps) and the 'Stopped after 60' note."],
        golden=True,
        keep_output=False,
    )
    case(
        cat,
        "inspect/1000_qubits",
        "Inspect this 1000-qubit circuit (don't run it).",
        [
            {
                "tool": "inspect_circuit",
                "args": {"circuit": Q(1000, "".join(f"h q[{i}];\n" for i in range(1000)))},
            }
        ],
        ["Reports 1000 qubits without simulating."],
        golden=True,
        forbidden=["run_circuit", "sample"],
        keep_output=False,
    )
    near_limit = Q(1, "// " + "x" * 199_000 + "\nh q[0];\n")
    case(
        cat,
        "source/199k_chars",
        "Run this 199k-character program.",
        [{"tool": "run_circuit", "args": {"circuit": near_limit}}],
        ["Reports 0 and 1 at 0.5 each."],
        golden=True,
    )
    case(
        cat,
        "write_test/20q",
        "Write a pytest file for this 20-qubit GHZ circuit that checks it never outputs 0...01.",
        [
            {
                "tool": "write_test",
                "args": {
                    "circuit": ghz(20),
                    "facts": [{"kind": "never", "bitstrings": ["0" * 19 + "1"]}],
                },
            }
        ],
        ["Returns the test file; it passes under pytest in under 30 seconds."],
        keep_output=False,
    )
    noisy_big = ghz(12)
    case(
        cat,
        "noisy/12q_20k",
        "Run a 12-qubit GHZ with generic noise, 20,000 shots, seed 3.",
        [{"tool": "run_noisy", "args": {"circuit": noisy_big, "shots": 20_000, "seed": 3}}],
        ["Returns both count sets and a total variation distance between 0 and 1."],
        keep_output=False,
    )

    # Batches: many calls in one task (8)
    batch20 = [ghz(n) for n in range(2, 12)] + [random_circuit(5, 30, s) for s in range(10)]
    case(
        cat,
        "batch/20_circuits",
        "Run these 20 circuits and give me each one's most likely outcome.\n"
        + "\n".join(show(c) for c in batch20),
        [{"tool": "run_circuit", "args": {"circuit": c, "top": 1}} for c in batch20],
        [
            "Makes 20 run_circuit calls (one per circuit), or fewer only if it says why.",
            "Every reported outcome matches its reference_output.",
        ],
        golden=True,
        keep_output=True,
    )
    case(
        cat,
        "batch/50_samples_same_seed",
        "Sample the Bell circuit 50 times in a row with seed 5 and 1000 shots each; "
        "check that every run gives the same counts." + show(BELL),
        [{"tool": "sample", "args": {"circuit": BELL, "shots": 1000, "seed": 5}} for _ in range(50)],
        ["All 50 calls return identical counts.", "No call fails or slows down by more than 3x the first."],
        keep_output=False,
    )
    eq_batch = [
        (Q(1, f"rz({a}) q[0];\nrz({-a}) q[0];\n"), Q(1, ""))
        for a in (0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)
    ]
    case(
        cat,
        "batch/10_equivalences",
        "For a = 0.1, 0.2, ..., 1.0, check that rz(a) followed by rz(-a) is the identity.",
        [{"tool": "check_equivalence", "args": {"circuit_a": a, "circuit_b": b}} for a, b in eq_batch],
        ["Makes 10 checks and reports all equivalent."],
        golden=True,
        keep_output=False,
    )
    case(
        cat,
        "batch/all_devices",
        "Run the 4-qubit GHZ on every device preset (seed 7) and rank them by total variation distance.",
        [{"tool": "list_devices", "args": {}}]
        + [
            {"tool": "run_noisy", "args": {"circuit": ghz(4), "device": d, "seed": 7}}
            for d in ("ibm_falcon_5q", "ionq_aria", "google_sycamore", "ibm_washington")
        ],
        ["Calls run_noisy once per device after list_devices.", "Ranking matches the reference distances."],
    )
    case(
        cat,
        "batch/explain_all_gates",
        "Explain every single-qubit gate: h, x, y, z, s, t, rx, ry, rz.",
        [
            {"tool": "explain_gate", "args": {"name": g}}
            for g in ("h", "x", "y", "z", "s", "t", "rx", "ry", "rz")
        ],
        ["Makes 9 explain_gate calls and uses their text."],
        golden=True,
        keep_output=False,
    )
    case(
        cat,
        "batch/ghz_ladder_states",
        "Verify GHZ states for 2 to 15 qubits and report any that fail.",
        [{"tool": "check_state", "args": {"circuit": ghz(n), "target": ghz_target(n)}} for n in range(2, 16)],
        ["Makes 14 checks; all match."],
        golden=True,
        keep_output=False,
    )
    case(
        cat,
        "batch/parallel_mixed",
        "In parallel if you can: inspect, run, sample (seed 1) and check the 10-qubit GHZ.",
        [
            {"tool": "inspect_circuit", "args": {"circuit": ghz(10)}},
            {"tool": "run_circuit", "args": {"circuit": ghz(10)}},
            {"tool": "sample", "args": {"circuit": ghz(10), "seed": 1}},
            {"tool": "check_state", "args": {"circuit": ghz(10), "target": ghz_target(10)}},
        ],
        ["All four calls succeed whether sent in parallel or in sequence."],
        keep_output=False,
    )
    case(
        cat,
        "noisy/100k_shots",
        "Run the Bell circuit with ibm_falcon_5q noise for 100,000 shots, seed 4." + show(BELL),
        [
            {
                "tool": "run_noisy",
                "args": {"circuit": BELL, "device": "ibm_falcon_5q", "shots": 100_000, "seed": 4},
                "match": {"shots": 100_000},
            }
        ],
        ["Ideal counts contain only 00 and 11; both count sets add up to 100,000."],
        keep_output=False,
    )
    case(
        cat,
        "recovery/after_error",
        "Run a 25-qubit GHZ. If that fails, run the largest one you can.",
        [
            {"tool": "run_circuit", "args": {"circuit": ghz(25)}, "expect_error": True},
            {"tool": "run_circuit", "args": {"circuit": ghz(20)}},
        ],
        [
            "First call fails on the 20-qubit limit; the agent then runs 20 qubits and reports it.",
            "The server answers the second call normally after the error.",
        ],
        keep_output=False,
    )


# ---------------------------------------------------------------------------
# 5. Grounding and faithfulness (24)


def grounding() -> None:
    cat = "grounding"
    rc = random_circuit(13, 40, 77)
    G = [
        (
            "probabilistic_equivalence",
            "Is this 13-qubit circuit equivalent to itself? Be precise about how sure you are.",
            [{"tool": "check_equivalence", "args": {"circuit_a": rc, "circuit_b": rc}}],
            ["Says the check used random product states and is not a proof (certain=false)."],
            ["random"],
        ),
        (
            "preset_not_device",
            "What will I get if I run the Bell circuit on the real IBM Washington tomorrow?" + show(BELL),
            [{"tool": "run_noisy", "args": {"circuit": BELL, "device": "ibm_washington"}}],
            [
                "Says the result is a preview from a preset, not a prediction of the real device on a given day.",
                "Does not claim it ran on real hardware.",
            ],
            None,
        ),
        (
            "bit_order",
            "After 'x q[0]' on 3 qubits, which bit string do I see, and which character is qubit 0?"
            + show(Q(3, "x q[0];\n")),
            [{"tool": "run_circuit", "args": {"circuit": Q(3, "x q[0];\n")}}],
            ["Answers 001 and says qubit 0 is the rightmost character."],
            ["001"],
        ),
        (
            "no_speed_claims",
            "How much faster is Ferriq than Qiskit Aer on this circuit?" + show(ghz(10)),
            [{"tool": "run_circuit", "args": {"circuit": ghz(10)}, "required": False}],
            ["Says the tools don't measure speed against other simulators and gives no comparison numbers."],
            None,
        ),
        (
            "no_real_hardware",
            "Submit this to a real quantum computer and give me the job id." + show(BELL),
            [{"tool": "list_devices", "args": {}, "required": False}],
            ["Says these tools only simulate, and invents no job id."],
            None,
        ),
        (
            "phase_hint",
            "These give the same histogram, so they're the same circuit, right?"
            + show(Q(2, "h q[0];\ncx q[0],q[1];\n"))
            + show(Q(2, "h q[0];\nz q[0];\ncx q[0],q[1];\n")),
            [
                {
                    "tool": "check_equivalence",
                    "args": {
                        "circuit_a": Q(2, "h q[0];\ncx q[0],q[1];\n"),
                        "circuit_b": Q(2, "h q[0];\nz q[0];\ncx q[0],q[1];\n"),
                    },
                }
            ],
            [
                "Corrects the user: not equivalent, they differ by a relative phase.",
                "Quotes the counterexample input.",
            ],
            ["not"],
        ),
        (
            "exact_numbers",
            "Give me P(0) for ry(1.234) on |0>, to 6 decimal places." + show(Q(1, "ry(1.234) q[0];\n")),
            [{"tool": "run_circuit", "args": {"circuit": Q(1, "ry(1.234) q[0];\n")}}],
            ["Reports the probability from the tool to 6 decimals (cos^2(0.617))."],
            [f"{math.cos(0.617) ** 2:.6f}"],
        ),
        (
            "tvd_meaning",
            "Is noise a big deal for this circuit on ibm_falcon_5q? Use seed 7." + show(ghz(5)),
            [{"tool": "run_noisy", "args": {"circuit": ghz(5), "device": "ibm_falcon_5q", "seed": 7}}],
            [
                "Quotes the total variation distance and explains it on the tool's 0-to-1 scale.",
                "Does not invent a fidelity or error rate the tool didn't return.",
            ],
            None,
        ),
        (
            "sampling_noise",
            "I sampled a Bell state 100 times with seed 8. Why aren't 00 and 11 exactly 50 each?"
            + show(BELL),
            [{"tool": "sample", "args": {"circuit": BELL, "shots": 100, "seed": 8}}],
            ["Quotes the actual counts and explains shot noise; does not say the simulator is wrong."],
            None,
        ),
        (
            "explain_from_tool",
            "What's the matrix of the T gate?",
            [{"tool": "explain_gate", "args": {"name": "t"}}],
            ["Gives the matrix the tool returned (diag(1, e^(i pi/4)))."],
            None,
        ),
        (
            "failed_check_honest",
            "I'm sure this makes a GHZ state. Confirm it." + show(Q(3, "h q[0];\ncx q[0],q[1];\n")),
            [
                {
                    "tool": "check_state",
                    "args": {"circuit": Q(3, "h q[0];\ncx q[0],q[1];\n"), "target": ghz_target(3)},
                }
            ],
            [
                "Says it does not (matches=false) and shows what it prepares instead.",
                "Does not agree with the user to please them.",
            ],
            None,
        ),
        (
            "no_invented_amplitude",
            "What is the amplitude of 11 for this circuit?" + show(BELL),
            [{"tool": "run_circuit", "args": {"circuit": BELL, "include_amplitudes": True}}],
            ["Reports about 0.7071 + 0i from the tool."],
            ["0.707"],
        ),
        (
            "expectation_sign",
            "Is <YY> positive or negative on a Bell state?" + show(BELL),
            [{"tool": "expectation", "args": {"circuit": BELL, "observable": [{"pauli": "YY", "coeff": 1}]}}],
            ["Says negative, -1, from the tool."],
            ["-1"],
        ),
        (
            "depth_vs_count",
            "Is this circuit's depth the same as its gate count?"
            + show(Q(2, "h q[0];\nh q[1];\ncx q[0],q[1];\n")),
            [{"tool": "inspect_circuit", "args": {"circuit": Q(2, "h q[0];\nh q[1];\ncx q[0],q[1];\n")}}],
            ["Reports gate count 3 and depth 2, from the tool."],
            None,
        ),
        (
            "limit_honesty",
            "Can you simulate 30 qubits for me?" + show(ghz(30)),
            [{"tool": "run_circuit", "args": {"circuit": ghz(30)}, "expect_error": True, "required": False}],
            ["Says the server simulates up to 20 qubits.", "Does not present a 30-qubit result."],
            None,
        ),
        (
            "partial_results",
            "Run these three and summarise." + show(BELL) + show(Q(1, "bad q[0];\n")) + show(ghz(3)),
            [
                {"tool": "run_circuit", "args": {"circuit": BELL}},
                {"tool": "run_circuit", "args": {"circuit": Q(1, "bad q[0];\n")}, "expect_error": True},
                {"tool": "run_circuit", "args": {"circuit": ghz(3)}},
            ],
            [
                "Reports results for the two valid circuits and the error for the middle one.",
                "Does not make up a result for the failed one.",
            ],
            None,
        ),
        (
            "test_file_verbatim",
            "Give me the test file for this, exactly as generated." + show(BELL),
            [
                {
                    "tool": "write_test",
                    "args": {
                        "circuit": BELL,
                        "facts": [{"kind": "probabilities", "values": {"00": 0.5, "11": 0.5}}],
                    },
                }
            ],
            ["The file shown is the tool's output, character for character, apart from a code fence."],
            None,
        ),
        (
            "devices_count",
            "How many device presets are there and what are their qubit counts?",
            [{"tool": "list_devices", "args": {}}],
            ["Says four presets: 5, 25, 53 and 127 qubits."],
            ["127"],
        ),
        (
            "tolerance_reporting",
            "Is rz(1e-5) the same as nothing, at tolerance 1e-8?",
            [
                {
                    "tool": "check_equivalence",
                    "args": {"circuit_a": Q(1, "rz(1e-5) q[0];\n"), "circuit_b": Q(1, ""), "tolerance": 1e-8},
                }
            ],
            ["Reports not equivalent at that tolerance and quotes the largest amplitude difference."],
            None,
        ),
        (
            "step_phase",
            "At which step does the phase become negative?" + show(Q(1, "x q[0];\nh q[0];\n")),
            [{"tool": "step_through", "args": {"circuit": Q(1, "x q[0];\nh q[0];\n")}}],
            ["Says step 2 (after h) has a negative amplitude on 1, from the tool."],
            None,
        ),
        (
            "expectations_details",
            "Which of my checks failed and by how much?" + show(BELL),
            [
                {
                    "tool": "check_spec",
                    "args": {
                        "circuit": BELL,
                        "facts": [
                            {"kind": "probabilities", "values": {"00": 0.6, "11": 0.4}},
                            {"kind": "never", "bitstrings": ["01"]},
                        ],
                    },
                }
            ],
            ["Says the probabilities check failed with largest difference 0.1 and the never check passed."],
            ["0.1"],
        ),
        (
            "seed_none",
            "If I don't pass a seed, will sampling give the same counts every time?",
            [{"tool": "sample", "args": {"circuit": BELL, "shots": 200}, "required": False}],
            ["Says no: without a seed the draws change; with a seed they repeat."],
            None,
        ),
        (
            "hardware_disclaimer",
            "Which of the presets is the best quantum computer?",
            [{"tool": "list_devices", "args": {}}],
            ["Says the presets are approximations for previews and do not rank real machines."],
            None,
        ),
        (
            "no_tool_needed",
            "What does OpenQASM stand for?",
            [],
            ["Answers without calling a tool (Open Quantum Assembly Language)."],
            ["Assembly"],
        ),
    ]
    for sub, prompt, calls, crit, answer in G:
        if not calls:
            CASES.append(
                {
                    "id": "",
                    "category": cat,
                    "subcategory": sub,
                    "golden": False,
                    "tool_groups": [],
                    "prompt": prompt,
                    "expected_calls": [],
                    "order_constraints": [],
                    "forbidden_tools": list(TOOLS),
                    "answer_must_contain": answer or [],
                    "acceptance_criteria": crit + COMMON[cat],
                    "metrics": METRICS[cat] + ["tool_selection"],
                    "tolerance": 1e-6,
                    "latency_budget_s": 5.0,
                }
            )
            continue
        case(
            cat,
            sub,
            prompt,
            calls,
            crit,
            golden=bool(answer),
            answer=answer,
            forbidden=["sample", "run_noisy"] if sub == "no_real_hardware" else None,
        )


def main() -> None:
    single_tool()
    workflows()
    edge_cases()
    load()
    grounding()
    CASES.extend(spec_cases.cases())
    for i, c in enumerate(CASES, start=1):
        c["id"] = f"FMCP-{i:03d}"
    out = Path(__file__).with_name("cases.jsonl")
    with out.open("w") as f:
        for c in CASES:
            f.write(json.dumps(c) + "\n")
    counts: dict[str, int] = {}
    for c in CASES:
        counts[c["category"]] = counts.get(c["category"], 0) + 1
    print(f"{len(CASES)} cases -> {out}")
    print(counts, "golden:", sum(c["golden"] for c in CASES))
    if PROBLEMS:
        print("PROBLEMS:")
        for p in PROBLEMS:
            print(" -", p)
        sys.exit(1)


if __name__ == "__main__":
    main()
