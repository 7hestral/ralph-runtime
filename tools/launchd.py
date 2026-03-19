#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from html import escape
from pathlib import Path


TOOL_PATH = Path(__file__).resolve()
DEFAULT_RUNTIME_ROOT = TOOL_PATH.parents[1]
RUNTIME_ROOT = Path(os.environ.get("RALPH_RUNTIME_ROOT", str(DEFAULT_RUNTIME_ROOT))).resolve()
ROOT = Path(os.environ.get("RALPH_WORKSPACE_ROOT", str(RUNTIME_ROOT.parent))).resolve()
SCRIPT_PATH = RUNTIME_ROOT / "scripts" / "ralph.sh"


def slugify(value: str) -> str:
    chars: list[str] = []
    for char in value.lower():
        if char.isalnum():
            chars.append(char)
        elif chars and chars[-1] != "-":
            chars.append("-")
    return "".join(chars).strip("-") or "ralph"


def default_label() -> str:
    return f"com.codex.ralph.{slugify(ROOT.name)}"


def default_launch_agents_dir() -> Path:
    return Path.home() / "Library" / "LaunchAgents"


def default_log_dir() -> Path:
    return ROOT / ".ralph" / "launchd"


def planned_paths(args: argparse.Namespace) -> tuple[str, Path, Path]:
    output_dir = Path(args.output_dir).expanduser() if getattr(args, "output_dir", None) else default_launch_agents_dir()
    log_dir = Path(args.log_dir).expanduser() if getattr(args, "log_dir", None) else default_log_dir()
    label = args.label or default_label()
    return label, output_dir / f"{label}.plist", log_dir


def build_supervise_program_args(args: argparse.Namespace) -> list[str]:
    program_args = [
        str(SCRIPT_PATH),
        "supervise",
        "--stale-minutes",
        str(args.stale_minutes),
        "--wake-on-stale",
    ]
    if args.max_iterations is not None:
        program_args.extend(["--max-iterations", str(args.max_iterations)])
    if args.total_max_iterations is not None:
        program_args.extend(["--total-max-iterations", str(args.total_max_iterations)])
    if args.model:
        program_args.extend(["--model", args.model])
    if args.profile:
        program_args.extend(["--profile", args.profile])
    if args.sandbox:
        program_args.extend(["--sandbox", args.sandbox])
    return program_args


def render_plist(
    *,
    label: str,
    program_args: list[str],
    interval_seconds: int,
    stdout_path: Path,
    stderr_path: Path,
) -> str:
    program_args_xml = "\n".join(f"      <string>{escape(value)}</string>" for value in program_args)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
  <dict>
    <key>Label</key>
    <string>{escape(label)}</string>
    <key>ProgramArguments</key>
    <array>
{program_args_xml}
    </array>
    <key>WorkingDirectory</key>
    <string>{escape(str(ROOT))}</string>
    <key>EnvironmentVariables</key>
    <dict>
      <key>RALPH_WORKSPACE_ROOT</key>
      <string>{escape(str(ROOT))}</string>
      <key>RALPH_RUNTIME_ROOT</key>
      <string>{escape(str(RUNTIME_ROOT))}</string>
    </dict>
    <key>RunAtLoad</key>
    <true/>
    <key>StartInterval</key>
    <integer>{interval_seconds}</integer>
    <key>StandardOutPath</key>
    <string>{escape(str(stdout_path))}</string>
    <key>StandardErrorPath</key>
    <string>{escape(str(stderr_path))}</string>
  </dict>
