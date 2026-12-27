#!/usr/bin/env bash
# Runs scripts/boat/boat-check against a stand-in for boat that runs the remote script here, in a
# home folder of its own. Checks when the install gets another try after boat's disk swap, and that
# the exit code, the pushed files and the local fallback stay as they are.
# BOAT_CHECK_SCRIPT=<path> tests another copy of the script.
set -euo pipefail
# A git hook sets these, and the git commands below would then change that repository.
unset "${!GIT_@}"
root=$(cd "$(dirname "$0")/.." && pwd -P)
script=${BOAT_CHECK_SCRIPT:-$root/scripts/boat/boat-check}
fixture=$(mktemp -d)
fixture=$(cd "$fixture" && pwd -P)
trap 'rm -rf "$fixture"' EXIT
bin=$fixture/bin; mkdir -p "$bin"
export FIXTURE=$fixture PATH="$bin:$PATH"
failed=0
fail() { echo "FAIL $case_name: $1" >&2; sed 's/^/    /' "$fixture/out" >&2; failed=1; }

# The remote script can stop Tailscale and T3 on its machine. Here it must reach neither.
for name in sudo systemctl; do printf '#!/bin/sh\nexit 1\n' >"$bin/$name"; done
# Copies the pushed folder to the home of the "machine", then runs the remote script there.
cat >"$bin/boat" <<'S'
#!/usr/bin/env bash
[ "$1" = run ] || exit 1
[ ! -e "$FIXTURE/refused" ] || { echo "error: rate_limited" >&2; exit 1; }
while [ "$1" != -- ]; do [ "$1" != --push ] || push=$2; shift; done
export HOME=$FIXTURE/home
cp -R "$push" "$HOME/"
cd "$HOME"
remote=${!#}
exec bash -c "${remote//\/tmp\/boat-check-install.log/$FIXTURE/install.log}"
S
# Fails with $FIXTURE/message.<try>, and works when there is no such file. The first try of a case with
# a "swap" file also does what boat does: the path gets another folder, and the old one is retired.
cat >"$bin/fake-install" <<'S'
#!/usr/bin/env bash
echo "$PWD" >>"$FIXTURE/tries"
try=$(wc -l <"$FIXTURE/tries" | tr -d ' ')
if [ -e "$FIXTURE/swap" ]; then
  rm "$FIXTURE/swap"
  mv "$HOME/code/app" "$FIXTURE/retired"
  cp -R "$FIXTURE/retired" "$HOME/code/app"
fi
echo "log of try $try"
if [ -e "$FIXTURE/message.$try" ]; then cat "$FIXTURE/message.$try"; exit 7; fi
mkdir -p "$(pwd -P)/node_modules" && echo ok >"$(pwd -P)/node_modules/installed"
S
chmod +x "$bin"/*

mkdir "$fixture/pushed"
git -C "$fixture/pushed" init -q
git -C "$fixture/pushed" -c user.name=t -c user.email=t@t -c commit.gpgsign=false commit -q --allow-empty -m t
echo new >"$fixture/pushed/file"
echo key >"$fixture/key"
printf 'BOAT_CHECK_%s\n' PROJECT=app SNAPSHOT=app-base ENVIRONMENT=app REPO_PATH=code/app \
  'INSTALL="${TEST_INSTALL:-fake-install --frozen-lockfile}"' >"$fixture/config"

# A new machine. Its snapshot has a file that is not in the pushed tree.
start() {
  case_name=$1
  rm -rf "$fixture/home" "$fixture/retired" "$fixture"/message.* "$fixture/tries" "$fixture/swap" "$fixture/refused"
  mkdir -p "$fixture/home/code/app"
  echo old >"$fixture/home/code/app/stale"
}
check() {
  rc=0
  (cd "$fixture/pushed" && BOAT_CHECK_CONFIG=$fixture/config BOAT_CHECK_KEY_FILE=$fixture/key bash "$script" -- "$@") \
    >"$fixture/out" 2>&1 || rc=$?
}
expect() { # exit code, tries, retry lines
  local tries=0 retries
  [ ! -e "$fixture/tries" ] || tries=$(wc -l <"$fixture/tries" | tr -d ' ')
  retries=$(grep -c 'transient boat disk fault' "$fixture/out" || true)
  [ "$rc" = "$1" ] || fail "exit code $rc, expected $1"
  [ "$tries" = "$2" ] || fail "$tries tries of the install, expected $2"
  [ "$retries" = "$3" ] || fail "$retries retry lines, expected $3"
}
has() { grep -qF -- "$1" "$fixture/out" || fail "no \"$1\" in the output"; }
hasnt() { ! grep -qF -- "$1" "$fixture/out" || fail "\"$1\" is in the output"; }

# Real messages, with the line breaks of pnpm.
cross_device='Error:   × installing dependencies
  ╰─▶ failed to place imported file "/home/user/code/personal/icb/node_modules/
      .pnpm/tinyexec@1.3.1/node_modules/tinyexec_pacquet-
      stage_21098_3243/package.json_pacquet-stage_21098_3250" at "/home/user/code/
      personal/icb/node_modules/.pnpm/tinyexec@1.3.1/node_modules/tinyexec_pacquet-stage_21098_3243/package.json":
      Invalid cross-device link (os error 18)'
# Broken inside the words, inside "node_modules/" and inside "(os error 18)".
cross_device_broken='  ╰─▶ failed to place
      imported file "/home/user/code/personal/icb/node_mod
      ules/.pnpm/a@1.0.0/package.json_pacquet-stage_1_2" at "/home/user/code/personal/icb/node_mod
      ules/.pnpm/a@1.0.0/package.json": Invalid cross-
      device link (os error
      18)'
missing_file='  ╰─▶ failed to import "/home/user/.local/share/pnpm/store/v11/files/
      e8/2ed16712b635ab1ee6aeb78d92f5e18813cada8d440dfe1d9d42df4cd271b6cfb0f31
      f99eae2c9dd5b16ceaa3c8906cb25a359bdfd9ec6a7dc95dc1f865adf" to "/home/
      user/code/personal/icb/node_modules/.pnpm/next@16.5.0/node_modules/next/package.json":
      No such file or directory (os
      error 2)'

start "no fault"
check bash -c 'cat file node_modules/installed && test ! -e stale && exit 5'
expect 5 1 0
has 'command exit 5'

for message in cross_device cross_device_broken missing_file; do
  start "fault, then success ($message)"
  echo "${!message}" >"$fixture/message.1"
  check true
  expect 0 2 1
  has "($([ "$message" = missing_file ] && echo 'os error 2' || echo 'os error 18')); trying again (try 2 of 3)"
done

start "the retry uses the new disk, not the retired one"
echo "$cross_device" >"$fixture/message.1"; touch "$fixture/swap"
check bash -c 'cat node_modules/installed file && test ! -e stale'
expect 0 2 1
[ ! -e "$fixture/retired/node_modules" ] || fail "the retry installed on the retired disk"

start "fault on every try"
for try in 1 2 3 4; do echo "$cross_device" >"$fixture/message.$try"; done
check echo the-check-ran
expect 1 3 2
has 'log of try 3'; has 'Invalid cross-device link (os error 18)'; hasnt 'the-check-ran'

start "fault, then a real error"
echo "$cross_device" >"$fixture/message.1"; echo 'ERR_PNPM_FETCH_404  GET https://registry.npmjs.org/nope' >"$fixture/message.2"
check echo the-check-ran
expect 1 2 1
has ERR_PNPM_FETCH_404; hasnt 'the-check-ran'

# Real errors. Some name the same error numbers, words or paths as the fault.
real_errors=(
  'ERR_PNPM_OUTDATED_LOCKFILE  Cannot install with "frozen-lockfile" because pnpm-lock.yaml is not up to date'
  'ERR_PNPM_FETCH_404  GET https://registry.npmjs.org/nope: Not Found - 404'
  'Error: could not read "/home/user/code/personal/icb/pnpm-workspace.yaml": No such file or directory (os error 2)'
  '  ╰─▶ failed to import "/home/user/.local/share/pnpm/store/v11/files/e8/2e" to "/home/user/icb/node_modules/a/package.json": No space left on device (os error 28)'
  'postinstall: failed to import "/home/user/icb/node_modules/no-such-plugin" to "/home/user/icb/dist/index.js": No such file or directory (os error 2)'
  "node_modules/a postinstall: Error: ENOENT: no such file or directory, open '/home/user/icb/node_modules/a/x.js'"
  'error: lockfile had changes, but lockfile is frozen'
)
for message in "${real_errors[@]}"; do
  start "real error: ${message:0:60}"
  echo "$message" >"$fixture/message.1"
  check echo the-check-ran
  expect 1 1 0
  has 'log of try 1'; has "$message"; hasnt 'the-check-ran'
done

start "an install command of several parts"
export TEST_INSTALL='true && fake-install || exit 1'
check true
expect 0 1 0
start "an install command that exits, after a fault"
echo "$cross_device" >"$fixture/message.1"
check true
expect 0 2 1
start "an install command that exits, after a real error"
echo ERR_PNPM_FETCH_404 >"$fixture/message.1"
check echo the-check-ran
expect 1 1 0
has ERR_PNPM_FETCH_404; hasnt 'the-check-ran'
unset TEST_INSTALL

start "boat refuses the start"
touch "$fixture/refused"
check bash -c 'echo ran-here; exit 3'
expect 3 0 0
has ran-here
BOAT_CHECK_NO_FALLBACK=1 check echo ran-here
expect 1 0 0
hasnt ran-here

[ "$failed" = 0 ] || exit 1
echo "ok"
