"""What check_spec costs over a plain pass/fail check.

Both get the same circuit and the same facts: every spec style from
the mutation study, on every reference circuit, plus GHZ circuits of 8, 12 and
16 qubits with a state fact and an equivalence fact (the 12- and 16-qubit
equivalence runs use random product states). The difference is the price of
the per-fact results, the coverage profile and the spec. The plain check
(bench/plain_check.py) is the logic of check_expectations, the tool
check_spec replaced.

    python bench/overhead.py            # writes bench/results/overhead.json
"""

from __future__ import annotations

import json
import math
import statistics
import sys
import time
from pathlib import Path

from ferriq_mcp.spec.validate import validate

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))
from mutation_study import FAMILIES, qasm, specs  # noqa: E402
from plain_check import plain_check  # noqa: E402

REPEATS = 15


def ghz(n: int) -> str:
    return qasm(n, ["h 0"] + [f"cx {i} {i + 1}" for i in range(n - 1)])


def timed_pair(circuit: str, facts: list[dict]) -> tuple[float, float]:
    """Median seconds for each tool, run alternately so drift hits both alike."""
    a, b = [], []
    for _ in range(REPEATS):
        t = time.perf_counter()
        plain_check(circuit, facts)
        a.append(time.perf_counter() - t)
        t = time.perf_counter()
        validate(circuit, facts)
        b.append(time.perf_counter() - t)
    return statistics.median(a), statistics.median(b)


def main() -> None:
    work = []
    for name, n, gates in FAMILIES:
        for style, facts in specs(n, gates).items():
            if facts:
                work.append((f"{name}/{style}", n, qasm(n, gates), facts))
    s = 1 / math.sqrt(2)
    for n in (8, 12, 16):
        state = [{"kind": "state", "values": {"0" * n: s, "1" * n: s}}]
        work.append((f"ghz{n}/S", n, ghz(n), state))
        work.append((f"ghz{n}/U", n, ghz(n), [{"kind": "equivalent_to", "circuit": ghz(n)}]))
    rows = []
    for label, n, circuit, facts in work:
        assert validate(circuit, facts)["status"] == "PASS", label
        assert plain_check(circuit, facts)["all_passed"], label
        a, b = timed_pair(circuit, facts)
        rows.append(
            {
                "case": label,
                "qubits": n,
                "facts": len(facts),
                "plain_check_ms": round(a * 1e3, 3),
                "check_spec_ms": round(b * 1e3, 3),
                "extra_ms": round((b - a) * 1e3, 3),
                "ratio": round(b / a, 3),
            }
        )
    extras = [r["extra_ms"] for r in rows]
    ratios = [r["ratio"] for r in rows]
    summary = {
        "cases": len(rows),
        "repeats_per_case": REPEATS,
        "median_extra_ms": round(statistics.median(extras), 3),
        "max_extra_ms": round(max(extras), 3),
        "median_ratio": round(statistics.median(ratios), 3),
        "max_check_spec_ms": round(max(r["check_spec_ms"] for r in rows), 3),
    }
    (HERE / "results").mkdir(exist_ok=True)
    (HERE / "results" / "overhead.json").write_text(
        json.dumps({"summary": summary, "rows": rows}, indent=1) + "\n"
    )
    print(json.dumps(summary, indent=1))
    for r in rows:
        if r["qubits"] >= 8:
            print(
                f"  {r['case']:10} plain check {r['plain_check_ms']:8.2f} ms   check_spec {r['check_spec_ms']:8.2f} ms"
            )


if __name__ == "__main__":
    main()
