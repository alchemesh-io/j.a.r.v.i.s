"""CLI entrypoint for `python3 -m workunits check`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .model import default_work_units_root, load_work_units, validate_work_units


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m workunits",
        description="Validate architecture work units against the Python model.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    check_p = sub.add_parser("check", help="Validate all work units.")
    check_p.add_argument(
        "--root",
        type=Path,
        default=default_work_units_root(),
        help="Path to architecture/work-units/ directory.",
    )

    list_p = sub.add_parser("list", help="List loaded work units.")
    list_p.add_argument(
        "--root",
        type=Path,
        default=default_work_units_root(),
        help="Path to architecture/work-units/ directory.",
    )

    args = parser.parse_args(argv)
    if args.command == "check":
        errors = validate_work_units(args.root)
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        units, _ = load_work_units(args.root)
        print(f"OK: validated {len(units)} work unit(s) in {args.root}")
        return 0

    if args.command == "list":
        units, errors = load_work_units(args.root)
        if errors:
            for err in errors:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        for unit in units:
            print(f"{unit.id}\t{unit.kind.value}\t{unit.status.value}\t{unit.title}")
        return 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
