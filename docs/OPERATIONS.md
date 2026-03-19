# Ralph Toolkit Operations

## Quickstart

```bash
scripts/ralph.sh new-task "Build provider + CLI integration" \
  --run-loop \
  --max-iterations 6 \
  --total-max-iterations 24
```

Loop turns are self-directed:
- `plan`: inspect the repo and choose the next concrete slice
- `refactor`: reshape structure first, under test protection
- `implement`: make the next behavior change
- `end`: stop only when the task is actually complete

File split:
- `AGENTS.md` holds stable repo-level operating rules
- `progress.md` is the human-readable status page
- `.ralph/` remains the machine control plane

## Supervisor

Manual one-shot check:

```bash
scripts/ralph.sh supervise --stale-minutes 20
```

Wake Ralph when stale:

```bash
scripts/ralph.sh supervise \
  --stale-minutes 20 \
  --wake-on-stale \
  --max-iterations 6 \
  --total-max-iterations 24
```

Semantics:

- `--max-iterations`: cap per loop batch
- `--total-max-iterations`: cap across all batches in the session
- when a batch cap is exhausted but total cap remains, supervisor can open a fresh batch automatically
- supervisor does not decide plan vs refactor vs implement; the loop result does

## launchd

Print a plist:

```bash
scripts/ralph.sh launchd-print \
  --label com.example.ralph.demo \
  --interval-minutes 10 \
  --stale-minutes 20 \
  --max-iterations 6 \
  --total-max-iterations 24
```

Install and load a launch agent:

```bash
scripts/ralph.sh launchd-install \
  --label com.example.ralph.demo \
  --interval-minutes 10 \
  --stale-minutes 20 \
  --max-iterations 6 \
  --total-max-iterations 24
```

Remove it:

```bash
scripts/ralph.sh launchd-uninstall --label com.example.ralph.demo
```

## One-Click Managed Start

This starts the task immediately and installs/loads a launchd supervisor:

```bash
scripts/ralph.sh managed-start "Build provider + CLI integration" \
  --label com.example.ralph.demo \
  --interval-minutes 10 \
  --stale-minutes 20 \
  --max-iterations 6 \
  --total-max-iterations 24
```

Dry run:

```bash
scripts/ralph.sh managed-start "Build provider + CLI integration" \
  --dry-run
```

## Notes For Other Agents

- Prefer `scripts/ralph.sh` as the single shell entrypoint.
- Use `managed-start` when you want "start now + keep supervising".
- Use `launchd-print` in review flows where you want the plist content without installing it.
- Use `supervise` directly when a scheduler already exists elsewhere.
- Inspect repo files directly; prompt context is intentionally short.
