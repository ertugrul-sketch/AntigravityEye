from __future__ import annotations

import json
import math
import os
import platform
import plistlib
import re
import shutil
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

_URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.IGNORECASE)
_CACHED_AGY_VERSION: Optional[Dict[str, str]] = None


def _safe_parse_args(raw_args: Any) -> Dict[str, Any]:
    if isinstance(raw_args, dict):
        parsed: Dict[str, Any] = {}
        for k, v in raw_args.items():
            if isinstance(v, str) and len(v) >= 2 and v[0] == '"' and v[-1] == '"':
                try:
                    parsed[k] = json.loads(v)
                    continue
                except json.JSONDecodeError:
                    pass
            parsed[k] = v
        return parsed
    return {}


def search_thoughts(
    conversations: List[Dict[str, Any]],
    query: str,
    use_regex: bool = False,
    conversation_id: Optional[str] = None,
    model_filter: Optional[str] = None,
) -> List[Dict[str, Any]]:
    q = (query or "").strip()
    if not q:
        return []

    pattern: Optional[re.Pattern[str]] = None
    if use_regex:
        try:
            pattern = re.compile(q, re.IGNORECASE)
        except re.error:
            return []
    else:
        pattern = re.compile(re.escape(q), re.IGNORECASE)

    matches: List[Dict[str, Any]] = []
    for conv in conversations:
        if conversation_id and conv.get("id") != conversation_id:
            continue
        steps = conv.get("steps") or []
        step_by_idx = {s.get("step_index"): s for s in steps}

        for pos, st in enumerate(steps):
            if st.get("type") != "PLANNER_RESPONSE":
                continue
            if model_filter and (st.get("model") or "") != model_filter:
                continue
            thinking = st.get("thinking") or ""
            if not thinking:
                continue
            spans = [[m.start(), m.end()] for m in pattern.finditer(thinking)]
            if not spans:
                continue

            step_idx = st.get("step_index", pos)
            tcalls = st.get("tool_calls") or []
            actions: List[Dict[str, Any]] = []
            for offset, tc in enumerate(tcalls):
                tc_name = tc.get("name") or ""
                tc_args = _safe_parse_args(tc.get("args"))
                res_step = step_by_idx.get(step_idx + 1 + offset)
                if res_step is None and (pos + 1 + offset) < len(steps):
                    candidate = steps[pos + 1 + offset]
                    if candidate.get("type") != "PLANNER_RESPONSE":
                        res_step = candidate

                output_preview = ""
                status = "UNKNOWN"
                act_dur: Optional[float] = None
                exit_code: Optional[int] = None
                if res_step is not None:
                    status = res_step.get("status") or "DONE"
                    act_dur = res_step.get("duration_sec")
                    exit_code = res_step.get("exit_code")
                    raw_content = res_step.get("content") or ""
                    output_preview = raw_content[:360] + ("..." if len(raw_content) > 360 else "")

                actions.append({
                    "tool": tc_name,
                    "args": tc_args,
                    "result_step_index": res_step.get("step_index") if res_step else None,
                    "status": status,
                    "duration_sec": act_dur,
                    "exit_code": exit_code,
                    "output_preview": output_preview,
                })

            matches.append({
                "conversation_id": conv.get("id"),
                "conversation_title": conv.get("title"),
                "step_index": step_idx,
                "created_at": st.get("created_at"),
                "model": st.get("model"),
                "thinking": thinking,
                "match_spans": spans,
                "duration_sec": st.get("duration_sec"),
                "tokens": {
                    "input": st.get("input_tokens", 0),
                    "cache_read": st.get("cache_read_tokens", 0),
                    "output": st.get("output_tokens", 0),
                },
                "actions": actions,
            })

    return matches


