# Single entry point: every target is what CI runs. `make check` is the pull-request gate.
.PHONY: bootstrap test cov lint fmt types security check scan clean
UV ?= uv
# Enforced level of the self-scan. Raise to 5 once the two human steps in docs/specs/self-scan-level-5.md are done.
MIN_LEVEL ?= 4

bootstrap:  ## install the pinned toolchain dependencies from uv.lock
	$(UV) sync --frozen

test:  ## unit tests
	$(UV) run --no-sync python -m unittest discover -s tests

cov:  ## unit tests with branch coverage; fails below the floor in pyproject.toml
	$(UV) run --no-sync coverage run -m unittest discover -s tests
	$(UV) run --no-sync coverage report

lint:  ## lint, format check, strict types
	$(UV) run --no-sync ruff check .
	$(UV) run --no-sync ruff format --check .
	$(UV) run --no-sync mypy

fmt:  ## apply formatting and safe lint fixes
	$(UV) run --no-sync ruff format .
	$(UV) run --no-sync ruff check . --fix

security:  ## static security analysis, secret scan, dependency audit
	$(UV) run --no-sync bandit -q -r agent_readiness -ll
	git ls-files -z | xargs -0 $(UV) run --no-sync detect-secrets-hook --baseline .secrets.baseline
	$(UV) export --frozen --no-hashes -q -o .venv/audit-requirements.txt
	$(UV) run --no-sync pip-audit --disable-pip --no-deps -r .venv/audit-requirements.txt

check: lint cov security  ## everything the pull-request gate runs

scan:  ## the scanner scanning itself, failing below MIN_LEVEL
	$(UV) run --no-sync python -m agent_readiness . --json /tmp/self-scan.json --min-level $(MIN_LEVEL)

clean:
	rm -rf .venv .mypy_cache .ruff_cache .coverage
