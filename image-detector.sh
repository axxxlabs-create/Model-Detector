#!/usr/bin/env bash
set -euo pipefail
APP_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$APP_DIR"
if [[ -x "$APP_DIR/.venv/bin/python" ]]; then
  APP_PYTHON="$APP_DIR/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  APP_PYTHON="$(command -v python3)"
else
  APP_PYTHON="$(command -v python)"
fi
exec "$APP_PYTHON" -m imagedetector.cli "${@:-status}"
