"""`python -m architecture_builder --config repositories.toml`."""

from __future__ import annotations

import argparse
import logging
import os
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

from .config import ConfigError, load_config
from .server import BuilderServer
from .store import Store


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m architecture_builder", description=__doc__)
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(os.environ.get("BUILDER_CONFIG", "repositories.toml")),
        help="repository declarations (env: BUILDER_CONFIG)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="address to listen on")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        config = load_config(args.config)
    except ConfigError as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 2

    store = Store(config)
    server = BuilderServer((args.host, args.port), store)
    stop = threading.Event()
    threading.Thread(target=store.run, args=(stop,), daemon=True).start()

    def shutdown(*_: object) -> None:
        stop.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    logging.getLogger("architecture_builder").info("listening on %s:%d", args.host, args.port)
    server.serve_forever()
    server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
