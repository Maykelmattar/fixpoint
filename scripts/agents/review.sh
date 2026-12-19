#!/usr/bin/env bash
# Usage: [BASE=origin/<branch>] [REVIEW_EXCLUDE='path ...'] scripts/agents/review.sh <branch> [reviewer ...]
# REVIEW_EXCLUDE drops paths from the diff (e.g. verbatim copies already checked with cmp); say so in the PR.
# Default reviewers by the task's risk (agent-tasks/<slug>.md front matter on the branch; unknown = high):
#   first pass: the non-Claude agent that did not write the branch (Gemini if possible);
#   high risk:  plus Claude as final reviewer (plus Codex instead, if Claude wrote it).
# Inside the Claude app session, Claude's review is written by the orchestrator: the script saves the
# prompt to reviews/<branch>/review.prompt.md and leaves claude.md to the session.
set -euo pipefail
branch="$1"; shift || true
author="${branch%%/*}"
reviewers=("$@")
root="$(git rev-parse --show-toplevel)"
source "$root/configs/agents.env"
slug="${branch#*/}"
git -C "$root" fetch origin "${BASE#origin/}" "$branch" --quiet
# risk: from the spec's front matter only. Low only if the branch's spec says exactly "low", the base's spec (if
# any) agrees, and no changed path is high risk (docs/plan_index.yaml). Anything else, unknown included, is high.
spec_risk() {
  git -C "$root" show "$1:agent-tasks/${slug}.md" 2>/dev/null \
    | awk 'NR == 1 && $0 != "---" { exit } NR > 1 && $0 == "---" { exit } /^risk:/ { print $2; exit }' || true
}
branch_risk="$(spec_risk "origin/${branch}")"
base_risk="$(spec_risk "$BASE")"
risk=high
if [ "$branch_risk" = low ] && { [ -z "$base_risk" ] || [ "$base_risk" = low ]; }; then risk=low; fi
if [ "$risk" = low ]; then
  # Fail closed: renames list both sides, and any checker error counts as high risk.
  if ! escalate="$(git -C "$root" diff --name-status --no-renames "${BASE}...origin/${branch}" | cut -f2- \
    | (cd "$root" && uv run --no-sync python scripts/agents/high_risk_paths.py))"; then
    echo "Risk check failed; treating as high risk." >&2
    risk=high
  elif [ -n "$escalate" ]; then
    echo "Declared low risk, but touches high-risk paths: $(echo "$escalate" | tr '\n' ' ')" >&2
    risk=high
  fi
fi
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
# The full prompt goes to a file: a single command-line argument is capped at 128 KB on Linux.
{ cat "$root/.github/REVIEW_PROMPT.md"; printf '\n<diff>\n'; cat "$out/diff.patch"; printf '</diff>\n'; } > "$out/review.prompt.md"
prompt="Read the file $out/review.prompt.md: it holds your review instructions and the diff under review. Follow those instructions exactly; your answer is the review in the output format given there. The current directory is a checkout of the reviewed branch, for context only."
tmp="$(mktemp -d)"
git -C "$root" worktree add --detach "$tmp" "origin/${branch}" >/dev/null
trap 'git -C "$root" worktree remove --force "$tmp" 2>/dev/null || true' EXIT
for r in "${reviewers[@]}"; do
  echo "Reviewing with $r ..." >&2
  case "$r" in
    claude)
      if [ -n "${CLAUDECODE:-}" ]; then
        echo "Claude review pending: the orchestrator session reads $out/review.prompt.md and writes $out/claude.md" >&2
      else
        (cd "$tmp" && claude -p "$prompt" --add-dir "$out" --allowedTools "Read,Grep,Glob") > "$out/claude.md"
      fi ;;
    codex)  (cd "$tmp" && codex exec -m "$CODEX_MODEL" -c model_reasoning_effort="$CODEX_EFFORT" --sandbox read-only \
              --ephemeral -o "$out/codex.md" "$prompt" < /dev/null) > "$out/codex.log" 2>&1 ;;
    gemini) (cd "$tmp" && "$GEMINI_BIN" -p "$prompt" --model "$GEMINI_MODEL" --mode plan --add-dir "$out" --settings "$root/configs/agy-settings.json" < /dev/null) > "$out/gemini.md" 2> "$out/gemini.log" ;;
    *) echo "unknown reviewer $r" >&2; continue ;;
  esac
  if [ "$r" != claude ] && [ ! -s "$out/$r.md" ]; then
    echo "WARNING: $r produced an empty review (see $out/$r.log); re-run: scripts/agents/review.sh $branch $r" >&2
  fi
  if [ -n "$(git -C "$tmp" status --porcelain)" ]; then
    echo "WARNING: $r modified files during review; discarding." >&2
    git -C "$tmp" reset --hard --quiet && git -C "$tmp" clean -fd --quiet
  fi
done

for f in "$out"/{gemini,codex,claude}.md; do [ -f "$f" ] && grep -H -m1 -E "VERDICT" "$f"; done || true