</plist>
"""


def write_plist(args: argparse.Namespace) -> Path:
    label, plist_path, log_dir = planned_paths(args)
    plist_path.parent.mkdir(parents=True, exist_ok=True)
    log_dir.mkdir(parents=True, exist_ok=True)
    plist_path.write_text(
        render_plist(
            label=label,
            program_args=build_supervise_program_args(args),
            interval_seconds=args.interval_minutes * 60,
            stdout_path=log_dir / f"{label}.out.log",
            stderr_path=log_dir / f"{label}.err.log",
        )
    )
    return plist_path


def command_print(args: argparse.Namespace) -> None:
    label, _plist_path, log_dir = planned_paths(args)
    print(
        render_plist(
            label=label,
            program_args=build_supervise_program_args(args),
            interval_seconds=args.interval_minutes * 60,
            stdout_path=log_dir / f"{label}.out.log",
            stderr_path=log_dir / f"{label}.err.log",
        )
    )


def command_install(args: argparse.Namespace) -> None:
    if args.dry_run:
        _label, plist_path, _log_dir = planned_paths(args)
        print(f"would write: {plist_path}")
        print(f"would run: launchctl unload {plist_path}")
        print(f"would run: launchctl load {plist_path}")
        return

    plist_path = write_plist(args)
    if args.load:
        subprocess.run(["launchctl", "unload", str(plist_path)], check=False)
        completed = subprocess.run(["launchctl", "load", str(plist_path)], check=False)
        if completed.returncode != 0:
            raise SystemExit(f"launchctl load failed for {plist_path}")
    print(plist_path)


def command_uninstall(args: argparse.Namespace) -> None:
    output_dir = Path(args.output_dir).expanduser() if args.output_dir else default_launch_agents_dir()
    label = args.label or default_label()
    plist_path = output_dir / f"{label}.plist"
    if args.dry_run:
        print(f"would run: launchctl unload {plist_path}")
        print(f"would remove: {plist_path}")
        return

    subprocess.run(["launchctl", "unload", str(plist_path)], check=False)
    plist_path.unlink(missing_ok=True)
    print(f"Removed {plist_path}")


def command_managed_start(args: argparse.Namespace) -> None:
    new_task_cmd = [
        str(SCRIPT_PATH),
        "new-task",
        args.task,
        "--run-loop",
        "--max-iterations",
        str(args.max_iterations),
    ]
    if args.total_max_iterations is not None:
        new_task_cmd.extend(["--total-max-iterations", str(args.total_max_iterations)])
    if args.model:
        new_task_cmd.extend(["--model", args.model])
    if args.profile:
        new_task_cmd.extend(["--profile", args.profile])
    if args.sandbox:
        new_task_cmd.extend(["--sandbox", args.sandbox])
    if args.dry_run:
        print("would run:")
        print(" ".join(new_task_cmd))
        _label, plist_path, _log_dir = planned_paths(args)
        print(f"would install launchd plist: {plist_path}")
        print(f"would load with interval {args.interval_minutes} minutes")
        return

    env = {
        **os.environ,
        "RALPH_WORKSPACE_ROOT": str(ROOT),
        "RALPH_RUNTIME_ROOT": str(RUNTIME_ROOT),
    }
    completed = subprocess.run(new_task_cmd, env=env, check=False)
    if completed.returncode != 0:
        raise SystemExit(completed.returncode)
    command_install(args)


def add_supervise_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--label")
    parser.add_argument("--interval-minutes", type=int, default=10)
    parser.add_argument("--stale-minutes", type=int, default=20)
    parser.add_argument("--max-iterations", type=int, default=6)
    parser.add_argument("--total-max-iterations", type=int, default=24)
    parser.add_argument("--model")
    parser.add_argument("--profile")
    parser.add_argument("--sandbox", choices=["read-only", "workspace-write", "danger-full-access"])
    parser.add_argument("--output-dir")
    parser.add_argument("--log-dir")
    parser.add_argument("--dry-run", action="store_true")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="launchd helpers for Ralph supervisor")
    subparsers = parser.add_subparsers(dest="command", required=True)

    print_parser = subparsers.add_parser("print", help="Print a launchd plist for Ralph supervisor")
    add_supervise_args(print_parser)
    print_parser.set_defaults(func=command_print)

    install_parser = subparsers.add_parser("install", help="Write and optionally load a launchd plist")
    add_supervise_args(install_parser)
    install_parser.add_argument("--load", dest="load", action="store_true", default=True)
    install_parser.add_argument("--no-load", dest="load", action="store_false")
    install_parser.set_defaults(func=command_install)

    uninstall_parser = subparsers.add_parser("uninstall", help="Unload and remove a launchd plist")
    uninstall_parser.add_argument("--label")
    uninstall_parser.add_argument("--output-dir")
    uninstall_parser.add_argument("--dry-run", action="store_true")
    uninstall_parser.set_defaults(func=command_uninstall)

    managed_start_parser = subparsers.add_parser(
        "managed-start",
        help="Start a Ralph task now and install/load launchd supervisor in one step",
    )
    managed_start_parser.add_argument("task")
    add_supervise_args(managed_start_parser)
    managed_start_parser.set_defaults(func=command_managed_start)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if getattr(args, "interval_minutes", 1) < 1:
        raise SystemExit("--interval-minutes must be at least 1")
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
