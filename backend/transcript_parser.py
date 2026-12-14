from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
DEMO_BRAIN_DIR = BASE_DIR / "demo_data" / "brain"

# Approximate USD per 1M tokens (input, cache_read, output)
MODEL_PRICING_PER_1M: Dict[str, Tuple[float, float, float]] = {
    "opus": (15.0, 1.50, 75.0),
    "sonnet": (3.0, 0.30, 15.0),
    "claude": (3.0, 0.30, 15.0),
    "gpt": (2.50, 1.25, 10.0),
    "flash_lite": (0.075, 0.01875, 0.30),
    "flash": (0.15, 0.0375, 0.60),
    "pro": (1.25, 0.3125, 10.0),
    "orchestrator": (1.25, 0.3125, 10.0),
    "neon": (1.25, 0.3125, 10.0),
    "hydrogen": (0.30, 0.075, 1.20),
    "default": (0.50, 0.125, 3.00),
}

_DURATION_RE = re.compile(r"Duration:\s*([0-9]+(?:\.[0-9]+)?)s", re.IGNORECASE)
_EXIT_CODE_RE = re.compile(r"Command exited with code\s+(-?[0-9]+)", re.IGNORECASE)
_USER_REQ_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.DOTALL)
_MODEL_SWITCH_RE = re.compile(
    r"Model Selection.*?from\s+([^\.\n]+?)\s+to\s+([^\.\n]+?)(?:\.|\n|$)",
    re.IGNORECASE,
)


def _get_local_brain_roots() -> List[Tuple[str, Path]]:
    home = Path.home()
    return [
        ("antigravity", home / ".gemini" / "antigravity" / "brain"),
        ("antigravity-cli", home / ".gemini" / "antigravity-cli" / "brain"),
        ("antigravity-ide", home / ".gemini" / "antigravity-ide" / "brain"),
    ]


def _parse_iso_dt(value: Optional[str]) -> Optional[datetime]:
    if not value or not isinstance(value, str):
        return None
    s = value.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _estimate_cost(model_name: str, input_tok: int, cache_tok: int, output_tok: int) -> float:
    m = (model_name or "").lower()
    rates = MODEL_PRICING_PER_1M["default"]
    for key in ("opus", "sonnet", "claude", "gpt", "flash_lite", "flash", "pro", "orchestrator", "neon", "hydrogen"):
        if key in m:
            rates = MODEL_PRICING_PER_1M[key]
            break
    in_rate, cache_rate, out_rate = rates
    cost = (
        (max(0, input_tok) / 1_000_000.0) * in_rate
        + (max(0, cache_tok) / 1_000_000.0) * cache_rate
        + (max(0, output_tok) / 1_000_000.0) * out_rate
    )
    return round(cost, 6)


def _extract_title(steps: List[Dict[str, Any]], conv_id: str) -> str:
    for st in steps:
        if st.get("type") == "USER_INPUT" or st.get("source") == "USER_EXPLICIT":
            raw = str(st.get("content") or "").strip()
            m = _USER_REQ_RE.search(raw)
            text = m.group(1).strip() if m else raw
            if text:
                first_line = text.splitlines()[0].strip()
                if len(first_line) > 90:
                    return first_line[:87] + "..."
                return first_line
    return conv_id


def _discover_transcripts(source: str = "auto") -> Tuple[str, List[Tuple[str, str, Path]]]:
    """Return (active_source, list of (conv_id, product, transcript_path))."""
    def scan_local() -> List[Tuple[str, str, Path]]:
        found: List[Tuple[str, str, Path]] = []
        for product, root in _get_local_brain_roots():
            try:
                if not root.exists() or not root.is_dir():
                    continue
                for entry in root.iterdir():
                    try:
                        if not entry.is_dir():
                            continue
                        candidates = (
                            entry / ".system_generated" / "logs" / "transcript.jsonl",
                            entry / ".system_generated" / "logs" / "transcript_full.jsonl",
                            entry / "logs" / "transcript.jsonl",
                            entry / "transcript.jsonl",
                        )
                        for tpath in candidates:
                            if tpath.is_file():
                                # Verify readable
                                with tpath.open("r", encoding="utf-8", errors="replace") as fh:
                                    fh.read(1)
                                found.append((entry.name, product, tpath))
                                break
                    except (PermissionError, OSError):
                        continue
            except (PermissionError, OSError):
                continue
        return found

    def scan_demo() -> List[Tuple[str, str, Path]]:
        found: List[Tuple[str, str, Path]] = []
        if not DEMO_BRAIN_DIR.exists():
            return found
        try:
            for entry in DEMO_BRAIN_DIR.iterdir():
                try:
                    if not entry.is_dir():
                        continue
                    tpath = entry / ".system_generated" / "logs" / "transcript.jsonl"
                    if tpath.is_file():
                        found.append((entry.name, "demo", tpath))
                except (PermissionError, OSError):
                    continue
        except (PermissionError, OSError):
            pass
        return found

    src = (source or "auto").lower()
    if src == "demo":
        return "demo", scan_demo()
    if src == "local":
        return "local", scan_local()

    local_items = scan_local()
    if local_items:
        return "local", local_items
    return "demo", scan_demo()


