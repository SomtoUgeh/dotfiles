# Agents

Agent configuration for Claude Code, Codex, OpenCode, Antigravity, Grok Build, and Cursor.

## Layout

- `shared/`: shared instructions with inline ethos, standalone ethos, hook
  scripts, and MCP server inventory.
- `claude/`: Claude Code settings, MCP, plugins, helper scripts, commands, and
  agents. `CLAUDE.md` symlinks to shared instructions.
- `codex/`: Codex instructions, config, and TOML agents.
- `opencode/`: OpenCode instructions, config, commands, and agents.
- `antigravity/`: Antigravity `GEMINI.md` (symlinked to shared instructions), and `hooks.json` with the `SessionStart` Executor skills index hook and the `PreToolUse` Git guard.
- `executor/`: local shared MCP gateway setup, migration, verification, and recovery.
- `skills/`: shared `SKILL.md` packages exposed at `~/.agents/skills`.

Each tool folder owns real files in that tool's format, except shared
instruction symlinks. Keep shared scripts and server inventory in `shared/`; do
not put tool-specific syntax there.

## Shared MCP gateway

[Executor setup and operations](executor/README.md) documents the opt-in local
MCP gateway for Codex, Claude Code, Grok Build, and Cursor. Run
`uv run --script scripts/setup_executor.py --check` to preview client setup
after installing Executor. The script preserves unrelated settings and writes
private backups. Migration of verified direct Codex connections is a separate
explicit option; fresh machines and the VM keep their existing direct defaults.

Executor owns integration connections and tool policies. Shared skills, hooks,
plugins, and app-specific tools still belong to their existing owners. The
`shared/mcp.json` file is an inventory, not an automatically imported runtime
catalog. `claude/mcp.json` is empty: Exa is supplied by Executor. The duplicate
Context7 plugins and Codex Granola plugin are disabled in favor of the gateway.

## Shared Skills

`agents/skills` is the canonical shared skill source.

[`services/skills-mcp`](../services/skills-mcp/README.md) publishes it at
`https://mcp.julds.com`: an MCP server with the MCP Skills extension, an
Agent Skills Discovery index, and the Executor app `Skills` that serves it to
every Executor client. A push to `main` that changes a skill deploys it.

Cloudflare guidance comes only from this shared library. Do not also install
the Cloudflare skill plugin in individual tools. `agents-sdk` covers agent
building and MCP servers; the `cloudflare` skill's sandbox reference covers
the Sandbox SDK. The Cloudflare MCP connection is configured through Executor on migrated
local setups and directly elsewhere; neither requires the skill plugin.

Keep one default owner for overlapping skills:

- The Build Web Apps `react-best-practices` copy stays disabled. The shared
  library has no React performance skill.
- The standalone Claude frontend-design plugin stays disabled in the tracked
  Claude and Codex settings. The shared library has no general
  frontend-design skill.
- Shared `shadcn` is the shadcn/ui skill, including the DESIGN.md workflow.
  It owns component, registry, preset, and design-system work.
- Shared `build-design` owns screenshot and design-image implementation.
  Product Design's `image-to-code` copy stays disabled; its other workflows
  and tools remain available.
- Figma's native design-to-code skill owns its integration. Shared
  `build-design` covers Figma for tools without that skill.
- The dedicated Stripe plugin owns Stripe guidance; the older Build Web Apps
  copy is disabled. Shared instructions also load the tracked
  [Stripe compatibility reference](skills/research/references/stripe-compatibility.md)
  for version, SDK, and browser/server compatibility corrections. It overrides
  stale bundled examples without changing the installed plugin.

