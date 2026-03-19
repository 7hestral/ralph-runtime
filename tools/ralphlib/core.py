from __future__ import annotations

import json
import os
import re
import subprocess
from pathlib import Path
from datetime import datetime, timezone
from typing import Any


TOOL_PATH = Path(__file__).resolve().parents[1] / "ralph.py"
DEFAULT_RUNTIME_ROOT = TOOL_PATH.parents[1]
RUNTIME_ROOT = Path(os.environ.get("RALPH_RUNTIME_ROOT", str(DEFAULT_RUNTIME_ROOT))).resolve()
DEFAULT_WORKSPACE_ROOT = RUNTIME_ROOT.parent
ROOT = Path(os.environ.get("RALPH_WORKSPACE_ROOT", str(DEFAULT_WORKSPACE_ROOT))).resolve()
RALPH_DIR = ROOT / ".ralph"
SESSIONS_DIR = RALPH_DIR / "sessions"
SHARED_DIR = RALPH_DIR / "shared"
SNAPSHOTS_DIR = RALPH_DIR / "snapshots"
RUNS_DIR = RALPH_DIR / "runs"
CURRENT_SESSION_PATH = RALPH_DIR / "current_session"
CONFIG_PATH = RALPH_DIR / "config.json"
TEMPLATES_DIR = RUNTIME_ROOT / "templates"
AGENTS_PATH = ROOT / "AGENTS.md"
PROGRESS_PATH = ROOT / "progress.md"
SESSION_STATE_KEYS = (
    "id",
    "goal",
    "status",
    "branch",
    "next_handoff",
    "loop_batch",
    "loop_iteration",
    "loop_max_iterations",
    "total_iterations",
    "total_max_iterations",
    "current_run_active",
    "current_run_dir",
    "created_at",
    "updated_at",
)


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def basename_or_dash(value: str | None) -> str:
    if not value:
        return "-"
    return Path(value).name


def slugify(value: str) -> str:
    chars: list[str] = []
    for char in value.lower():
        if char.isalnum():
            chars.append(char)
        elif chars and chars[-1] != "-":
            chars.append("-")
    return "".join(chars).strip("-") or "session"


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=True, indent=2) + "\n")


def read_json(path: Path, default: Any | None = None) -> Any:
    if not path.exists():
        return default
    return json.loads(path.read_text())


def append_jsonl(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, ensure_ascii=True) + "\n")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def normalize_session_state(state: dict[str, Any]) -> dict[str, Any]:
    normalized = dict(state)
    normalized.setdefault("status", "active")
    normalized.setdefault("branch", None)
    normalized.setdefault("loop_batch", 0)
    normalized.setdefault("loop_iteration", 0)
    normalized.setdefault("loop_max_iterations", None)
    normalized.setdefault("total_iterations", 0)
    normalized.setdefault("total_max_iterations", None)
    normalized.setdefault("current_run_active", False)
    normalized.setdefault("current_run_dir", None)
    normalized.setdefault("next_handoff", build_next_handoff(normalized))
    normalized.setdefault("created_at", normalized.get("updated_at") or now_iso())
    return {key: normalized.get(key) for key in SESSION_STATE_KEYS if key in normalized}


def build_next_handoff(state: dict[str, Any]) -> str:
    next_handoff = str(state.get("next_handoff") or "").strip()
    if next_handoff:
        return next_handoff

    next_action = str(state.get("next_action") or "").strip()
    next_mode = str(state.get("next_mode") or "").strip()
    mode_assessment = [str(item).strip() for item in state.get("last_mode_assessment") or [] if str(item).strip()]

    parts: list[str] = []
    if mode_assessment:
        parts.extend(mode_assessment[:2])
    elif next_mode == "refactor":
        parts.append("Next turn should refactor first before adding more feature logic.")
    elif next_mode == "plan":
        parts.append("Next turn should clarify scope and file placement before editing code.")
    elif next_mode == "end":
        parts.append("The current task appears complete unless new follow-up work is discovered.")
    else:
        parts.append("Next turn can probably continue implementation if the module boundary is already good enough.")

    if next_action:
        parts.append(f"Concrete next step: {next_action}")

    return " ".join(parts).strip() or "Inspect the workspace, decide the smallest sensible next step, and continue."


