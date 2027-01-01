"""`python -m architecture_builder`, configured by BUILDER_* environment variables."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading
from pathlib import Path

# In the image `workunits` is on PYTHONPATH; in a checkout it lives in the governance referential.
try:
    import workunits  # noqa: F401
except ModuleNotFoundError:
    sys.path.append(
        str(
            Path(__file__).resolve().parents[3]
            / "governance/design-architecture/architecture/work-units"
        )
    )

from .config import ConfigError, load_settings
from .server import BuilderServer


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m architecture_builder", description=__doc__)
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        settings = load_settings()
    except ConfigError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2

    server = BuilderServer((args.host, args.port), settings)

    def shutdown(*_: object) -> None:
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    logging.getLogger("architecture_builder").info("listening on %s:%d", args.host, args.port)
    server.serve_forever()
    server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
