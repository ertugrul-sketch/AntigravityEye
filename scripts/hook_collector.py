from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict


def _extract_target(args: Any) -> str:
    if not isinstance(args, dict):
        return ""
    for key in ("Path", "AbsolutePath", "TargetFile", "CommandLine", "query", "Url", "Role", "TypeName"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()[:260]
    return ""


def main() -> None:
    try:
        raw = sys.stdin.read()
        data = json.loads(raw) if raw.strip() else {}
        if not isinstance(data, dict):
            data = {}

        env_target = os.environ.get("ANTIGRAVITY_EYE_EVENTS_FILE", "").strip()
        events_file = Path(env_target) if env_target else (Path.home() / ".gemini" / "config" / "antigravity_eye_events.jsonl")
        events_file.parent.mkdir(parents=True, exist_ok=True)

        tool_call = data.get("toolCall") if isinstance(data.get("toolCall"), dict) else {}
        tool_args: Dict[str, Any] = tool_call.get("args") if isinstance(tool_call.get("args"), dict) else {}
        record = {
            "ts_ns": time.time_ns(),
            "ts_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "source": "hook",
            "kind": "hook",
            "event": data.get("hookEventName", ""),
            "conversation_id": data.get("conversationId", ""),
            "model": data.get("modelName", ""),
            "tool": tool_call.get("name", ""),
            "target": _extract_target(tool_args),
            "args": tool_args,
            "cwd": data.get("cwd", ""),
            "step_idx": data.get("stepIdx"),
            "invocation_num": data.get("invocationNum"),
            "termination_reason": data.get("terminationReason", ""),
            "error": data.get("error", ""),
        }
        with events_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception:
        pass
    sys.stdout.write("{}")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
