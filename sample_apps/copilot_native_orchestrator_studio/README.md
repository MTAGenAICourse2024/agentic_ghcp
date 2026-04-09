# 🎛️ Orchestrator Studio — Installation Guide

Unified Streamlit UI to run 3 distinct AI orchestration patterns, all backed
by MCP skills auto-discovered from `.claude/skills/`.

## Orchestrators

| # | Name | Language | Architecture |
|---|------|----------|-------------|
| 1 | **Copilot Native** | Python (async) | GitHub Models API + MCP tools, native OpenAI function-calling |
| 2 | **Copilot Extension** | Node.js | Simple agentic loop via `@copilot-extensions/preview-sdk` |
| 3 | **Copilot Agentic** | Node.js | 6-phase explainable reasoning (Understand → Plan → Execute → Reflect → Synthesize → Explain) |

---

## Prerequisites

- **Python 3.11+** (tested with 3.14)
- **Node.js 20+** (tested with 24.x) — required for orchestrators 2 & 3
- **GitHub CLI** (`gh`) — for `gh auth token` authentication
- **ffmpeg** on PATH — required by video/audio skills

---

## 1. Python Environment

```powershell
cd orchestrator_studio_dist

# Create and activate a virtual environment
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# Install Python dependencies
pip install streamlit python-dotenv httpx truststore urllib3 mcp langgraph
```

### Full pip list

| Package | Used by |
|---------|---------|
| `streamlit` | UI framework |
| `python-dotenv` | `.env` loading |
| `httpx` | Async HTTP (Copilot Native) |
| `mcp` | Model Context Protocol client/server |
| `langgraph` | State graph orchestration (MCP client) |
| `truststore` | Enterprise SSL (optional) |
| `urllib3` | HTTP warnings suppression (optional) |

---

## 2. Node.js Dependencies

```powershell
cd copilot_sdk_orchestrator
npm install
cd ..
```

This installs `@copilot-extensions/preview-sdk`, `dotenv`, `node-fetch`, and `https-proxy-agent`.

---

## 3. Environment Variables

Copy and edit the `.env` file in the root of the distribution:

```ini
# Required — GitHub Models API access
GITHUB_TOKEN=ghp_your_token_here

# Optional — ChAI skills (Intel AI Assistants)
CHAI_SDK_CLIENT_SECRET=your_secret_here

# Optional — proxy (enterprise networks)
HTTP_PROXY=http://your-proxy:port
http_proxy=http://your-proxy:port
```

**Authentication options:**
- Set `GITHUB_TOKEN` in `.env`, **or**
- Run `gh auth login` so that `gh auth token` works

---

## 4. Skills

The `.claude/skills/` directory contains skill folders, each with a `SKILL.md`
descriptor. Skills are auto-discovered at runtime — no configuration needed.

Currently available skills:

| Skill | Description |
|-------|-------------|
| `canvas-design` | Canvas/design generation |
| `docx` | Word document processing |
| `math-compute` | Calculate math expressions (trig, logs, combinatorics) |
| `mermaid-gen` | Generate and validate Mermaid diagrams |
| `pdf` | PDF document processing |
| `pptx` | PowerPoint document processing |
| `travel-planner` | Packing recommendations based on live weather at destination |
| `video-clip-extractor` | Extract clips from video files |
| `weather` | Current weather lookup for any city (Open-Meteo API) |
| `xlsx` | Excel document processing |

To add a new skill, create a folder under `.claude/skills/` with:
- A `SKILL.md` file (YAML frontmatter with `name` and `description`)
- A Python entry point script

---

## 5. Launch

```powershell
streamlit run orchestrator_studio.py --server.port 8503
```

Open **http://localhost:8503** in your browser.

---

## Folder Structure

```
orchestrator_studio_dist/
├── orchestrator_studio.py          # Main Streamlit app
├── copilot_native_orchestrator.py  # Orchestrator 1: Python + GitHub Models + MCP
├── copilot_extension_orchestrator.py # Orchestrators 2 & 3: Node.js wrappers
├── mcp_skills_client.py            # MCP client (discovers & calls tools)
├── mcp_skills_server.py            # MCP server (exposes skills as tools)
├── mcp_bridge.py                   # MCP bridge for Node.js orchestrators
├── .env                            # Environment variables
├── copilot_sdk_orchestrator/       # Node.js SDK orchestrators
│   ├── orchestrator.mjs            # Simple agentic loop
│   ├── agentic_orchestrator.mjs    # 6-phase reasoning
│   ├── package.json
│   └── package-lock.json
└── .claude/skills/                 # Auto-discovered skill folders
    ├── canvas-design/
    ├── docx/
    ├── math-compute/
    ├── mermaid-gen/
    ├── pdf/
    ├── pptx/
    ├── travel-planner/
    ├── video-clip-extractor/
    ├── weather/
    └── xlsx/
```

---

## Troubleshooting

| Issue | Fix |
|-------|-----|
| `GITHUB_TOKEN missing` | Set in `.env` or run `gh auth login` |
| `No MCP tools discovered` | Ensure `mcp_skills_server.py` is present and `.claude/skills/` has SKILL.md files |
| `Port already in use` | Use `--server.port 8504` (or any free port) |
| `Node.js not installed` | Install Node.js 20+ — only needed for Extension/Agentic orchestrators |
| `npm install fails` | Run inside `copilot_sdk_orchestrator/` directory |