def extract_footprint(steps: List[Dict[str, Any]]) -> Dict[str, Any]:
    files_read: List[Dict[str, Any]] = []
    files_written: List[Dict[str, Any]] = []
    dirs_set: Set[str] = set()
    commands: List[Dict[str, Any]] = []
    urls_and_queries: List[Dict[str, Any]] = []
    subagents: List[Dict[str, Any]] = []
    activated_skills: List[str] = []

    seen_read: Set[str] = set()
    seen_write: Set[str] = set()
    seen_skills: Set[str] = set()

    step_by_idx = {s.get("step_index"): s for s in steps}

    for pos, st in enumerate(steps):
        tcalls = st.get("tool_calls") or []
        step_idx = st.get("step_index", pos)

        for offset, tc in enumerate(tcalls):
            name = tc.get("name") or ""
            args = _safe_parse_args(tc.get("args"))
            res_step = step_by_idx.get(step_idx + 1 + offset)

            if name in ("read_file", "view_file", "view_file_outline", "view_code_item"):
                fpath = str(args.get("Path") or args.get("AbsolutePath") or args.get("File") or "")
                if fpath:
                    if fpath not in seen_read:
                        seen_read.add(fpath)
                        files_read.append({"path": fpath, "tool": name, "step_index": step_idx})
                    try:
                        dirs_set.add(str(Path(fpath).parent))
                    except Exception:
                        pass
                    if fpath.lower().endswith("skill.md") and fpath not in seen_skills:
                        seen_skills.add(fpath)
                        activated_skills.append(fpath)

            elif name in ("write_file", "edit_file", "replace_file_content", "multi_replace_file_content"):
                fpath = str(args.get("Path") or args.get("TargetFile") or "")
                if fpath:
                    if fpath not in seen_write:
                        seen_write.add(fpath)
                        files_written.append({"path": fpath, "tool": name, "step_index": step_idx})
                    try:
                        dirs_set.add(str(Path(fpath).parent))
                    except Exception:
                        pass

            elif name == "run_command":
                cmd = str(args.get("CommandLine") or "")
                summary = str(args.get("toolSummary") or "")
                commands.append({
                    "command": cmd,
                    "summary": summary,
                    "step_index": step_idx,
                    "exit_code": res_step.get("exit_code") if res_step else None,
                    "duration_sec": res_step.get("duration_sec") if res_step else None,
                })

            elif name in ("search_web", "read_url_content"):
                urls_and_queries.append({
                    "tool": name,
                    "value": str(args.get("query") or args.get("Url") or ""),
                    "step_index": step_idx,
                })

            elif name == "invoke_subagent":
                subagents.append({
                    "type_name": str(args.get("TypeName") or ""),
                    "role": str(args.get("Role") or ""),
                    "model": str(args.get("Model") or "inherit"),
                    "step_index": step_idx,
                })

            # Scan any URLs inside args
            for v in args.values():
                if isinstance(v, str):
                    for u in _URL_RE.findall(v):
                        urls_and_queries.append({"tool": name, "value": u, "step_index": step_idx})

    return {
        "files_read": files_read,
        "files_written": files_written,
        "directories": sorted(dirs_set),
        "commands": commands,
        "urls_and_queries": urls_and_queries,
        "subagents": subagents,
        "activated_skills": activated_skills,
    }


def _parse_frontmatter(md_text: str) -> Dict[str, str]:
    lines = md_text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}
    fm_lines: List[str] = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        fm_lines.append(line)

    result: Dict[str, str] = {}
    current_key: Optional[str] = None
    buf: List[str] = []

    def flush() -> None:
        if current_key is not None:
            result[current_key] = " ".join(x.strip() for x in buf if x.strip()).strip()

    for line in fm_lines:
        if ":" in line and not line.startswith((" ", "\t")):
            flush()
            k, v = line.split(":", 1)
            current_key = k.strip()
            v_clean = v.strip()
            buf = [] if v_clean in (">-", ">", "|", "|-") else [v_clean]
        elif current_key is not None:
            buf.append(line.strip())
    flush()
    return result


