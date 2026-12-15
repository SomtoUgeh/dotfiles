#!/usr/bin/env bash
# Mac automation for the boat VMs, kept in git so nothing is edited by hand in ~/.local/bin.
#   - links scripts/mac/bin/* into ~/.local/bin and scripts/mac/boat-vms to ~/.config/boat-vms
#   - moves replaced files and old *.bak / *.old copies to ~/.local/share/mac-bin-archive/<date>/ (nothing is deleted)
#   - keeps one boat CLI: ~/.local/bin/boat links to ~/.ascii/bin/boat, which every script uses
#   - drops LaunchAgents for VMs that are no longer in boat-vms
# Safe to run again.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd); BIN=$HOME/.local/bin; ARCH=$HOME/.local/share/mac-bin-archive/$(date +%Y%m%d)
mkdir -p "$BIN" "$HOME/.config"
archive() { mkdir -p "$ARCH"; mv "$1" "$ARCH/"; echo "archived $(basename "$1")"; }
for f in "$HERE"/bin/*; do
  t=$BIN/$(basename "$f")
  [ -L "$t" ] && [ "$(readlink "$t")" = "$f" ] && continue
  [ -e "$t" ] && ! [ -L "$t" ] && archive "$t"
  ln -sfn "$f" "$t"; echo "linked $(basename "$f")"
done
for f in "$BIN"/*.bak* "$BIN"/*.old; do [ -e "$f" ] && archive "$f"; done
c=$HOME/.config/boat-vms
if ! { [ -L "$c" ] && [ "$(readlink "$c")" = "$HERE/boat-vms" ]; }; then
  [ -e "$c" ] && archive "$c"; ln -sfn "$HERE/boat-vms" "$c"; echo "linked boat-vms"
fi
for f in "$HOME"/.config/boat-vms.bak*; do [ -e "$f" ] && archive "$f"; done
# One boat CLI: ~/.ascii/bin/boat (where boat's installer puts it, and what every script uses). A second copy in
# ~/.local/bin drifted to another version (1.0.151 against 1.0.145, 15 Dec 2026). Run `boat update` by hand to update it.
# Never copy a new binary over it in place: macOS kills a signed binary rewritten in place (SIGKILL).
A=$HOME/.ascii/bin/boat
if [ -e "$BIN/boat" ] && ! { [ -L "$BIN/boat" ] && [ "$(readlink "$BIN/boat")" = "$A" ]; }; then
  archive "$BIN/boat"; ln -sfn "$A" "$BIN/boat"; echo "boat: ~/.local/bin/boat now links to $A"
fi
# Executor bridges only for VMs in the list (a bridge for a deleted VM polls boat every 20 s forever).
U=gui/$(id -u)
for p in "$HOME"/Library/LaunchAgents/com.julds.boat-executor-bridge.*.plist; do
  [ -e "$p" ] || continue
  n=${p##*/com.julds.boat-executor-bridge.}; n=${n%.plist}
  grep -q "^$n[[:space:]]" "$c" && [ "$n" != julds ] && continue   # julds uses the main com.julds.boat-executor-bridge
  launchctl print "$U/com.julds.boat-executor-bridge.$n" >/dev/null 2>&1 &&
    { launchctl bootout "$U/com.julds.boat-executor-bridge.$n" 2>/dev/null || { echo "could not stop bridge $n; run this script from Terminal"; continue; }; }
  archive "$p"
done
launchctl kickstart -k "$U/com.julds.boat-executor-bridge" 2>/dev/null && echo "restarted the julds Executor bridge" || true
