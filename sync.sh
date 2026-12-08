#!/usr/bin/env bash
# 执行 `bash ./sync.sh` 就能同步

set -e

SRC="$HOME/code/ai-skills/skills"

sync_skills() {
  local target="$1"
  shift
  mkdir -p "$target"
  rsync -av "$@" "$SRC/" "$target/"
}

echo "Syncing skills..."

# 注释对应的调用即可跳过该 CLI。
sync_skills "$HOME/.claude/skills"
sync_skills "$HOME/.codex/skills" --exclude ".system"
sync_skills "$HOME/.gemini/config/skills"

echo "Done."
