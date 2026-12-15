#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["tomlkit==0.13.3"]
# ///
"""Seed Codex defaults and refresh managed hooks without overwriting local settings."""

import argparse
from collections.abc import MutableMapping
from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shlex
import tempfile

import tomlkit

REPO = Path(__file__).resolve().parent.parent
# Direct MCP servers agents/codex/config.toml used to seed. Executor 2 provides all of them (through
# T3's gateway), so sync removes an entry that still has exactly this definition. An entry pointing
# somewhere else was set up on purpose and is left alone.
RETIRED_DIRECT = {
    "cloudflare": {"url": "https://mcp.cloudflare.com/mcp"},
    "context7": {"url": "https://mcp.context7.com/mcp"},
    "exa": {"url": "https://mcp.exa.ai/mcp"},
    "granola": {"url": "https://mcp.granola.ai/mcp"},
    "openaiDeveloperDocs": {"url": "https://developers.openai.com/mcp"},
    "paper": {"url": "http://127.0.0.1:29979/mcp"},
    "playwright": {"command": "npx", "args": ["@playwright/mcp@latest"]},
    "posthog": {"url": "https://mcp-eu.posthog.com/mcp"},
    "postman": {"url": "https://mcp.postman.com/mcp"},
}
EXECUTOR_DIRECT_DEFAULTS = tuple(RETIRED_DIRECT)
OVERLAPPING_PLUGIN_SKILLS = {
    "build-web-apps": ("react-best-practices", "stripe-best-practices"),
    "product-design": ("image-to-code",),
}


def retire_direct(current) -> None:
    servers = current.get("mcp_servers")
    if not isinstance(servers, MutableMapping):
        return
    for name, old in RETIRED_DIRECT.items():
        entry = servers.get(name)
        if not isinstance(entry, MutableMapping):
            continue
        if all(entry.get(key) == value for key, value in old.items()) and (
                "url" in old or entry.get("url") is None):
            del servers[name]
    if not servers:
        del current["mcp_servers"]


def seed_defaults(current, defaults) -> None:
    for key, value in defaults.items():
        if key not in current:
            current[key] = deepcopy(value)
        elif isinstance(current[key], MutableMapping) and isinstance(value, MutableMapping):
            seed_defaults(current[key], value)


def seed_skill_choices(current, home: Path) -> None:
    """Disable overlapping plugin copies without disabling same-named owners.

    Codex name selectors affect every matching skill. Path selectors keep the
    dedicated Stripe and shared image skills enabled. Rediscover versioned cache
    paths on each sync; preserve explicit choices already made in Manage Skills.
    """
    cache = home / ".codex/plugins/cache"
    paths = sorted(path for plugin, skills in OVERLAPPING_PLUGIN_SKILLS.items()
                   for skill in skills
                   for path in cache.glob(f"*/{plugin}/*/skills/{skill}/SKILL.md")
                   if path.is_file())
    if not paths:
        return
    overrides = current.setdefault("skills", tomlkit.table()).setdefault("config", tomlkit.aot())
    configured = {str(entry.get("path")) for entry in overrides}
    for path in paths:
        if str(path) not in configured:
            entry = tomlkit.table()
            entry["path"] = str(path)
            entry["enabled"] = False
            overrides.append(entry)


MANAGED_HOOK_FILES = (
    "agents/shared/hooks/git_guard.py",
    "agents/skills/shaping/shaping-ripple.sh",
    "agents/shared/hooks/skills_index.sh",
)


def resolve_hook_command(command: str, repo: Path) -> str:
    """Resolve path placeholders. Quoted forms are replaced first so a leftover
    wrapping quote cannot make Grok treat the path as relative to ~/.claude/.

    The hooks run from the repository. A tool's skill folder such as
    ~/.agents/skills holds only the skills that stay on disk (see
    scripts/link_skills.sh), so a hook must not run from there.
    """
    for relative in MANAGED_HOOK_FILES:
        placeholder = "${DOTFILES_DIR}/" + relative
        path = shlex.quote(str(repo / relative))
        command = command.replace(f'"{placeholder}"', path).replace(placeholder, path)
    return command