def scan_policies_and_skills(activated_skill_paths: Optional[Set[str]] = None) -> Dict[str, Any]:
    home = Path.home()
    act_lower = {p.lower() for p in (activated_skill_paths or set())}

    skills: List[Dict[str, Any]] = []
    rules: List[Dict[str, Any]] = []
    plugins: List[Dict[str, Any]] = []
    hooks_summary: List[Dict[str, Any]] = []

    def add_skill(skill_md: Path, scope: str, plugin_name: str = "") -> None:
        try:
            text = skill_md.read_text(encoding="utf-8", errors="replace")
        except (PermissionError, OSError):
            return
        fm = _parse_frontmatter(text)
        name = fm.get("name") or skill_md.parent.name
        desc = fm.get("description") or ""
        path_str = str(skill_md)
        is_active = (
            path_str.lower() in act_lower
            or any(name.lower() in p for p in act_lower)
        )
        skills.append({
            "name": name,
            "description": desc,
            "scope": scope,
            "plugin": plugin_name,
            "path": path_str,
            "activated": is_active,
        })

    # 1. Built-in skills
    builtin_dir = home / ".gemini" / "antigravity" / "builtin" / "skills"
    if builtin_dir.is_dir():
        for d in sorted(builtin_dir.iterdir()):
            sfile = d / "SKILL.md"
            if sfile.is_file():
                add_skill(sfile, "builtin")

    # 2. Global user skills
    global_skills = home / ".gemini" / "config" / "skills"
    if global_skills.is_dir():
        for d in sorted(global_skills.iterdir()):
            sfile = d / "SKILL.md"
            if sfile.is_file():
                add_skill(sfile, "global")

    # 3. Plugins (skills, rules, mcp_config.json)
    plugins_dir = home / ".gemini" / "config" / "plugins"
    if plugins_dir.is_dir():
        for pdir in sorted(plugins_dir.iterdir()):
            if not pdir.is_dir():
                continue
            p_name = pdir.name
            p_desc = ""
            pjson = pdir / "plugin.json"
            if pjson.is_file():
                try:
                    pdata = json.loads(pjson.read_text(encoding="utf-8", errors="replace"))
                    p_name = pdata.get("name") or p_name
                    p_desc = pdata.get("description") or ""
                except Exception:
                    pass

            mcp_servers: List[str] = []
            mcp_file = pdir / "mcp_config.json"
            if mcp_file.is_file():
                try:
                    mdata = json.loads(mcp_file.read_text(encoding="utf-8", errors="replace"))
                    mcp_servers = list((mdata.get("mcpServers") or {}).keys())
                except Exception:
                    pass

            plugins.append({
                "name": p_name,
                "description": p_desc,
                "mcp_servers": mcp_servers,
                "path": str(pdir),
            })

            pskills = pdir / "skills"
            if pskills.is_dir():
                for sd in sorted(pskills.iterdir()):
                    sfile = sd / "SKILL.md"
                    if sfile.is_file():
                        add_skill(sfile, "plugin", p_name)
                root_sfile = pskills / "SKILL.md"
                if root_sfile.is_file():
                    add_skill(root_sfile, "plugin", p_name)

            prules = pdir / "rules"
            if prules.is_dir():
                for rf in sorted(prules.glob("*.md")):
                    rules.append({
                        "name": f"{p_name}/{rf.name}",
                        "scope": "plugin",
                        "path": str(rf),
                    })

    # 4. Global hooks.json
    hooks_file = home / ".gemini" / "config" / "hooks.json"
    hooks_installed = False
    if hooks_file.is_file():
        try:
            hdata = json.loads(hooks_file.read_text(encoding="utf-8", errors="replace"))
            if isinstance(hdata, dict):
                for hname, hcfg in hdata.items():
                    if hname == "antigravity-eye-telemetry":
                        hooks_installed = bool(hcfg.get("enabled", True))
                    events = [k for k in hcfg.keys() if k != "enabled"] if isinstance(hcfg, dict) else []
                    hooks_summary.append({
                        "name": hname,
                        "enabled": bool(hcfg.get("enabled", True)) if isinstance(hcfg, dict) else True,
                        "events": events,
                        "path": str(hooks_file),
                    })
        except Exception:
            pass

    return {
        "skills": skills,
        "rules": rules,
        "plugins": plugins,
        "hooks": hooks_summary,
        "hooks_installed": hooks_installed,
        "priority_order": ["workspace", "declared", "global", "builtin"],
    }


def get_events_file() -> Path:
    return Path.home() / ".gemini" / "config" / "antigravity_eye_events.jsonl"


def read_live_events(limit: int = 100) -> List[Dict[str, Any]]:
    efile = get_events_file()
    if not efile.is_file():
        return []
    try:
        lines = efile.read_text(encoding="utf-8", errors="replace").splitlines()
    except (PermissionError, OSError):
        return []
    events: List[Dict[str, Any]] = []
    for line in lines[-limit:]:
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events


