#!/usr/bin/env bash
# Give a project VM Somto's shared agent setup from the dotfiles repo: skills,
# Claude and Codex instructions, settings, output styles, agents, commands and
# hooks. Same links as install.sh on the Mac and the julds runbook
# (docs/boat-t3-workspace.md). Runs as `user`. Idempotent: devvm-setup.sh runs
# it once, and agent-config-sync.timer runs it after each boot and every hour,
# so skills pushed from the Mac reach the VM without a manual step.
set -euo pipefail
# retire_skillhub.sh needs the skillhub command from ~/.bun/bin, which is not in the timer's PATH.
export PATH=$HOME/.bun/bin:$HOME/.local/bin:$PATH
P=$HOME/code/personal
D=$P/dotfiles
A=$D/agents

# Local edits (Claude Code writes settings.json through its link) ride along
# in an autostash. An edit that conflicts with main stays in `git stash` and
# the checkout takes main, so a conflict never leaves markers in a live file.
ff_pull() { # <dir>
  git -C "$1" pull -q --ff-only --autostash || return 1
  if [ -n "$(git -C "$1" diff --name-only --diff-filter=U)" ]; then
    git -C "$1" reset -q --hard
    echo "link-agent-config: local edits in $1 conflict with main; they are in git stash" >&2
  fi
}
clone_or_pull() { # <repo> <dir>
  if [ -d "$2/.git" ]; then
    ff_pull "$2" || echo "link-agent-config: $2 did not fast-forward; left as is" >&2
  else
    mkdir -p "$(dirname "$2")"
    git clone -q "git@github.com:SomtoUgeh/$1.git" "$2"
  fi
}
clone_or_pull dotfiles "$D"
# The p3 skills are relative links into this repo.
clone_or_pull p3-stack "$P/p3-stack"

link() { # <source> <target>: move a real file aside once, then link
  mkdir -p "$(dirname "$2")"
  if [ -L "$2" ] && [ "$(readlink "$2")" = "$1" ]; then return; fi
  if [ -e "$2" ] || [ -L "$2" ]; then mv "$2" "$2.backup.$(date +%Y%m%d_%H%M%S)"; fi
  ln -s "$1" "$2"
}

# Shared skills. Each tool's skill folder holds only the skills that stay on
# disk (the p3-stack and slash-only skills); the others load through Executor, from the app
# `skills` that services/skills-mcp serves. boat's own `boat` and `synced`
# folders stay. Skillhub is retired: the first run removes it from the VM.
if ! bash "$D/scripts/retire_skillhub.sh"; then
  echo "link-agent-config: Skillhub was not fully removed; see the message above" >&2
fi
folders=("$HOME/.agents/skills" "$HOME/.claude/skills")
for tool in "$HOME/.config/opencode" "$HOME/.grok" "$HOME/.cursor"; do
  if [ -d "$tool" ]; then folders+=("$tool/skills"); fi
