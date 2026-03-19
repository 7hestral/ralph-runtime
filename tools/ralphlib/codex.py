from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .core import (
    CONFIG_PATH,
    ROOT,
    RUNS_DIR,
    append_session_event,
    append_shared_record,
    is_git_repo,
    read_json,
    slugify,
    update_session_state,
    write_json,
)


def create_run_dir(label: str) -> Path:
    run_stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base_name = f"{run_stamp}-{slugify(label)[:40]}"
    candidate = RUNS_DIR / base_name
    index = 1
    while candidate.exists():
        index += 1
        candidate = RUNS_DIR / f"{base_name}-{index}"
    candidate.mkdir(parents=True, exist_ok=False)
    return candidate


def build_codex_command(
    args: argparse.Namespace, last_message_path: Path, output_schema_path: Path | None = None
) -> list[str]:
    config = read_json(CONFIG_PATH, {})
    codex_config = config.get("codex", {})
    cmd = [codex_config.get("command", "codex"), "exec", "-C", str(ROOT), "-o", str(last_message_path)]

    model = args.model or codex_config.get("model")
    profile = args.profile or codex_config.get("profile")
    sandbox = args.sandbox or codex_config.get("sandbox")

    if model:
        cmd.extend(["-m", model])
    if profile:
        cmd.extend(["-p", profile])
    if sandbox:
        cmd.extend(["-s", sandbox])
    if output_schema_path:
        cmd.extend(["--output-schema", str(output_schema_path)])
    if args.skip_git_repo_check or not is_git_repo():
        cmd.append("--skip-git-repo-check")
    if args.json:
        cmd.append("--json")
    if args.full_auto or (args.full_auto is None and codex_config.get("full_auto", True)):
        cmd.append("--full-auto")

    cmd.append("-")
    return cmd


def execute_codex(
    session_id: str,
    args: argparse.Namespace,
    task: str | None,
    prompt_text: str,
    label: str,
    event_prefix: str,
    output_schema: dict[str, Any] | None = None,
) -> tuple[subprocess.CompletedProcess[str], Path, Path]:
    run_dir = create_run_dir(label)
    prompt_path = run_dir / "prompt.md"
    last_message_path = run_dir / "last_message.md"
    prompt_path.write_text(prompt_text)

    schema_path: Path | None = None
    if output_schema:
        schema_path = run_dir / "output_schema.json"
        write_json(schema_path, output_schema)

    cmd = build_codex_command(args, last_message_path, schema_path)

    append_session_event(
        session_id,
        f"{event_prefix}_start",
        task or "Continue development.",
        run_dir=str(run_dir),
    )
    update_session_state(
        session_id,
        current_run_active=True,
        current_run_dir=str(run_dir),
    )
    print(f"Running: {' '.join(cmd)}", file=sys.stderr)
    result = subprocess.run(cmd, cwd=ROOT, input=prompt_text, text=True, check=False)

    if result.returncode == 0:
        append_session_event(
            session_id,
            f"{event_prefix}_complete",
            task or "Continue development.",
            last_message=str(last_message_path),
        )
        append_shared_record("artifact", session_id, f"Codex run output: {last_message_path}")
        update_session_state(session_id, current_run_active=False)
    else:
        append_session_event(
            session_id,
            f"{event_prefix}_failed",
            task or "Continue development.",
            exit_code=result.returncode,
            last_message=str(last_message_path),
        )
        update_session_state(session_id, current_run_active=False)

    return result, run_dir, last_message_path


def plan_output_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "summary",
            "next_action",
            "next_mode",
            "write_scope",
        ],
        "properties": {
            "summary": {"type": "string"},
            "next_action": {"type": "string"},
            "next_mode": {"type": "string", "enum": ["implement", "plan", "refactor", "end"]},
            "write_scope": {"type": "array", "items": {"type": "string"}},
        },
    }


def loop_output_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": [
            "status",
            "summary",
            "next_handoff",
            "tests_added",
            "tests_run",
            "tdd_notes",
            "should_commit",
            "commit_message",
            "decisions",
            "risks",
            "artifacts",
        ],
        "properties": {
            "status": {"type": "string", "enum": ["continue", "done", "blocked"]},
            "summary": {"type": "string"},
            "next_handoff": {"type": "string"},
            "tests_added": {"type": "array", "items": {"type": "string"}},
            "tests_run": {"type": "array", "items": {"type": "string"}},
            "tdd_notes": {"type": "string"},
            "should_commit": {"type": "boolean"},
            "commit_message": {"type": "string"},
            "decisions": {"type": "array", "items": {"type": "string"}},
            "risks": {"type": "array", "items": {"type": "string"}},
            "artifacts": {"type": "array", "items": {"type": "string"}},
        },
    }


def parse_structured_result(last_message_path: Path, required: list[str], label: str) -> dict[str, Any]:
    if not last_message_path.exists():
        raise SystemExit(f"Codex did not produce a final message file: {last_message_path}")

    data = json.loads(last_message_path.read_text())
    missing = [name for name in required if name not in data]
    if missing:
        raise SystemExit(f"{label} response missing fields: {', '.join(missing)}")
    return data


def parse_loop_result(last_message_path: Path) -> dict[str, Any]:
    return parse_structured_result(
        last_message_path,
        [
            "status",
            "summary",
            "next_handoff",
            "tests_added",
            "tests_run",
            "tdd_notes",
            "should_commit",
            "commit_message",
            "decisions",
            "risks",
            "artifacts",
        ],
        "Loop",
    )


def validate_loop_result(result: dict[str, Any]) -> None:
    tests_run = [item.strip() for item in result["tests_run"] if item.strip()]
    status = result["status"]
    next_handoff = str(result["next_handoff"]).strip()

    if status == "continue" and not next_handoff:
        raise SystemExit("Invalid loop result: continue status requires a non-empty next_handoff.")

    handoff_text = next_handoff.lower()
    handoff_expects_code = any(word in handoff_text for word in ("implement", "refactor", "extract", "code"))
    if handoff_expects_code and not tests_run:
        raise SystemExit(
            "Invalid loop result: code-changing handoffs must report at least one executed test command."
        )
