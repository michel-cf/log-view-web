#!/usr/bin/env bash
set -euo pipefail

SKIP_GO=false
for arg in "$@"; do
  case "$arg" in
    --skip-go)
      SKIP_GO=true
      ;;
    *)
      echo "Unknown option: $arg"
      echo "Usage: $0 [--skip-go]"
      exit 1
      ;;
  esac
done

# Resolve repository root regardless of where the script is called from
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

echo "========================================"
echo "1/5 Running Python tests (pytest)..."
echo "========================================"
./.venv/bin/pytest

echo "========================================"
echo "2/5 Running Frontend unit tests..."
echo "========================================"
(cd src/frontend && npm test)

if [ "$SKIP_GO" = true ]; then
  echo "========================================"
  echo "3/5 Skipping Go Agent tests (--skip-go)"
  echo "========================================"
else
  echo "========================================"
  echo "3/5 Running Go Agent tests..."
  echo "========================================"
  (cd agent && make test)
fi

echo "========================================"
echo "4/5 Building Frontend production assets..."
echo "========================================"
(cd src/frontend && npm run build)

echo "========================================"
echo "5/5 Running Playwright E2E tests..."
echo "========================================"
(cd src/frontend && PYTHON_BIN="$REPO_ROOT/.venv/bin/python" npm run test:browser)

echo ""
echo "✅ All test suites passed!"
