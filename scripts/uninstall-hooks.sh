#!/usr/bin/env bash
set -euo pipefail

PYTHON_BIN="$(command -v python3 || command -v python || true)"
if [ -z "$PYTHON_BIN" ]; then
  echo "[ERROR] Python 3.9+ not found in PATH."
  exit 1
fi

"$PYTHON_BIN" - <<'PY'
import json
from pathlib import Path

config_dir = Path.home() / ".gemini" / "config"
config_dir.mkdir(parents=True, exist_ok=True)
(config_dir / ".antigravity_eye_hooks_disabled").write_text("1", encoding="utf-8")

hooks_file = config_dir / "hooks.json"
if not hooks_file.is_file():
    print("[AntigravityEye] hooks.json not found. Opt-out recorded.")
    raise SystemExit(0)

raw = hooks_file.read_text(encoding="utf-8", errors="replace").strip()
if not raw:
    raise SystemExit(0)

hooks = json.loads(raw)
if isinstance(hooks, dict) and "antigravity-eye-telemetry" in hooks:
    del hooks["antigravity-eye-telemetry"]
    hooks_file.write_text(json.dumps(hooks, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"[AntigravityEye] Telemetry hooks removed from {hooks_file}")
PY