def detect_antigravity_version() -> Dict[str, str]:
    global _CACHED_AGY_VERSION
    if _CACHED_AGY_VERSION is not None:
        return _CACHED_AGY_VERSION

    # 1. Windows Registry (Uninstall keys)
    if sys.platform == "win32":
        try:
            import winreg

            roots = [
                (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
                (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            ]
            for hive, subkey in roots:
                try:
                    with winreg.OpenKey(hive, subkey) as k:
                        count = winreg.QueryInfoKey(k)[0]
                        for i in range(count):
                            try:
                                sname = winreg.EnumKey(k, i)
                                with winreg.OpenKey(k, sname) as sk:
                                    dname, _ = winreg.QueryValueEx(sk, "DisplayName")
                                    if isinstance(dname, str) and "antigravity" in dname.lower():
                                        dver, _ = winreg.QueryValueEx(sk, "DisplayVersion")
                                        if isinstance(dver, str) and dver.strip():
                                            _CACHED_AGY_VERSION = {
                                                "version": dver.strip(),
                                                "display_name": dname.strip(),
                                                "source": "registry",
                                            }
                                            return _CACHED_AGY_VERSION
                            except OSError:
                                continue
                except OSError:
                    continue
        except Exception:
            pass

    # 2. macOS Info.plist
    if sys.platform == "darwin":
        plist_candidates = [
            Path("/Applications/Antigravity.app/Contents/Info.plist"),
            Path.home() / "Applications" / "Antigravity.app" / "Contents" / "Info.plist",
        ]
        for pp in plist_candidates:
            if pp.is_file():
                try:
                    with pp.open("rb") as fh:
                        pdata = plistlib.load(fh)
                    ver = str(pdata.get("CFBundleShortVersionString") or pdata.get("CFBundleVersion") or "").strip()
                    if ver:
                        _CACHED_AGY_VERSION = {
                            "version": ver,
                            "display_name": str(pdata.get("CFBundleName") or "Antigravity"),
                            "source": "macos_plist",
                        }
                        return _CACHED_AGY_VERSION
                except Exception:
                    pass

    # 3. App package.json / product.json fallback (Windows / macOS / Linux)
    local_app = os.environ.get("LOCALAPPDATA", "")
    json_candidates = [
        Path(local_app) / "Programs" / "antigravity" / "resources" / "app" / "package.json" if local_app else None,
        Path(local_app) / "Programs" / "antigravity" / "resources" / "app" / "product.json" if local_app else None,
        Path("/Applications/Antigravity.app/Contents/Resources/app/package.json"),
        Path("/Applications/Antigravity.app/Contents/Resources/app/product.json"),
        Path.home() / "Applications" / "Antigravity.app" / "Contents" / "Resources" / "app" / "package.json",
        Path("/usr/share/antigravity/resources/app/package.json"),
        Path("/usr/share/antigravity/resources/app/product.json"),
        Path("/opt/Antigravity/resources/app/package.json"),
        Path("/opt/Antigravity/resources/app/product.json"),
        Path.home() / ".local" / "share" / "antigravity" / "resources" / "app" / "package.json",
        Path("/snap/antigravity/current/resources/app/package.json"),
    ]
    for jp in json_candidates:
        if jp and jp.is_file():
            try:
                data = json.loads(jp.read_text(encoding="utf-8", errors="replace"))
                ver = str(data.get("version") or "").strip()
                if ver:
                    _CACHED_AGY_VERSION = {
                        "version": ver,
                        "display_name": str(data.get("name") or "Antigravity"),
                        "source": "package_json",
                    }
                    return _CACHED_AGY_VERSION
            except Exception:
                pass

    # 4. CLI fallback
    for cmd_name in ("agy", "antigravity"):
        exe = shutil.which(cmd_name)
        if exe:
            try:
                out = subprocess.check_output([exe, "--version"], stderr=subprocess.STDOUT, timeout=2)
                text = out.decode("utf-8", errors="replace").strip().splitlines()[0].strip()
                if text:
                    _CACHED_AGY_VERSION = {
                        "version": text,
                        "display_name": f"Antigravity ({cmd_name})",
                        "source": "cli",
                    }
                    return _CACHED_AGY_VERSION
            except Exception:
                pass

    _CACHED_AGY_VERSION = {
        "version": "",
        "display_name": "Antigravity",
        "source": "unknown",
    }
    return _CACHED_AGY_VERSION


def detect_platform_info() -> Dict[str, str]:
    sys_name = platform.system()
    if sys_name == "Darwin":
        os_label = "macOS"
    elif sys_name == "Windows":
        os_label = "Windows"
    else:
        os_label = sys_name or "Linux"
    return {
        "os": os_label,
        "arch": platform.machine() or "",
    }


def _extract_action_target(tool_name: str, args: Dict[str, Any]) -> str:
    for key in ("Path", "AbsolutePath", "TargetFile", "CommandLine", "query", "Url", "Role", "TypeName", "focus"):
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()[:260]
    for v in args.values():
        if isinstance(v, str) and v.strip():
            return v.strip()[:160]
    return tool_name


def step_to_live_item(conv_id: str, conv_title: str, st: Dict[str, Any]) -> Dict[str, Any]:
    stype = st.get("type") or ""
    if stype == "PLANNER_RESPONSE":
        kind = "thought"
    elif stype == "USER_INPUT":
        kind = "user"
    else:
        kind = "result"

    tcalls = st.get("tool_calls") or []
    actions: List[Dict[str, Any]] = []
    if isinstance(tcalls, list):
        for tc in tcalls:
            tname = tc.get("name") or ""
            targs = _safe_parse_args(tc.get("args"))
            actions.append({
                "tool": tname,
                "target": _extract_action_target(tname, targs),
                "args": targs,
            })

    content = st.get("content") or ""
    content_preview = ""
    if isinstance(content, str) and content.strip():
        cleaned = content.strip()
        content_preview = cleaned[:400] + ("..." if len(cleaned) > 400 else "")

    return {
        "source": "transcript",
        "kind": kind,
        "ts_iso": st.get("created_at") or "",
        "event": stype or st.get("source") or "STEP",
        "conversation_id": conv_id,
        "conversation_title": conv_title,
        "step_index": st.get("step_index"),
        "model": st.get("model") or "",
        "thinking": st.get("thinking") or "",
        "actions": actions,
        "tool": actions[0]["tool"] if actions else "",
        "target": actions[0]["target"] if actions else "",
        "tokens": {
            "input": int(st.get("input_tokens") or 0),
            "cache_read": int(st.get("cache_read_tokens") or 0),
            "output": int(st.get("output_tokens") or 0),
        },
        "duration_sec": st.get("duration_sec"),
        "exit_code": st.get("exit_code"),
        "content_preview": content_preview,
    }


def read_recent_live_feed(conversations: List[Dict[str, Any]], limit: int = 60) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for conv in conversations[:5]:
        cid = conv.get("id") or ""
        ctitle = conv.get("title") or cid
        steps = conv.get("steps") or []
        for st in steps[-20:]:
            items.append(step_to_live_item(cid, ctitle, st))

    for ev in read_live_events(limit=limit):
        ev_copy = dict(ev)
        ev_copy.setdefault("source", "hook")
        ev_copy.setdefault("kind", "hook")
        items.append(ev_copy)

    items.sort(key=lambda x: str(x.get("ts_iso") or ""), reverse=True)
    return items[:limit]


def _hooks_optout_file() -> Path:
    return Path.home() / ".gemini" / "config" / ".antigravity_eye_hooks_disabled"


def install_telemetry_hooks() -> Dict[str, Any]:
    config_dir = Path.home() / ".gemini" / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    optout = _hooks_optout_file()
    if optout.is_file():
        try:
            optout.unlink()
        except OSError:
            pass
    hooks_file = config_dir / "hooks.json"
    collector = (Path(__file__).resolve().parent.parent / "scripts" / "hook_collector.py").resolve()

    hooks: Dict[str, Any] = {}
    if hooks_file.is_file():
        raw = hooks_file.read_text(encoding="utf-8", errors="replace").strip()
        if raw:
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    hooks = parsed
            except json.JSONDecodeError:
                hooks = {}

    cmd = f'"{sys.executable}" "{collector}"'
    # Register only non-gating observability hooks (omit PreToolUse so tool calls are never blocked)
    hooks["antigravity-eye-telemetry"] = {
        "enabled": True,
        "SessionStart": [{"type": "command", "command": cmd, "timeout": 5}],
        "PreInvocation": [{"type": "command", "command": cmd, "timeout": 5}],
        "PostInvocation": [{"type": "command", "command": cmd, "timeout": 5}],
        "PostToolUse": [{"matcher": "*", "hooks": [{"type": "command", "command": cmd, "timeout": 5}]}],
        "Stop": [{"type": "command", "command": cmd, "timeout": 5}],
    }
    hooks_file.write_text(json.dumps(hooks, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"ok": True, "hooks_installed": True, "path": str(hooks_file)}


def uninstall_telemetry_hooks() -> Dict[str, Any]:
    config_dir = Path.home() / ".gemini" / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    try:
        _hooks_optout_file().write_text("1", encoding="utf-8")
    except OSError:
        pass
    hooks_file = config_dir / "hooks.json"
    if not hooks_file.is_file():
        return {"ok": True, "hooks_installed": False, "path": str(hooks_file)}
    raw = hooks_file.read_text(encoding="utf-8", errors="replace").strip()
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict) and "antigravity-eye-telemetry" in parsed:
                del parsed["antigravity-eye-telemetry"]
                hooks_file.write_text(json.dumps(parsed, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        except json.JSONDecodeError:
            pass
    return {"ok": True, "hooks_installed": False, "path": str(hooks_file)}


def ensure_telemetry_hooks_installed() -> Dict[str, Any]:
    if _hooks_optout_file().is_file():
        return {"ok": True, "hooks_installed": False, "skipped": "user_opt_out"}
    return install_telemetry_hooks()


_USER_REQ_EXTRACT_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.DOTALL)


def build_message_flows(conv: Dict[str, Any]) -> List[Dict[str, Any]]:
    steps = conv.get("steps") or []
    transcript_path = str(conv.get("transcript_path") or "")
    events_file = get_events_file()
    hooks_file = Path.home() / ".gemini" / "config" / "hooks.json"

    provenance: List[str] = []
    if transcript_path:
        provenance.append(transcript_path)
    if hooks_file.is_file():
        provenance.append(str(hooks_file))
    if events_file.is_file():
        provenance.append(str(events_file))

    turns: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None

    def flush_current() -> None:
        if current is None:
            return
        denom = current["input_tokens"] + current["cache_read_tokens"]
        current["cache_hit_rate"] = round((current["cache_read_tokens"] / denom) * 100.0, 2) if denom > 0 else 0.0
        current["thinking_duration_sec"] = round(current["thinking_duration_sec"], 3)
        current["tool_duration_sec"] = round(current["tool_duration_sec"], 3)
        turns.append(current)

    for st in steps:
        stype = st.get("type") or ""
        if stype == "USER_INPUT" or st.get("source") == "USER_EXPLICIT":
            flush_current()
            raw_msg = str(st.get("content") or "").strip()
            m = _USER_REQ_EXTRACT_RE.search(raw_msg)
            msg_text = m.group(1).strip() if m else raw_msg
            current = {
                "turn_index": len(turns) + 1,
                "user_message": msg_text[:500] + ("..." if len(msg_text) > 500 else ""),
                "started_at": st.get("created_at") or "",
                "ended_at": st.get("created_at") or "",
                "thinking_duration_sec": 0.0,
                "tool_duration_sec": 0.0,
                "cloud_round_trips": 0,
                "models_used": [],
                "input_tokens": 0,
                "cache_read_tokens": 0,
                "output_tokens": 0,
                "cache_hit_rate": 0.0,
                "thinking_snippets": [],
                "local_context_sources": {"files": [], "commands": [], "urls": []},
                "provenance_files": provenance,
            }
            continue

        if current is None:
            continue

        ca = st.get("created_at") or ""
        if ca:
            current["ended_at"] = ca

        dur = st.get("duration_sec")
        if stype == "PLANNER_RESPONSE":
            current["cloud_round_trips"] += 1
            model = st.get("model") or ""
            if model and model not in current["models_used"]:
                current["models_used"].append(model)
            current["input_tokens"] += int(st.get("input_tokens") or 0)
            current["cache_read_tokens"] += int(st.get("cache_read_tokens") or 0)
            current["output_tokens"] += int(st.get("output_tokens") or 0)
            if dur is not None and 0.0 <= float(dur) <= 600.0:
                current["thinking_duration_sec"] += float(dur)

            th = st.get("thinking") or ""
            if th:
                current["thinking_snippets"].append({
                    "step_index": st.get("step_index"),
                    "model": model,
                    "duration_sec": dur,
                    "thinking": th[:450] + ("..." if len(th) > 450 else ""),
                })

            for tc in st.get("tool_calls") or []:
                tname = tc.get("name") or ""
                targs = _safe_parse_args(tc.get("args"))
                target = _extract_action_target(tname, targs)
                if tname in ("read_file", "view_file", "edit_file", "write_file", "replace_file_content", "multi_replace_file_content"):
                    if target and target not in current["local_context_sources"]["files"]:
                        current["local_context_sources"]["files"].append(target)
                elif tname == "run_command":
                    if target and target not in current["local_context_sources"]["commands"]:
                        current["local_context_sources"]["commands"].append(target)
                elif tname in ("search_web", "read_url_content"):
                    if target and target not in current["local_context_sources"]["urls"]:
                        current["local_context_sources"]["urls"].append(target)
        else:
            if dur is not None and 0.0 <= float(dur) <= 600.0:
                current["tool_duration_sec"] += float(dur)

    flush_current()
    return turns


def probe_cloud_edges() -> Dict[str, Any]:
    hosts = ["antigravity.google", "generativelanguage.googleapis.com"]
    endpoints: List[Dict[str, Any]] = []
    for host in hosts:
        ip = ""
        rdns = ""
        rtt_ms: Optional[float] = None
        status = "unreachable"
        try:
            infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            if infos:
                family, _, _, _, sockaddr = infos[0]
                ip = str(sockaddr[0])
                try:
                    rdns = socket.gethostbyaddr(ip)[0]
                except Exception:
                    rdns = ""
                t0 = time.perf_counter()
                with socket.socket(family, socket.SOCK_STREAM) as sock:
                    sock.settimeout(2.0)
                    sock.connect(sockaddr)
                rtt_ms = round((time.perf_counter() - t0) * 1000.0, 1)
                status = "reachable"
        except Exception:
            pass
        endpoints.append({
            "host": host,
            "ip": ip,
            "rdns": rdns,
            "rtt_ms": rtt_ms,
            "status": status,
        })

    return {
        "endpoints": endpoints,
        "note_tr": (
            "Burada gördüğün IP ve gecikme (RTT), bilgisayarının bağlandığı Google Anycast Edge (kenar) sunucusudur. "
            "Google Cloud içindeki fiziksel veri merkezi/bölge yönlendirmesi (ör. europe-west / us-central) "
            "yerel loglarda yayınlanmaz."
        ),
        "note_en": (
            "The IP and RTT shown here belong to the Google Anycast Edge server your machine connects to. "
            "Internal physical data-center routing inside Google Cloud is not exposed in local logs."
        ),
    }


def parse_model_version(model_id: str) -> Dict[str, str]:
    raw = (model_id or "").strip()
    low = raw.lower()
    family = "Unknown"
    if "gemini" in low or "neon" in low or "hydrogen" in low or "orchestrator" in low:
        family = "Gemini"
    elif "claude" in low or "opus" in low or "sonnet" in low:
        family = "Claude"
    elif "gpt" in low:
        family = "GPT"

    ver = ""
    m_ver = re.search(r"(\d+(?:[.-]\d+)?[bB]?)", raw)
    if m_ver:
        ver = m_ver.group(1).replace("-", ".")

    tier_parts: List[str] = []
    for kw in ("orchestrator", "xhigh", "high", "medium", "low", "flash_lite", "flash", "pro", "neon", "hydrogen", "opus", "sonnet"):
        if kw in low:
            tier_parts.append(kw)
    tier = " / ".join(tier_parts) if tier_parts else "standard"

    return {
        "raw": raw,
        "family": family,
        "version": ver or "—",
        "tier": tier,
    }


def detect_open_antigravity_windows() -> List[Dict[str, Any]]:
    windows: List[Dict[str, Any]] = []
    try:
        if sys.platform == "win32":
            ps_cmd = (
                "Get-Process | Where-Object { $_.ProcessName -match 'antigravity' -and $_.MainWindowTitle -ne '' } | "
                "Select-Object Id, ProcessName, MainWindowTitle, @{N='Start';E={try{$_.StartTime.ToString('s')}catch{''}}} | "
                "ConvertTo-Json -Compress"
            )
            out = subprocess.check_output(
                ["powershell", "-NoProfile", "-Command", ps_cmd],
                stderr=subprocess.DEVNULL,
                timeout=3,
            )
            text = out.decode("utf-8", errors="replace").strip()
            if text:
                parsed = json.loads(text)
                rows = parsed if isinstance(parsed, list) else [parsed]
                for r in rows:
                    if isinstance(r, dict):
                        windows.append({
                            "pid": r.get("Id"),
                            "process": r.get("ProcessName") or "Antigravity",
                            "title": r.get("MainWindowTitle") or "",
                            "started_at": r.get("Start") or "",
                        })
        else:
            out = subprocess.check_output(["ps", "-eo", "pid,comm,args"], stderr=subprocess.DEVNULL, timeout=3)
            for line in out.decode("utf-8", errors="replace").splitlines()[1:]:
                if "antigravity" in line.lower() and "antigravityeye" not in line.lower():
                    parts = line.strip().split(None, 2)
                    if len(parts) >= 2:
                        windows.append({
                            "pid": int(parts[0]) if parts[0].isdigit() else parts[0],
                            "process": parts[1],
                            "title": parts[2][:120] if len(parts) > 2 else parts[1],
                            "started_at": "",
                        })
    except Exception:
        pass
    return windows


def build_brain_registry(conversations: List[Dict[str, Any]], agy_version: Dict[str, str]) -> Dict[str, Any]:
    now_ts = time.time()
    ver_str = agy_version.get("version") or ""
    active_brains: List[Dict[str, Any]] = []
    previous_brains: List[Dict[str, Any]] = []

    for idx, c in enumerate(conversations, start=1):
        mtime = float(c.get("mtime") or 0.0)
        is_active = (now_ts - mtime) <= 900.0 if mtime > 0 else False

        mstats = c.get("model_stats") or {}
        models_detail: List[Dict[str, Any]] = []
        seen_m: Set[str] = set()
        for mname, ms in mstats.items():
            seen_m.add(mname)
            parsed = parse_model_version(mname)
            parsed["calls"] = int(ms.get("calls") or 0)
            parsed["tokens"] = int(ms.get("input_tokens") or 0) + int(ms.get("output_tokens") or 0)
            models_detail.append(parsed)
        for mname in c.get("models_used") or []:
            if mname not in seen_m:
                parsed = parse_model_version(mname)
                parsed["calls"] = 0
                parsed["tokens"] = 0
                models_detail.append(parsed)

        entry = {
            "brain_num": idx,
            "brain_id": c.get("id") or "",
            "title": c.get("title") or "",
            "product": c.get("product") or "",
            "status": "active" if is_active else "previous",
            "updated_at": c.get("updated_at") or "",
            "step_count": c.get("step_count") or 0,
            "active_work_sec": c.get("total_active_work_sec") or 0.0,
            "antigravity_version": ver_str,
            "models": models_detail,
            "model_switches": c.get("model_switches") or [],
        }
        if is_active:
            active_brains.append(entry)
        else:
            previous_brains.append(entry)

    return {
        "antigravity_version": agy_version,
        "open_windows": detect_open_antigravity_windows(),
        "active_brains": active_brains,
        "previous_brains": previous_brains,
        "total_brains": len(conversations),
    }


def _detect_user_region() -> Dict[str, Any]:
    offset_sec = datetime.now().astimezone().utcoffset().total_seconds() if datetime.now().astimezone().utcoffset() else 0
    offset_hrs = round(offset_sec / 3600.0, 1)
    if 2.5 <= offset_hrs <= 3.5:
        return {"name": "Istanbul / Turkiye", "code": "TR", "lat": 41.01, "lon": 28.98, "utc_offset": offset_hrs}
    if 0.5 <= offset_hrs <= 2.4:
        return {"name": "Central Europe", "code": "EU", "lat": 50.11, "lon": 8.68, "utc_offset": offset_hrs}
    if -0.5 <= offset_hrs < 0.5:
        return {"name": "Western Europe / UK", "code": "UK", "lat": 51.51, "lon": -0.13, "utc_offset": offset_hrs}
    if -6.0 <= offset_hrs <= -3.5:
        return {"name": "North America East", "code": "US-E", "lat": 40.71, "lon": -74.01, "utc_offset": offset_hrs}
    if -9.0 <= offset_hrs < -6.0:
        return {"name": "North America West", "code": "US-W", "lat": 37.77, "lon": -122.42, "utc_offset": offset_hrs}
    if 7.0 <= offset_hrs <= 10.0:
        return {"name": "East Asia", "code": "APAC", "lat": 35.68, "lon": 139.69, "utc_offset": offset_hrs}
    return {"name": "Local Region", "code": "LOC", "lat": 41.01, "lon": 28.98, "utc_offset": offset_hrs}


_HOP_IP_RE = re.compile(r"(\d{1,3}(?:\.\d{1,3}){3})")
_HOP_MS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*ms", re.IGNORECASE)


def _run_fast_traceroute(target_host: str) -> List[Dict[str, Any]]:
    hops: List[Dict[str, Any]] = []
    try:
        if sys.platform == "win32":
            cmd = ["tracert", "-d", "-h", "10", "-w", "350", target_host]
        else:
            cmd = ["traceroute", "-n", "-m", "10", "-w", "1", target_host]
        out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, timeout=7)
        text = out.decode("utf-8", errors="replace")
        for line in text.splitlines():
            s = line.strip()
            if not s or not s[0].isdigit():
                continue
            parts = s.split()
            if not parts[0].isdigit():
                continue
            hop_num = int(parts[0])
            ip_m = _HOP_IP_RE.search(s)
            ip_str = ip_m.group(1) if ip_m else "*"
            ms_vals = [float(x) for x in _HOP_MS_RE.findall(s)]
            rtt = round(sum(ms_vals) / len(ms_vals), 1) if ms_vals else None
            if hop_num == 1 or ip_str.startswith(("192.168.", "10.", "172.16.", "172.17.", "172.18.")):
                role = "local_gateway"
            elif ip_str.startswith(("142.250.", "172.217.", "34.", "35.", "74.125.", "108.177.")):
                role = "google_edge"
            else:
                role = "isp_exchange"
            hops.append({"hop": hop_num, "ip": ip_str, "rtt_ms": rtt, "role": role})
    except Exception:
        pass
    return hops


def build_world_map_telemetry() -> Dict[str, Any]:
    user_region = _detect_user_region()
    data_centers = [
        {"id": "europe-west3", "name": "Frankfurt (europe-west3)", "lat": 50.11, "lon": 8.68},
        {"id": "europe-west1", "name": "Belgium (europe-west1)", "lat": 50.45, "lon": 3.82},
        {"id": "europe-west2", "name": "London (europe-west2)", "lat": 51.51, "lon": -0.13},
        {"id": "europe-west4", "name": "Eemshaven (europe-west4)", "lat": 53.44, "lon": 6.83},
        {"id": "europe-central2", "name": "Warsaw (europe-central2)", "lat": 52.23, "lon": 21.01},
        {"id": "us-east4", "name": "Virginia (us-east4)", "lat": 39.04, "lon": -77.49},
        {"id": "us-central1", "name": "Iowa (us-central1)", "lat": 41.26, "lon": -95.86},
        {"id": "asia-southeast1", "name": "Singapore (asia-southeast1)", "lat": 1.35, "lon": 103.82},
        {"id": "asia-northeast1", "name": "Tokyo (asia-northeast1)", "lat": 35.68, "lon": 139.69},
    ]

    def dist2(dc: Dict[str, Any]) -> float:
        return math.hypot(dc["lat"] - user_region["lat"], dc["lon"] - user_region["lon"])

    primary_dc = min(data_centers, key=dist2)
    probe = probe_cloud_edges()
    endpoints = probe.get("endpoints") or []
    rtts = [float(e["rtt_ms"]) for e in endpoints if e.get("rtt_ms") is not None]
    total_rtt = round(sum(rtts) / len(rtts), 1) if rtts else None
    outgoing_ms = round(total_rtt * 0.5, 1) if total_rtt is not None else None
    return_ms = round(total_rtt - outgoing_ms, 1) if (total_rtt is not None and outgoing_ms is not None) else None

    hops = _run_fast_traceroute("generativelanguage.googleapis.com")

    return {
        "user_region": user_region,
        "data_centers": data_centers,
        "primary_dc": primary_dc,
        "edges": endpoints,
        "hops": hops,
        "total_rtt_ms": total_rtt,
        "outgoing_ms": outgoing_ms,
        "return_ms": return_ms,
        "note_tr": probe.get("note_tr", ""),
        "note_en": probe.get("note_en", ""),
    }
