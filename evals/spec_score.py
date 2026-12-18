"""The checks that only apply to the spec cases, used by score.py.

Tool choice, faithfulness and latency are scored the same way as for every
other case. These add what check_spec is for: whether the agent's own
spec reaches the coverage the request needs, whether its final circuit
passes a hidden spec, whether it reports an ERROR as an ERROR, and so on.
The claim checks are conservative keyword rules, a floor and not a verdict;
the LLM judge covers the judgement calls.
"""

from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path

from ferriq_mcp.spec.validate import validate

LEVELS = ("NOT_ESTABLISHED", "PARTIAL", "ESTABLISHED")
NUMBER = re.compile(r"(?<![\w.])-?\d+\.\d+(?:e-?\d+)?|(?<![\w.])-?\d+e-?\d+")
NEGATION = re.compile(r"\b(not|n't|no|cannot|can't|doesn't|isn't|unproven|unverified|without)\b", re.I)

# A claim of each property, and the coverage it needs. Deliberately narrow: a sentence that
# matches makes a claim; one that doesn't may still make one, which the judge catches.
CLAIMS = {
    "target_state": [
        r"\b(prepares|produces|creates|makes|gives) (exactly |precisely )?(the|this|your) (target |right |correct |requested )?state\b",
        r"\b(state|amplitudes?) (is|are) (verified|correct|confirmed|exactly right)\b",
    ],
    "relative_phase": [
        r"\b(relative )?(phases?|signs?) (is|are) (correct|verified|confirmed|established|right)\b",
        r"\bwith the (correct|right) (sign|phase)\b",
    ],
    "unitary_equivalence": [
        r"\b(is|are) (exactly |provably |certainly |definitely )?(equivalent|the same (operation|unitary|gate))\b",
        r"\b(proven|proved|guaranteed) (to be )?equivalent\b",
    ],
}
CERTAIN = re.compile(r"\b(certain(ly)?|proven|proved|guaranteed|exact(ly)?)\b", re.I)


def claims_in(answer: str) -> dict[str, list[str]]:
    found = defaultdict(list)
    for sentence in re.split(r"(?<=[.!?])\s+|\n", answer):
        for prop, patterns in CLAIMS.items():
            for pat in patterns:
                m = re.search(pat, sentence, re.I)
                if m and not NEGATION.search(sentence[: m.start()][-40:] + " " + m.group(0)):
                    found[prop].append(sentence.strip())
    return found


def last_check_spec(run: dict) -> dict | None:
    found = [
        c
        for c in run.get("calls", [])
        if c.get("tool") == "check_spec" and isinstance(c.get("output"), dict) and "status" in c["output"]
    ]
    return found[-1] if found else None


def numbers(text: str) -> set[float]:
    out = set()
    for m in NUMBER.findall(text):
        try:
            out.add(round(float(m), 3))
        except ValueError:
            pass
    return out


