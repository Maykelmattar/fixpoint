#!/usr/bin/env bash
# Usage: [BASE=origin/<branch>] [REVIEW_EXCLUDE='path ...'] scripts/agents/review.sh <branch> [reviewer ...]
# REVIEW_EXCLUDE drops paths from the diff (e.g. verbatim copies already checked with cmp); say so in the PR.
# Default reviewers by the task's risk (agent-tasks/<slug>.md front matter on the branch; unknown = high):
#   first pass: the non-Claude agent that did not write the branch (Gemini if possible);
#   high risk:  plus Claude as final reviewer (plus Codex instead, if Claude wrote it).
# Inside the Claude app session, Claude's review is written by the orchestrator: the script saves the
# prompt to reviews/<branch>/claude.prompt.md and leaves claude.md to the session.
set -euo pipefail
branch="$1"; shift || true
author="${branch%%/*}"
reviewers=("$@")
root="$(git rev-parse --show-toplevel)"
source "$root/configs/agents.env"
slug="${branch#*/}"
git -C "$root" fetch origin "${BASE#origin/}" "$branch" --quiet
risk="$(git -C "$root" show "origin/${branch}:agent-tasks/${slug}.md" 2>/dev/null | grep -m1 '^risk:' | awk '{print $2}' || true)"
risk="${risk:-high}"
if [ ${#reviewers[@]} -eq 0 ]; then
  for a in gemini codex; do
    if [ "$a" != "$author" ]; then reviewers+=("$a"); break; fi
  done
  if [ "$risk" = "high" ]; then
    if [ "$author" = "claude" ]; then reviewers+=("codex"); else reviewers+=("claude"); fi
  fi
fi
echo "Task risk: $risk; reviewers: ${reviewers[*]}" >&2
out="$root/reviews/${branch//\//__}"
mkdir -p "$out"
excludes=(':(exclude)uv.lock' ':(exclude)reviews/')
for p in ${REVIEW_EXCLUDE:-}; do excludes+=(":(exclude)$p"); done
git -C "$root" diff "${BASE}...origin/${branch}" -- . "${excludes[@]}" > "$out/diff.patch"
size=$(wc -c < "$out/diff.patch")
if [ "$size" -gt 200000 ]; then echo "Diff is ${size} bytes; split the task." >&2; exit 1; fi
prompt="$(cat "$root/.github/REVIEW_PROMPT.md")

<diff>
$(cat "$out/diff.patch")
</diff>"
tmp="$(mktemp -d)"
git -C "$root" worktree add --detach "$tmp" "origin/${branch}" >/dev/null
for r in "${reviewers[@]}"; do
  echo "Reviewing with $r ..." >&2
  case "$r" in
    claude)
      if [ -n "${CLAUDECODE:-}" ]; then
        printf '%s\n' "$prompt" > "$out/claude.prompt.md"
        echo "Claude review pending: the orchestrator session writes $out/claude.md" >&2
      else
        (cd "$tmp" && claude -p "$prompt" --allowedTools "Read,Grep,Glob") > "$out/claude.md"
      fi ;;
    codex)  (cd "$tmp" && codex exec -m "$CODEX_MODEL" -c model_reasoning_effort="$CODEX_EFFORT" --sandbox read-only \
              --ephemeral -o "$out/codex.md" "$prompt") > "$out/codex.log" 2>&1 ;;
    gemini) (cd "$tmp" && "$GEMINI_BIN" -p "$prompt" --model "$GEMINI_MODEL" --mode plan --settings "$root/configs/agy-settings.json") > "$out/gemini.md" 2> "$out/gemini.log" ;;
    *) echo "unknown reviewer $r" >&2; continue ;;
  esac
  if [ -n "$(git -C "$tmp" status --porcelain)" ]; then
    echo "WARNING: $r modified files during review; discarding." >&2
    git -C "$tmp" reset --hard --quiet && git -C "$tmp" clean -fd --quiet
  fi
done
git -C "$root" worktree remove --force "$tmp"

grep -H -E "VERDICT" "$out"/*.md 2>/dev/null || true
