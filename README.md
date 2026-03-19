# Ralph Runtime

Reusable Ralph runtime for Codex-driven repo loops.

What lives here:
- `scripts/ralph.sh`: runtime entrypoint
- `tools/`: Ralph CLI, launchd helper, and runtime library code
- `templates/`: default `project_brief`, `working_memory`, and `AGENTS` templates
- `docs/OPERATIONS.md`: operator notes

What stays in each workspace:
- `.ralph/`: machine state, runs, snapshots, and logs
- `AGENTS.md`: workspace-specific operating rules
- `progress.md`: human-readable status

Expected layout in a consuming repo:

```text
your-repo/
  scripts/ralph.sh
  ralph_runtime/
```

Recommended workspace wrapper:

```bash
#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export RALPH_WORKSPACE_ROOT="$ROOT_DIR"
export RALPH_RUNTIME_ROOT="$ROOT_DIR/ralph_runtime"
exec "$ROOT_DIR/ralph_runtime/scripts/ralph.sh" "$@"
```

Usage from the workspace root:

```bash
scripts/ralph.sh init
scripts/ralph.sh new-task "your task" --run-loop --max-iterations 8 --total-max-iterations 40
scripts/ralph.sh status
```

Notes:
- Templates are loaded from the runtime.
- Session state and progress files are written to the workspace.
- If you share this submodule across repos, point `.gitmodules` to a real remote before publishing the parent repo.
