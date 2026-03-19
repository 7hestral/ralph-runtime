from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .core import (
    ROOT,
    latest_snapshot_path,
    load_session_state,
    read_jsonl,
    session_events_path,
)


@dataclass
class PromptContext:
    session_state: dict[str, Any]
    events: list[dict[str, Any]]
    latest_snapshot: str | None


def build_context(session_id: str) -> PromptContext:
    state = load_session_state(session_id)
    events = read_jsonl(session_events_path(session_id))
    snapshot_path = latest_snapshot_path()
    return PromptContext(
        session_state=state,
        events=events,
        latest_snapshot=(snapshot_path.relative_to(ROOT).as_posix() if snapshot_path else None),
    )


def build_prompt(context: PromptContext) -> str:
    state = context.session_state
    next_handoff = str(state.get("next_handoff") or "").strip()
    lines = [
        "# Ralph Context",
        "",
        f"- id: {state['id']}",
        f"- status: {state['status']}",
        f"- goal: {state['goal']}",
    ]

    if next_handoff:
        lines.append(f"- next_handoff: {next_handoff}")
    if state.get("branch"):
        lines.append(f"- branch: {state['branch']}")

    lines.extend(
        [
            "",
            "## Control Files",
            "- Workspace files are the source of truth.",
            "- agent rules: `AGENTS.md`",
            "- human status: `progress.md`",
            "- shared brief: `.ralph/shared/project_brief.md`",
            "- shared memory: `.ralph/shared/working_memory.md`",
            "- repo docs: inspect `PRODUCT_POSITIONING.md` or `docs/` when relevant",
        ]
    )

    lines.extend(["", "## Recent Events"])

    if context.events:
        for event in context.events[-3:]:
            lines.append(f"- [{event['timestamp']}] {event['type']}: {event['text']}")
    else:
        lines.append("- No events recorded yet.")

    lines.extend(["", "## Latest Snapshot", f"- {context.latest_snapshot or 'No snapshots yet.'}"])

    return "\n".join(lines).strip() + "\n"


def build_codex_prompt(context: PromptContext, task: str | None, mode: str) -> str:
    lines = [build_prompt(context).rstrip(), "", "## Execution Contract"]
    lines.extend(
        [
            "- You are running via `codex exec` inside this repository.",
            "- Use the workspace as the source of truth.",
            "- Read files directly instead of relying on long prompt context.",
            "- Keep `.ralph` updated only with durable decisions, risks, and artifacts.",
            "- After meaningful progress, run a Ralph checkpoint.",
            "",
            "## TDD Contract",
            "- When editing code, add or update the smallest relevant test first when practical.",
            "- Run the smallest relevant test command for the slice you changed.",
            "- Do not claim completion without reporting tests run, or why tests were not possible.",
        ]
    )

    if task:
        lines.extend(["", "## Current Task", task.strip()])
    else:
        lines.extend(
            [
                "",
                "## Current Task",
                "Continue developing this repository from the current goal and next_handoff.",
            ]
        )

    return "\n".join(lines).strip() + "\n"


def build_loop_codex_prompt(
    context: PromptContext, task: str | None, mode: str, iteration: int, max_iterations: int
) -> str:
    lines = [build_codex_prompt(context, task, mode).rstrip()]
    lines.extend(
        [
            "",
            "## Ralph Loop Contract",
            f"- This is iteration {iteration} of at most {max_iterations}.",
            "- Use the previous handoff as guidance, not as a rigid state machine.",
            "- Decide what to do from repo reality: planning, refactoring, implementing, or ending are all allowed if justified.",
            "- If the overall task is blocked by an external dependency or missing input, return `status = blocked`.",
            "- If the next sensible move is planning, do not force code changes.",
            "- If the next sensible move is refactoring, prefer protection tests first, then structural cleanup, then stop.",
            "- If the next sensible move is implementation, make the smallest real code change that moves the task forward.",
            "- The summary must describe work actually completed in this turn.",
            "- `next_handoff` must be 2 to 4 short sentences in plain language for the next Ralph agent.",
            "- In `next_handoff`, say whether the next turn should mostly plan, refactor, implement, or end, and explain why.",
            "- Make `next_handoff` concrete: refer to module boundaries, unfinished extraction, redundant code, or why the current structure is already good enough.",
            "- Your `tests_added` must list new or changed tests created in this iteration.",
            "- Your `tests_run` must list the exact test commands or checks executed in this iteration.",
            "- Your `tdd_notes` must briefly explain the testing path, or why tests were not possible.",
            "- Set `should_commit = true` when this iteration reaches a meaningful milestone worth committing.",
            "- If `should_commit = true`, provide a concrete `commit_message`.",
            "- Include only new decisions, risks, and artifacts produced in this iteration.",
            "- `next_handoff` is the main handoff to the next Ralph agent. Write it so the next turn can pivot cleanly.",
            "- Return only the structured response required by the schema.",
        ]
    )
    return "\n".join(lines).strip() + "\n"


def build_plan_codex_prompt(context: PromptContext, task: str | None) -> str:
    lines = [build_prompt(context).rstrip()]
    lines.extend(
        [
            "",
            "## Planner Contract",
            "- Do not edit repository files in this turn.",
            "- Inspect the workspace directly and produce the smallest concrete next step.",
            "- Call out the proposed write scope explicitly.",
            "- Prefer simpler boundaries over elaborate architecture plans.",
            "",
            "## Planning Task",
            task.strip()
            if task
            else "Review the current goal and next_handoff, then propose the smallest useful next step.",
            "",
            "## Output Contract",
            "- Return only the structured response required by the schema.",
        ]
    )
    return "\n".join(lines).strip() + "\n"
