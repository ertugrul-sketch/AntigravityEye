from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from backend.analyzers import (
    build_brain_registry,
    build_message_flows,
    build_world_map_telemetry,
    detect_antigravity_version,
    detect_platform_info,
    ensure_telemetry_hooks_installed,
    extract_footprint,
    get_events_file,
    install_telemetry_hooks,
    probe_cloud_edges,
    read_live_events,
    read_recent_live_feed,
    scan_policies_and_skills,
    search_thoughts,
    step_to_live_item,
    uninstall_telemetry_hooks,
)
from backend.transcript_parser import (
    _discover_transcripts,
    get_conversation_by_id,
    get_full_step,
    load_all_conversations,
)

FRONTEND_HTML = BASE_DIR / "frontend" / "index.html"
WORLD_GEO_JSON = BASE_DIR / "frontend" / "world_geo.json"


def _build_overview(source: str) -> Dict[str, Any]:
    active_source, convs = load_all_conversations(source)
    total_convs = len(convs)
    total_input = sum(c["total_input_tokens"] for c in convs)
    total_cache = sum(c["total_cache_read_tokens"] for c in convs)
    total_output = sum(c["total_output_tokens"] for c in convs)
    total_thinking_tok = sum(c["estimated_thinking_tokens"] for c in convs)
    total_cost = round(sum(c["estimated_cost_usd"] for c in convs), 6)
    total_tools = sum(c["tool_call_count"] for c in convs)

    denom = total_input + total_cache
    avg_cache_hit = round((total_cache / denom) * 100.0, 2) if denom > 0 else 0.0

    think_durs: List[float] = []
    tool_counts: Dict[str, int] = {}
    agg_models: Dict[str, Dict[str, Any]] = {}
    all_switches: List[Dict[str, Any]] = []
    active_dates: Set[str] = set()
    first_used_at = ""
    last_used_at = ""

    def _ensure_model(name: str) -> Dict[str, Any]:
        entry = agg_models.get(name)
        if entry is None:
            entry = {
                "name": name,
                "calls": 0,
                "sessions": 0,
                "input_tokens": 0,
                "cache_read_tokens": 0,
                "output_tokens": 0,
                "estimated_thinking_tokens": 0,
                "total_thinking_sec": 0.0,
                "thinking_samples": 0,
                "avg_thinking_sec": 0.0,
                "cache_hit_rate": 0.0,
                "estimated_cost_usd": 0.0,
                "first_seen": "",
                "last_seen": "",
            }
            agg_models[name] = entry
        return entry

    for c in convs:
        mstats = c.get("model_stats") or {}
        if mstats:
            for mname, ms in mstats.items():
                agg = _ensure_model(mname)
                agg["calls"] += int(ms.get("calls") or 0)
                agg["sessions"] += 1
                agg["input_tokens"] += int(ms.get("input_tokens") or 0)
                agg["cache_read_tokens"] += int(ms.get("cache_read_tokens") or 0)
                agg["output_tokens"] += int(ms.get("output_tokens") or 0)
                agg["estimated_thinking_tokens"] += int(ms.get("estimated_thinking_tokens") or 0)
                agg["total_thinking_sec"] = round(agg["total_thinking_sec"] + float(ms.get("total_thinking_sec") or 0.0), 3)
                agg["thinking_samples"] += int(ms.get("thinking_samples") or 0)
                agg["estimated_cost_usd"] = round(agg["estimated_cost_usd"] + float(ms.get("estimated_cost_usd") or 0.0), 6)
                fs = ms.get("first_seen") or ""
                ls = ms.get("last_seen") or ""
                if fs and (not agg["first_seen"] or fs < agg["first_seen"]):
                    agg["first_seen"] = fs
                if ls and (not agg["last_seen"] or ls > agg["last_seen"]):
                    agg["last_seen"] = ls
        else:
            for mname in c.get("models_used") or []:
                agg = _ensure_model(mname)
                agg["sessions"] += 1

        for sw in c.get("model_switches") or []:
            all_switches.append({
                "conversation_id": c["id"],
                "conversation_title": c["title"],
                **sw,
            })
            for m_key in ("from_model", "to_model"):
                m_val = (sw.get(m_key) or "").strip()
                if m_val:
                    _ensure_model(m_val)

        for st in c.get("steps") or []:
            ca = st.get("created_at") or ""
            if len(ca) >= 10 and ca[4] == "-" and ca[7] == "-":
                active_dates.add(ca[:10])
            if ca:
                if not first_used_at or ca < first_used_at:
                    first_used_at = ca
                if not last_used_at or ca > last_used_at:
                    last_used_at = ca
            if st.get("type") == "PLANNER_RESPONSE" and st.get("duration_sec") is not None:
                think_durs.append(float(st["duration_sec"]))
            for tc in st.get("tool_calls") or []:
                tname = tc.get("name") or "unknown"
                tool_counts[tname] = tool_counts.get(tname, 0) + 1

    # Also merge historical models from live hook events if not already present
    for ev in read_live_events(limit=500):
        ev_model = (ev.get("model") or "").strip()
        if ev_model and ev_model.lower() != "auto":
            agg = _ensure_model(ev_model)
            ts = ev.get("ts_iso") or ""
            if ts and (not agg["last_seen"] or ts > agg["last_seen"]):
                agg["last_seen"] = ts

    for agg in agg_models.values():
        if agg["thinking_samples"] > 0:
            agg["avg_thinking_sec"] = round(agg["total_thinking_sec"] / agg["thinking_samples"], 2)
        m_denom = agg["input_tokens"] + agg["cache_read_tokens"]
        if m_denom > 0:
            agg["cache_hit_rate"] = round((agg["cache_read_tokens"] / m_denom) * 100.0, 2)

    model_analytics = sorted(
        agg_models.values(),
        key=lambda m: (m["calls"], m["sessions"], m["last_seen"]),
        reverse=True,
    )

    avg_think = round(sum(think_durs) / len(think_durs), 2) if think_durs else 0.0
    total_usage_sec = round(sum(float(c.get("active_usage_sec") or 0.0) for c in convs), 3)
    total_active_work_sec = round(sum(float(c.get("total_active_work_sec") or 0.0) for c in convs), 3)
    total_thinking_sec = round(sum(float(c.get("total_thinking_duration_sec") or 0.0) for c in convs), 3)
    total_tool_sec = round(sum(float(c.get("total_tool_duration_sec") or 0.0) for c in convs), 3)
    total_wall_sec = round(sum(float(c.get("total_wall_duration_sec") or 0.0) for c in convs), 3)

    summaries = [
        {
            "id": c["id"],
            "product": c["product"],
            "title": c["title"],
            "updated_at": c["updated_at"],
            "step_count": c["step_count"],
            "models_used": c["models_used"],
            "total_input_tokens": c["total_input_tokens"],
            "total_cache_read_tokens": c["total_cache_read_tokens"],
            "total_output_tokens": c["total_output_tokens"],
            "estimated_thinking_tokens": c["estimated_thinking_tokens"],
            "cache_hit_rate": c["cache_hit_rate"],
            "estimated_cost_usd": c["estimated_cost_usd"],
            "total_thinking_duration_sec": c["total_thinking_duration_sec"],
            "total_tool_duration_sec": c["total_tool_duration_sec"],
            "total_active_work_sec": c["total_active_work_sec"],
            "active_usage_sec": c["active_usage_sec"],
            "total_wall_duration_sec": c["total_wall_duration_sec"],
            "tool_call_count": c["tool_call_count"],
        }
        for c in convs
    ]

    top_tools = sorted(
        [{"name": k, "count": v} for k, v in tool_counts.items()],
        key=lambda x: x["count"],
        reverse=True,
    )[:12]

    return {
        "active_source": active_source,
        "platform": detect_platform_info(),
        "antigravity_version": detect_antigravity_version(),
        "kpi": {
            "conversations": total_convs,
            "avg_thinking_sec": avg_think,
            "total_input_tokens": total_input,
            "total_cache_read_tokens": total_cache,
            "total_output_tokens": total_output,
            "estimated_thinking_tokens": total_thinking_tok,
            "cache_hit_rate": avg_cache_hit,
            "estimated_cost_usd": total_cost,
            "tool_calls": total_tools,
            "total_usage_sec": total_usage_sec,
            "total_usage_hours": round(total_usage_sec / 3600.0, 2),
            "total_active_work_sec": total_active_work_sec,
            "total_active_work_hours": round(total_active_work_sec / 3600.0, 2),
            "total_thinking_sec": total_thinking_sec,
            "total_tool_sec": total_tool_sec,
            "total_wall_sec": total_wall_sec,
            "total_wall_hours": round(total_wall_sec / 3600.0, 2),
            "active_days": len(active_dates),
            "first_used_at": first_used_at,
            "last_used_at": last_used_at,
        },
        "models": [{"name": m["name"], "count": m["calls"] or m["sessions"] or 1} for m in model_analytics],
        "model_analytics": model_analytics,
        "model_switches": all_switches,
        "top_tools": top_tools,
        "conversations": summaries,
    }


class AntigravityEyeHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    default_source = "auto"

    def log_message(self, format: str, *args: Any) -> None:
        # Keep console output clean
        return

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, OSError):
            return

    def _send_html(self, html_bytes: bytes) -> None:
        try:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html_bytes)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(html_bytes)
        except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, OSError):
            return

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        if path == "/api/live/hooks/install":
            self._send_json(install_telemetry_hooks())
            return
        if path == "/api/live/hooks/uninstall":
            self._send_json(uninstall_telemetry_hooks())
            return
        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        source = (qs.get("source", [self.default_source])[0] or "auto").lower()

        if path == "/" or path == "/index.html":
            if not FRONTEND_HTML.is_file():
                self._send_json({"error": "frontend/index.html not found"}, HTTPStatus.NOT_FOUND)
                return
            self._send_html(FRONTEND_HTML.read_bytes())
            return

        if path == "/world_geo.json":
            if not WORLD_GEO_JSON.is_file():
                self._send_json({"error": "world_geo.json not found"}, HTTPStatus.NOT_FOUND)
                return
            try:
                data = WORLD_GEO_JSON.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=86400")
                self.end_headers()
                self.wfile.write(data)
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError, OSError):
                pass
            return

        if path == "/api/overview":
            self._send_json(_build_overview(source))
            return

        if path == "/api/conversations":
            active_source, convs = load_all_conversations(source)
            items = []
            for c in convs:
                fp = extract_footprint(c["steps"])
                items.append({
                    "id": c["id"],
                    "product": c["product"],
                    "title": c["title"],
                    "updated_at": c["updated_at"],
                    "step_count": c["step_count"],
                    "models_used": c["models_used"],
                    "total_input_tokens": c["total_input_tokens"],
                    "total_cache_read_tokens": c["total_cache_read_tokens"],
                    "total_output_tokens": c["total_output_tokens"],
                    "estimated_thinking_tokens": c["estimated_thinking_tokens"],
                    "cache_hit_rate": c["cache_hit_rate"],
                    "estimated_cost_usd": c["estimated_cost_usd"],
                    "total_thinking_duration_sec": c["total_thinking_duration_sec"],
                    "total_wall_duration_sec": c["total_wall_duration_sec"],
                    "tool_call_count": c["tool_call_count"],
                    "footprint": fp,
                })
            self._send_json({"active_source": active_source, "conversations": items})
            return

        if path.startswith("/api/conversations/"):
            parts = [p for p in path.split("/") if p]
            if len(parts) == 3:
                conv_id = urllib.parse.unquote(parts[2])
                active_source, conv = get_conversation_by_id(conv_id, source)
                if conv is None:
                    self._send_json({"error": "Conversation not found"}, HTTPStatus.NOT_FOUND)
                    return
                conv["active_source"] = active_source
                conv["footprint"] = extract_footprint(conv["steps"])
                conv["message_flows"] = build_message_flows(conv)
                self._send_json(conv)
                return
            if len(parts) == 5 and parts[3] == "step":
                conv_id = urllib.parse.unquote(parts[2])
                try:
                    step_idx = int(parts[4])
                except ValueError:
                    self._send_json({"error": "Invalid step index"}, HTTPStatus.BAD_REQUEST)
                    return
                step_obj = get_full_step(conv_id, step_idx, source)
                if step_obj is None:
                    self._send_json({"error": "Step not found"}, HTTPStatus.NOT_FOUND)
                    return
                self._send_json({"step": step_obj})
                return

        if path == "/api/search":
            q = qs.get("q", [""])[0]
            use_regex = qs.get("regex", ["0"])[0] in ("1", "true", "yes")
            conv_filter = qs.get("conversation_id", [""])[0] or None
            model_filter = qs.get("model", [""])[0] or None
            active_source, convs = load_all_conversations(source)
            matches = search_thoughts(
                convs,
                q,
                use_regex=use_regex,
                conversation_id=conv_filter,
                model_filter=model_filter,
            )
            self._send_json({
                "active_source": active_source,
                "query": q,
                "regex": use_regex,
                "count": len(matches),
                "matches": matches,
            })
            return

        if path == "/api/policies":
            active_source, convs = load_all_conversations(source)
            activated: Set[str] = set()
            for c in convs:
                fp = extract_footprint(c["steps"])
                for sp in fp.get("activated_skills") or []:
                    activated.add(sp)
            data = scan_policies_and_skills(activated)
            data["active_source"] = active_source
            self._send_json(data)
            return

        if path == "/api/network/probe":
            self._send_json(probe_cloud_edges())
            return

        if path == "/api/network/map":
            self._send_json(build_world_map_telemetry())
            return

        if path == "/api/brains":
            active_source, convs = load_all_conversations(source)
            data = build_brain_registry(convs, detect_antigravity_version())
            data["active_source"] = active_source
            self._send_json(data)
            return

        if path == "/api/live/recent":
            policies = scan_policies_and_skills()
            active_source, convs = load_all_conversations(source)
            self._send_json({
                "active_source": active_source,
                "platform": detect_platform_info(),
                "hooks_installed": policies.get("hooks_installed", False),
                "events": read_recent_live_feed(convs, limit=60),
            })
            return

        if path == "/api/live":
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()

            efile = get_events_file()
            last_hook_size = efile.stat().st_size if efile.is_file() else 0

            transcript_offsets: Dict[str, Tuple[str, Path, int]] = {}
            _, t_items = _discover_transcripts(source)
            for cid, _, tpath in t_items:
                try:
                    transcript_offsets[cid] = (cid, tpath, tpath.stat().st_size)
                except OSError:
                    continue

            try:
                init_payload = json.dumps({"type": "hello"}, ensure_ascii=False)
                self.wfile.write(f"data: {init_payload}\n\n".encode("utf-8"))
                self.wfile.flush()

                ticks = 0
                while True:
                    time.sleep(1.0)
                    ticks += 1

                    # 1. Stream new hook events
                    if efile.is_file():
                        cur_size = efile.stat().st_size
                        if cur_size > last_hook_size:
                            with efile.open("r", encoding="utf-8", errors="replace") as fh:
                                fh.seek(last_hook_size)
                                chunk = fh.read()
                            last_hook_size = cur_size
                            for line in chunk.splitlines():
                                line = line.strip()
                                if line:
                                    self.wfile.write(f"data: {line}\n\n".encode("utf-8"))
                            self.wfile.flush()

                    # 2. Re-discover new transcripts every 3 seconds
                    if ticks % 3 == 0:
                        _, fresh_items = _discover_transcripts(source)
                        for cid, _, tpath in fresh_items:
                            if cid not in transcript_offsets:
                                transcript_offsets[cid] = (cid, tpath, 0)

                    # 3. Tail all known transcript.jsonl files for real-time thinking & actions
                    for cid, (_, tpath, prev_sz) in list(transcript_offsets.items()):
                        try:
                            if not tpath.is_file():
                                continue
                            cur_sz = tpath.stat().st_size
                            if cur_sz > prev_sz:
                                with tpath.open("r", encoding="utf-8", errors="replace") as fh:
                                    fh.seek(prev_sz)
                                    chunk = fh.read()
                                transcript_offsets[cid] = (cid, tpath, cur_sz)
                                for line in chunk.splitlines():
                                    line = line.strip()
                                    if not line:
                                        continue
                                    try:
                                        raw_st = json.loads(line)
                                        live_item = step_to_live_item(cid, cid, raw_st)
                                        payload = json.dumps(live_item, ensure_ascii=False)
                                        self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                                    except json.JSONDecodeError:
                                        continue
                                self.wfile.flush()
                        except (PermissionError, OSError):
                            continue

                    if ticks % 15 == 0:
                        self.wfile.write(b": heartbeat\n\n")
                        self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                return

        self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)


class QuietThreadingHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionAbortedError, ConnectionResetError, BrokenPipeError)):
            return
        if isinstance(exc, OSError) and (
            getattr(exc, "winerror", None) in (10053, 10054)
            or getattr(exc, "errno", None) in (32, 104)
        ):
            return
        super().handle_error(request, client_address)


def create_server(host: str = "127.0.0.1", port: int = 8765, default_source: str = "auto") -> ThreadingHTTPServer:
    handler_cls = type(
        "ConfiguredAntigravityEyeHandler",
        (AntigravityEyeHandler,),
        {"default_source": default_source},
    )
    return QuietThreadingHTTPServer((host, port), handler_cls)


def main() -> None:
    parser = argparse.ArgumentParser(description="AntigravityEye local observability server")
    parser.add_argument("--port", type=int, default=8765, help="Port to bind on 127.0.0.1")
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser automatically")
    parser.add_argument("--demo", action="store_true", help="Default to synthetic demo data")
    parser.add_argument("--no-auto-hooks", action="store_true", help="Skip automatic hook installation on startup")
    args = parser.parse_args()

    if not args.no_auto_hooks:
        try:
            res = ensure_telemetry_hooks_installed()
            if res.get("hooks_installed"):
                print(f"[AntigravityEye] Telemetry hooks active ({res.get('path')})")
        except Exception:
            pass

    default_source = "demo" if args.demo else "auto"
    server = create_server("127.0.0.1", args.port, default_source=default_source)
    url = f"http://127.0.0.1:{args.port}"
    print(f"[AntigravityEye] Listening on {url} (127.0.0.1 local only)")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[AntigravityEye] Shutting down...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