def render_default_project_brief() -> str:
    return """# Project Brief

What this workspace is for:
- Fill in the business goal and constraints.

What Ralph Loop should optimize for:
- Fast iteration with durable context.
- Clear handoffs between sessions or agents.
- Reproducible checkpoints.
"""


def render_default_working_memory() -> str:
    return """# Working Memory

Stable facts:
- Add facts that should survive across sessions.

Current heuristics:
- Add rules of thumb for this project.

Known gaps:
- Add unknowns or assumptions that still need validation.
"""


def render_default_agents() -> str:
    return """# AGENTS

Stable operating rules for Ralph-driven Codex turns:

- Inspect the workspace directly; prompts are intentionally short.
- Decide each loop turn as one of `plan`, `refactor`, `implement`, or `end`.
- Use `plan` before code changes when the next slice is unclear.
- Use `refactor` when structure should improve before more feature work.
- Use `implement` for direct behavior changes.
- Use `end` only when the task is actually complete.
- Prefer the smallest useful change, with tests whenever practical.
- Treat `progress.md` as the human-readable status view.
- Treat `.ralph` state and events as the machine control plane.
"""


def render_default_progress() -> str:
    return """# Progress

No active Ralph session yet.

This file is a human-readable view. The machine control state lives under `.ralph/`.
"""


def load_template(filename: str, fallback: str) -> str:
    path = TEMPLATES_DIR / filename
    if path.exists():
        return path.read_text()
    return fallback


def ensure_base_layout() -> None:
    RALPH_DIR.mkdir(exist_ok=True)
    SESSIONS_DIR.mkdir(exist_ok=True)
    SHARED_DIR.mkdir(exist_ok=True)
    SNAPSHOTS_DIR.mkdir(exist_ok=True)
    RUNS_DIR.mkdir(exist_ok=True)

    if not CONFIG_PATH.exists():
        write_json(
            CONFIG_PATH,
            {
                "version": 1,
                "project_name": ROOT.name,
                "created_at": now_iso(),
                "default_prompt_mode": "agent",
                "codex": {
                    "command": "codex",
                    "sandbox": "workspace-write",
                    "full_auto": True,
                    "model": None,
                    "profile": None,
                },
                "supervisor": {
                    "stale_minutes": 20,
                    "wake_iterations": 1,
                },
            },
        )

    project_brief = SHARED_DIR / "project_brief.md"
    if not project_brief.exists():
        project_brief.write_text(
            load_template("project_brief.template.md", render_default_project_brief())
        )

    working_memory = SHARED_DIR / "working_memory.md"
    if not working_memory.exists():
        working_memory.write_text(
            load_template("working_memory.template.md", render_default_working_memory())
        )

    if not AGENTS_PATH.exists():
        AGENTS_PATH.write_text(load_template("agents.template.md", render_default_agents()))

    if not PROGRESS_PATH.exists():
        PROGRESS_PATH.write_text(render_default_progress())

    for name in ("decisions.jsonl", "risks.jsonl", "artifacts.jsonl"):
        path = SHARED_DIR / name
        if not path.exists():
            path.write_text("")


def current_session_id() -> str | None:
    if not CURRENT_SESSION_PATH.exists():
        return None
    content = CURRENT_SESSION_PATH.read_text().strip()
    return content or None


def require_current_session() -> str:
    session_id = current_session_id()
    if not session_id:
        raise SystemExit("No active Ralph session. Run `scripts/ralph.sh start \"<goal>\"` first.")
    return session_id


def session_dir(session_id: str) -> Path:
    return SESSIONS_DIR / session_id


