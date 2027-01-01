#!/usr/bin/env bash
# Single-command verification runner for local sessions, cloud sessions, and CI.
# Runs every fast deterministic check (< 2 minutes) from a fresh Ubuntu clone,
# executes every check rather than stopping at the first failure, and prints
# a concise summary of what failed.

set -u

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

FAILED=()
TOTAL=0

run_check() {
  local label="$1"
  shift
  TOTAL=$((TOTAL + 1))
  echo "==> ${label}"
  if ! "$@"; then
    FAILED+=("$label")
  fi
}

# 1. Governance referential checks (OKF v0.3, links, forcing functions, indexes/logs, descriptions, workunits, plugins/harness)
run_check "governance: okf-frontmatter" python3 .github/scripts/check_okf_frontmatter.py
run_check "governance: link-integrity" python3 .github/scripts/check_link_integrity.py
run_check "governance: forcing-functions" python3 .github/scripts/check_forcing_functions.py
run_check "governance: index-log-freshness" python3 .github/scripts/check_index_log_freshness.py
run_check "governance: description-limits" python3 .github/scripts/check_description_limits.py
run_check "governance: work-units" python3 .github/scripts/check_work_units.py
run_check "governance: plugin-integrity" python3 .github/scripts/check_plugin_integrity.py

# 2. Repository acceptance tests (always run; protected by CODEOWNERS)
if [ -d "$REPO_ROOT/tests/acceptance" ]; then
  run_check "acceptance: tests/acceptance" python3 -m unittest discover -s tests/acceptance -v
fi

# 3. Auto-discovered Python unit tests for future code directories (libs/, bridges/, services/)
for code_dir in libs bridges services; do
  if [ -d "$REPO_ROOT/$code_dir" ] && find "$REPO_ROOT/$code_dir" -maxdepth 4 -name 'test_*.py' -print -quit | grep -q .; then
    if command -v pytest >/dev/null 2>&1; then
      run_check "python-tests: $code_dir" pytest -q "$code_dir"
    else
      while IFS= read -r test_dir; do
        rel_dir="${test_dir#"$REPO_ROOT"/}"
        run_check "python-tests: $rel_dir" python3 -m unittest discover -s "$test_dir" -p "test_*.py" -v
      done < <(find "$REPO_ROOT/$code_dir" -maxdepth 4 -name 'test_*.py' -exec dirname {} \; | sort -u)
    fi
  fi
done

# 4. Auto-discovered Node/UI tests when ui/package.json defines a test script
if [ -f "$REPO_ROOT/ui/package.json" ]; then
  UI_PKG_STATUS=0
  python3 -c '
import json, sys
try:
    with open("ui/package.json", encoding="utf-8") as fh:
        pkg = json.load(fh)
    if not isinstance(pkg, dict):
        print("ERROR: ui/package.json must be a JSON object.", file=sys.stderr)
        sys.exit(2)
except Exception as exc:
    print(f"ERROR: invalid ui/package.json: {exc}", file=sys.stderr)
    sys.exit(2)
scripts = pkg.get("scripts")
if scripts is not None and not isinstance(scripts, dict):
    print("ERROR: ui/package.json `scripts` must be a JSON object.", file=sys.stderr)
    sys.exit(2)
sys.exit(0 if "test" in (scripts or {}) else 1)
' || UI_PKG_STATUS=$?
  if [ "$UI_PKG_STATUS" -eq 0 ]; then
    run_check "ui-tests: ui/" npm --prefix ui test -- --run
  elif [ "$UI_PKG_STATUS" -ne 1 ]; then
    TOTAL=$((TOTAL + 1))
    FAILED+=("ui-tests: ui/package.json validation")
  fi
fi

if [ "${#FAILED[@]}" -gt 0 ]; then
  echo ""
  echo "FAILED (${#FAILED[@]}/${TOTAL}):"
  for item in "${FAILED[@]}"; do
    echo "  - $item"
  done
  exit 1
fi

echo ""
echo "ALL ${TOTAL} CHECKS PASSED."
