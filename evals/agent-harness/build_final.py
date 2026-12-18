"""Assemble the agent report files into runs.jsonl (the shape score.py reads).

Reads $OUT/reports/<id>.json (one per case, written by each agent) and writes
$OUT/runs.jsonl. Tolerant of trailing junk via raw_decode; unescapes HTML entities
(agents sometimes emit &gt; for ->); coerces null timings to 0 so score.py can run.
"""
import json, html, os
from _paths import CASES, REPORTS, RUNS

def unescape(o):
    if isinstance(o, str): return html.unescape(o)
    if isinstance(o, list): return [unescape(x) for x in o]
    if isinstance(o, dict): return {k: unescape(v) for k, v in o.items()}
    return o

missing, bad, rows = [], [], []
for cid in (json.loads(line)["id"] for line in open(CASES)):
    p = os.path.join(REPORTS, cid + ".json")
    if not os.path.exists(p):
        missing.append(cid); continue
    txt = open(p).read().strip()
    try:
        d = json.loads(txt)
    except Exception:
        try:
            d, _ = json.JSONDecoder().raw_decode(txt)
        except Exception as e:
            bad.append(f"{cid}: {e}"); continue
    d = unescape(d)
    norm = [{
        "tool": c.get("tool"),
        "args": c.get("args", {}) or {},
        "output": c.get("output"),
        "error": c.get("error"),
        "seconds": c.get("seconds") or 0,
    } for c in d.get("calls", [])]
    rows.append({
        "id": cid,
        "calls": norm,
        "commands": d.get("commands") or [],
        "final_answer": d.get("final_answer", ""),
        "seconds": d.get("total_seconds") or 0,
    })

with open(RUNS, "w") as f:
    for r in rows:
        f.write(json.dumps(r) + "\n")

print(f"assembled {len(rows)} rows -> {RUNS}")
if missing: print("MISSING:", missing)
if bad: print("BAD:", bad)