def session_state_path(session_id: str) -> Path:
    return session_dir(session_id) / "state.json"


def session_events_path(session_id: str) -> Path:
    return session_dir(session_id) / "events.jsonl"

def session_plans_dir(session_id: str) -> Path:
    return session_dir(session_id) / "plans"


def load_session_state(session_id: str) -> dict[str, Any]:
    state = read_json(session_state_path(session_id))
    if not state:
        raise SystemExit(f"Session state missing: {session_state_path(session_id)}")
    normalized = normalize_session_state(state)
    if normalized != state:
        save_session_state(session_id, normalized)
    return normalized


def save_session_state(session_id: str, state: dict[str, Any]) -> None:
    filtered = normalize_session_state(state)
    filtered["updated_at"] = now_iso()
    write_json(session_state_path(session_id), filtered)


def update_session_state(session_id: str, **fields: Any) -> dict[str, Any]:
    state = load_session_state(session_id)
    state.update(fields)
    save_session_state(session_id, state)
    return state


def append_session_event(session_id: str, event_type: str, text: str, **meta: Any) -> None:
    record = {"timestamp": now_iso(), "type": event_type, "text": text, "meta": meta}
    append_jsonl(session_events_path(session_id), record)


def append_shared_record(kind: str, session_id: str, text: str) -> None:
    file_map = {
        "decision": SHARED_DIR / "decisions.jsonl",
        "risk": SHARED_DIR / "risks.jsonl",
        "artifact": SHARED_DIR / "artifacts.jsonl",
    }
    path = file_map.get(kind)
    if not path:
        return
    append_jsonl(path, {"timestamp": now_iso(), "session_id": session_id, "text": text})


def git_status_summary() -> dict[str, Any] | None:
    try:
        inside = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            return None

        branch = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        status = subprocess.run(
            ["git", "status", "--short", "--branch"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        return {
            "branch": branch.stdout.strip() or "detached",
            "status": [line for line in status.stdout.splitlines() if line.strip()],
        }
    except FileNotFoundError:
        return None


def is_git_repo() -> bool:
    return git_status_summary() is not None


def git_has_changes() -> bool:
    if not is_git_repo():
        return False
    result = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return bool(result.stdout.strip())


def run_git_command(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, check=False)


def workspace_file_manifest() -> list[str]:
    ignored = {".git", ".ralph", "__pycache__"}
    files: list[str] = []
    for current_root, dirs, filenames in os.walk(ROOT):
        dirs[:] = [name for name in dirs if name not in ignored]
        current = Path(current_root)
        for filename in filenames:
            relative = (current / filename).relative_to(ROOT)
            files.append(relative.as_posix())
    return sorted(files)


def latest_snapshot_path() -> Path | None:
    snapshots = sorted(SNAPSHOTS_DIR.glob("*.json"))
    return snapshots[-1] if snapshots else None


def infer_loop_iteration_from_events(events: list[dict[str, Any]]) -> tuple[int | None, int | None, str | None]:
    for event in reversed(events):
        if event.get("type") != "codex_loop_start":
            continue
        run_dir_value = event.get("meta", {}).get("run_dir")
        if not run_dir_value:
            continue
        prompt_path = Path(run_dir_value) / "prompt.md"
        if not prompt_path.exists():
            return None, None, run_dir_value
        match = re.search(r"iteration (\d+) of at most (\d+)", prompt_path.read_text())
        if not match:
            return None, None, run_dir_value
        return int(match.group(1)), int(match.group(2)), run_dir_value
    return None, None, None


def discover_product_positioning_path() -> Path | None:
    candidates = [
        ROOT / "PRODUCT_POSITIONING.md",
        ROOT / "PRODUCT.md",
        ROOT / "docs" / "PRODUCT_POSITIONING.md",
        ROOT / "docs" / "product_positioning.md",
        ROOT / "docs" / "product.md",
    ]
    for path in candidates:
        if path.exists():
            return path
    return None