def parse_transcript(transcript_path: Path, conv_id: str, product: str) -> Dict[str, Any]:
    raw_steps: List[Dict[str, Any]] = []
    try:
        with transcript_path.open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    raw_steps.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    except (PermissionError, OSError):
        raw_steps = []

    steps: List[Dict[str, Any]] = []
    total_input = 0
    total_cache = 0
    total_output = 0
    est_thinking_tokens = 0
    total_thinking_dur = 0.0
    total_tool_dur = 0.0
    active_usage_sec = 0.0
    tool_call_count = 0
    models_used: List[str] = []
    model_stats: Dict[str, Dict[str, Any]] = {}
    model_switches: List[Dict[str, Any]] = []
    total_cost = 0.0

    prev_dt: Optional[datetime] = None
    first_dt: Optional[datetime] = None
    last_dt: Optional[datetime] = None

    for idx, st in enumerate(raw_steps):
        created_str = st.get("created_at")
        dt = _parse_iso_dt(created_str)
        if dt is not None:
            if first_dt is None:
                first_dt = dt
            last_dt = dt

        step_dur: Optional[float] = None
        if dt is not None and prev_dt is not None:
            diff = (dt - prev_dt).total_seconds()
            if diff >= 0:
                step_dur = round(diff, 3)
                if diff <= 1800.0:
                    active_usage_sec += diff

        content = st.get("content")
        explicit_dur = False
        if isinstance(content, str):
            dm = _DURATION_RE.search(content)
            if dm:
                try:
                    step_dur = round(float(dm.group(1)), 3)
                    explicit_dur = True
                except ValueError:
                    pass

        if dt is not None:
            prev_dt = dt

        thinking = st.get("thinking") or ""
        model = st.get("model") or ""
        in_tok = int(st.get("input_tokens") or 0)
        cache_tok = int(st.get("cache_read_tokens") or 0)
        out_tok = int(st.get("output_tokens") or 0)

        if model:
            if model not in models_used:
                models_used.append(model)
            ms = model_stats.get(model)
            if ms is None:
                ms = {
                    "name": model,
                    "calls": 0,
                    "input_tokens": 0,
                    "cache_read_tokens": 0,
                    "output_tokens": 0,
                    "estimated_thinking_tokens": 0,
                    "total_thinking_sec": 0.0,
                    "thinking_samples": 0,
                    "estimated_cost_usd": 0.0,
                    "first_seen": created_str or "",
                    "last_seen": created_str or "",
                }
                model_stats[model] = ms
            ms["calls"] += 1
            if created_str:
                if not ms["first_seen"] or created_str < ms["first_seen"]:
                    ms["first_seen"] = created_str
                if not ms["last_seen"] or created_str > ms["last_seen"]:
                    ms["last_seen"] = created_str
            ms["input_tokens"] += in_tok
            ms["cache_read_tokens"] += cache_tok
            ms["output_tokens"] += out_tok
            if thinking:
                ms["estimated_thinking_tokens"] += max(1, int(len(thinking) / 4))
            if step_dur is not None:
                ms["total_thinking_sec"] = round(ms["total_thinking_sec"] + step_dur, 3)
                ms["thinking_samples"] += 1
            ms["estimated_cost_usd"] = round(
                ms["estimated_cost_usd"] + _estimate_cost(model, in_tok, cache_tok, out_tok),
                6,
            )

        if isinstance(content, str) and "Model Selection" in content:
            sw = _MODEL_SWITCH_RE.search(content)
            if sw:
                from_m = sw.group(1).strip()
                to_m = sw.group(2).strip()
                model_switches.append({
                    "step_index": st.get("step_index", idx),
                    "created_at": created_str or "",
                    "from_model": "" if from_m.lower() == "none" else from_m,
                    "to_model": to_m,
                })

        if st.get("type") == "PLANNER_RESPONSE":
            total_input += in_tok
            total_cache += cache_tok
            total_output += out_tok
            if thinking:
                est_thinking_tokens += max(1, int(len(thinking) / 4))
            if step_dur is not None and 0.0 <= step_dur <= 600.0:
                total_thinking_dur += step_dur
            total_cost += _estimate_cost(model, in_tok, cache_tok, out_tok)
        elif st.get("type") != "USER_INPUT":
            if step_dur is not None and step_dur >= 0.0:
                if explicit_dur or step_dur <= 600.0:
                    total_tool_dur += step_dur

        tcalls = st.get("tool_calls") or []
        if isinstance(tcalls, list):
            tool_call_count += len(tcalls)

        exit_code: Optional[int] = None
        if isinstance(content, str):
            em = _EXIT_CODE_RE.search(content)
            if em:
                try:
                    exit_code = int(em.group(1))
                except ValueError:
                    pass

        steps.append({
            "step_index": st.get("step_index", idx),
            "source": st.get("source", ""),
            "type": st.get("type", ""),
            "status": st.get("status", ""),
            "created_at": created_str or "",
            "duration_sec": step_dur,
            "model": model,
            "input_tokens": in_tok,
            "cache_read_tokens": cache_tok,
            "output_tokens": out_tok,
            "thinking": thinking,
            "tool_calls": tcalls if isinstance(tcalls, list) else [],
            "content": content if isinstance(content, str) else "",
            "truncated": bool(st.get("truncated_fields")),
            "exit_code": exit_code,
        })

    denom = total_input + total_cache
    cache_hit_rate = round((total_cache / denom) * 100.0, 2) if denom > 0 else 0.0
    total_wall_sec = round((last_dt - first_dt).total_seconds(), 3) if (first_dt and last_dt) else 0.0
    total_active_work_sec = round(total_thinking_dur + total_tool_dur, 3)
    active_usage_sec = round(max(active_usage_sec, total_active_work_sec), 3)

    try:
        mtime = transcript_path.stat().st_mtime
    except OSError:
        mtime = 0.0

    return {
        "id": conv_id,
        "product": product,
        "title": _extract_title(steps, conv_id),
        "transcript_path": str(transcript_path),
        "first_at": first_dt.isoformat() if first_dt else "",
        "updated_at": last_dt.isoformat() if last_dt else (steps[-1]["created_at"] if steps else ""),
        "mtime": mtime,
        "step_count": len(steps),
        "models_used": models_used,
        "model_stats": model_stats,
        "model_switches": model_switches,
        "total_input_tokens": total_input,
        "total_cache_read_tokens": total_cache,
        "total_output_tokens": total_output,
        "estimated_thinking_tokens": est_thinking_tokens,
        "cache_hit_rate": cache_hit_rate,
        "estimated_cost_usd": round(total_cost, 6),
        "total_thinking_duration_sec": round(total_thinking_dur, 3),
        "total_tool_duration_sec": round(total_tool_dur, 3),
        "total_active_work_sec": total_active_work_sec,
        "active_usage_sec": active_usage_sec,
        "total_wall_duration_sec": total_wall_sec,
        "tool_call_count": tool_call_count,
        "steps": steps,
    }


