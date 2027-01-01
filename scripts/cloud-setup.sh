#!/usr/bin/env bash
# Idempotent setup script for Ubuntu cloud sessions (e.g., claude --cloud)
# and fresh local developer checkouts. Cached by cloud environments at startup.

set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

echo "==> Checking base toolchain"
python3 --version
git --version

# Install Python dependencies only when manifests exist
if [ -f "$REPO_ROOT/requirements-dev.txt" ]; then
  echo "==> Installing Python dev dependencies from requirements-dev.txt"
  python3 -m pip install --quiet -r "$REPO_ROOT/requirements-dev.txt"
elif [ -f "$REPO_ROOT/pyproject.toml" ]; then
  echo "==> Installing Python package in editable mode"
  python3 -m pip install --quiet -e ".[dev]" || python3 -m pip install --quiet -e .
fi

# Install Node dependencies only when ui/package.json exists
if [ -f "$REPO_ROOT/ui/package.json" ]; then
  echo "==> Installing UI dependencies"
  if [ -f "$REPO_ROOT/ui/package-lock.json" ]; then
    npm --prefix ui ci
  else
    npm --prefix ui install
  fi
fi

echo "==> Verifying fresh checkout with scripts/check.sh"
bash "$REPO_ROOT/scripts/check.sh"
