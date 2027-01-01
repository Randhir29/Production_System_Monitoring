"""Helper for migrations that carry whole SQL scripts."""


def split_statements(script: str) -> list[str]:
    """Split on semicolons that end a statement, keeping $$ function bodies together."""
    parts: list[str] = []
    current: list[str] = []
    in_body = False
    for line in script.splitlines():
        current.append(line)
        if line.count("$$") % 2 == 1:
            in_body = not in_body
        if not in_body and line.rstrip().endswith(";"):
            parts.append("\n".join(current).strip())
            current = []
    if "".join(current).strip():
        parts.append("\n".join(current).strip())
    return [p for p in parts if p]
