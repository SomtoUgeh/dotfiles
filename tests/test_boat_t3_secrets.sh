#!/usr/bin/env bash
# vm-setup may drop T3's one-time replay files, but must keep its keys, in the clean-up and in VM saves.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
SETUP=$ROOT/scripts/boat/vm-setup
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
S=.t3/userdata/secrets
KEEP=(cloud-mint-ed25519-public-key.bin cloud-link-ed25519-key-pair.bin cloud-relay-environment-credential.bin server-signing-key.bin)
DROP=(cloud-mint-jti-a.bin cloud-mint-nonce-a.bin cloud-health-jti-a.bin cloud-health-nonce-a.bin dpop-proof-a.bin)
fail() { echo "FAIL: $*" >&2; exit 1; }

mkdir -p "$T/$S"
for f in "${KEEP[@]}" "${DROP[@]}"; do : >"$T/$S/$f"; touch -d '5 days ago' "$T/$S/$f"; done

# .boatignore uses gitignore syntax, so git can judge the patterns.
git init -q "$T"
sed -n "/^    cat <<'IGN'\$/,/^IGN\$/p" "$SETUP" | sed '1d;$d' >"$T/.gitignore"
[ -s "$T/.gitignore" ] || fail "could not read the .boatignore patterns"
for f in "${KEEP[@]}"; do ! git -C "$T" check-ignore -q "$S/$f" || fail "$f is left out of VM saves"; done
for f in "${DROP[@]}"; do git -C "$T" check-ignore -q "$S/$f" || fail "$f is saved"; done

# Run only the clean-up command itself, on the throwaway home.
cmd=$(grep -E '^ *find "\$HOME/\.t3/userdata/secrets" ' "$SETUP")
[ "$(printf '%s\n' "$cmd" | wc -l)" = 1 ] || fail "expected one clean-up command"
HOME=$T bash -c "$cmd"
for f in "${KEEP[@]}"; do [ -e "$T/$S/$f" ] || fail "$f was deleted"; done
for f in "${DROP[@]}"; do [ ! -e "$T/$S/$f" ] || fail "$f was not deleted"; done
echo "ok"
