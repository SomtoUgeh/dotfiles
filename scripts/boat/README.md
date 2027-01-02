# boat per-project setup

One always-on boat VM per project runs `t3 serve`. Heavy checks go to throwaway
machines started from a per-project saved snapshot through `boat-check`.

| File | Runs on | Does |
| - | - | - |
| `boat-check` | project VM (`/usr/local/bin/boat-check`) | Runs a command on a throwaway machine from `<project>-base` and prints output, time and cost |
| `base-common.sh` + `base-<project>.sh` | a new build machine | Installs the toolchain, clones the repo from a git bundle, installs deps |
| `clean-base.sh` | a throwaway copy of a project VM | Removes the Tailscale node, T3 server, keepalive and sign-ins so the copy can be saved as `<project>-base` |
| `vm-new` | the Mac | One command for a new project VM or a replica: creates the sandbox, runs `vm-setup`, GitHub key, Tailscale, T3 links, Mac ssh config, VM list and Executor bridge. See "New project VM" |
| `vm-setup` | project VM (`~/.local/bin/vm-setup`, linked to this clone) | The one setup every project VM shares: base tools, zsh and prompt, T3, keepalive, git key, dotfiles, agent config, Executor, the Aside CLI (pointed at the Mac, updated daily), repos, boat-check, vm-heal, keep-awake, hourly `vm-setup sync` timer. Safe to re-run. `vm-setup <p> status` shows what is done |
| `projects/<p>.env` (+ `<p>.sh`) | read by `vm-setup` and `vm-new` | The only per-project part: VM name, boat environment, repos and install commands, extra `~/.zshenv.local` lines, and optional `project_setup` (icb: Java, Android SDK, emulators) |
| `link-agent-config.sh` | run by `vm-setup` (agents stage) | Clones dotfiles and p3-stack, links the skills that stay on disk and retires Skillhub, Claude and Codex config like `install.sh`, adds `~/.claude/rules/boat-project-vm.md` |

## Agent config on a project VM

`vm-setup` runs `link-agent-config.sh` in its agents stage, and `vm-setup sync` runs it
again after each boot and every hour, so skills pushed from the Mac reach every VM within an
hour. It keeps boat's own `boat` and `synced` folders in `~/.claude/skills` and adds one link
per shared skill. The same stage writes the Executor bridges and gives T3 its MCP gateway with `executor_v2` and
`executor_v2_local`; T3 hands both to every agent, so no agent config has its own copy
(the sync removes old Claude and Antigravity entries).

The cloud bridge (`~/.local/bin/executor-v2-mcp`) runs Executor's own CLI, `executor mcp`, signed in
with the token file from the boat environment, so a new or restored VM needs no browser sign-in.
The same stage gives T3 one `executor_v2` entry that runs this bridge; T3 hands it to every agent.
A command entry has no sign-in in T3, so it never shows "Needs sign-in". The CLI version is pinned
in `vm-setup` (`EXECUTOR_CLI_VERSION`). When the token expires, replace the file in the boat
environment; `vm-setup <project> status` shows whether Executor still accepts it.

## Skills on a project VM

Each run of `link-agent-config` keeps the tool skill folders (`~/.agents`,
`~/.claude`, and OpenCode, Grok and Cursor where they exist) to the skills that
stay on disk: the p3-stack skills and the slash-only skills
(`disable-model-invocation: true`), through `scripts/link_skills.sh`. Every other
skill loads through Executor, from the app `skills` that
[services/skills-mcp](../../services/skills-mcp/README.md) serves at
`mcp.julds.com`. `skill-fetch <skill>` (in `~/.local/bin`) puts a whole skill on
disk when it runs scripts. The SessionStart hook `~/.claude/hooks/skills-index.sh`
lists the library for Claude Code; Codex gets the same hook from
`sync_agent_config.py`.

Skillhub is retired. The first run on a VM runs `scripts/retire_skillhub.sh`:
`skillhub uninstall --yes`, then it removes `skillhub-sync.timer`, the
`skillhub` command, `~/.skillhub` and the `~/code/personal/skillhub` checkout
(a checkout with work that is not pushed stays). Later runs find nothing to do.
## Rebuild a base

1. On julds: `git bundle create /tmp/<p>.bundle --remotes=origin --tags` in the repo, copy it to the Mac.
2. `boat new --type default --environment <p> --name <p>-base-build --ttl 7200`, `boat scp` the bundle to `/home/user/`.
3. `cat base-common.sh base-<p>.sh | boat ssh <id> -- bash -s`, run the project's checks once.
4. `boat snapshot <id> <p>-base` (same name replaces it), then `boat delete <id> --yes`.

