"""Shared paths for the agent-harness scripts.

ROOT is the eval set (evals/, holds cases.jsonl). OUT is where a run's working
files land: prompts, agent reports, judge inputs, verdicts, and the assembled
runs.jsonl / judge_verdicts.jsonl. OUT is ephemeral and git-ignored; set
FERRIQ_EVAL_OUT to point a run somewhere else (e.g. a CI workspace).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)  # evals/
OUT = os.environ.get("FERRIQ_EVAL_OUT") or os.path.join(HERE, "_out")

CASES = os.path.join(ROOT, "cases.jsonl")
PROMPTS = os.path.join(OUT, "prompts")
WORKSPACES = os.path.join(OUT, "workspaces")
REPORTS = os.path.join(OUT, "reports")
JUDGE_INPUTS = os.path.join(OUT, "judge_inputs")
VERDICTS = os.path.join(OUT, "verdicts")
RUNS = os.path.join(OUT, "runs.jsonl")
JUDGE_VERDICTS = os.path.join(OUT, "judge_verdicts.jsonl")
