"""Read expected values straight from agent.md, so tests do not copy program output."""

import re
from pathlib import Path

SPEC = Path(__file__).resolve().parents[1] / "agent.md"
ROLE_ORDER = [
    "super_admin", "admin", "hqo", "zonal_operation", "plant_incharge",
    "maintenance_officer", "planning_officer", "viewer",
]  # fmt: skip


def _section(start: str, end: str) -> list[str]:
    lines = SPEC.read_text(encoding="utf-8").splitlines()
    first = next(i for i, line in enumerate(lines) if line.startswith(start))
    last = next(i for i, line in enumerate(lines) if i > first and line.startswith(end))
    return lines[first:last]


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def permission_matrix() -> dict[str, set[str]]:
    """Section 13.5: permission code -> roles that hold it."""
    matrix: dict[str, set[str]] = {}
    for line in _section("### 13.5", "### 13.6"):
        if not re.match(r"^\| `[a-z_.]+` \|", line):
            continue
        cells = _cells(line)
        code = cells[0].strip("`")
        marks = cells[2:10]
        matrix[code] = {role for role, mark in zip(ROLE_ORDER, marks, strict=True) if mark == "yes"}
    return matrix


def menu_matrix() -> dict[str, set[str]]:
    """Section 13.7: menu label -> roles that see it."""
    matrix: dict[str, set[str]] = {}
    for line in _section("### 13.7", "### 13.8"):
        cells = _cells(line)
        if len(cells) == 9 and cells[1] in ("yes", "—"):
            matrix[cells[0]] = {
                role for role, mark in zip(ROLE_ORDER, cells[1:9], strict=True) if mark == "yes"
            }
    return matrix


def setting_keys() -> list[str]:
    """Section 22.1: every setting key."""
    keys = []
    for line in _section("### 22.1", "### 22.2"):
        match = re.match(r"^\| `([a-z_.]+)`", line)
        if match:
            keys.append(match.group(1))
    return keys


def setting_defaults() -> dict[str, str]:
    """Section 22.1: key -> default cell text."""
    rows = {}
    for line in _section("### 22.1", "### 22.2"):
        match = re.match(r"^\| `([a-z_.]+)`", line)
        if match:
            rows[match.group(1)] = _cells(line)[1]
    return rows