def render_hooks(repo: Path) -> dict:
    data = json.loads((repo / "agents/codex/hooks.json").read_text())
    for groups in data["hooks"].values():
        for group in groups:
            for hook in group["hooks"]:
                hook["command"] = resolve_hook_command(hook["command"], repo)
    return data


def keep_transports(current, defaults) -> None:
    """Seed nothing into an MCP server that has another transport than its default.

    A headless host replaces a `url` entry with a stdio wrapper. Codex refuses
    a stdio server that has `url` or another key of an HTTP server, and then
    loads no configuration at all.
    """
    servers = current.get("mcp_servers", {})
    default_servers = defaults.get("mcp_servers", {})
    for name in list(default_servers):
        server, default = servers.get(name), default_servers[name]
        if not isinstance(server, MutableMapping) or not isinstance(default, MutableMapping):
            continue
        if ("command" in server and "url" in default) or ("url" in server and "command" in default):
            del default_servers[name]


def merge_hooks(current: dict, defaults: dict) -> dict:
    merged = deepcopy(current)
    events = merged.setdefault("hooks", {})
    # Skillhub's retired index hook goes with the managed ones.
    managed = ("git_guard.py", "shaping-ripple.sh", "skills_index.sh", "skillhub index")
    for event in list(events):
        kept = []
        for group in events[event]:
            group = deepcopy(group)
            group["hooks"] = [hook for hook in group.get("hooks", [])
                              if not any(name in hook.get("command", "") for name in managed)
                              and not (event == "Stop" and hook.get("command", "").strip('"').endswith("/.local/bin/plannotator"))]
            if group["hooks"]:
                kept.append(group)
        if kept:
            events[event] = kept
        else:
            del events[event]
    for event, groups in defaults["hooks"].items():
        events[event] = deepcopy(groups) + events.get(event, [])
    return merged


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        backup = path.with_name(path.name + ".backup." + stamp)
        with backup.open("xb") as file:
            os.chmod(backup, 0o600)
            file.write(path.read_bytes())
    fd, name = tempfile.mkstemp(prefix=path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def sync(home: Path, repo: Path, check: bool = False) -> list[Path]:
    config = home / ".codex/config.toml"
    hooks = home / ".codex/hooks.json"
    current_text = config.read_text() if config.exists() else ""
    current = tomlkit.parse(current_text)
    defaults = tomlkit.parse((repo / "agents/codex/config.toml").read_text())
    # Every host gets these tools from Executor 2. Never seed them, and remove copies an older
    # sync wrote (they came back on every VM rebuild or restore until 15 Dec 2026).
    for name in EXECUTOR_DIRECT_DEFAULTS:
        defaults.get("mcp_servers", {}).pop(name, None)
    retire_direct(current)
    keep_transports(current, defaults)
    seed_defaults(current, defaults)
    seed_skill_choices(current, home)
    # Only retire the obsolete bundled notifier when its executable is missing.
    notify = current.get("notify")
    if isinstance(notify, list) and notify and "/plugins/cache/openai-bundled/computer-use/" in str(notify[0]):
        executable = str(notify[0]).replace("${HOME}", str(home))
        if not Path(executable).exists():
            del current["notify"]
    current_hooks = json.loads(hooks.read_text()) if hooks.exists() else {}
    outputs = {config: tomlkit.dumps(current), hooks: json.dumps(merge_hooks(current_hooks, render_hooks(repo)), indent=2) + "\n"}
    # Parse both inputs before writing either. Never modify hook trust records.
    changed = []
    for path, content in outputs.items():
        if path.is_symlink() or not path.exists() or path.read_text() != content:
            changed.append(path)
            if not check:
                atomic_write(path, content)
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--home", type=Path, default=Path.home())
    parser.add_argument("--check", action="store_true", help="report changes without writing")
    args = parser.parse_args()
    changed = sync(args.home.resolve(), REPO, args.check)
    for path in changed:
        print(f"{'Would update' if args.check else 'Updated'}: {path}")
    if not changed:
        print("Codex defaults and managed hooks are current")
    if args.check and changed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
