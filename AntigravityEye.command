#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "=================================================="
echo "  AntigravityEye - Local Observability Dashboard"
echo "  Starting on http://127.0.0.1:8765"
echo "=================================================="

if command -v python3 >/dev/null 2>&1; then
  exec python3 backend/server.py "$@"
elif command -v python >/dev/null 2>&1; then
  exec python backend/server.py "$@"
else
  echo "[ERROR] Python 3.9+ not found in PATH. Please install Python 3.9+."
  read -r -p "Press Enter to exit..."
  exit 1
fi
