#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


TOOL_PATH = Path(__file__).resolve()
if str(TOOL_PATH.parent) not in sys.path:
    sys.path.insert(0, str(TOOL_PATH.parent))
for module_name in list(sys.modules):
    if module_name != "ralphlib" and not module_name.startswith("ralphlib."):
        continue
    module = sys.modules.get(module_name)
    module_file = getattr(module, "__file__", None)
    if module_file and not Path(module_file).resolve().is_relative_to(TOOL_PATH.parent):
        sys.modules.pop(module_name, None)

from ralphlib.codex import (  # noqa: E402
    execute_codex,
    loop_output_schema,
    parse_loop_result,
    parse_structured_result,
    plan_output_schema,
    validate_loop_result,
)
from ralphlib.core import (  # noqa: E402
    CONFIG_PATH,
    CURRENT_SESSION_PATH,
    PROGRESS_PATH,
    RALPH_DIR,
    ROOT,
    SHARED_DIR,
    append_session_event,
    append_shared_record,
    basename_or_dash,
    current_session_id,
    ensure_base_layout,
    git_has_changes,
    git_status_summary,
    infer_loop_iteration_from_events,
    is_git_repo,
    latest_snapshot_path,
    load_session_state,
    now_iso,
    parse_iso,
    read_jsonl,
    require_current_session,
    run_git_command,
    save_session_state,
    session_events_path,
    session_plans_dir,
    session_dir,
    slugify,
    update_session_state,
    workspace_file_manifest,
    write_json,
)
from ralphlib.prompts import (  # noqa: E402
    build_codex_prompt,
    build_context,
    build_loop_codex_prompt,
    build_plan_codex_prompt,
)


def command_init(_: argparse.Namespace) -> None:
    ensure_base_layout()
    refresh_progress_file()
    print(f"Initialized Ralph context at {RALPH_DIR}")


def render_progress_text(session_id: str | None) -> str:
    if not session_id:
        return (
            "# Progress\n\n"
            "No active Ralph session yet.\n\n"
            "This file is a human-readable view. The machine control state lives under `.ralph/`.\n"
        )

    state = load_session_state(session_id)
    events = read_jsonl(session_events_path(session_id))
    last_snapshot = latest_snapshot_path()
    recent_events = [
        event
        for event in events
        if event.get("type") in {"session_start", "plan", "step", "decision", "risk", "artifact", "session_close"}
    ][-6:]
    iteration = state.get("loop_iteration") or 0
    loop_limit = state.get("loop_max_iterations") or "-"
    total_iterations = state.get("total_iterations") or 0
    total_limit = state.get("total_max_iterations") or "-"
    lines = [
        "# Progress",
        "",
        "This file is a human-readable view. The machine control state lives under `.ralph/`.",
        "",
        "## Current Session",
        f"- id: {state['id']}",
        f"- status: {state['status']}",
        f"- goal: {state['goal']}",
        f"- next_handoff: {state.get('next_handoff') or '-'}",
        f"- batch: {state.get('loop_batch') or '-'}",
        f"- iteration: {iteration}/{loop_limit}",
        f"- total_iterations: {total_iterations}/{total_limit}",
        f"- current_run: {basename_or_dash(state.get('current_run_dir'))}",
        f"- last_checkpoint: {basename_or_dash(str(last_snapshot) if last_snapshot else None)}",
        f"- updated_at: {state['updated_at']}",
        "",
        "## File Roles",
        "- `AGENTS.md`: stable operating rules for Codex turns.",
        "- `progress.md`: current human-readable status.",
        "- `.ralph/`: machine state, events, runs, and snapshots.",
    ]
    if recent_events:
        lines.extend(["", "## Recent Events"])
        for event in recent_events:
            lines.append(f"- [{event['timestamp']}] {event['type']}: {event['text']}")
    return "\n".join(lines).strip() + "\n"


def refresh_progress_file(session_id: str | None = None) -> None:
    target_session = session_id or current_session_id()
    PROGRESS_PATH.write_text(render_progress_text(target_session))


