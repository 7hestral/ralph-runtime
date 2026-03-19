# AGENTS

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
