#!/usr/bin/env bash
# Antigravity SessionStart hook wrapper around agents/shared/hooks/skills_index.sh.
set -euo pipefail
here=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd -P)
out=$("$here/../../shared/hooks/skills_index.sh")
if command -v jq >/dev/null 2>&1; then
  jq -Rn --arg msg "$out" '{injectSteps: [{systemMessage: {systemMessage: $msg}}]}'
else
  python3 -c 'import json,sys; print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": sys.stdin.read()}}]}))' <<<"$out"
fi
