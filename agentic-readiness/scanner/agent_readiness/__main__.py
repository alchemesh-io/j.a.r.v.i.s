"""CLI: python -m agent_readiness [path] [--json out.json] [--html out.html] [--no-github] [--min-level N]"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .render import render_html
from .runner import run


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="agent-readiness", description="Deterministic agent-readiness scan of a repository.")
    ap.add_argument("path", nargs="?", default=".")
    ap.add_argument("--json", dest="json_out", help="Write the JSON report here.")
    ap.add_argument("--html", dest="html_out", help="Write the HTML dashboard here.")
    ap.add_argument("--no-github", action="store_true", help="Do not call the GitHub API (checks needing it become inconclusive).")
    ap.add_argument("--min-level", type=int, default=0, help="Exit 1 when the level is below this (CI gate).")
    a = ap.parse_args(argv)

    try:
        report = run(Path(a.path), use_github=not a.no_github)
    except FileNotFoundError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    for w in report["warnings"]:
        print(f"warning: {w}", file=sys.stderr)
    if a.json_out:
        Path(a.json_out).write_text(json.dumps(report, indent=2))
    if a.html_out:
        Path(a.html_out).write_text(render_html(report))

    s = report["summary"]
    print(f"{report['repository']} @ {report['commit']}  kinds={','.join(report['kinds'])}")
    print(
        f"Level {report['level']} ({report['level_name']})  ·  gates cleared: {report['gates_cleared']}  ·  {s['passed']}/{s['applicable']} applicable checks pass"
    )
    print(f"{'Lvl':<4}{'App':>5}{'Dec':>5}{'Fail':>6}{'Cov':>7}{'Fail%':>7}  Verdict")
    for lv in report["levels"]:
        cov = f"{lv['coverage']:.0%}" if lv["coverage"] is not None else "–"
        fr = f"{lv['failure_rate']:.0%}" if lv["failure_rate"] is not None else "–"
        print(f"L{lv['level']:<3}{lv['applicable']:>5}{lv['decided']:>5}{lv['failed']:>6}{cov:>7}{fr:>7}  {lv['verdict']}")
    return 1 if report["level"] < a.min_level else 0


if __name__ == "__main__":
    sys.exit(main())
