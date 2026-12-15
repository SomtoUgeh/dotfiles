# ============================================================================
# PATH (portable, applies to ALL shells: login, non-login, interactive, non-interactive)
# ============================================================================
# .zshenv runs for every zsh shell, so PATH set here is also seen by:
#   - SSH commands like `ssh host 'gh ...'`
#   - cron jobs
#   - agent-driven non-interactive invocations
# Each entry is dir-guarded (skipped if the dir doesn't exist) and
# duplicate-guarded (skipped if already in PATH), so this is safe to source
# repeatedly and portable across Mac and Linux.
_add_to_path() {
  local d=$1
  [[ -d "$d" ]] || return
  [[ ":$PATH:" == *":$d:"* ]] && return
  export PATH="$d:$PATH"
}

_add_to_path "$HOME/bin"
_add_to_path "$HOME/.local/bin"   # also covers uv, pipx, and the Claude CLI
_add_to_path "$HOME/.bun/bin"
_add_to_path "$HOME/.grok/bin"
_add_to_path "$HOME/.opencode/bin"
_add_to_path "$HOME/.cargo/bin"
_add_to_path "$HOME/.ascii/bin"   # boat CLI (boat.dev sandboxes)
# fnm's default Node, so non-interactive SSH (e.g. T3 device hosts) finds node/npm.
# Interactive shells still get fnm's per-directory version from .zshrc.
_add_to_path "$HOME/.local/share/fnm/aliases/default/bin"

unset -f _add_to_path

# Rust/Cargo (if installed)
[ -f "$HOME/.cargo/env" ] && . "$HOME/.cargo/env"

# ============================================================================
# 1Password SSH agent
# ============================================================================
# ~/.ssh/config sets IdentityAgent, which covers `ssh` itself — but ssh-add,
# ssh-keygen -Y and other agent-aware tools read SSH_AUTH_SOCK and would
# otherwise talk to Apple's launchd agent and report "no identities".
# Guarded on the socket existing, so the cloud worker (file-based keys, no
# 1Password) and any Linux box are unaffected.
_op_agent="$HOME/Library/Group Containers/2BUA8C4S2C.com.1password/t/agent.sock"
[ -S "$_op_agent" ] && export SSH_AUTH_SOCK="$_op_agent"
unset _op_agent

# ============================================================================
# Agent skills
# ============================================================================
# Skills come from the Executor app `skills` (services/skills-mcp). OpenCode also reads
# ~/.claude/skills, where the Claude app syncs the skills of the Claude
# account. Those are for Claude only, so OpenCode does not load that folder.
export OPENCODE_DISABLE_CLAUDE_CODE_SKILLS=1

# Machine-local secrets; never committed.
[ -f "$HOME/.config/agent-secrets/context7.zsh" ] && . "$HOME/.config/agent-secrets/context7.zsh"

# ASCII BOAT SHELL INTEGRATION START boat
case ":$PATH:" in
  *":/Users/somto/.ascii/bin:"*) ;;
  *) PATH="/Users/somto/.ascii/bin:$PATH" ;;
esac
export PATH
# ASCII BOAT SHELL INTEGRATION END boat

# ============================================================================
# Boat VM cache routing (~/.cache is never snapshotted by Boat)
# ============================================================================
if [ "$(uname -s)" = Linux ] && [ -d /opt/ascii-agent ]; then
  export GRADLE_USER_HOME="${GRADLE_USER_HOME:-$HOME/.cache/gradle}"
  export npm_config_cache="${npm_config_cache:-$HOME/.cache/npm}"
  export npm_config_store_dir="${npm_config_store_dir:-$HOME/.cache/pnpm/store}"
  export PNPM_STORE_DIR="${PNPM_STORE_DIR:-$HOME/.cache/pnpm/store}"
  export BUN_INSTALL_CACHE_DIR="${BUN_INSTALL_CACHE_DIR:-$HOME/.cache/bun}"
  export GOMODCACHE="${GOMODCACHE:-$HOME/.cache/go-mod}"
  export UV_CACHE_DIR="${UV_CACHE_DIR:-$HOME/.cache/uv}"
  export PIP_CACHE_DIR="${PIP_CACHE_DIR:-$HOME/.cache/pip}"
fi

# Machine-only lines (a boat VM's project tools, written by vm-setup from projects/<p>.env).
[ -r "$HOME/.zshenv.local" ] && . "$HOME/.zshenv.local"
