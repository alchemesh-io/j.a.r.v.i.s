"""Renders the JSON report as a self-contained HTML dashboard. All numbers come from the report; the page
computes nothing that changes a result (it only re-runs the level rule for the 'what-if' fix ladder)."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

TEMPLATE = Path(__file__).with_name("dashboard.html")


def render_html(report: dict[str, Any]) -> str:
    data = json.dumps(report).replace("</", "<\\/")
    return TEMPLATE.read_text().replace("/*__REPORT__*/null", data).replace("__TITLE__", html.escape(report["repository"]))