See [skill ownership](skills/RUNTIME_TOOLS.md#skill-ownership) for routing and
explicit user-choice overrides. Keep installed plugin files unmodified so
upgrades retain their tools, templates, and other skills.

The shared library also keeps one entry point for research (`research`),
general motion (`animate`), and UI polish (`emil-design-eng`).
`shaping` owns problem definition. Specialized motion skills keep their
separate jobs.

The installer (`scripts/link_skills.sh`) puts only the skills that stay on
disk, the p3-stack skills and the slash-only skills
(`disable-model-invocation: true`, which run only as `/<name>`), in the paths below. Every other skill loads through
Executor from the app `skills`; the SessionStart hook
`agents/shared/hooks/skills_index.sh` lists the library for Claude Code and
Codex, and `skill-fetch <skill>` puts a whole skill on disk for skills that run
scripts. Skillhub is retired: `scripts/retire_skillhub.sh` removes it. Hooks
run from the repository or from `~/.claude/hooks`, never from one of these
paths.

- `~/.agents/skills` for Codex discovery (and as a shared agent-compatible path)
- `~/.claude/skills` for Claude Code's native skill path
- `~/.config/opencode/skills` for OpenCode's native skill path
- `~/.gemini/config/skills` and `~/.t3/userdata/providers/antigravity/*/config/skills` for Antigravity (plus `~/.gemini/hooks/skills-index.sh` loading the Executor index)
- `~/.grok/AGENTS.md` for Grok's global instructions; Grok reads skills from
  the neutral path (the cloud installer also links its native skill path)

Model versions belong in each tool's configuration. Shared instructions and
skills use the selected model and describe roles and required capabilities.
See [runtime equivalents](skills/RUNTIME_TOOLS.md) for tool-specific mappings.

## Shared specialist prompts

`shared/roles/` owns specialist descriptions and review standards. Each role has
a Markdown source, with `_common.md` supplying the shared scope and evidence
rules. Native files keep their model, tool, and permission settings; the prompt
body and description are generated copies. Grok uses its existing discovery
paths rather than a separate set of review standards.

After editing shared role prompts, run `uv run --script scripts/sync_agent_roles.py`
from the repository root. `--check` reports drift without writing. This command
updates only tracked native role files; it does not change host-local config.
The setup tests verify parity and preservation of native settings. No extra
runtime read of the canonical source is needed because native prompts contain
the generated text.

## Host-local configuration

Codex config stays host-local. `uv run --script scripts/sync_agent_config.py`
(from the repository root) adds missing template defaults while preserving
existing model choices, MCP/plugin settings, comments, and hook trust records.
It refreshes the managed Git/shaping hooks, preserves custom hooks, and removes
the retired plannotator Stop hook. Changed files get private backups and atomic
replacement. `--check` previews changes without writing. Updated hook definitions
may need review through Codex's native trust interface; the script never grants
trust. New sessions pick up shared instruction changes.

The same sync discovers the installed paths for the three overlapping Codex
plugin skills and disables only those copies. Codex's name selector would also
disable same-named skills from other sources, so these overrides use paths.
Rerun the sync after plugin upgrades to cover new versioned cache paths.
Existing explicit per-path choices are preserved. Plugin caches are never
edited, and the plugins' other skills and tools stay enabled.
Stripe compatibility corrections live in the shared repository and remain in
force after plugin updates; there is no cache patch to reapply.

The Git guard uses a pinned shell parser through `uv`; it checks literal commands
and substitutions independently. It also refuses `gh pr merge --admin` and
`alchemy nuke`. Claude Code, Codex, OpenCode and Antigravity run it before each
shell command. Antigravity ignores a failed hook, so its `hooks.json` passes
`--antigravity` and the guard answers with a JSON `deny`. The guard is a
tripwire, not a sandbox for aliases or arbitrary interpreter code. The installer warms its environment before use.
The shaping hook accepts both file edits and multi-file patch payloads.
Claude/Grok keep the command unquoted so `${HOME}` expands to an absolute
path; a wrapping quote makes Grok treat it as relative to `~/.claude/`.

Run `uv run --script tests/test_agent_setup.py` for hook/config regression
tests and shared skill validation; `bun tests/test_agent_hooks.mjs` checks the
OpenCode adapters. Existing unrelated local settings and
`~/.codex/skills` remain outside the shared library's ownership.

OpenCode 2 (`opencode2`) setup includes:

- `~/.config/opencode/AGENTS.md`
- `~/.config/opencode/opencode.jsonc`
- `~/.config/opencode/agents`
- `~/.config/opencode/commands`
- `~/.config/opencode/skills` → shared `agents/skills`
- `~/.config/opencode/plugins` for local hook plugins

Do not replace `~/.codex/skills`; Codex can keep local-only skills there while
also reading the shared `~/.agents/skills` path.
