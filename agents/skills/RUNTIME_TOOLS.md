# Runtime Tool Equivalents

Shared skills describe capabilities. Use the active session's tool schemas and
permissions to select the implementation; the names below are examples, not a
promise that a particular version exposes them. A missing example tool is not
a reason to stop work when the fallback can complete it.

| Capability | Claude Code | Codex | OpenCode | Fallback |
| --- | --- | --- | --- | --- |
| Ask a necessary question | `AskUserQuestion` | `request_user_input_async`, or `request_user_input` in its supported mode | `question` | Ask concisely in chat; continue independent work |
| Track progress | `TodoWrite` | `update_plan` when exposed | `todowrite` / `todoread` | Maintain a short in-context checklist; no unsolicited file |
| Launch a worker (Antigravity uses `invoke_subagent`) | `Agent` | `spawn_agent` / collaboration tools | `subagent` | See [Threads, subagents, and workflows](#threads-subagents-and-workflows). Work locally; disclose when independence could not be provided |
| Read a skill | `Skill` or `/skill-name` | `$skill-name` or skill loader | `skill` | Read the discovered `SKILL.md` and resolve references from its real directory |
| Read official web docs | `WebFetch` / search tools | Docs MCP / web tools | `webfetch` / search tools | Use an available read-only HTTP client; report inaccessible sources |
| Interact with a browser | Available browser tool/CLI | Native browser or installed browser tool | Available browser tool/CLI | See [Browser verification](#browser-verification); otherwise report the specific unverified interaction |
| Generate an image | Available image tool | Native image-generation tool | Available image tool | Provide a clearly labelled prompt/specification; do not claim an image was generated |

## Applying the mapping

- The user's named tool takes precedence. Check the installed CLI's help or
  tool schema before using version-specific arguments. Never install a CLI or
  dependency merely to satisfy an informational request.
- Respect question limits and mode restrictions. Split optional choices or use
  free text when needed. A tool's presence does not mean its current mode allows
  it. Authorization comes from the user/session, not from a skill's questionnaire.
- Check callable agent roles before choosing one. A role name in a skill is a
  responsibility, not permission to invent `subagent_type` or model parameters.
  Give independent workers explicit scope and ownership; respect dependency
  order and concurrency limits. Work locally when delegation is unavailable.
- Progress tools need not support custom IDs, metadata, or dependency graphs.
  Keep that reasoning in context and use only fields their schemas accept.
- `$ARGUMENTS` in an imported example means the user's actual invocation text;
  it is not an environment variable to pass literally into a shell.
- Choose one owner for each overlapping capability. Follow explicit
  user/project choice, otherwise use the owners below. Complementary skills
  can work together; do not load duplicate copies or combine competing styles.
- Runtime permissions and model configuration belong in each app's config.
  Shared role guidance lives in `agents/shared/AGENTS.md`. Verify an actual
  distinct model before promising a cross-model review.

## Threads, subagents, and workflows

User instructions, skills the user invokes (such as `p3-mode`), and repository
orchestration charters (such as `CHARTER.md`) override these defaults.

| Scope | Tools | When to use | When not to use | Context and isolation |
| --- | --- | --- | --- | --- |
| Standalone top-level thread | T3 Code `t3_thread_launch` or `create_threads` | Independent work with its own history, branch/worktree, PR lifecycle, release/deploy, standalone ops/audit, or cross-machine handoff | Short helper lookups or in-thread adversarial reviews | Visible sidebar history. `workspaceStrategy` creates an isolated branch/worktree. Keeps orchestrator roots free of nested subagents. |
| Subagent inside a work thread | Claude Code `Agent`, Codex `spawn_agent`, OpenCode `subagent`, Antigravity `invoke_subagent`, T3 Code `delegate_task` | Bounded research, independent cross-model adversarial reviews (`isolation: "shared"`, zero parent history), log/trace parsing, parallel slices owned by that thread | Top-level feature/PR ownership, deploys, or root-nested review/ops subagents on an orchestrator | Results return to the owning work thread. Async `delegate_task` wakes the parent when done. |
| Workflow in current thread | Claude Code `Workflow`, Antigravity `run_workflow` | Only when the user or a skill or charter they invoked requests a workflow | Ordinary coding or a single delegated task | Stages exchange outputs within this thread. |

- **Standalone top-level threads.** Launch independent units of work via
  `t3_thread_launch` in the active topic group with `notifyOnCompletion: true`
  and a self-contained brief. Never pass `delegatedFrom` on `t3_thread_launch`.
  The server stores it when the launcher has a link origin, which the ICB
  orchestrator has. A stored value hides the thread from the sidebar, search,
  and `t3_thread_list`, and settles it at once. It does not skip the group join
  on a local launch; only the forwarded remote path skips grouping. Omitting
  it keeps the thread visible and lets T3 group it in the caller's sidebar
  group. Set `workspaceStrategy` for branch and worktree selection; never
  create thread worktrees in the shell. Allow one writer per worktree. Use
  `create_threads` only for a batch sharing one checkout. Keep orchestrator
  roots free of nested review or ops `delegate_task` subagents, and refer to
  launched threads by their verbatim `link`.
- **Subagents inside a work thread.** Use inside the thread that owns the
  work. Use the native tool when the child uses your provider, a model it
  offers, and no settings beyond yours. Use T3 `delegate_task` (`mode: "async"`)
  for another provider's model, custom `target.options`, background execution,
  or extra slots. For adversarial code review, run `delegate_task` with
  `isolation: "shared"` on the owning thread's worktree (zero parent history),
  keep one lead reviewer, and do dependent work sequentially.
- **Workflows.** Keep the workflow in this thread. If a workflow would help
  but nobody asked, say so and use subagents. Never use a workflow for a
  single delegated task.

### T3 Code runtime mechanics

- **Cross-model review integrity.** A work thread spawns its own cross-model
  reviewer via `delegate_task` (`mode: "async"`, `isolation: "shared"`) and
  returns both child `taskId` and `childThreadId` (or remote environment and
  thread) plus the verbatim verdict. An orchestrator verifies the verdict
  directly with `t3_thread_read` on the child thread rather than trusting a
  self-report. If a runtime omits `delegate_task`, fall back to a separate
  top-level review thread via `t3_thread_launch` (`existing_worktree`).
- **OpenCode bridge.** OpenCode sessions access `t3-code` MCP dynamically
  inside `execute` by calling `search({ query: "delegate_task" })` and then
  invoking `tools["t3-code-<hash>"].delegate_task` (or sibling T3 tools).
- **Async `delegate_task` wakeup and multi-turn follow-up.** After spawning
  async `delegate_task` children, end the turn instead of polling; T3 holds the
  parent thread in `status: "waiting"` (`settled: false`,
  `pendingBackgroundTasks` populated) and wakes it on completion. Sending
  `t3_thread_send` to a finished `app_owned` `delegate_task` child thread
  allocates a new durable `delegatedTaskId` with `completionWake: "always"`
  that survives restarts and wakes the parent on errors and pending questions.
- **Standalone `t3_thread_launch` supervision.** `notifyOnCompletion: true`
  requires a `message` on launch. It covers run 1 plus the delegate and
  background follow-up runs it starts, not later `t3_thread_send` turns. It
  ends after 24 hours with no notice. It lives in memory and is dropped on
  caller archive or server restart. Follow-up `t3_thread_send` runs have no
  completion watcher.
  `t3_thread_wait` caps at 45 seconds and returns `next` only for a
  `delegate_task` child of the caller. Pair mandatory worker `t3_thread_send`
  (`mode: "auto"`) exit reports with short orchestrator turns (no lingering
  background shells or Antigravity native `schedule(...)` timers, which keep
  the T3 run active and queue all inbound messages) and a bound T3
  `schedule_task` reconciler (`sendMode: "queue"`, calling `t3_thread_list` and
  `t3_queue(action: "list")` first, and `t3_thread_read` only on changed,
  terminal, missing, or pending-input threads). A tick is skipped while the
  earlier tick is queued or held, so a tick is not proof of liveness after a
  restart. `t3_thread_list` omits threads that carry `delegatedFrom`, so the
  reconciler keeps its own thread IDs in the trail store and reads by ID.
- **Queueing cautions.** `t3_thread_send` `mode: "auto"` starts a new run at
  once on an idle target, even with a held queue, ahead of the held messages.
  An `auto` steer becomes `queue_after_active` when the target run reached its
  stop, is preparing or starting, has no running provider turn such as a run in
  waiting, has a held queued run or pending approval or question, hits the
  5-minute queue-age or same-sender guard, or the provider cannot steer but
  supports queued messages. A queued run carries `queueHeld: true` when the
  latest run failed with an error class other than `validation_error` on the
  same provider as the queued run, when worktree
  setup failed or the provider instance is disabled, when a replaced provider
  session still runs background work, on a thread stop, or on server startup or
  shutdown (every queued run, except buffered provider notifications). A new
  message that queues behind an active run while a held run exists is held too.
  A completed run with no completed interrupt request releases held runs from
  agents, the server, and scheduled tasks, but not held runs from a person. A
  person's web or mobile message releases all held runs. The server commands
  `queue.resume` and `queued-run.start` release held runs. A retry of the latest
  run also clears held queue entries. The MCP `t3_queue` tool has no resume; it
  supports `list`, `read`, `edit`, `cancel`, `reorder`, and `promote_to_steer`.
- **Auto-settle and PR watch behavior.** Omitting `delegatedFrom` on
  `t3_thread_launch` keeps the thread visible and `notifyOnCompletion: true`
  active. A stored `delegatedFrom` settles the thread at once.
  `untouchedAutomated` is search-ranking metadata only, not an auto-settle rule.
  Standalone `t3_thread_launch` threads without `delegatedFrom` do not
  auto-settle immediately on idle; immediate auto-settle applies only to
  `isDelegatedAppThread` (`subagent` or `delegatedFrom != null`) and
  `latestRunQuiet` scheduled runs. PR-linked threads settle on merge or close
  (`sidebarAutoSettleOnMerge`), idle threads follow `sidebarAutoSettleAfterDays`,
  `watch_pull_request` survives pushes, and `t3_thread_send` clears any
  settlement override.

## Browser verification

The user's named browser tool wins. Otherwise pick by environment:

- **Production and staging:** Aside (`aside-browser` skill) first. It
  drives the user's browser on the default Aside host with its saved
  logins and sessions. Use one saved login per origin; if none or
  several match, ask. Never try saved logins one after another.
- **Dev** (`*.localhost`, local ports, dev previews): `agent-browser`.
  Aside runs on the user's MacBook and cannot reach this VM.
- **Fallback:** use `agent-browser` when the Aside host is offline, no
  single saved login matches, or a check needs video, network, console,
  or trace capture. Aside has none of those; its screenshots are
  viewport-only. Record which check fell back and why.

Project QA skills (for example a repository's `verify-*` skills) give the
origins, accounts, and evidence rules.

## Executor routing

Call built-in harness controls exposed over MCP directly, without probing
`executor_v2` or `executor_v2_local` or printing a fallback disclaimer. These
include T3 Code's `t3-code` thread, delegation, workflow, device, `preview_*`,
`html_preview`, `html_render`, pull-request, schedule, and `request_secret` tools.

On the Mac, use `executor_v2` (Executor 2 in the cloud) for internet services and
`executor_v2_local` for tools that need the Mac: Paper, Playwright, 1Password,
Aside, Agentation, shadcn and Canva. Desktop computer use is not in Executor:
use the `agent-desktop` CLI through the `agent-desktop` skill. On hosts that still have Executor 1 (the
julds VM), the equivalents are `executor_cloud` and `executor`. Explicit user
tool choices take precedence. Discover the live catalog rather than assuming a
service exists on both gateways.

### Calling tools

1. Find the selected gateway's callable `skills`, `execute`, and `resume` tools
   in the active harness. Their prefixes differ between agents; do not invent
   names. Call that gateway's `skills({ name: "execute" })` before writing code.
   This is an MCP tool call, not a request to load a filesystem skill named
   `executor`, `executor_cloud`, `executor_v2` or `executor_v2_local`.
2. Inside its `execute`, use `tools.search({ query, namespace, limit })`, then
   `tools.describe.tool({ path })`. Read the current input/output schemas and
   use the returned full path for the intended account/connection. Use
   `tools.executor.coreTools.connections.list({})` when account selection is
   unclear; do not assume every service uses the same owner or connection name.
3. Call the discovered tool through `tools[path](input)`. Check the execution
   status and the tool's `{ ok, data }` / `{ ok: false, error }` envelope;
   upstream MCP results can also contain `isError`. Return only needed fields,
   keeping credentials and large payloads out of logs. Follow the gateway's
   current execute skill for files, images, pagination, and other result types.
4. If execution pauses, follow its returned interaction and resume instructions
   under existing user authorization. Complete user-only approvals in the
   indicated UI. Never bypass an agent denial or gateway approval by switching
   transports, changing policies, or invoking the upstream service directly.

Authentication, agent permissions, Executor policies, and upstream service
permissions are separate layers. Identify which layer failed. Cloud sign-in is
per device; upstream credentials stay in Executor. Never copy OAuth caches or
put service tokens into skills. For local failures, check the service and any
required open app/project. After a repair or migration, verify a harmless real
read through the intended gateway; discovery or a healthy badge alone is not
proof. Do not recreate direct MCP duplicates to work around an unresolved error.

### Existing plugin skills

Keep domain workflows and use an equivalent discovered Executor operation when
its capability and permissions match. A skill's native tool name is not proof
that the tool is available or that a REST endpoint is equivalent. Figma REST
`figma_api`, for example, does not replace native Figma MCP design editing.
Native app/browser tools and unsupported capabilities retain their own tools.
Leave installed plugin caches unchanged; report an unavailable capability when
there is no verified equivalent.

See the [Executor setup guide](../executor/README.md) for configuration and
migration, and the [Cloudflare guide](../executor/cloud.md) for device auth,
service ownership, verification evidence, and recovery. Resolve these references
from the real dotfiles directory when reading through a symlink. These guides
record setup evidence, not continuous health guarantees.

## Skill ownership

| Job | Default owner | Overlapping copy |
| --- | --- | --- |
| shadcn/ui components, registries, presets, and DESIGN.md systems | Shared `shadcn` | Vercel plugin `shadcn` |
| Screenshot / image implementation | Shared `build-design` | Product Design `image-to-code` |
| Figma implementation | Native Figma `figma-design-to-code` when available; shared `build-design` otherwise | Shared skill is only a fallback |
| Stripe integration | Dedicated Stripe `stripe-best-practices` when available; current official Stripe docs otherwise | Build Web Apps `stripe-best-practices` |
| Delegation and integration | p3-stack `p3-mode` delegation rules; `swarm` for parallel workers | Provider-specific delegation workflows |
| Problem shaping | Shared `shaping` | Duplicate brainstorming methods |
| General motion decisions | Shared `animate` | Duplicate general animation guidance |
| UI polish | Shared `emil-design-eng` | Duplicate UI-polish checklists |
| Source-backed research and implementation documentation | Shared `research`; implementation checks are a reference | Separate docs-first research workflow |
| Codebase security audits, pen tests, and vulnerability research | Shared `security-audit`; diff review stays with `code-review` and its `security-sentinel` lane | Built-in Claude `security-review` |

These are ownership choices, not a request to install missing plugins. Resolve
an overlapping recommendation from another workflow to its owner here. Keep
plugin-specific tools, templates, and explicitly requested workflows available.
An explicitly requested installed copy can be re-enabled through the harness's
native controls when needed; disabled copies are not automatically callable.
Check API and dependency versions against the actual project and current
official docs; a version labelled "latest" in a bundled skill can be stale.
For Stripe, load the [shared compatibility reference](research/references/stripe-compatibility.md)
alongside the dedicated plugin. Its corrections are the maintained source for
version and SDK assumptions; leave the plugin's installed files unmodified.

CSS animation, Motion for React, motion accessibility, and motion performance
remain separate implementation and verification specialisms. Planning,
deepening, plan review, and execution also remain distinct stages. Load only
the specialism or stage the task needs.

The Cloudflare and OpenAI `agents-sdk` skills cover different SDKs and remain
separate. Shared authoring guidance also remains distinct from a runtime's
packaging or tool-schema requirements.

## Discovery

The installer exposes the canonical library through `~/.agents/skills` and the
tools' native paths. Codex supports the neutral path.

Sources: [Codex skills](https://learn.chatgpt.com/docs/build-skills).
