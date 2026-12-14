# AntigravityEye — English User Guide

**AntigravityEye** is a zero-dependency local observability dashboard for Google Antigravity. It lets you inspect model thinking durations, thought contents, keyword-based thought-to-action traces, file/command/URL access footprints, estimated token/cost usage, and active skills/policies.

---

## 1. Requirements

- **Python 3.9 or higher** (check with `python --version` or `py --version`)
- **No external packages required** (no `pip install`; uses Python standard library only)
- OS: Windows (recommended launchers), macOS, or Linux (`python3 backend/server.py`)

---

## 2. Launching the Dashboard

### A. Windows (`AntigravityEye.bat` / `AntigravityEye.ps1`)
1. Double-click **`AntigravityEye.bat`** in the project directory.
2. The server starts on `http://127.0.0.1:8765` and opens your browser automatically.
3. Or use PowerShell with parameters:
```powershell
.\AntigravityEye.ps1 -Port 9000
.\AntigravityEye.ps1 -Demo
.\AntigravityEye.ps1 -NoBrowser
```

### B. macOS (`AntigravityEye.command` / `AntigravityEye.sh`)
1. Double-click **`AntigravityEye.command`** in Finder (if needed once: `chmod +x AntigravityEye.command`).
2. Or run in Terminal:
```bash
./AntigravityEye.sh
```

### C. Linux (`AntigravityEye.sh`)
```bash
chmod +x AntigravityEye.sh
./AntigravityEye.sh
```

### D. Direct Python Launch
```bash
python3 backend/server.py --port 8765
```

---

## 3. Top Control Bar

- **Data Source (`Auto` / `Local` / `Demo`):**
  - **Auto:** Scans `~/.gemini/antigravity/brain/` (and CLI/IDE variants) first; if no readable local sessions exist, falls back to `demo_data/`.
  - **Local:** Displays only your real local Antigravity sessions.
  - **Demo:** Displays the built-in synthetic sample session (`demo-session-001`).
- **Language Switcher (`TR` | `EN`):** Strictly supports Turkish and English. Your selection is saved in `localStorage`.
- **Refresh:** Reloads the latest transcripts, skills, and policies from disk.

---

## 4. Dashboard Tabs

### 1. Overview
- **KPI Cards:** Total conversations, average thinking time, total tokens + estimated thinking tokens, **Cache Hit Rate (%)**, and **estimated cost (USD)**.
- **Charts:** Models used and top tools invoked.
- **Conversations Table:** Click any row to jump directly to its **Trajectory & Thinking Time** view.

### 2. Keyword → Thought & Action
Designed to show **what the model was thinking and which exact actions it triggered from that thought**:
1. Enter a keyword or phrase in the search box (e.g., `cache`, `security`, `refactor`).
2. Optionally check **Regex** or filter by a specific conversation.
3. Click **Search** (or press `Enter`).
4. Each result card shows the highlighted `thinking` block **on the left** and the exact `tool_calls` (with arguments, status, and output preview) triggered in that same step **on the right**.

### 3. Trajectory & Thinking Time
- Displays every step of the selected session in chronological order with duration bars, model name, `in / cache / out` token counts, and expandable thinking blocks.
- For truncated outputs, click **Load Full Content** to lazy-load the full step from `transcript_full.jsonl`.

### 4. Access Footprint
Categorizes everything the model touched during the selected session:
- **Files Read** (`read_file`, `view_file`)
- **Files Written / Edited** (`edit_file`, `write_file`)
- **Directories Visited**
- **Commands Executed** (`run_command` with exit code and duration)
- **Web Searches & URLs**
- **Subagents** (`invoke_subagent` with role and model)

### 5. Skills & Policies
- Inventories Built-in, Global, and Plugin skills, rules, MCP servers, and `hooks.json` entries.
- Skills that were actually read/activated in inspected sessions are marked with an **"Activated in Session"** badge.

### 6. Live Trace (Optional Hook Telemetry)
To stream real-time events with millisecond precision while Antigravity is running:
- **Windows (PowerShell):** `.\scripts\install-hooks.ps1` (remove: `.\scripts\uninstall-hooks.ps1`)
- **macOS & Linux (Bash):** `./scripts/install-hooks.sh` (remove: `./scripts/uninstall-hooks.sh`)

This safely merges `antigravity-eye-telemetry` into `~/.gemini/config/hooks.json` without disturbing existing hooks.

---

## 5. Using the `/AntigravityEye` Skill

You can type `/AntigravityEye` inside any Antigravity chat to activate the global skill and inspect thinking trajectories, access footprints, or token estimates directly in conversation.

---

## 6. Privacy & Troubleshooting

- **100% Local:** The server binds strictly to `127.0.0.1` and never sends data externally.
- **Port 8765 already in use:** Run `.\AntigravityEye.ps1 -Port 8770` (Windows) or `./AntigravityEye.sh --port 8770` (macOS/Linux).
- **No local sessions shown:** Switch the top bar to **Demo** to explore the UI with sample data, or verify sessions exist under `~/.gemini/antigravity/brain/`.
