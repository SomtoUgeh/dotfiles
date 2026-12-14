#!/usr/bin/env python3
"""Remove a url-based [mcp_servers.executor_v2] table from ~/.codex/config.toml.

T3 hands Codex its own stdio executor_v2. If Codex's own config also has executor_v2 with a url,
every Codex turn fails: "url is not supported for stdio in mcp_servers.executor_v2".
Several tools (setup scripts, `codex mcp add`, the agent server) can write that table, so this runs
from vm-setup and from a systemd path unit that fires whenever the file changes. It does nothing
when the file is already clean, so the path unit settles after one pass.
"""
import os
import re
import sys
import tempfile
from pathlib import Path

TABLE = re.compile(r"^\[mcp_servers\.executor_v2\][ \t]*\n(?:[A-Za-z_][^\n]*\n)*", re.M)


def strip(text: str) -> str:
    def drop(match: re.Match) -> str:
        body = match.group(0)
        # Keep a command (stdio) entry; only remove one that has a url.
        return "" if re.search(r"^\s*url\s*=", body, re.M) and not re.search(r"^\s*command\s*=", body, re.M) else body

    cleaned = TABLE.sub(drop, text)
    return re.sub(r"\n{3,}", "\n\n", cleaned) if cleaned != text else text


def main() -> int:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / ".codex/config.toml"
    if not path.is_file():
        return 0
    text = path.read_text()
    cleaned = strip(text)
    if cleaned == text:
        return 0
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as tmp:
        tmp.write(cleaned)
    os.chmod(tmp.name, path.stat().st_mode & 0o777)
    os.replace(tmp.name, path)
    print(f"Removed the executor_v2 url entry from {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
