#!/usr/bin/env python3
"""CLI helper for local j.a.r.v.i.s development environment setup and smoke checks."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

REQUIRED_TOOLS = ("python3", "git", "bash")
OPTIONAL_TOOLS = ("uv", "gh", "ruff", "mypy", "node", "npm", "docker")


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[5]


def cmd_doctor() -> int:
    missing_required = []
    print("Toolchain doctor for j.a.r.v.i.s:")
    for tool in REQUIRED_TOOLS:
        path = shutil.which(tool)
        status = f"OK ({path})" if path else "MISSING [required]"
        print(f"  {tool:<10} {status}")
        if not path:
            missing_required.append(tool)
    for tool in OPTIONAL_TOOLS:
        path = shutil.which(tool)
        status = f"OK ({path})" if path else "missing [optional]"
        print(f"  {tool:<10} {status}")
    return 1 if missing_required else 0


def cmd_smoke() -> int:
    root = _repo_root()
    check_sh = root / "scripts" / "check.sh"
    if not check_sh.is_file():
        print(f"ERROR: {check_sh} not found", file=sys.stderr)
        return 1
    proc = subprocess.run(["bash", str(check_sh)], cwd=str(root), check=False)
    return proc.returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="j.a.r.v.i.s local dev environment CLI")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="Check local toolchain prerequisites")
    sub.add_parser("smoke", help="Run repository smoke checks (scripts/check.sh)")
    args = parser.parse_args(argv)
    if args.command == "doctor":
        return cmd_doctor()
    if args.command == "smoke":
        return cmd_smoke()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
