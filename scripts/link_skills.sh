#!/usr/bin/env bash
# Usage: link_skills.sh <agents-dir> <tool skill folder>...
set -euo pipefail
skills=$(cd "$1/skills" && pwd)
shift
neutral=$HOME/.agents/skills
claude=$HOME/.claude/skills

migrate_boat() (
  local source target=$neutral/boat
  [ ! -L "$neutral" ] && [ ! -L "$target" ] || return 0
  shopt -s dotglob nullglob
  for source in "$claude/boat" "$HOME/.codex/skills/boat" "$HOME/.config/opencode/skills/boat"; do
    [ ! -L "${source%/*}" ] && [ ! -L "$source" ] || continue
    [ -f "$source/SKILL.md" ] && [ ! -L "$source/SKILL.md" ] || continue
    if [ ! -e "$target" ]; then
      mkdir -p "$neutral"
      mv "$source" "$target"
      continue
    fi
    [ ! "$source" -ef "$target" ] || continue
    set -- "$source"/*
    if [ "$#" = 1 ] && [ -f "$target/SKILL.md" ] && [ ! -L "$target/SKILL.md" ] &&
      cmp -s "$source/SKILL.md" "$target/SKILL.md"; then
      rm "$source/SKILL.md"
      rmdir "$source"
    else
      echo "link_skills: $source differs from $target; left in place" >&2
    fi
  done
)

standalone() {
  [ ! -L "$neutral" ] && [ -d "$1" ] && [ ! -L "$1" ] && [ -f "$1/SKILL.md" ]
}

slash_only() { # <skill dir>: true when its front matter has disable-model-invocation: true
  [ -f "$1/SKILL.md" ] && awk 'NR == 1 { if ($0 != "---") exit; next }
    /^---[[:space:]]*$/ { exit }
    /^disable-model-invocation:[[:space:]]*true[[:space:]]*$/ { found = 1 }
    END { exit !found }' "$1/SKILL.md"
}

on_disk=
for s in "$skills"/*; do
  if { [ -L "$s" ] && [[ $(readlink "$s") == */p3-stack/skills/* ]]; } || slash_only "$s"; then
    on_disk+=$(basename "$s")$'\n'
  fi
done
count=$(grep -c . <<<"$on_disk" || true)

for folder in "$@"; do
  # An earlier setup linked the whole folder to the shared skills.
  if [ -L "$folder" ]; then
    if [ "$(readlink "$folder")" != "$skills" ]; then
      echo "link_skills: $folder links to $(readlink "$folder"); left as it is" >&2
      continue
    fi
    rm "$folder"
  fi
  mkdir -p "$folder"
  if [ "$folder" = "$claude" ]; then migrate_boat; fi
  for t in "$folder"/*; do
    [ -L "$t" ] || continue
    # A broken link goes, and so does a link to a shared skill that is not on disk.
    name=${t##*/}
    if [ ! -e "$t" ]; then
      rm "$t"
    elif [ ! -f "$t/SKILL.md" ] && [ ! -L "$neutral/$name" ] && [ "$t" -ef "$neutral/$name" ]; then
      rm "$t"
    elif [ "$t" -ef "$skills/$name" ] && ! grep -qxF -- "$name" <<<"$on_disk"; then
      rm "$t"
    fi
  done
  while IFS= read -r name; do
    [ -n "$name" ] || continue
    t=$folder/$name
    if [ -e "$t" ] && [ ! -L "$t" ]; then continue; fi
    ln -sfn "$skills/$name" "$t"
  done <<<"$on_disk"
  total=$count
  case "$folder" in
    "$claude"|"$HOME/.gemini/config/skills"|"$HOME/.t3/userdata/providers/antigravity/"*/config/skills)
      for s in "$neutral"/*; do
        standalone "$s" || continue
        t=$folder/${s##*/}
        if [ ! -e "$t" ] && [ ! -L "$t" ]; then ln -s "$s" "$t"; fi
        if [ -L "$t" ] && [ "$t" -ef "$s" ]; then total=$((total + 1)); fi
      done
      ;;
  esac
  echo "link_skills: $folder has $total skills on disk; the others load through Executor"
done