Never save a live project VM straight to `<project>-base`. The snapshot keeps the VM's
Tailscale node key, T3 service and keepalive, so every boat-check machine joins the tailnet
as that VM and runs a second T3 server: T3 times out and the VM looks offline (erivault,
12 Nov 2026). Build bases on a fresh machine as above, or start a throwaway copy, run
`clean-base.sh <project>` on it, then snapshot that copy. Never run `tailscale logout` on a
copy: the node key is shared with the live VM. boat-check also stops Tailscale and T3 on a
check machine and prints a warning when a base still carries them.

Keep repo `.boatignore` patterns anchored (`/apps/*/dist/`, not `dist/`). An
unanchored `dist/` also matches package folders inside `node_modules`, and the
saved snapshot then has broken packages.

`vm-setup` writes `~/.boatignore` on every project VM and the hourly `sync` keeps it current.
It leaves out every repo's `node_modules` (`/code/**/node_modules/`), the pnpm store
(`/.local/share/pnpm/store/`) and worktree build output. boat merges every save at each wake,
so fewer tracked files means a faster wake. After a wake, run the repo's install again.
julds is not set up by `vm-setup`: it has its own hand-written `~/.boatignore` with the same rules.

The hourly `sync` also removes Docker volumes that have no name and no container (left by
throwaway containers such as a test Postgres). boat cannot save a VM whose volumes hold millions
of files: on erivault, 8 Dec 2026, 71 of them made every save fail for two hours. To keep a
volume, give it a name (`docker run -v mydata:/var/lib/postgresql ...`) or keep its container.

Secrets stay in the boat environment (`boat env set-file`), never in a snapshot.
Add a secret file only after the base is saved. A VM that sleeps must get each secret
file from its own environment: at resume boat deletes a secret file that the environment
does not grant, also a copy put on the disk by hand (julds lost its Executor tokens this way
on 26 Nov 2026).

## boat-check

- Config: `/etc/boat-check.env`. Key: `~/.config/boat-check/key`, a `ci`-preset
  key scoped to the project's environment (`boat api-key create <p>-ci --preset ci --ttl 90d --env <environment id>`).
- The CLI reads `BOAT_API_KEY`, so the VM's own boat login stays untouched.
- When boat refuses the start (`rate_limited`, `no_ready_machine`), the command runs locally.
- boat serves `/home/user` of a check machine from a temporary disk (`ascii-lazyfs`) and swaps in the
  real one some minutes after the start. When that happens during `pnpm install`, pnpm fails with
  `os error 18` or `os error 2` on a package file. Only then the install runs again on the same machine,
  from the folder on the new disk, at most 3 tries. Each retry prints `install hit a transient boat disk
  fault`: count these lines to see how often it happens. Do not write a retry loop around `boat-check`.
- Tests: `./tests/test_boat_check.sh` (offline).
- `vm-setup sync` does not install a changed `boat-check`. Run `vm-setup <p> check` on each VM.

## New project VM (or a replica)

From the Mac, in the dotfiles clone:

```sh
scripts/boat/vm-new icb                 # a new VM for a project that has projects/icb.env
scripts/boat/vm-new icb --name icb2     # a replica: same project and secrets, its own name
scripts/boat/vm-new icb --dry-run       # print the plan only
scripts/boat/vm-new icb --resume bx_... # carry on after a stop (every step is safe to repeat)
```

It runs every step of the old checklist. You only: open the Tailscale sign-in link it prints
(or set `TS_AUTHKEY`), add the VM in the T3 desktop app (Settings > Environments, select it on
the map, Add), sign Claude in on the VM (`claude auth login --claudeai`), and do the follow-ups it
lists at the end (julds wake list and key, the Executor "Boat VMs" app, telling Dev). It also signs the
Aside CLI in: confirm the VM in Aside > Settings > Account > Devices with the code it prints.

### A new project

1. `projects/<p>.env`: copy another one. Repos are `"<path under ~>|<git url>|<install command>"`.
   Anything special (toolchains, emulators) goes in `projects/<p>.sh` as `project_setup`.
2. The boat environment holds the project's secret files, so a replica needs no copying:
   `boat env new <p>`, then `boat env set <p> --agents-credentials false --github false --secrets true --boat-credentials true`,
   and add the shared secret files (`.config/op/service-account-token`, `.config/executor-v2/{cloud,mac}.token`)
   and the project's `.env` files with `boat env set-file`. `boat env new` and `boat env list` print every
   environment with its secrets: never paste their output anywhere.
