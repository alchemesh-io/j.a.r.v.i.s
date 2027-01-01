---
name: local-dev-env
description: Use when setting up, diagnosing, or running the local j.a.r.v.i.s toolchain and governance verification environment via local_dev_cli.py.
metadata:
  version: "0.1.0"
---

# Local Development Environment (`local-dev-env`)

Use the bundled CLI script `scripts/local_dev_cli.py` to check local prerequisites and run deterministic smoke checks for `j.a.r.v.i.s`.

## Commands

- **Check toolchain prerequisites** (`python3`, `uv`, `git`, `gh`, `ruff`, `mypy`, `node`, `npm`, `docker`):
  ```bash
  python3 plugins/local-dev/skills/local-dev-env/scripts/local_dev_cli.py doctor
  ```
- **Run full local smoke check** (`bash scripts/check.sh`):
  ```bash
  python3 plugins/local-dev/skills/local-dev-env/scripts/local_dev_cli.py smoke
  ```

## Safety & Invariants

- Never commit `.env` files, tokens, or private keys.
- Prefer pinned tooling via `make bootstrap` (`uv sync --frozen`).