def load_all_conversations(source: str = "auto") -> Tuple[str, List[Dict[str, Any]]]:
    active_source, items = _discover_transcripts(source)
    convs: List[Dict[str, Any]] = []
    for conv_id, product, tpath in items:
        parsed = parse_transcript(tpath, conv_id, product)
        convs.append(parsed)
    convs.sort(key=lambda c: c.get("mtime", 0.0), reverse=True)
    return active_source, convs


def get_conversation_by_id(conv_id: str, source: str = "auto") -> Tuple[str, Optional[Dict[str, Any]]]:
    active_source, items = _discover_transcripts(source)
    for cid, product, tpath in items:
        if cid == conv_id:
            return active_source, parse_transcript(tpath, cid, product)
    return active_source, None


def get_full_step(conv_id: str, step_index: int, source: str = "auto") -> Optional[Dict[str, Any]]:
    _, items = _discover_transcripts(source)
    for cid, _, tpath in items:
        if cid != conv_id:
            continue
        full_path = tpath.parent / "transcript_full.jsonl"
        target_path = full_path if full_path.is_file() else tpath
        try:
            with target_path.open("r", encoding="utf-8", errors="replace") as fh:
                for idx, line in enumerate(fh):
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if obj.get("step_index", idx) == step_index:
                        return obj
        except (PermissionError, OSError):
            return None
    return None
