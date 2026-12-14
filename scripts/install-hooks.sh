#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
COLLECTOR_PATH="${SCRIPT_DIR}/hook_collector.py"
PYTHON_BIN="$(command -v python3 || command -v python || true)"

if [ -z "$PYTHON_BIN" ]; then
  echo "[ERROR] Python 3.9+ not found in PATH."
  exit 1
fi

"$PYTHON_BIN" - "$COLLECTOR_PATH" "$PYTHON_BIN" <<'PY'
import json, sys
from pathlib import Path

collector = sys.argv[1]
py_bin = sys.argv[2]
config_dir = Path.home() / ".gemini" / "config"
config_dir.mkdir(parents=True, exist_ok=True)
hooks_file = config_dir / "hooks.json"

hooks = {}
if hooks_file.is_file():
    raw = hooks_file.read_text(encoding="utf-8", errors="replace").strip()
    if raw:
        hooks = json.loads(raw)

cmd = f'"{py_bin}" "{collector}"'
hooks["antigravity-eye-telemetry"] = {
    "enabled": True,
    "SessionStart": [{"type": "command", "command": cmd, "timeout": 5}],
    "PreInvocation": [{"type": "command", "command": cmd, "timeout": 5}],
    "PostInvocation": [{"type": "command", "command": cmd, "timeout": 5}],
    "PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": cmd, "timeout": 5}]}],
    "Stop": [{"type": "command", "command": cmd, "timeout": 5}],
}
hooks_file.write_text(json.dumps(hooks, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"[AntigravityEye] Telemetry hooks installed into {hooks_file}")
PY
