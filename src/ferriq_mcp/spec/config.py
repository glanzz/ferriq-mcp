"""Which circuits in a repository must have a spec.

Read from `[tool.ferriq-spec]` in pyproject.toml, or from a top-level table
in ferriq-spec.toml, found by walking up from the starting folder:

    [tool.ferriq-spec]
    governed = ["circuits/release/**/*.qasm"]   # these need a spec
    exclude = ["circuits/release/scratch/**"]

With no config, no circuit is governed: `ferriq-spec check` runs whatever
specs it finds and reports none missing.
"""

from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    try:
        import tomli as tomllib
    except ImportError:  # the `spec` extra installs it on Python 3.10
        tomllib = None


class ConfigError(ValueError):
    pass


@dataclass
class Config:
    root: Path
    governed: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    source: Path | None = None


def _list(table: dict, key: str, source: Path) -> list[str]:
    value = table.get(key, [])
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise ConfigError(f"{source}: '{key}' should be a list of glob patterns.")
    return value


def find_config(start: Path) -> Config:
    start = start.resolve()
    if start.is_file():
        start = start.parent
    for folder in (start, *start.parents):
        toml = folder / "ferriq-spec.toml"
        if toml.is_file():
            return _from(toml, _load(toml))
        py = folder / "pyproject.toml"
        if py.is_file():
            table = _load(py).get("tool", {}).get("ferriq-spec")
            if table is not None:
                return _from(py, table)
        if (folder / ".git").exists():
            return Config(root=folder)
    return Config(root=start)


def _load(path: Path) -> dict:
    if tomllib is None:  # pragma: no cover
        raise ConfigError(f"Reading {path} on Python 3.10 needs tomli: pip install 'ferriq-mcp[spec]'.")
    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from None


def _from(source: Path, table: dict) -> Config:
    unknown = set(table) - {"governed", "exclude"}
    if unknown:
        raise ConfigError(f"{source}: unknown key {', '.join(sorted(unknown))}. Keys: governed, exclude.")
    return Config(
        root=source.parent,
        governed=_list(table, "governed", source),
        exclude=_list(table, "exclude", source),
        source=source,
    )


SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "build", "dist", "__pycache__", ".tox", ".nox"}


def glob_regex(pattern: str) -> re.Pattern:
    """A regex for a glob over '/'-separated relative paths: '**' spans folders, '*' and '?' don't."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("".join(out) + r"\Z")


def files_under(root: Path):
    """Every file under root, skipping hidden folders and build or environment folders."""
    for folder, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
        for name in sorted(files):
            yield Path(folder) / name


def governed_circuits(cfg: Config) -> list[Path]:
    if not cfg.governed:
        return []
    include = [glob_regex(p) for p in cfg.governed]
    exclude = [glob_regex(p) for p in cfg.exclude]
    found = []
    for path in files_under(cfg.root):
        rel = path.relative_to(cfg.root).as_posix()
        if any(r.match(rel) for r in include) and not any(r.match(rel) for r in exclude):
            found.append(path.resolve())
    return found
