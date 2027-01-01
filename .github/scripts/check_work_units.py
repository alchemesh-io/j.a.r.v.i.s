#!/usr/bin/env python3
"""Check 6: Work units validation (`python3 -m workunits check` + unit tests)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent.parent
WORK_UNITS_ROOT = REPO_ROOT / "governance" / "design-architecture" / "architecture" / "work-units"


def main() -> int:
    env = os.environ.copy()
    existing_pp = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = (
        f"{WORK_UNITS_ROOT}{os.pathsep}{existing_pp}" if existing_pp else str(WORK_UNITS_ROOT)
    )

    check_proc = subprocess.run(
        [sys.executable, "-m", "workunits", "check"],
        cwd=str(REPO_ROOT),
        env=env,
        check=False,
    )
    if check_proc.returncode != 0:
        return check_proc.returncode

    test_proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "unittest",
            "discover",
            "-s",
            str(WORK_UNITS_ROOT / "tests"),
            "-v",
        ],
        cwd=str(REPO_ROOT),
        env=env,
        check=False,
    )
    return test_proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