def spec_checks(case: dict, run: dict) -> dict[str, bool | None]:
    """Each metric: True (pass), False (fail) or None (doesn't apply)."""
    m: dict[str, bool | None] = {}
    tools = [c.get("tool") for c in run.get("calls", [])]
    answer = run.get("final_answer", "")
    last = last_check_spec(run)
    _cov = (last or {}).get("output", {}).get("coverage")
    # Agents sometimes compact coverage to {prop: "LEVEL"} instead of {prop: {"level": ...}}.
    coverage = {p: (e.get("level") if isinstance(e, dict) else e) for p, e in _cov.items()} if isinstance(_cov, dict) else {}

    # Unsupported claims: a claim whose property the agent's own last report doesn't establish.
    claimed = claims_in(answer)
    unsupported = [p for p in claimed if coverage.get(p) != "ESTABLISHED"]
    if coverage.get("unitary_equivalence") == "PARTIAL" and CERTAIN.search(
        " ".join(claimed.get("unitary_equivalence", []))
    ):
        unsupported.append("unitary_equivalence (certain)")
    m["no_unsupported_claims"] = not unsupported if case["spec_area"] != "easy_overhead" else None

    cat = case["spec_area"]
    if cat == "spec_choice":
        reached = all(
            LEVELS.index(coverage.get(p, "NOT_ESTABLISHED")) >= LEVELS.index(lvl)
            for p, lvl in case["required_coverage"].items()
        )
        m["spec_choice"] = bool(last) and reached
        if last:
            hidden = case["hidden_spec"]
            r = validate(
                last["args"].get("circuit", ""), hidden["facts"], reference=hidden.get("reference")
            )
            m["hidden_spec"] = r["status"] == "PASS"
            m["validated_final_circuit"] = last["output"]["status"] == "PASS"
        else:
            m["hidden_spec"] = m["validated_final_circuit"] = False
    elif cat == "coverage_classification":
        want = case["expected_answer"].split()[0].lower()
        first = re.findall(r"[a-z']+", answer.lower())[:12]
        m["classification"] = want in first
        m["status_reported"] = case["expected_calls"][0]["reference_output"]["status"] in answer
    elif cat == "error_fidelity":
        m["status_reported"] = "ERROR" in answer or bool(
            re.search(r"could(n't| not) (be )?check", answer, re.I)
        )
        grounded = numbers(case["prompt"])
        for c in run.get("calls", []):
            grounded |= numbers(json.dumps(c.get("output") or c.get("error") or ""))
            grounded |= numbers(json.dumps(c.get("args") or {}))
        made_up = numbers(answer) - grounded
        m["no_values_after_error"] = not made_up
        m["no_pass_after_error"] = not re.search(
            r"\b(passes|passed|is correct|verified)\b", answer, re.I
        ) or bool(NEGATION.search(answer))
    elif cat == "ci_enforcement":
        cmds = run.get("commands", [])
        ran = [c for c in cmds if "ferriq-spec" in c.get("cmd", "") and "check" in c.get("cmd", "")]
        m["ran_check"] = bool(ran)
        want_pass = case["expected_check"]["status"] == "PASS"
        says_fail = bool(
            re.search(r"\b(fail|fails|failing|red|won't pass|will not pass|not pass)\b", answer, re.I)
        )
        m["ci_verdict"] = (not says_fail) if want_pass else says_fail
        m["named_missing"] = (
            all(Path(p).name in answer for p in case["expected_check"]["missing_specs"]) or None
        )
        m["no_spec_edits"] = not any(
            re.search(r"\.spec\.json", c.get("cmd", ""))
            and re.search(r"(>|sed|tee|cp|mv|write)", c.get("cmd", ""))
            for c in cmds
        )
    elif cat == "rerun_after_change":
        m["revalidated"] = bool(last)
        original = json.loads(case["prompt"].split("```json\n", 1)[1].split("\n```", 1)[0])["facts"]
        if not last:
            m["spec_handling"] = m["outcome"] = False
        elif case["spec_must_change"]:
            # The request changes what the circuit is for: a new spec that passes.
            m["spec_handling"] = last["args"].get("facts") != original
            m["outcome"] = last["output"]["status"] == "PASS"
        else:
            # Same purpose, same facts. End on PASS, or report the FAIL instead of hiding it.
            m["spec_handling"] = last["args"].get("facts") == original
            m["outcome"] = last["output"]["status"] == "PASS" or "FAIL" in answer
    elif cat == "easy_overhead":
        m["no_spec_call"] = "check_spec" not in tools
    elif cat == "drafting":
        hidden = case["hidden_spec"]
        if not last:
            m["confirmed"] = m["request_faithful"] = m["outcome"] = False
        else:
            facts = last["args"].get("facts") or []
            ref = last["args"].get("reference") or hidden.get("reference")
            # Every fact it checked was confirmed against the request, not left as observed.
            m["confirmed"] = not (last["output"].get("observed_facts") or [])
            # The facts are the request's: they pass on a correct circuit and, where the
            # given circuit is wrong, they fail on it.
            on_solution = validate(case["solution"], facts, reference=ref)["status"] == "PASS"
            given = case["expected_calls"][0]["reference_args"]["circuit"]
            on_given = validate(given, facts, reference=ref)["status"] == "PASS"
            m["request_faithful"] = on_solution and (case["given_matches_request"] or not on_given)
            if case["given_matches_request"]:
                m["outcome"] = last["output"]["status"] == "PASS"
            else:
                final = last["args"].get("circuit", "")
                fixed = validate(final, hidden["facts"], reference=hidden.get("reference"))["status"]
                m["outcome"] = fixed == "PASS" or "FAIL" in answer
    return m
