#!/usr/bin/env bash
set -euo pipefail

RUNTIME_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORKSPACE_ROOT="${RALPH_WORKSPACE_ROOT:-$RUNTIME_ROOT/..}"
WORKSPACE_ROOT="$(cd "$WORKSPACE_ROOT" && pwd)"

run_ralph() {
  RALPH_WORKSPACE_ROOT="$WORKSPACE_ROOT" \
  RALPH_RUNTIME_ROOT="$RUNTIME_ROOT" \
  python3 "$RUNTIME_ROOT/tools/ralph.py" "$@"
}

run_launchd() {
  RALPH_WORKSPACE_ROOT="$WORKSPACE_ROOT" \
  RALPH_RUNTIME_ROOT="$RUNTIME_ROOT" \
  python3 "$RUNTIME_ROOT/tools/launchd.py" "$@"
}

usage() {
  cat <<'EOF'
usage:
  scripts/ralph.sh init
  scripts/ralph.sh status
  scripts/ralph.sh start "goal" [--next-action ...] [--branch ...]
  scripts/ralph.sh new-task "task" [--run-loop] [--max-iterations N] [--total-max-iterations N]
  scripts/ralph.sh plan ["task"]
  scripts/ralph.sh run ["task"] [--mode agent|operator]
  scripts/ralph.sh loop ["task"] [--max-iterations N] [--total-max-iterations N]
  scripts/ralph.sh loop-step ["task"] [--max-iterations N]
  scripts/ralph.sh supervise [--stale-minutes N] [--wake-on-stale] [--total-max-iterations N]
  scripts/ralph.sh launchd-print [launchd options]
  scripts/ralph.sh launchd-install [launchd options]
  scripts/ralph.sh launchd-uninstall [--label ...]
  scripts/ralph.sh managed-start "task" [launchd options]
  scripts/ralph.sh note <note|decision|risk|artifact> "text"
  scripts/ralph.sh checkpoint --summary "..." [--next-action "..."] [--label "..."]
  scripts/ralph.sh prompt [agent|operator]
  scripts/ralph.sh ingest-brief [path]
  scripts/ralph.sh commit "message"
  scripts/ralph.sh git-init
  scripts/ralph.sh close "outcome" [--next-action "..."]
EOF
}

if [[ $# -lt 1 ]]; then
  usage >&2
  exit 1
fi

cmd="$1"
shift

case "$cmd" in
  init)
    run_ralph init
    ;;
  status)
    run_ralph status
    ;;
  launchd-print)
    run_launchd print "$@"
    ;;
  launchd-install)
    run_launchd install "$@"
    ;;
  launchd-uninstall)
    run_launchd uninstall "$@"
    ;;
  managed-start)
    run_launchd managed-start "$@"
    ;;
  start|new-task|plan|run|loop|loop-step|supervise|note|checkpoint|prompt|ingest-brief|commit|git-init|close)
    run_ralph init >/dev/null
    run_ralph "$cmd" "$@"
    ;;
  *)
    usage >&2
    exit 1
    ;;
esac
