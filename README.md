![AntigravityEye Banner](./docs/assets/banner.jpg)

# AntigravityEye

**Local Observability & X-Ray Dashboard for Google Antigravity**

![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)
![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero%20(Stdlib%20Only)-34d399)
![100% Local](https://img.shields.io/badge/Privacy-100%25%20Local%20(127.0.0.1)-38bdf8)
![Platforms](https://img.shields.io/badge/OS-Windows%20%7C%20macOS%20%7C%20Linux-818cf8)
![Languages](https://img.shields.io/badge/UI-TR%20%7C%20EN-fbbf24)
![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)

AntigravityEye lets you inspect how Antigravity models think, how long each step takes, which files/commands/URLs they touch, how many tokens and estimated cost they consume, which skills/policies are active, and how requests route across the network — **100% locally on `127.0.0.1` with zero `pip install` dependencies**.

---

## User Guides / Kullanım Kılavuzları

- 🇹🇷 **Türkçe Kullanım Kılavuzu:** [docs/KULLANIM_KILAVUZU_TR.md](./docs/KULLANIM_KILAVUZU_TR.md)
- 🇬🇧 **English User Guide:** [docs/USER_GUIDE_EN.md](./docs/USER_GUIDE_EN.md)

---

## Dashboard Modules / Panel Modülleri

| Module | What It Shows |
| :--- | :--- |
| **1. Overview & Model History** | Total usage hours, active work time (thinking + tools), active days, cache hit %, estimated USD cost, installed Antigravity version, and per-model comparison across all current & past sessions. |
| **2. Keyword → Thought & Action** | Search inside `thinking` blocks (plain text or regex, filterable by session & model) and inspect the exact `tool_calls` and results triggered from each thought. |
| **3. Trajectory & Thinking Time** | Step-by-step chronological waterfall with duration bars, token breakdown, model switches, and lazy-loading for truncated `transcript_full.jsonl` outputs. |
| **4. Access Footprint** | Files read, files written/edited, visited directories, executed shell commands + exit codes, web queries/URLs, and spawned subagents. |
| **5. Skills & Policies** | Inventories Built-in, Global, and Plugin skills, rules, MCP servers, and `hooks.json` entries — highlighting skills actually activated in sessions. |
| **6. Data Flow & Routing** | 5-stage end-to-end message journey, per-turn cloud round-trips, local data provenance, and on-demand Anycast Edge IP / RTT (`ms`) probe. |
| **7. Global Data Flow Map** | Interactive **176-country** offline Natural Earth dark SVG world map (Zoom/Pan + Europe & TR focus) with animated outgoing/returning `ms` arcs and real traceroute hops. |
| **8. Brains & Windows Registry** | Live detection of open Antigravity windows, active/new brains, and searchable previous conversation archive with Brain `#`, Brain UUID, and parsed model versions. |
| **9. Live Activity Stream (SSE)** | Real-time `transcript.jsonl` tailing + automatic non-blocking `hooks.json` telemetry (auto-installed on startup, zero manual setup). |

---

## Quick Start / Hızlı Başlangıç

### Windows
- Double-click **`AntigravityEye.bat`** (auto-elevates to Administrator via UAC and opens `http://127.0.0.1:8765`).
- Or via PowerShell:
  ```powershell
  .\AntigravityEye.ps1
  # Optional flags: -Port 8765 -Demo -NoBrowser
  ```

### macOS
- Double-click **`AntigravityEye.command`** in Finder (if needed once: `chmod +x AntigravityEye.command`).
- Or via Terminal:
  ```bash
  ./AntigravityEye.sh
  ```

### Linux
```bash
chmod +x AntigravityEye.sh scripts/install-hooks.sh scripts/uninstall-hooks.sh
./AntigravityEye.sh
```

> **Note on Telemetry Hooks:** AntigravityEye automatically configures safe, non-gating telemetry hooks (`SessionStart`, `PreInvocation`, `PostInvocation`, `PostToolUse`, `Stop` — **never** `PreToolUse`) on startup. You can toggle or remove them anytime from the **Live Trace** tab or via `scripts/uninstall-hooks.ps1` / `scripts/uninstall-hooks.sh`.

---

## Project Structure

```text
AntigravityEye/
├── AntigravityEye.bat             # Windows UAC launcher
├── AntigravityEye.ps1             # Windows PowerShell launcher
├── AntigravityEye.command         # macOS Finder double-click launcher
├── AntigravityEye.sh              # Linux / macOS terminal launcher
├── backend/
│   ├── server.py                  # 127.0.0.1 HTTP API + SSE live stream
│   ├── transcript_parser.py       # transcript.jsonl & lazy transcript_full.jsonl parser
│   └── analyzers.py               # Search, footprint, policies, world map, brains & hooks
├── frontend/
│   ├── index.html                 # Self-contained dark SPA (strictly TR | EN)
│   └── world_geo.json             # Offline 176-country Natural Earth GeoJSON
├── scripts/
│   ├── hook_collector.py          # Fast (<15ms) hook event logger
│   ├── install-hooks.ps1 / .sh    # Manual hook installers
│   └── uninstall-hooks.ps1 / .sh  # Hook removers with opt-out persistence
├── docs/
│   ├── KULLANIM_KILAVUZU_TR.md    # Turkish user guide
│   └── USER_GUIDE_EN.md           # English user guide
└── demo_data/                     # Synthetic sample session for instant preview
```

---

## Privacy / Gizlilik

- Binds strictly to **`127.0.0.1`** (localhost only).
- Sends **zero** data to external servers.
- Ships only synthetic sample data under `demo_data/`.

---

## License & Disclaimer / Lisans & Bilgilendirme

- **License:** [MIT License](./LICENSE)
- **Map Data:** Natural Earth (Public Domain)
- **Disclaimer:** AntigravityEye is an independent open-source community tool and is not officially affiliated with Google. / AntigravityEye bağımsız bir açık kaynak topluluk projesidir; Google ile resmi bir bağlantısı yoktur.
