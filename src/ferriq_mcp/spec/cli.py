"""The ferriq-spec command.

    ferriq-spec validate ghz.qasm --spec ghz.spec.json
    ferriq-spec validate ghz.qasm --facts '[{"kind": "never", "bitstrings": ["01"]}]'
    ferriq-spec check                      # every spec in the repository
    ferriq-spec check circuits --report spec-report.json

`validate` and `check` exit with 0 when every spec passes, 1 when any
spec fails, errors or is incomplete, or a governed circuit has no
spec, and 2 when the command itself is used wrongly. Neither command
writes or changes a spec.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .. import __version__
from .config import ConfigError, files_under, find_config, governed_circuits
from .coverage import ESTABLISHED, PARTIAL, PROPERTIES
from .specfile import SUFFIX, SpecError, load_spec, run_spec
from .validate import ERROR, PASS, error_report, validate

LEVEL_MARK = {ESTABLISHED: "yes", PARTIAL: "partly", "NOT_ESTABLISHED": "no"}


def _facts_arg(value: str):
    text = Path(value[1:]).read_text(encoding="utf-8") if value.startswith("@") else value
    data = json.loads(text)
    if isinstance(data, dict) and "facts" in data:
        data = data["facts"]
    return data


def print_report(report: dict, out=None, name: str | None = None) -> None:
    out = out or sys.stdout
    title = f"{report['status']}  {name}" if name else report["status"]
    print(title, file=out)
    print(f"  {report['summary']}", file=out)
    for c in report.get("checks", []):
        line = f"  [{c['status']:<7}] {c['id']} ({c['kind']})"
        if not c["required"]:
            line += " optional"
        if c.get("method"):
            line += f": {c['method']}"
        if c.get("message"):
            line += f": {c['message']}"
        print(line, file=out)
    cov = report.get("coverage")
    if cov:
        print("  coverage: " + ", ".join(f"{p} {LEVEL_MARK[cov[p]['level']]}" for p in PROPERTIES), file=out)
    for note in report.get("notes", []):
        print(f"  note: {note}", file=out)


def cmd_validate(args) -> int:
    if not args.circuit and not args.spec:
        print("ferriq-spec validate: give a circuit, a --spec, or both.", file=sys.stderr)
        return 2
    if args.spec:
        try:
            spec = load_spec(args.spec)
        except SpecError as e:
            report = error_report(str(e), 0.0)
        else:
            if args.facts:
                spec.facts = _facts_arg(args.facts)
            report = run_spec(spec, circuit_override=args.circuit)
    else:
        if not args.facts:
            print("ferriq-spec validate: give --spec or --facts.", file=sys.stderr)
            return 2
        circuit = Path(args.circuit).read_text(encoding="utf-8")
        reference = Path(args.reference).read_text(encoding="utf-8") if args.reference else None
        report = validate(circuit, _facts_arg(args.facts), reference=reference)
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print_report(report, name=args.circuit or args.spec)
    return 0 if report["status"] == PASS else 1


def find_specs(paths: list[Path]) -> list[Path]:
    found: set[Path] = set()
    for p in paths:
        if p.is_file():
            if p.name.endswith(SUFFIX):
                found.add(p.resolve())
            continue
        found |= {f.resolve() for f in files_under(p) if f.name.endswith(SUFFIX)}
    return sorted(found)


def run_check(paths: list[Path]) -> dict:
    """Run every spec under `paths` and find governed circuits with none."""
    cfg = find_config(paths[0])
    specs = find_specs(paths)
    results, covered = [], set()
    for path in specs:
        try:
            spec = load_spec(path)
        except SpecError as e:
            report = error_report(f"Invalid spec: {e}", 0.0)
            report["spec_file"] = str(path)
        else:
            covered.add(spec.circuit_path)
            report = run_spec(spec)
        results.append(report)
    roots = [p.resolve() for p in paths]
    missing = [
        str(c)
        for c in governed_circuits(cfg)
        if c not in covered and any(c == r or r in c.parents for r in roots)
    ]
    ok = all(r["status"] == PASS for r in results) and not missing
    by_status: dict[str, int] = {}
    for r in results:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    return {
        "status": PASS if ok else ("ERROR" if any(r["status"] == ERROR for r in results) else "FAIL"),
        "specs": len(results),
        "by_status": by_status,
        "missing_specs": missing,
        "config": str(cfg.source) if cfg.source else None,
        "results": results,
    }


def _rel(path: str, root: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(root))
    except ValueError:
        return path


def cmd_check(args) -> int:
    paths = [Path(p) for p in (args.paths or ["."])]
    for p in paths:
        if not p.exists():
            print(f"ferriq-spec check: {p} does not exist.", file=sys.stderr)
            return 2
    try:
        summary = run_check(paths)
    except ConfigError as e:
        print(f"ferriq-spec check: {e}", file=sys.stderr)
        return 2
    if args.report:
        Path(args.report).write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        root = Path.cwd().resolve()
        for r in summary["results"]:
            if r["status"] == PASS and not args.verbose:
                cov = r.get("coverage") or {}
                est = [p for p in PROPERTIES if cov.get(p, {}).get("level") == ESTABLISHED]
                name = _rel(r["spec_file"], root)
                print(f"PASS     {name}  (establishes: {', '.join(est) or 'nothing'})")
            else:
                print_report(r, name=_rel(r["spec_file"], root))
        for m in summary["missing_specs"]:
            print(f"MISSING  {_rel(m, root)}  (governed circuit with no spec)")
        counts = ", ".join(f"{n} {s}" for s, n in sorted(summary["by_status"].items())) or "no specs"
        missing = len(summary["missing_specs"])
        print(f"\nferriq-spec check: {counts}" + (f", {missing} missing" if missing else "") + ".")
    return 0 if summary["status"] == PASS else 1


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ferriq-spec", description="Specs for quantum circuits.")
    parser.add_argument("--version", action="version", version=f"ferriq-spec (ferriq-mcp {__version__})")
    sub = parser.add_subparsers(dest="command", required=True)

    v = sub.add_parser("validate", help="check one circuit against a spec or a list of facts")
    v.add_argument("circuit", nargs="?", help="OpenQASM 2.0 file (default: the spec's circuit)")
    v.add_argument("--spec", help="a .spec.json spec file")
    v.add_argument("--facts", help="facts as JSON, or @file.json (replaces the spec's facts)")
    v.add_argument("--reference", help="reference circuit for equivalent_to facts without a circuit")
    v.add_argument("--json", action="store_true", help="print the full JSON report")
    v.set_defaults(func=cmd_validate)

    c = sub.add_parser("check", help="re-run every spec and find governed circuits without one")
    c.add_argument("paths", nargs="*", help="folders or spec files (default: .)")
    c.add_argument("--report", help="also write the JSON report to this file")
    c.add_argument("--json", action="store_true", help="print the JSON report")
    c.add_argument("-v", "--verbose", action="store_true", help="show every check, not just failures")
    c.set_defaults(func=cmd_check)

    args = parser.parse_args(argv)
    sys.exit(args.func(args))