3. `scripts/boat/vm-new <p>`.

### Existing VMs

`vm-setup <p>` on the VM brings it in line with the current setup and only restarts T3 when its
unit changed. `vm-setup <p> status` lists anything still missing.

## Sleep when idle, wake on demand

boat stops a project VM, and julds once `keep-awake-setup` has run there (90 minutes; see
[docs/boat-t3-workspace.md](../../docs/boat-t3-workspace.md), "Idle auto-stop and waking"): its auto-stop is a deadline, 30 minutes after the last resume or
the last `boat extend` (`TTL_MIN` in `/etc/boat-idle.env`; 60 until 25 Nov 2026, lowered because every
VM was then a `large` at twice the base rate, about $0.07 an hour while it is up; since 7 Dec 2026 only icb,
erivault and julds are `large`, see "Cost and sizes" in the runbook). boat has no idle timer, and only a prompt to boat's own agent moves the
deadline, so a T3 run does not. `boat-keep-awake` moves the deadline while the VM is in use, and a
quiet VM stops at the deadline.

Until 24 Nov 2026 `boat-idle-stop` kept its own 45-minute idle clock and ran `boat stop self`. It
stopped altschool 45 minutes after a resume: a phone or desktop with T3 open did not count as use. It
also needed its own state and resume detection. Now the script only says "busy", and when it breaks
the VM stops `TTL_MIN` minutes after its resume, where before it ran on with nobody to stop it.

