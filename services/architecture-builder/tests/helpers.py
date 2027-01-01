"""Puts the service and the front matter parser on the path, however the tests are started."""

import sys
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
for folder in (
    SERVICE,
    SERVICE / "tests",
    SERVICE.parents[1] / "governance/design-architecture/architecture/work-units",
):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
