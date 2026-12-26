#!/usr/bin/env bash
# Runs scripts/link_skills.sh and scripts/retire_skillhub.sh against a
# temporary home. skillhub and trash are stubs: no network, no real Trash.
set -euo pipefail
root=$(cd "$(dirname "$0")/.." && pwd -P)
fixture=$(mktemp -d)
trap 'rm -rf "$fixture"' EXIT
export HOME=$fixture/home
unset SKILLHUB_HOME
A=$fixture/dotfiles/agents
mkdir -p "$HOME" "$A/skills/alpha" "$fixture/p3-stack/skills/p3one" "$fixture/p3-stack/skills/p3two" "$fixture/elsewhere/own"
ln -s ../../../p3-stack/skills/p3one "$A/skills/p3one"
ln -s ../../../p3-stack/skills/p3two "$A/skills/p3two"
# A slash-only skill stays on disk; the same line outside the front matter does not count.
mkdir -p "$A/skills/cmd" "$A/skills/notcmd"
printf '%s\n' --- 'name: cmd' 'disable-model-invocation: true' --- body >"$A/skills/cmd/SKILL.md"
printf '%s\n' --- 'name: notcmd' --- 'disable-model-invocation: true' >"$A/skills/notcmd/SKILL.md"

link() { bash "$root/scripts/link_skills.sh" "$A" "$@"; }
is_link_to() { [ -L "$1" ] && [ "$(readlink "$1")" = "$2" ]; }
listing() { for x in "$1"/*; do echo "$x $(readlink "$x" || true)"; done; }
t=$HOME/.claude/skills

# A new folder gets only the p3-stack and slash-only skills.
link "$t" | grep -q 'has 3 skills on disk'
is_link_to "$t/p3one" "$A/skills/p3one"
is_link_to "$t/p3two" "$A/skills/p3two"
is_link_to "$t/cmd" "$A/skills/cmd"
[ ! -e "$t/alpha" ] && [ ! -e "$t/notcmd" ]

# The old link of the whole folder becomes a real folder.
rm -r "$t"
ln -s "$A/skills" "$t"
link "$t" >/dev/null
[ -d "$t" ] && [ ! -L "$t" ]
is_link_to "$t/p3one" "$A/skills/p3one"

# Links to shared skills that are not on disk go, and so do broken links.
# Real folders and links to other places stay.
ln -s "$A/skills/alpha" "$t/alpha"
ln -s "$fixture/gone" "$t/broken"
mkdir "$t/aside-browser"
ln -s "$fixture/elsewhere/own" "$t/own"
link "$t" >/dev/null
[ ! -L "$t/alpha" ] && [ ! -L "$t/broken" ]
[ -d "$t/aside-browser" ] && [ ! -L "$t/aside-browser" ]
is_link_to "$t/own" "$fixture/elsewhere/own"

# A second run changes nothing.
before=$(listing "$t")
link "$t" >/dev/null
[ "$before" = "$(listing "$t")" ]

# A relative agents folder still makes absolute links.
rm "$t/p3one"
(cd "$fixture/dotfiles" && bash "$root/scripts/link_skills.sh" agents "$t" >/dev/null)
is_link_to "$t/p3one" "$A/skills/p3one"
[ -e "$t/p3one" ]

# A folder that links to another place is left as it is.
ln -s "$fixture/elsewhere" "$HOME/other"
link "$HOME/other" 2>&1 | grep -q 'left as it is'
is_link_to "$HOME/other" "$fixture/elsewhere"

neutral=$HOME/.agents/skills
codex=$HOME/.codex/skills
opencode=$HOME/.config/opencode/skills
gemini=$HOME/.gemini/config/skills
t3=$HOME/.t3/userdata/providers/antigravity
targets=("$t" "$gemini" "$t3/one/config/skills" "$t3/two/config/skills")
mkdir -p "$neutral"/{local,empty,own,aside-browser} "$t/boat" "$codex/boat" "$opencode/boat"
touch "$neutral"/{local,own,aside-browser}/SKILL.md "$A/skills/alpha/SKILL.md"
ln -s "$A/skills/alpha" "$neutral/alias"
touch "$fixture/elsewhere/own/SKILL.md"
ln -s "$fixture/elsewhere/own" "$neutral/external"
ln -s "$neutral/external" "$t/external"
ln -s ../../.agents/skills/local "$t/local"
printf '%s\n' --- 'name: sandbox' --- >"$t/boat/SKILL.md"
cp "$t/boat/SKILL.md" "$codex/boat/"
cp "$t/boat/SKILL.md" "$opencode/boat/"
sync_skills() { link "$neutral" "$t" "$opencode" "${targets[@]:1}" >/dev/null; }
sync_skills
[ ! -L "$neutral/boat" ]
grep -qx 'name: sandbox' "$neutral/boat/SKILL.md"
for folder in "${targets[@]}"; do
  [ "$folder/local" -ef "$neutral/local" ]
  is_link_to "$folder/boat" "$neutral/boat"
  is_link_to "$folder/cmd" "$A/skills/cmd"
  for name in empty alias alpha notcmd; do
    [ ! -e "$folder/$name" ]
    [ ! -L "$folder/$name" ]
  done
done
for folder in "$codex" "$opencode"; do
  [ ! -e "$folder/boat" ]
  [ ! -L "$folder/boat" ]
  [ ! -L "$folder/local" ]
done
is_link_to "$t/own" "$fixture/elsewhere/own"
[ ! -L "$t/aside-browser" ]
is_link_to "$t/external" "$neutral/external"
is_link_to "$t/local" ../../.agents/skills/local
link "$t" | grep -q 'has 5 skills on disk'
before=$(listing "$t")
sync_skills
[ "$before" = "$(listing "$t")" ]

rm "$neutral/local/SKILL.md"
rm -r "$neutral/own"
sync_skills
for folder in "${targets[@]}"; do [ ! -L "$folder/local" ]; done
[ ! -L "$gemini/own" ]
is_link_to "$t/own" "$fixture/elsewhere/own"

mkdir "$codex/boat" "$opencode/boat"
echo edited >"$codex/boat/SKILL.md"
cp "$neutral/boat/SKILL.md" "$opencode/boat/"
touch "$opencode/boat/.notes"
sync_skills 2>"$fixture/conflicts"
grep -qx edited "$codex/boat/SKILL.md"
[ -f "$opencode/boat/.notes" ]
grep -qx 'name: sandbox' "$neutral/boat/SKILL.md"

# Retiring Skillhub: the uninstall runs, the state folder and a pushed
# checkout go, and a checkout with work that is not pushed stays.
stubs=$fixture/stubs
mkdir -p "$stubs" "$HOME/.skillhub" "$HOME/.bun/bin"
echo '{}' >"$HOME/.skillhub/managed.json"
printf '%s\n' '#!/bin/sh' 'echo "$*" >>"$HOME/skillhub.calls"' >"$stubs/skillhub"
printf '%s\n' '#!/bin/sh' 'rm -rf "$1"' >"$stubs/trash"
chmod +x "$stubs/skillhub" "$stubs/trash"
ln -s "$stubs/skillhub" "$HOME/.bun/bin/skillhub"
g() { git -c user.name=t -c user.email=t@t -c commit.gpgsign=false "$@"; }
git init -q --bare "$fixture/remote.git"
g clone -q "$fixture/remote.git" "$HOME/code/personal/skillhub" 2>/dev/null
g -C "$HOME/code/personal/skillhub" commit -q --allow-empty -m one
g -C "$HOME/code/personal/skillhub" push -q origin HEAD 2>/dev/null
g clone -q "$fixture/remote.git" "$HOME/.t3/projects/skillset" 2>/dev/null
g -C "$HOME/.t3/projects/skillset" commit -q --allow-empty -m unpushed

retire() { PATH="$stubs:$PATH" bash "$root/scripts/retire_skillhub.sh"; }
retire >"$fixture/out" 2>"$fixture/err"
[ "$(cat "$HOME/skillhub.calls")" = "uninstall --yes" ]
[ ! -e "$HOME/.skillhub" ] && [ ! -L "$HOME/.bun/bin/skillhub" ]
[ ! -e "$HOME/code/personal/skillhub" ]
[ -d "$HOME/.t3/projects/skillset/.git" ]
grep -q 'skillset has work that is not pushed; left in place' "$fixture/err"

# A second run is quiet and calls nothing.
rm "$HOME/skillhub.calls"
g -C "$HOME/.t3/projects/skillset" push -q origin HEAD 2>/dev/null
retire >"$fixture/out" 2>"$fixture/err"
[ ! -e "$HOME/skillhub.calls" ]
[ ! -e "$HOME/.t3/projects/skillset" ]
retire >"$fixture/out" 2>"$fixture/err"
[ ! -s "$fixture/out" ] && [ ! -s "$fixture/err" ]

# A stash, a second worktree or a git error keeps the checkout.
kept() {
  retire >"$fixture/out" 2>"$fixture/err"
  [ -d "$1/.git" ] && grep -q "$1 has work that is not pushed" "$fixture/err"
}
repo=$HOME/code/personal/skillhub
g clone -q "$fixture/remote.git" "$repo" 2>/dev/null
echo draft >"$repo/notes"
g -C "$repo" stash -q -u
kept "$repo"
g -C "$repo" stash drop -q
g -C "$repo" worktree add -q "$fixture/wt" 2>/dev/null
kept "$repo"
g -C "$repo" worktree remove "$fixture/wt"
g -C "$repo" checkout -q --detach
g -C "$repo" commit -q --allow-empty -m detached
kept "$repo"
g -C "$repo" checkout -q -
echo broken >"$repo/.git/index"
kept "$repo"

# State that records changes stays when the skillhub command is missing.
mkdir -p "$HOME/.skillhub" && echo '{}' >"$HOME/.skillhub/managed.json"
mv "$stubs/skillhub" "$fixture/skillhub.off"
! retire 2>"$fixture/err"
[ -f "$HOME/.skillhub/managed.json" ] && grep -q 'skillhub command is missing' "$fixture/err"
echo "test_link_skills: ok"