done
agy_dirs=("$HOME/.gemini/config")
for cfg in "$HOME/.t3/userdata/providers/antigravity"/*/config; do
  [ -d "$cfg" ] || continue
  agy_dirs+=("$cfg")
done
for cfg in "${agy_dirs[@]}"; do
  folders+=("$cfg/skills")
done
skills=$(bash "$D/scripts/link_skills.sh" "$A" "${folders[@]}" | tail -n 1)
skills=${skills#link_skills: }
mkdir -p "$HOME/.local/bin"
ln -sfn "$D/scripts/skill-fetch" "$HOME/.local/bin/skill-fetch"

# Claude Code
link "$A/claude/CLAUDE.md" "$HOME/.claude/CLAUDE.md"
link "$A/shared/ETHOS.md" "$HOME/.claude/ETHOS.md"
link "$A/claude/settings.json" "$HOME/.claude/settings.json"
link "$A/claude/commands" "$HOME/.claude/commands"
link "$A/claude/agents" "$HOME/.claude/agents"
link "$A/claude/output-styles" "$HOME/.claude/output-styles"
link "$A/shared/hooks/git_guard.py" "$HOME/.claude/hooks/git_guard.py"
link "$A/shared/hooks/skills_index.sh" "$HOME/.claude/hooks/skills-index.sh"
link "$A/skills/shaping" "$HOME/.claude/hooks/shaping"
link "$A/claude/statusline.sh" "$HOME/.claude/statusline.sh"
link "$A/claude/file-suggestion.sh" "$HOME/.claude/file-suggestion.sh"

# Codex
link "$A/codex/AGENTS.md" "$HOME/.codex/AGENTS.md"
link "$A/shared/ETHOS.md" "$HOME/.codex/ETHOS.md"
link "$A/codex/agents" "$HOME/.codex/agents"
uv run -q --script "$D/scripts/sync_agent_config.py"

# Antigravity (CLI ~/.gemini/config plus any T3 provider config directories)
link "$A/antigravity/hooks/skills_index.sh" "$HOME/.gemini/hooks/skills-index.sh"
for cfg in "${agy_dirs[@]}"; do
  link "$A/antigravity/GEMINI.md" "$cfg/GEMINI.md"
  link "$A/shared/ETHOS.md" "$cfg/ETHOS.md"
  link "$A/antigravity/hooks.json" "$cfg/hooks.json"
done

# Rules for this kind of machine. Claude also reads ~/.claude/rules/*.md, so
# they live beside the shared CLAUDE.md instead of replacing it.
mkdir -p "$HOME/.claude/rules"
cat >"$HOME/.claude/rules/boat-project-vm.md" <<'R'
# This machine

This is a boat project VM for one project. Several agents share it (8 vCPU, 16 GB).

- Read the repository's `AGENTS.md` before you work, and follow it.
- Run e2e runs, production builds and any check that takes more than about a
  minute through `boat-check -- <command>`. It runs on a throwaway boat machine
  and prints the output, the time and the cost. Run `boat-check --help` for options.
- Never run the full e2e suite on this machine.
- Keep at most 3 worktrees. Remove a worktree when its work is merged or abandoned.
- Boat snapshots `/home/user` every minute and never snapshots `/tmp` or `~/.cache`.
  Put scratch runs, temporary clones, Playwright/Chrome profiles, test APKs and
  verification artifacts in `/tmp` or `~/.cache`, never in `~/.local/share` or `~/`.
- When you call `boat` yourself, always pass the sandbox id. `current` does not
  work in scripts.
- Never quote boat prices from memory. Read `boat limits` or the cost line that
  `boat-check` prints.
R

# vm-setup runs this as its "agents" stage and owns the hourly timer (vm-setup sync).
if [ "${VM_SETUP:-}" = 1 ]; then
  echo "link-agent-config: $skills, dotfiles $(git -C "$D" rev-parse --short HEAD)"
  exit 0
fi
# Run by hand on a VM without vm-setup: keep a copy outside the clone (the timer runs it).
mkdir -p "$HOME/.local/bin"
self=$D/scripts/boat/link-agent-config.sh
if [ -f "$self" ]; then install -m 755 "$self" "$HOME/.local/bin/link-agent-config"; fi
u=$HOME/.config/systemd/user
if [ ! -f "$u/agent-config-sync.timer" ]; then
  export XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
  mkdir -p "$u"
  printf '[Unit]\nDescription=Pull dotfiles and relink the shared agent config\n[Service]\nType=oneshot\nExecStart=%%h/.local/bin/link-agent-config\n' >"$u/agent-config-sync.service"
  printf '[Unit]\nDescription=Sync the shared agent config after boot and every hour\n[Timer]\nOnBootSec=3min\nOnUnitActiveSec=1h\n[Install]\nWantedBy=timers.target\n' >"$u/agent-config-sync.timer"
  systemctl --user daemon-reload
  systemctl --user enable --now agent-config-sync.timer
fi

echo "link-agent-config: $skills, dotfiles $(git -C "$D" rev-parse --short HEAD)"