def command_start(args: argparse.Namespace) -> None:
    ensure_base_layout()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    session_id = f"{timestamp}-{slugify(args.goal)[:48]}"
    session_path = session_dir(session_id)
    session_path.mkdir(parents=True, exist_ok=False)

    state = {
        "id": session_id,
        "goal": args.goal,
        "status": "active",
        "branch": args.branch or None,
        "next_handoff": args.next_action or "Inspect the workspace, decide the smallest sensible next step, and continue.",
        "loop_batch": 0,
        "loop_iteration": 0,
        "loop_max_iterations": None,
        "total_iterations": 0,
        "total_max_iterations": None,
        "current_run_active": False,
        "current_run_dir": None,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    save_session_state(session_id, state)
    append_session_event(session_id, "session_start", args.goal, branch=args.branch)
    CURRENT_SESSION_PATH.write_text(session_id + "\n")
    refresh_progress_file(session_id)
    print(session_id)


def command_note(args: argparse.Namespace) -> None:
    ensure_base_layout()
    session_id = require_current_session()
    append_session_event(session_id, args.kind, args.text)
    append_shared_record(args.kind, session_id, args.text)
    refresh_progress_file(session_id)
    print(f"Recorded {args.kind} for {session_id}")


def command_step(args: argparse.Namespace) -> None:
    ensure_base_layout()
    session_id = require_current_session()
    state = load_session_state(session_id)
    append_session_event(
        session_id,
        "step",
        args.summary,
        command=args.command,
        next_handoff=args.next_action,
        status=args.status,
    )

    if args.next_action:
        state["next_handoff"] = args.next_action
    if args.status:
        state["status"] = args.status
    save_session_state(session_id, state)
    refresh_progress_file(session_id)
    print(f"Updated session {session_id}")


def command_snapshot(args: argparse.Namespace) -> None:
    ensure_base_layout()
    label = args.label or "checkpoint"
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    manifest = workspace_file_manifest()
    payload = {
        "timestamp": now_iso(),
        "label": label,
        "cwd": str(ROOT),
        "file_count": len(manifest),
        "files": manifest,
        "git": git_status_summary(),
    }
    path = RALPH_DIR / "snapshots" / f"{timestamp}-{slugify(label)[:48]}.json"
    write_json(path, payload)

    session_id = current_session_id()
    if session_id:
        append_session_event(session_id, "snapshot", f"{label}: {path.name}", file_count=len(manifest))
        refresh_progress_file(session_id)

    print(path)


def command_status(_: argparse.Namespace) -> None:
    ensure_base_layout()
    session_id = current_session_id()
    if not session_id:
        print("No active Ralph session.")
        return

    state = load_session_state(session_id)
    events = read_jsonl(session_events_path(session_id))
    loop_iteration = state.get("loop_iteration")
    loop_max_iterations = state.get("loop_max_iterations")
    total_iterations = state.get("total_iterations") or 0
    total_max_iterations = state.get("total_max_iterations")
    inferred_run = None
    if not (loop_iteration and loop_max_iterations):
        loop_iteration, loop_max_iterations, inferred_run = infer_loop_iteration_from_events(events)
    iteration_text = f"{loop_iteration}/{loop_max_iterations}" if loop_iteration and loop_max_iterations else "-/-"

    current_run = state.get("current_run_dir") or inferred_run
    last_snapshot = latest_snapshot_path()
    print(f"session_id   {state['id']}")
    print(f"status       {state['status']}")
    print(f"workspace    {ROOT}")
    print(f"goal         {state['goal']}")
    print(f"batch        {(state.get('loop_batch') or '-')}")
    print(f"iteration    {iteration_text}")
    print(f"total_iteration  {total_iterations}/{total_max_iterations or '-'}")
    print(f"next_handoff {state.get('next_handoff') or '-'}")
    print(f"current_run  {basename_or_dash(current_run)}")
    print(f"run_active   {state.get('current_run_active')}")
    print(f"last_checkpoint  {basename_or_dash(str(last_snapshot) if last_snapshot else None)}")
    print(f"events       {len(events)}")
    print(f"updated_at   {state['updated_at']}")


def command_prompt(args: argparse.Namespace) -> None:
    ensure_base_layout()
    session_id = require_current_session()
    context = build_context(session_id)
    print(build_codex_prompt(context, None, args.mode))


def command_ingest_brief(args: argparse.Namespace) -> None:
    ensure_base_layout()
    from ralphlib.core import discover_product_positioning_path

    source = Path(args.path).resolve() if args.path else discover_product_positioning_path()
    if not source or not source.exists():
        raise SystemExit(
            "No product brief found. Pass a file path or create PRODUCT_POSITIONING.md in the repo root."
        )

    target = SHARED_DIR / "project_brief.md"
    target.write_text(source.read_text())

    session_id = current_session_id()
    if session_id:
        append_session_event(session_id, "artifact", f"Ingested project brief from {source}")
        refresh_progress_file(session_id)

    print(f"Ingested project brief from {source}")


def ensure_active_session_for_run(task: str | None) -> str:
    session_id = current_session_id()
    if session_id:
        return session_id

    goal = task or "Continuous product development"
    next_handoff = task or "Inspect product positioning and decide the smallest sensible next step."
    command_start(argparse.Namespace(goal=goal, next_action=next_handoff, branch=None))
    return require_current_session()


def record_plan_result(session_id: str, result: dict[str, object]) -> Path:
    plans_dir = session_plans_dir(session_id)
    plans_dir.mkdir(parents=True, exist_ok=True)
    plan_path = plans_dir / f"{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-plan.json"
    write_json(plan_path, result)
    next_mode = str(result["next_mode"]).strip()
    next_action = str(result["next_action"]).strip()
    next_handoff = f"Planner suggests the next turn should mostly {next_mode}. Concrete next step: {next_action}"
    update_session_state(session_id, next_handoff=next_handoff)
    append_session_event(
        session_id,
        "plan",
        str(result["summary"]),
        plan_path=str(plan_path),
        write_scope=result["write_scope"],
    )
    append_shared_record("artifact", session_id, f"Planner output: {plan_path}")
    refresh_progress_file(session_id)
    return plan_path


def record_loop_result(session_id: str, iteration: int, result: dict[str, object]) -> None:
    state = load_session_state(session_id)
    state["loop_iteration"] = iteration
    state["total_iterations"] = (state.get("total_iterations") or 0) + 1
    state["next_handoff"] = str(result["next_handoff"]).strip()
    save_session_state(session_id, state)

    for text in result["tests_added"]:
        append_session_event(session_id, "artifact", f"Test added: {text}", iteration=iteration)
        append_shared_record("artifact", session_id, f"Test added: {text}")
    for text in result["tests_run"]:
        append_session_event(session_id, "artifact", f"Test run: {text}", iteration=iteration)
        append_shared_record("artifact", session_id, f"Test run: {text}")
    if str(result["tdd_notes"]).strip():
        append_session_event(session_id, "note", f"TDD: {result['tdd_notes']}", iteration=iteration)
    append_session_event(session_id, "decision", f"Next handoff: {result['next_handoff']}", iteration=iteration)

    for text in result["decisions"]:
        append_session_event(session_id, "decision", text, iteration=iteration)
        append_shared_record("decision", session_id, text)
    for text in result["risks"]:
        append_session_event(session_id, "risk", text, iteration=iteration)
        append_shared_record("risk", session_id, text)
    for text in result["artifacts"]:
        append_session_event(session_id, "artifact", text, iteration=iteration)
        append_shared_record("artifact", session_id, text)

    status_map = {"continue": "active", "done": "done", "blocked": "blocked"}
    summary = str(result["summary"])
    if result["tests_run"]:
        summary = f"{summary} Tests run: {'; '.join(result['tests_run'])}."
    elif str(result["tdd_notes"]).strip():
        summary = f"{summary} TDD note: {result['tdd_notes']}"
    command_checkpoint(
        argparse.Namespace(
            label=f"loop-{iteration:03d}",
            summary=summary,
            command=f"codex exec (loop iteration {iteration})",
            next_action=result["next_handoff"] or None,
            status=status_map[result["status"]],
        )
    )
    refresh_progress_file(session_id)


def ensure_git_repo_initialized() -> None:
    if is_git_repo():
        return
    result = run_git_command(["git", "init", "-b", "main"])
    if result.returncode != 0:
        raise SystemExit(result.stderr.strip() or "Failed to initialize git repository.")


def commit_worktree(message: str, session_id: str | None = None) -> str | None:
    ensure_git_repo_initialized()
    if not git_has_changes():
        return None

    add_result = run_git_command(["git", "add", "-A"])
    if add_result.returncode != 0:
        error = add_result.stderr.strip() or "git add failed"
        if session_id:
            append_session_event(session_id, "risk", f"Commit failed during staging: {error}")
            append_shared_record("risk", session_id, f"Commit failed during staging: {error}")
        raise SystemExit(error)

    commit_result = run_git_command(["git", "commit", "-m", message])
    if commit_result.returncode != 0:
        error = commit_result.stderr.strip() or commit_result.stdout.strip() or "git commit failed"
        if session_id:
            append_session_event(session_id, "risk", f"Commit failed: {error}")
            append_shared_record("risk", session_id, f"Commit failed: {error}")
        raise SystemExit(error)

    rev_result = run_git_command(["git", "rev-parse", "HEAD"])
    commit_sha = rev_result.stdout.strip() if rev_result.returncode == 0 else ""
    if session_id:
        text = f"Committed milestone: {message}"
        if commit_sha:
            text = f"{text} ({commit_sha[:12]})"
        append_session_event(session_id, "artifact", text)
        append_shared_record("artifact", session_id, text)
    return commit_sha or None


def maybe_commit_loop_result(session_id: str, result: dict[str, object]) -> str | None:
    if not result["should_commit"]:
        return None
    message = str(result["commit_message"]).strip()
    if not message:
        raise SystemExit("Loop requested a commit but did not provide `commit_message`.")
    return commit_worktree(message, session_id=session_id)


def resolve_total_limit(args_total_limit: int | None, state: dict[str, object], batch_size: int) -> int:
    configured = args_total_limit if args_total_limit is not None else state.get("total_max_iterations")
    if configured is None:
        configured = batch_size
    if configured < 1:
        raise SystemExit("--total-max-iterations must be at least 1")
    return configured


def total_limit_reached(state: dict[str, object]) -> bool:
    total_limit = state.get("total_max_iterations")
    if total_limit is None:
        return False
    return (state.get("total_iterations") or 0) >= total_limit


def batch_limit_reached(state: dict[str, object]) -> bool:
    batch_limit = state.get("loop_max_iterations")
    if batch_limit is None:
        return False
    return (state.get("loop_iteration") or 0) >= batch_limit


def start_loop_batch(session_id: str, batch_size: int, total_limit: int) -> dict[str, object]:
    if batch_size < 1:
        raise SystemExit("--max-iterations must be at least 1")
    if total_limit < 1:
        raise SystemExit("--total-max-iterations must be at least 1")

    state = load_session_state(session_id)
    total_done = state.get("total_iterations") or 0
    remaining_total = total_limit - total_done
    if remaining_total <= 0:
        raise SystemExit(
            f"Cannot start another loop batch: total iteration cap reached ({total_done}/{total_limit})."
        )

    batch_limit = min(batch_size, remaining_total)
    next_batch = (state.get("loop_batch") or 0) + 1
    return update_session_state(
        session_id,
        loop_batch=next_batch,
        loop_iteration=0,
        loop_max_iterations=batch_limit,
        total_max_iterations=total_limit,
    )


def command_plan(args: argparse.Namespace) -> None:
    ensure_base_layout()
    session_id = ensure_active_session_for_run(args.task)
    context = build_context(session_id)
    prompt_text = build_plan_codex_prompt(context, args.task)
    plan_args = argparse.Namespace(
        task=args.task,
        model=args.model,
        profile=args.profile,
        sandbox=args.sandbox or "read-only",
        json=args.json,
        skip_git_repo_check=args.skip_git_repo_check,
        full_auto=False,
    )
    result, _run_dir, last_message_path = execute_codex(
        session_id=session_id,
        args=plan_args,
        task=args.task,
        prompt_text=prompt_text,
        label="plan",
        event_prefix="codex_plan",
        output_schema=plan_output_schema(),
    )
    if result.returncode != 0:
        raise SystemExit(result.returncode)

    plan_result = parse_structured_result(
        last_message_path,
        ["summary", "next_action", "next_mode", "write_scope"],
        "Plan",
    )
    plan_path = record_plan_result(session_id, plan_result)
    print(f"Recorded plan {plan_path}")


def run_loop_iteration(
    session_id: str,
    current_task: str | None,
    args: argparse.Namespace,
    iteration: int,
    max_iterations: int,
) -> dict[str, object]:
    print(
        f"[ralph] iteration {iteration}/{max_iterations}: {current_task or 'Continue from current session state.'}",
        file=sys.stderr,
    )
    update_session_state(session_id, loop_iteration=iteration, loop_max_iterations=max_iterations)
    context = build_context(session_id)
    prompt_text = build_loop_codex_prompt(
        context=context,
        task=current_task,
        mode=args.mode,
        iteration=iteration,
        max_iterations=max_iterations,
    )
    result, _run_dir, last_message_path = execute_codex(
        session_id=session_id,
        args=args,
        task=current_task,
        prompt_text=prompt_text,
        label=f"loop-{iteration:03d}",
        event_prefix="codex_loop",
        output_schema=loop_output_schema(),
    )
    if result.returncode != 0:
        raise SystemExit(result.returncode)

    loop_result = parse_loop_result(last_message_path)
    validate_loop_result(loop_result)
    record_loop_result(session_id, iteration, loop_result)
    maybe_commit_loop_result(session_id, loop_result)
    return loop_result


def handle_loop_result(session_id: str, iteration: int, loop_result: dict[str, object]) -> str | None:
    status = loop_result["status"]
    next_handoff = str(loop_result["next_handoff"]).strip()
    if status == "done":
        command_close(
            argparse.Namespace(
                outcome=loop_result["summary"],
                next_action=next_handoff or None,
            )
        )
        print("[ralph] loop completed", file=sys.stderr)
        return None

    if status == "blocked":
        print("[ralph] loop blocked", file=sys.stderr)
        return None

    if not next_handoff:
        append_session_event(
            session_id,
            "risk",
            "Loop stopped because Codex returned `continue` without a concrete next_handoff.",
            iteration=iteration,
        )
        append_shared_record(
            "risk",
            session_id,
            "Loop stopped because Codex returned `continue` without a concrete next_handoff.",
        )
        print("[ralph] loop stopped: missing next_handoff", file=sys.stderr)
        return None

    return next_handoff


def command_run(args: argparse.Namespace) -> None:
    ensure_base_layout()
    session_id = ensure_active_session_for_run(args.task)
    context = build_context(session_id)
    prompt_text = build_codex_prompt(context, args.task, args.mode)
    result, run_dir, _last_message_path = execute_codex(
        session_id=session_id,
        args=args,
        task=args.task,
        prompt_text=prompt_text,
        label="codex-run",
        event_prefix="codex_run",
    )

    if result.returncode == 0:
        command_snapshot(argparse.Namespace(label=f"post-{run_dir.name}"))
        refresh_progress_file(session_id)

    raise SystemExit(result.returncode)


def command_new_task(args: argparse.Namespace) -> None:
    ensure_base_layout()
    if current_session_id():
        raise SystemExit("A Ralph session is already active. Close it before starting a new task.")

    command_start(
        argparse.Namespace(
            goal=args.task,
            next_action=(
                "Inspect the workspace, decide the smallest sensible next step, and then continue."
            ),
            branch=args.branch,
        )
    )
    session_id = require_current_session()
    if args.total_max_iterations is not None:
        update_session_state(session_id, total_max_iterations=args.total_max_iterations)
    if args.run_loop:
        command_loop(args)


def command_loop_step(args: argparse.Namespace) -> None:
    ensure_base_layout()
    session_id = ensure_active_session_for_run(args.task)
    state = load_session_state(session_id)
    if total_limit_reached(state):
        raise SystemExit(
            f"Cannot continue loop: total iteration cap reached ({state.get('total_iterations')}/{state.get('total_max_iterations')})."
        )
    max_iterations = args.max_iterations or state.get("loop_max_iterations") or 1
    next_iteration = (state.get("loop_iteration") or 0) + 1
    if next_iteration > max_iterations:
        raise SystemExit(f"Cannot continue loop beyond configured cap ({next_iteration}>{max_iterations}).")
    current_task = args.task or state.get("next_handoff")
    loop_result = run_loop_iteration(session_id, current_task, args, next_iteration, max_iterations)
    handle_loop_result(session_id, next_iteration, loop_result)


def command_loop(args: argparse.Namespace) -> None:
    ensure_base_layout()
    if args.max_iterations < 1:
        raise SystemExit("--max-iterations must be at least 1")
    session_id = ensure_active_session_for_run(args.task)
    state = load_session_state(session_id)
    total_limit = resolve_total_limit(args.total_max_iterations, state, args.max_iterations)
    batch_state = start_loop_batch(session_id, args.max_iterations, total_limit)
    current_task = args.task or load_session_state(session_id).get("next_handoff")

    for iteration in range(1, (batch_state.get("loop_max_iterations") or args.max_iterations) + 1):
        loop_result = run_loop_iteration(
            session_id,
            current_task,
            args,
            iteration,
            batch_state.get("loop_max_iterations") or args.max_iterations,
        )
        next_task = handle_loop_result(session_id, iteration, loop_result)
        if not next_task:
            return
        current_task = next_task

    append_session_event(
        session_id,
        "risk",
        f"Loop batch stopped after reaching the safety cap of {batch_state.get('loop_max_iterations')} iterations.",
    )
    append_shared_record(
        "risk",
        session_id,
        f"Loop batch stopped after reaching the safety cap of {batch_state.get('loop_max_iterations')} iterations.",
    )
    print(
        f"[ralph] reached batch iteration cap: {batch_state.get('loop_max_iterations')} (total {load_session_state(session_id).get('total_iterations')}/{load_session_state(session_id).get('total_max_iterations')})",
        file=sys.stderr,
    )


def command_supervise(args: argparse.Namespace) -> None:
    ensure_base_layout()
    session_id = current_session_id()
    if not session_id:
        print("No active Ralph session.")
        return

    state = load_session_state(session_id)
    updated_at = parse_iso(state.get("updated_at"))
    idle_minutes = 0.0
    if updated_at:
        idle_minutes = max(0.0, (datetime.now(timezone.utc) - updated_at).total_seconds() / 60.0)
    stale = idle_minutes >= args.stale_minutes
    total_limit = resolve_total_limit(
        args.total_max_iterations,
        state,
        args.max_iterations or state.get("loop_max_iterations") or 1,
    )
    batch_cap_hit = batch_limit_reached(state)
    total_cap_hit = total_limit_reached({**state, "total_max_iterations": total_limit})
    can_open_new_batch = state.get("status") == "active" and batch_cap_hit and not total_cap_hit
    report = {
        "session_id": session_id,
        "workspace_root": str(ROOT),
        "status": state.get("status"),
        "batch": state.get("loop_batch") or 0,
        "iteration": state.get("loop_iteration") or 0,
        "max_iterations": state.get("loop_max_iterations"),
        "total_iterations": state.get("total_iterations") or 0,
        "total_max_iterations": total_limit,
        "current_run": state.get("current_run_dir"),
        "current_run_active": state.get("current_run_active"),
        "next_handoff": state.get("next_handoff"),
        "idle_minutes": round(idle_minutes, 2),
        "stale": stale,
        "batch_cap_hit": batch_cap_hit,
        "total_cap_hit": total_cap_hit,
        "can_open_new_batch": can_open_new_batch,
    }
    last_snapshot = latest_snapshot_path()

    if args.json:
        report["last_checkpoint"] = str(last_snapshot) if last_snapshot else None
        print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        print(f"session_id      {report['session_id']}")
        print(f"stale           {report['stale']}")
        print(f"idle_minutes    {report['idle_minutes']}")
        print(f"batch           {report['batch']}")
        print(f"iteration       {report['iteration']}/{report['max_iterations'] or '-'}")
        print(f"total_iteration {report['total_iterations']}/{report['total_max_iterations'] or '-'}")
        print(f"current_run     {basename_or_dash(report['current_run'])}")
        print(f"run_active      {report['current_run_active']}")
        print(f"last_checkpoint {basename_or_dash(str(last_snapshot) if last_snapshot else None)}")
        print(f"batch_cap_hit   {report['batch_cap_hit']}")
        print(f"total_cap_hit   {report['total_cap_hit']}")
        print(f"new_batch_ready {report['can_open_new_batch']}")
        print(f"next_handoff    {report['next_handoff'] or '-'}")

    append_session_event(
        session_id,
        "supervisor_check",
        f"Supervisor checked session: stale={stale}",
        idle_minutes=report["idle_minutes"],
    )

    if not stale or not args.wake_on_stale:
        return

    if total_cap_hit:
        append_session_event(
            session_id,
            "risk",
            f"Supervisor did not wake Ralph because total iteration cap was reached ({report['total_iterations']}/{report['total_max_iterations']}).",
        )
        return

    append_session_event(session_id, "note", "Supervisor wake-on-stale triggered.")
    if can_open_new_batch:
        refreshed = start_loop_batch(
            session_id,
            args.max_iterations or state.get("loop_max_iterations") or 1,
            total_limit,
        )
        append_session_event(
            session_id,
            "note",
            f"Supervisor opened loop batch {refreshed.get('loop_batch')} with cap {refreshed.get('loop_max_iterations')} and total cap {refreshed.get('total_max_iterations')}.",
        )

    refreshed_state = load_session_state(session_id)
    command_loop_step(
        argparse.Namespace(
            task=refreshed_state.get("next_handoff"),
            mode=args.mode,
            model=args.model,
            profile=args.profile,
            sandbox=args.sandbox,
            json=args.json,
            skip_git_repo_check=args.skip_git_repo_check,
            full_auto=args.full_auto,
            max_iterations=refreshed_state.get("loop_max_iterations") or args.max_iterations or 1,
        )
    )


def command_close(args: argparse.Namespace) -> None:
    ensure_base_layout()
    session_id = require_current_session()
    state = load_session_state(session_id)
    state["status"] = "done"
    state["current_run_active"] = False
    if args.next_action:
        state["next_handoff"] = args.next_action
    save_session_state(session_id, state)
    append_session_event(session_id, "session_close", args.outcome, next_action=args.next_action)
    refresh_progress_file(session_id)

    CURRENT_SESSION_PATH.unlink(missing_ok=True)
    print(f"Closed session {session_id}")


def command_git_init(_: argparse.Namespace) -> None:
    ensure_base_layout()
    ensure_git_repo_initialized()
    print("Initialized git repository on branch main")


def command_commit(args: argparse.Namespace) -> None:
    ensure_base_layout()
    session_id = current_session_id()
    commit_sha = commit_worktree(args.message, session_id=session_id)
    print(f"Created commit {commit_sha[:12]}" if commit_sha else "No changes to commit.")


def command_checkpoint(args: argparse.Namespace) -> None:
    ensure_base_layout()
    session_id = require_current_session()
    command_snapshot(argparse.Namespace(label=args.label))
    command_step(
        argparse.Namespace(
            summary=args.summary or "Checkpoint completed.",
            command=args.command,
            next_action=args.next_action,
            status=args.status,
        )
    )
    print(f"Checkpoint captured for {session_id}")


def add_exec_args(
    parser: argparse.ArgumentParser,
    *,
    include_mode: bool = True,
    include_full_auto: bool = True,
) -> None:
    if include_mode:
        parser.add_argument("--mode", choices=["agent", "operator"], default="agent")
    parser.add_argument("--model")
    parser.add_argument("--profile")
    parser.add_argument("--sandbox", choices=["read-only", "workspace-write", "danger-full-access"])
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--skip-git-repo-check", action="store_true")
    if include_full_auto:
        parser.add_argument("--full-auto", dest="full_auto", action="store_true", default=None)
        parser.add_argument("--no-full-auto", dest="full_auto", action="store_false")


def add_iteration_args(
    parser: argparse.ArgumentParser,
    *,
    default_max_iterations: int | None = None,
    include_total_limit: bool = False,
) -> None:
    parser.add_argument("--max-iterations", type=int, default=default_max_iterations)
    if include_total_limit:
        parser.add_argument("--total-max-iterations", type=int)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Ralph loop context manager")
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Create Ralph context directories")
    init_parser.set_defaults(func=command_init)

    start_parser = subparsers.add_parser("start", help="Start a new Ralph session")
    start_parser.add_argument("goal")
    start_parser.add_argument("--next-action")
    start_parser.add_argument("--branch")
    start_parser.set_defaults(func=command_start)

    new_task_parser = subparsers.add_parser(
        "new-task",
        help="Start a new task with intake/bootstrap defaults and optionally run the loop immediately",
    )
    new_task_parser.add_argument("task")
    new_task_parser.add_argument("--branch")
    new_task_parser.add_argument("--run-loop", action="store_true")
    add_exec_args(new_task_parser)
    add_iteration_args(new_task_parser, default_max_iterations=8, include_total_limit=True)
    new_task_parser.set_defaults(func=command_new_task)

    note_parser = subparsers.add_parser("note", help="Record a note in the current session")
    note_parser.add_argument("kind", choices=["note", "decision", "risk", "artifact"])
    note_parser.add_argument("text")
    note_parser.set_defaults(func=command_note)

    step_parser = subparsers.add_parser("step", help="Record a step and update session state")
    step_parser.add_argument("summary")
    step_parser.add_argument("--command")
    step_parser.add_argument("--next-action")
    step_parser.add_argument("--status", choices=["active", "blocked", "done"])
    step_parser.set_defaults(func=command_step)

    snapshot_parser = subparsers.add_parser("snapshot", help="Capture workspace snapshot")
    snapshot_parser.add_argument("--label")
    snapshot_parser.set_defaults(func=command_snapshot)

    status_parser = subparsers.add_parser("status", help="Show current session status")
    status_parser.set_defaults(func=command_status)

    prompt_parser = subparsers.add_parser("prompt", help="Render the current context prompt")
    prompt_parser.add_argument("--mode", choices=["agent", "operator"], default="agent")
    prompt_parser.set_defaults(func=command_prompt)

    git_init_parser = subparsers.add_parser("git-init", help="Initialize a git repository in this workspace")
    git_init_parser.set_defaults(func=command_git_init)

    commit_parser = subparsers.add_parser("commit", help="Stage all changes and create a commit")
    commit_parser.add_argument("message")
    commit_parser.set_defaults(func=command_commit)

    ingest_parser = subparsers.add_parser("ingest-brief", help="Copy a product brief into shared project context")
    ingest_parser.add_argument("path", nargs="?")
    ingest_parser.set_defaults(func=command_ingest_brief)

    plan_parser = subparsers.add_parser("plan", help="Run a planning-only Codex turn that proposes file/module structure")
    plan_parser.add_argument("task", nargs="?")
    add_exec_args(plan_parser, include_mode=False, include_full_auto=False)
    plan_parser.set_defaults(func=command_plan)

    run_parser = subparsers.add_parser("run", help="Run Codex with the current Ralph context")
    run_parser.add_argument("task", nargs="?")
    add_exec_args(run_parser)
    run_parser.set_defaults(func=command_run)

    loop_parser = subparsers.add_parser(
        "loop", help="Keep calling Codex until the task is done, blocked, or the safety cap is reached"
    )
    loop_parser.add_argument("task", nargs="?")
    add_exec_args(loop_parser)
    add_iteration_args(loop_parser, default_max_iterations=8, include_total_limit=True)
    loop_parser.set_defaults(func=command_loop)

    loop_step_parser = subparsers.add_parser(
        "loop-step", help="Run exactly one structured loop iteration using the current session state"
    )
    loop_step_parser.add_argument("task", nargs="?")
    add_exec_args(loop_step_parser)
    add_iteration_args(loop_step_parser)
    loop_step_parser.set_defaults(func=command_loop_step)

    supervise_parser = subparsers.add_parser(
        "supervise", help="Check session liveness and optionally wake Ralph once when stale"
    )
    add_exec_args(supervise_parser)
    supervise_parser.add_argument("--stale-minutes", type=int, default=20)
    supervise_parser.add_argument("--wake-on-stale", action="store_true")
    add_iteration_args(supervise_parser, include_total_limit=True)
    supervise_parser.set_defaults(func=command_supervise)

    close_parser = subparsers.add_parser("close", help="Close the current session")
    close_parser.add_argument("outcome")
    close_parser.add_argument("--next-action")
    close_parser.set_defaults(func=command_close)

    checkpoint_parser = subparsers.add_parser("checkpoint", help="Snapshot plus step update")
    checkpoint_parser.add_argument("--label", default="checkpoint")
    checkpoint_parser.add_argument("--summary")
    checkpoint_parser.add_argument("--command")
    checkpoint_parser.add_argument("--next-action")
    checkpoint_parser.add_argument("--status", choices=["active", "blocked", "done"])
    checkpoint_parser.set_defaults(func=command_checkpoint)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