| File | Runs on | Does |
| - | - | - |
| `keep-awake-setup` | project VM (vm-setup's idle stage) and julds (by hand) | `keep-awake-setup <sandbox id> [minutes]` installs `boat-keep-awake`, its timer, `vm-stay`, `/etc/boat-idle.env` and T3's polkit rule. A new config gets 30 minutes; given minutes replace `TTL_MIN`. julds: `keep-awake-setup bx_qgcecah7 90` |
| `boat-keep-awake` | project VM and julds (`/usr/local/sbin`, `boat-keep-awake.timer` every 5 min) | While the VM is busy, runs `boat extend self` to put the deadline `TTL_MIN` minutes from now (30 on every project VM, 90 on julds; the script falls back to 60 when the line is missing). Busy: a hold, the first check after a resume on a new machine, a T3 run that works and started in the last 12 hours, a T3 scheduled task due within `TTL_MIN` minutes, a phone or desktop that connected to T3 in the last 10 minutes, a pts terminal used in the last 30 min, user CPU over 40%. Gives a VM with auto-stop off a deadline. Config `/etc/boat-idle.env` (`ENABLED=0` for always on: the check then turns boat's auto-stop off). When the VM's own boat login gets 401, the calls use the boat-check key (`~/.config/boat-check/key`), and the log says so once (icb, 7 Dec 2026: the deadline never moved and boat stopped the busy VM). Log: `journalctl -t boat-keep-awake`; last busy time and reason in `/var/lib/boat-idle` |
| `vm-stay` | project VM and julds (`/usr/local/bin`) | `vm-stay 8` keeps it awake 8 hours; `vm-stay 0` clears it. A deadline set by hand with `boat extend` is replaced at the next busy check, so use this |
| `vm-heal` | project VM (`~/.local/bin`) | Puts the VM back together after a resume: see "Repair after resume" below |

The script reads T3's database: runs that work, the next scheduled task with a time (so boat cannot
stop the VM just before T3 starts it), and the last time a phone or desktop connected. A run
older than 12 hours does not count, so a stuck row cannot keep the VM awake forever. A client that stays
connected with no run does not count either: T3 records only the moment it connects, and the Mac app
stays connected to every VM that is up. To read for longer than half an hour with no run, use `vm-stay`.

T3 also tells logind when agents work: a sleep inhibitor named "T3 Code". T3 is a user service with no
login session, so logind refused it ("Failed to inhibit: Access denied", hundreds of times a day in
T3's log) until `vm-setup` added `/etc/polkit-1/rules.d/50-t3code-keep-awake.rules`. The script does
not read the inhibitor: it has no 12-hour limit.

After a stop boat keeps the machine for 10 minutes with every process frozen, so a resume in that time
gets the same machine and memory back. In those 10 minutes the VM can still show as connected on
Tailscale and accept an ssh connection, and T3 and every command hang: that is a stopped VM, not a
broken one. A later resume gets another machine. boat has it up some minutes before the resume, so
the uptime does not show a resume; the kernel boot id does, and `boat-keep-awake` reads that.

On a cold resume Boat mounts temporary storage (`ascii-lazyfs`) at `/home/user` while it restores
the disk. This can take longer than five minutes. The T3 launcher checks home and existing SQLite
files every two seconds, including separate mounts for the database and its write-ahead log. It
waits if a mount check fails or still shows temporary storage. Starting early can leave the database
on the retired mount. Boat can also leave the temporary mount under the real disk, so the checks ask
`stat -f` for the file system in use and not `findmnt`, which lists both. If startup stalls, check
`journalctl -t t3-service-launcher` and Boat's restore status. A running launcher does not by itself
mean T3 is ready.

Waking: the Mac's `com.julds.autowake` (`~/.local/bin/julds-autowake`, not in this repo) resumes the
VMs in `~/.config/boat-vms` that stopped in the last 24 hours (`RECENT_H`) at the start of a session:
T3 Code comes to the front after 60+ minutes away, and wake sweeps run only in its first 5 minutes
(26 Nov 2026; before, T3 in front woke a VM again within a minute of its idle stop, 73 wakes a day).
A VM that sleeps during a session stays asleep until `vm up`, wake.julds.com or `vms.wake`. It also wakes any VM stopped 10+ days so boat's 14-day disk retention never runs out. Until 25 Nov
2026 it resumed every stopped VM, 54 to 118 resumes a day, each at least an hour of machine time for
a project nobody had open. A VM that stopped longer ago wakes by name: `vm up <name>` on the Mac, or
`https://wake.julds.com/?vm=<name>` on the phone (the page wakes nothing else by itself; since 28 Nov 2026 every VM is on T3 Connect, so the
page shows whether T3 answers on each VM and the phone needs no Tailscale). `vm` on the Mac shows and wakes them.

The script reads the VM states from `boat list --all`, so the Mac's boat CLI must be signed in to the
account that owns the VMs (GitHub, SomtoUgeh). From 23 to 25 Nov 2026 a Google sign-in had it in an
empty account: the list was empty, no VM was woken and nothing was logged. The hourly check now logs
and shows "VM wake is off" when boat answers without our VMs. First check for "T3 cannot reach a VM":
`boat list --all` on the Mac shows the six VMs. Agents use the Executor
app `boat-vms` (`vms.list`, `vms.status`, `vms.wake`, julds included; `vms.wake` on julds waits until
its T3 answers through T3 Connect) with a key limited to `sandbox.read` and `sandbox.resume` on the
VMs (a key made before 26 Nov 2026 covers only the project VMs: julds then shows `no access`); julds has `vm-wake` with its own such key. boat sends
error/degraded/recovered events to Dev's Coworkers webhook.

A new project VM also needs: this Mac's key in its `~/.ssh/authorized_keys` and a Host entry
(templates/ssh-config.template, used by Zed), its line in `~/.config/boat-vms`, its id in the `boat-vms` Executor app
and in julds's `vm-wake`, and new wake keys that include it (boat keys cannot gain sandboxes).

## Repair after resume (vm-heal)

What happened on 18 Nov 2026: on a resume boat boots the machine from its base image and only then
restores the saved disk, lazily (`ascii-agents-server ... [restore] STEP 1: ... lazyfs staging` in
the journal, after systemd has already started). systemd never sees our units, so `tailscaled`,
`<p>-keepalive.timer`, `boat-idle-stop.timer` and `agent-config-sync.timer` stay down: coworkers was
running for four hours with T3 up but unreachable and no idle-stop. On erivault the restore went
further wrong: `/etc`, `/usr` and `/var` came back as the base image (Tailscale uninstalled, node key
gone, our timers and scripts gone, `/var/log/dpkg.log` starting 31 Jul) while `/home/user` was intact.
Separately, resuming five VMs at once got investor-os `Resume failed: Failed to restore snapshot:
Please reduce your request rate`, and a later stop was refused because the final snapshot failed.

`vm-heal` lives in `/home` (the part that always survives) and fixes this:

- Keeps `~/.local/share/vm-heal/system.tgz` (our units, scripts, `/etc/boat-idle.env`,
  `/etc/boat-check.env`, the apt sources for Tailscale and 1Password, the memory-protection drop-ins)
  and a copy of `/var/lib/tailscale/tailscaled.state`, refreshed every 6 h while all is healthy.
- Each run: restores missing files, reinstalls Tailscale or the 1Password CLI if gone, restores the
  node key if missing, starts `tailscaled`, reloads systemd and starts our timers, resets the
  hostname, starts `t3code` and `vm-setup-sync.timer`, re-adds `tailscale serve` for T3.
- Only the real VM takes the identity back: it compares the IPv6 boat reports for its sandbox id with
  the machine's own (a fork or check copy has another). `clean-base.sh` deletes the copies. When the
  VM's own boat login has expired, it asks with the boat-check key (`~/.config/boat-check/key`); if
  both fail, `tailscaled` stays stopped and the log says so once an hour (icb, 7 Dec 2026).
- Triggers: `~/.config/autostart/vm-heal.desktop` (boat restarts the desktop session after the
  restore), `/etc/cron.d/vm-heal` every minute (cron rescans, systemd does not), and the Mac:
  `vm up` heals a VM that is running but silent after 45 s, and `julds-autowake` after 60 s.
- `vm-heal --status` shows what it checks; log `~/.local/state/vm-heal.log`.

What happened on 19 to 21 Nov 2026 (found 21 Nov): later restores also lost files under `/home`.
coworkers, erivault and investor-os came back without `~/.gitconfig`, the per-VM GitHub key, the
`gh` login, T3's unit and `~/.t3/runtime/service-state.json`, the npm tools in `~/.local/lib`, half of
`~/.local/share/vm-heal`, and every repo's `.git/HEAD` and `config` (plus hundreds of tracked files).
Outside `/home`: `/etc/group` and `/etc/gshadow` (erivault, so apt failed), `ubuntu.sources`
(coworkers, so Tailscale could not be reinstalled), and zsh (investor-os, so sshd refused every
login). T3 had been down on coworkers and erivault since about 19 Nov.

How it was fixed: files were copied back from each VM's last good boat snapshot with
`GET https://boat.dev/api/v1/snapshots/<id>/files?path=<abs path>` (a folder comes back as a .tar;
`boat snapshots <sandbox> --all --json` lists them, and a big drop in `fileCount` marks the bad
restore). Damaged repos got fresh history from GitHub, were put on the branch their surviving files
matched exactly, and the missing tracked files were checked out; the old folder is kept as
`.git.broken-20261121`.

vm-heal now also:
- keeps `/etc/group` and `/etc/gshadow` copies and puts them back if missing;
- reinstalls the login shell if it is missing;
- keeps the first SSH host keys (`sshhost.tgz`) and puts them back after a fresh boot, so the Mac
  does not refuse the VM with "Host key verification failed";
- keeps `home.tgz` (git config, GitHub key, `gh`, user units, Executor tokens, T3 launcher, runtime
  state and identity files) and restores it if `~/.gitconfig`, the T3 unit, the T3 environment id or
  T3's runtime state is missing;
- adds `ubuntu.sources` to `system.tgz`;
- mirrors `~/.local/share/vm-heal` to `/var/lib/vm-heal-mirror` (root only) and fills gaps from it;
- logs repos that lost `.git/HEAD` (rebuilding needs GitHub, so it only reports).

Mac side (not in this repo, backups `*.bak-20261118` next to them): `vm up all` resumes one VM every
4 s, retries once when boat marks the resume as error and gives up after 3 minutes; new `vm heal
<name|all>` and `vm snapshot <name|all>` (saved snapshot `<name>-weekly`, replaced each week).
`julds-autowake` spaces resumes 4 s apart and runs `vm snapshot all` once a week.

## Mac side (scripts/mac)

The Mac automation lives in `scripts/mac` and is linked into place by `scripts/mac/install.sh`:
`vm`, `julds-autowake` (LaunchAgent every 20 s), `julds-executor-bridge` (one LaunchAgent per VM),
`julds-up`/`julds-down`/`julds-tunnel`, `boat-ssh-proxy`, the Executor helpers and `t3-events`.
`~/.config/boat-vms` links to `scripts/mac/boat-vms`, the one list of live VMs; every script reads
sandbox ids from it, so a rebuilt VM needs one line changed. Edit these in git, never in `~/.local/bin`:
install.sh moves hand-edited copies and `*.bak` files to `~/.local/share/mac-bin-archive/<date>/`.

To stop T3 on a VM on purpose (for example `t3 doctor --fix`), first `touch ~/.local/state/t3-hold`:
keepalive and vm-heal leave T3 stopped for 30 minutes after that.
