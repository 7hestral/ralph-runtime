#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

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
    RALPH_WORKSPACE_ROOT="$ROOT_DIR" python3 "$ROOT_DIR/tools/ralph.py" init
    ;;
  status)
    RALPH_WORKSPACE_ROOT="$ROOT_DIR" python3 "$ROOT_DIR/tools/ralph.py" status
    ;;
  launchd-print)
    RALPH_WORKSPACE_ROOT="$ROOT_DIR" python3 "$ROOT_DIR/tools/launchd.py" print "$@"
    ;;
  launchd-install)
    RALPH_WORKSPACE_ROOT="$ROOT_DIR" python3 "$ROOT_DIR/tools/launchd.py" install "$@"
    ;;
  launchd-uninstall)
    RALPH_WORKSPACE_ROOT="$ROOT_DIR" python3 "$ROOT_DIR/tools/launchd.py" uninstall "$@"
    ;;
  managed-start)
    RALPH_WORKSPACE_ROOT="$ROOT_DIR" python3 "$ROOT_DIR/tools/launchd.py" managed-start "$@"
    ;;
  start|new-task|plan|run|loop|loop-step|supervise|note|checkpoint|prompt|ingest-brief|commit|git-init|close)
    RALPH_WORKSPACE_ROOT="$ROOT_DIR" python3 "$ROOT_DIR/tools/ralph.py" init >/dev/null
    RALPH_WORKSPACE_ROOT="$ROOT_DIR" python3 "$ROOT_DIR/tools/ralph.py" "$cmd" "$@"
    ;;
  *)
    usage >&2
    exit 1
    ;;
esac
