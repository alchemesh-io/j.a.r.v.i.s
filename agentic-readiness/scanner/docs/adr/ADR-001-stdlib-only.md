# ADR-001: Runtime depends on the Python standard library only

- Status: accepted
- Context: the scanner runs against arbitrary repositories, in CI and on laptops, often without network access to a package index. A scanner that needs a dependency installed before it can scan adds a failure mode and a supply-chain surface to the tool that audits both.
- Decision: `dependencies = []`. Development tools (ruff, mypy, coverage, bandit, pip-audit, detect-secrets) live in the `dev` dependency group, locked in `uv.lock`.
- Consequences: YAML is parsed with targeted patterns, not a YAML library, so unusual layouts can be missed (tier B, confidence `medium`). The cost is accepted and documented in the README.
