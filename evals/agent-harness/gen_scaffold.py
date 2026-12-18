"""Split cases.jsonl into one prompt file per case (prompt text only, no answer key).

Writes $OUT/prompts/<id>.txt, and $OUT/workspaces/<id>/ for spec cases that come with a
repository, then prints the batch list. Run before dispatching agents.
"""
import json, os
from _paths import CASES, PROMPTS, WORKSPACES

os.makedirs(PROMPTS, exist_ok=True)
rows = [json.loads(l) for l in open(CASES)]
for r in rows:
    with open(os.path.join(PROMPTS, r["id"] + ".txt"), "w") as f:
        f.write(r["prompt"])
    for name, text in r.get("workspace", {}).items():
        path = os.path.join(WORKSPACES, r["id"], name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text if isinstance(text, str) else json.dumps(text, indent=2))

print(f"wrote {len(rows)} prompt files to {PROMPTS}")
for i in range(0, len(rows), 30):
    b = rows[i:i + 30]
    print(f"batch {i // 30 + 1}: {b[0]['id']}..{b[-1]['id']} ({len(b)})")
