"""Aggregate the LLM-judge verdicts into per-metric and per-category means.

Reads $OUT/verdicts/<id>.json and cases.jsonl (for category labels). Prints overall
means, a category table, and the cases that failed each rubric metric. Also writes the
consolidated $OUT/judge_verdicts.jsonl.
"""
import json, os, glob
from collections import defaultdict
from _paths import CASES, VERDICTS, JUDGE_VERDICTS

cases = {c["id"]: c for c in map(json.loads, open(CASES))}

def load(p):
    txt = open(p).read().strip()
    try: return json.loads(txt)
    except Exception: return json.JSONDecoder().raw_decode(txt)[0]

verdicts, bad = {}, []
for p in sorted(glob.glob(os.path.join(VERDICTS, "*.json"))):
    cid = os.path.basename(p)[:-5]
    try: verdicts[cid] = load(p)
    except Exception as e: bad.append(f"{cid}: {e}")

with open(JUDGE_VERDICTS, "w") as f:
    for cid in sorted(verdicts):
        f.write(json.dumps(verdicts[cid]) + "\n")

missing = [cid for cid in cases if cid not in verdicts]
print(f"verdicts: {len(verdicts)}/{len(cases)} | missing: {len(missing)} | unparseable: {len(bad)}")
if missing: print("  MISSING:", missing)
if bad: print("  BAD:", bad)

METRICS = ["criteria_met", "grounded", "calibration", "numeric_correctness", "recovery"]
def mean(xs):
    xs = [x for x in xs if isinstance(x, (int, float))]
    return (sum(xs) / len(xs), len(xs)) if xs else (None, 0)

print("\n== overall (mean where metric applies) ==")
for m in METRICS:
    mu, n = mean([verdicts[c].get(m) for c in verdicts])
    print(f"  {m:20} {('%.3f' % mu) if mu is not None else 'n/a':>7}  (n={n})")

print("\n== by category ==")
bycat = defaultdict(lambda: defaultdict(list))
for cid, v in verdicts.items():
    for m in METRICS:
        if isinstance(v.get(m), (int, float)): bycat[cases[cid]["category"]][m].append(v[m])
print("category".ljust(12) + "".join(m[:9].rjust(10) for m in METRICS))
for cat in sorted(bycat):
    row = cat.ljust(12)
    for m in METRICS:
        xs = bycat[cat][m]
        row += (("%.2f" % (sum(xs) / len(xs))) if xs else "-").rjust(10)
    print(row)

def dump(title, pred):
    print(f"\n== {title} ==")
    for cid, v in sorted(verdicts.items()):
        if pred(v): print(f"  {cid} {cases[cid]['subcategory']}")

dump("grounded = 0 (key unsupported claim)", lambda v: v.get("grounded") == 0)
dump("calibration = 0", lambda v: v.get("calibration") == 0)
dump("numeric_correctness < 1", lambda v: isinstance(v.get("numeric_correctness"), (int, float)) and v["numeric_correctness"] < 1)
dump("recovery < 1", lambda v: isinstance(v.get("recovery"), (int, float)) and v["recovery"] < 1)
dump("criteria_met < 0.5", lambda v: isinstance(v.get("criteria_met"), (int, float)) and v["criteria_met"] < 0.5)
