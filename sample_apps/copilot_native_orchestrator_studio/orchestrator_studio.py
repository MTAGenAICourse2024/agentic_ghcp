"""
🎛️ Orchestrator Studio
========================
Unified Streamlit UI to run 4 distinct orchestration patterns — all backed
by MCP skills discovered from mcp_skills_server.py.

Orchestrators (each with a unique architecture):
  1. Copilot Native (GitHub Models + MCP) — Python, GitHub Models API, MCP tools, native function-calling
  2. Copilot Extension (Node.js SDK)      — Node.js, simple agentic loop, local skills, subprocess
  3. Copilot Agentic (Node.js SDK)        — Node.js, 6-phase reasoning, local skills, subprocess

Launch:
    streamlit run orchestrator_studio.py --server.port 8503

Author: WCS Engineering
Date:   March 2026
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
except Exception:
    pass

import streamlit as st
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent / ".env")

# Enterprise SSL
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass
try:
    import urllib3
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
except Exception:
    pass

WORKSPACE_ROOT = Path(__file__).resolve().parent
OUTPUT_DIR = WORKSPACE_ROOT / "video_qa_output"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def _find_videos() -> List[str]:
    """Quick scan for video files in common locations."""
    exts = {".mp4", ".mkv", ".avi", ".mov", ".webm"}
    vids = []
    for folder in ["Data/Videos", "Data/BM_Educational_Videos", "video_qa_output"]:
        p = WORKSPACE_ROOT / folder
        if p.is_dir():
            for f in sorted(p.iterdir()):
                if f.suffix.lower() in exts:
                    vids.append(str(f.relative_to(WORKSPACE_ROOT)))
    return vids[:30]


# ============================================================================
# Orchestrator Registry
# ============================================================================

# ── GitHub Models — full model catalogue ──
GITHUB_MODELS = [
    "openai/gpt-4o-mini",
    "openai/gpt-4o",
    "openai/gpt-4.1-nano",
    "openai/gpt-4.1-mini",
    "openai/gpt-4.1",
    "openai/o3-mini",
    "openai/o4-mini",
    "openai/o3",
    "anthropic/claude-opus-4.6",
    "google/gemini-3.1-pro",
]

GITHUB_MODELS_NO_PREFIX = [
    "gpt-4o-mini",
    "gpt-4o",
    "gpt-4.1-nano",
    "gpt-4.1-mini",
    "gpt-4.1",
    "o3-mini",
    "o4-mini",
    "o3",
    "claude-opus-4.6",
    "gemini-3.1-pro",
]

ORCHESTRATORS = {
    "copilot_native": {
        "label": "🐙 Copilot Native (GitHub Models + MCP)",
        "short": "GH Models + MCP",
        "icon": "🐙",
        "color": "#4a9eff",
        "description": (
            "**Language:** Python (async)  •  **LLM:** GitHub Models API  •  **Tools:** MCP auto-discovery  •  "
            "**Protocol:** Native OpenAI function-calling (`tool_calls`)\n\n"
            "Converts MCP tool schemas to OpenAI function definitions, then sends them "
            "with `tool_choice: \"auto\"` — the model returns real `tool_calls` in the response. "
            "No prompt engineering needed. Uses async `httpx` for non-blocking HTTP. "
            "Closest to how a real **GitHub Copilot agent** works in the SDK cookbook."
        ),
        "auth_label": "GITHUB_TOKEN",
        "models": GITHUB_MODELS,
        "default_model": "openai/gpt-4o-mini",
        "module": "copilot_native_orchestrator",
    },
    "copilot_extension": {
        "label": "🔷 Copilot Extension (Node.js SDK)",
        "short": "Node.js Extension",
        "icon": "🔷",
        "color": "#00b894",
        "description": (
            "**Language:** Node.js  •  **LLM:** GitHub Models API  •  **Tools:** MCP auto-discovery + local skills  •  "
            "**Protocol:** OpenAI function-calling via `@copilot-extensions/preview-sdk`\n\n"
            "Runs `orchestrator.mjs` as a subprocess — a **simple agentic loop** "
            "(query → tool_calls → execute → answer). "
            "MCP-discovered tools are passed via `--tools-json` and executed through `mcp_bridge.py`. "
            "Can be registered as a real GitHub Copilot Extension endpoint with "
            "request verification, SSE streaming, and the full Extension protocol."
        ),
        "auth_label": "gh auth token",
        "models": GITHUB_MODELS_NO_PREFIX,
        "default_model": "gpt-4o-mini",
        "module": "copilot_extension_orchestrator",
    },
    "copilot_agentic": {
        "label": "🧠 Copilot Agentic (Node.js 6-Phase)",
        "short": "Node.js 6-Phase",
        "icon": "🧠",
        "color": "#9b59b6",
        "description": (
            "**Language:** Node.js  •  **LLM:** GitHub Models API  •  **Tools:** MCP auto-discovery + local skills  •  "
            "**Protocol:** SDK `prompt()` + direct API hybrid\n\n"
            "Multi-phase **explainable reasoning** via `agentic_orchestrator.mjs`:\n"
            "1️⃣ UNDERSTAND — Parse intent & entities\n"
            "2️⃣ PLAN — Create step-by-step execution plan with rationale\n"
            "3️⃣ EXECUTE — Run tools via MCP bridge + local skills (direct API, since SDK has a camelCase bug)\n"
            "4️⃣ REFLECT — Evaluate result quality, decide if goals are met\n"
            "5️⃣ SYNTHESIZE — Produce polished final answer\n"
            "6️⃣ EXPLAIN — Generate human-readable reasoning report\n\n"
            "Each phase is timed and produces structured JSON output for full observability."
        ),
        "auth_label": "gh auth token",
        "models": GITHUB_MODELS_NO_PREFIX,
        "default_model": "gpt-4o-mini",
        "module": "copilot_extension_orchestrator",
    },
}

# ============================================================================
# CSS
# ============================================================================

CUSTOM_CSS = """
<style>
/* Dark theme */
.stApp, .main, [data-testid="stAppViewContainer"],
[data-testid="stMain"], [data-testid="stMainBlockContainer"],
[data-testid="stVerticalBlock"], [data-testid="stAppViewBlockContainer"] {
    background-color: #0d1117 !important;
    color: #c9d1d9 !important;
}
section[data-testid="stSidebar"] {
    background: linear-gradient(180deg, #0a1628 0%, #162240 100%);
}
section[data-testid="stSidebar"] .stMarkdown h1,
section[data-testid="stSidebar"] .stMarkdown h2,
section[data-testid="stSidebar"] .stMarkdown h3 {
    color: #FFD700 !important;
}
section[data-testid="stSidebar"] .stMarkdown p,
section[data-testid="stSidebar"] .stMarkdown li,
section[data-testid="stSidebar"] label,
section[data-testid="stSidebar"] span {
    color: #E0E0E0 !important;
}
.stApp h1, .stApp h2, .stApp h3, .stApp h4 { color: #e6edf3 !important; }
.stApp p, .stApp li, .stApp label, .stApp span { color: #c9d1d9 !important; }
[data-testid="stTextInput"] input,
[data-testid="stTextArea"] textarea {
    background-color: #161b22 !important;
    color: #c9d1d9 !important;
    border-color: #30363d !important;
}
[data-testid="stSelectbox"] > div > div {
    background-color: #161b22 !important;
    color: #c9d1d9 !important;
}
.stButton > button {
    background: linear-gradient(135deg, #238636 0%, #2ea043 100%) !important;
    color: white !important;
    border: none !important;
    padding: 0.5rem 1.5rem !important;
    border-radius: 8px !important;
    font-weight: 600 !important;
}
.stButton > button:hover {
    background: linear-gradient(135deg, #2ea043 0%, #3fb950 100%) !important;
}

/* Orchestrator cards */
.orch-card {
    background: linear-gradient(135deg, #161b22 0%, #1c2333 100%);
    border: 1px solid #30363d;
    border-radius: 12px;
    padding: 1.2rem;
    margin-bottom: 0.8rem;
    transition: border-color 0.3s;
}
.orch-card:hover { border-color: #58a6ff; }
.orch-card .orch-title { font-size: 1.1rem; font-weight: 700; margin-bottom: 0.3rem; }
.orch-card .orch-desc { font-size: 0.85rem; color: #8b949e; }

/* Result box */
.result-box {
    background: #161b22;
    border: 1px solid #30363d;
    border-radius: 10px;
    padding: 1.2rem;
    margin-top: 1rem;
}
.result-header {
    font-size: 1.1rem;
    font-weight: 700;
    margin-bottom: 0.5rem;
}

/* Reasoning steps */
.reasoning-step {
    font-family: 'Cascadia Code', 'Fira Code', monospace;
    font-size: 0.82rem;
    padding: 0.15rem 0;
    color: #8b949e;
}

/* Metric cards */
.metric-row { display: flex; gap: 12px; flex-wrap: wrap; margin: 0.8rem 0; }
.metric-card {
    background: #21262d;
    border: 1px solid #30363d;
    border-radius: 8px;
    padding: 0.6rem 1rem;
    min-width: 100px;
    text-align: center;
}
.metric-card .label { font-size: 0.7rem; color: #8b949e; text-transform: uppercase; }
.metric-card .value { font-size: 1.2rem; font-weight: 700; color: #58a6ff; }

/* Tool badge */
.tool-badge {
    display: inline-block;
    background: #1f6feb33;
    color: #58a6ff;
    border: 1px solid #1f6feb;
    border-radius: 20px;
    padding: 0.2rem 0.7rem;
    font-size: 0.78rem;
    margin: 0.15rem 0.3rem 0.15rem 0;
}

/* Auth pill */
.auth-ok { color: #3fb950; }
.auth-missing { color: #f85149; }

/* Status indicator */
.status-dot {
    display: inline-block;
    width: 8px; height: 8px;
    border-radius: 50%;
    margin-right: 6px;
}
.status-ok { background: #3fb950; }
.status-warn { background: #d29922; }
.status-err { background: #f85149; }
</style>
"""


# ============================================================================
# Helpers
# ============================================================================

def _get_event_loop():
    """Get or create an asyncio event loop (Streamlit-safe)."""
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        return loop
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        return loop


def _run_async(coro):
    """Run an async coroutine from sync Streamlit context."""
    loop = _get_event_loop()
    return loop.run_until_complete(coro)


def _check_auth(orch_key: str) -> tuple[bool, str]:
    """Check authentication status for an orchestrator."""
    if orch_key == "copilot_native":
        tok = os.environ.get("GITHUB_TOKEN", "")
        return (bool(tok), "GITHUB_TOKEN set" if tok else "GITHUB_TOKEN missing")
    elif orch_key in ("copilot_extension", "copilot_agentic"):
        import shutil
        node = shutil.which("node")
        if not node:
            return (False, "Node.js not installed")
        # Check gh auth
        import subprocess
        try:
            r = subprocess.run(["gh", "auth", "token"], capture_output=True, text=True, timeout=5)
            if r.returncode == 0 and r.stdout.strip():
                return (True, "gh auth token OK")
        except Exception:
            pass
        tok = os.environ.get("GITHUB_TOKEN", "")
        return (bool(tok), "GITHUB_TOKEN set" if tok else "gh auth / GITHUB_TOKEN missing")
    return (False, "Unknown orchestrator")


def _metrics_html(metrics: Dict[str, str]) -> str:
    """Render metric cards row."""
    cards = []
    for label, value in metrics.items():
        cards.append(
            f'<div class="metric-card">'
            f'<div class="label">{label}</div>'
            f'<div class="value">{value}</div>'
            f'</div>'
        )
    return '<div class="metric-row">' + "".join(cards) + '</div>'


def _tools_html(tools: List[str]) -> str:
    """Render tool badges."""
    if not tools:
        return '<span style="color:#8b949e">No tools called</span>'
    return "".join(f'<span class="tool-badge">{t}</span>' for t in tools)


# ============================================================================
# Skill Discovery from .claude/skills/
# ============================================================================

SKILLS_DIR = WORKSPACE_ROOT / ".claude" / "skills"


@st.cache_resource(show_spinner="🔍 Discovering skills from .claude/skills/ …")
def discover_skills_from_dir() -> List[Dict]:
    """Scan .claude/skills/*/SKILL.md and return a list of skill metadata dicts.

    Handles two frontmatter styles:
      1. Standard ``---`` YAML frontmatter
      2. Code-fenced  ````skill\\n---\\n…\\n---``  (used by several skills)
    Falls back to the directory name when no parseable frontmatter is found.
    """
    skills: List[Dict] = []
    if not SKILLS_DIR.is_dir():
        return skills
    for skill_md in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        try:
            text = skill_md.read_text(encoding="utf-8")
        except Exception:
            continue

        yaml_block = ""
        if text.startswith("---"):
            # Style 1: raw ---\n…\n---
            parts = text.split("---", 2)
            if len(parts) >= 3:
                yaml_block = parts[1]
        elif text.lstrip().startswith("```"):
            # Style 2: ```skill\n---\n…\n---  (code fenced)
            m = re.search(r"---\s*\n(.*?)\n\s*---", text, re.DOTALL)
            if m:
                yaml_block = m.group(1)

        meta: Dict[str, str] = {}
        for line in yaml_block.strip().splitlines():
            if ":" in line:
                key, _, val = line.partition(":")
                meta[key.strip()] = val.strip()

        name = meta.get("name", skill_md.parent.name)
        desc = meta.get("description", "")
        skills.append({
            "name": name,
            "description": desc,
            "dir": skill_md.parent.name,
            "path": str(skill_md.parent),
        })
    return skills


# ============================================================================
# MCP Client (cached singleton)
# ============================================================================

@st.cache_resource(show_spinner="🔌 Connecting to MCP Skills Server...")
def get_mcp_tools() -> List[Dict]:
    """Discover MCP tools once and cache."""
    from mcp_skills_client import MCPSkillsClient

    async def _discover():
        async with MCPSkillsClient() as client:
            return await client.discover_tools()

    return _run_async(_discover()) or []


# ============================================================================
# Orchestrator Runners
# ============================================================================

def run_copilot_native(query: str, model: str, tools: List[Dict]) -> Dict:
    """Run CopilotNativeOrchestrator (GitHub Models + MCP)."""
    from copilot_native_orchestrator import CopilotNativeOrchestrator
    from mcp_skills_client import MCPSkillsClient

    async def _run():
        async with MCPSkillsClient() as client:
            orch = CopilotNativeOrchestrator(client, tools)
            return await orch.orchestrate(query, model=model)

    start = time.time()
    result = _run_async(_run())
    result["elapsed"] = round(time.time() - start, 1)
    return result


def run_copilot_extension(query: str, model: str, tools: List[Dict]) -> Dict:
    """Run CopilotExtensionOrchestrator (Node.js SDK — simple loop + MCP tools)."""
    from copilot_extension_orchestrator import CopilotExtensionOrchestrator

    start = time.time()
    try:
        orch = CopilotExtensionOrchestrator(auto_install=True)
        result = orch.orchestrate(query, model=model, mcp_tools=tools)
    except Exception as e:
        result = {
            "success": False,
            "mode": "copilot_extension",
            "reasoning": [f"❌ {e}"],
            "tools_used": [],
            "tool_results": [],
            "final_answer": str(e),
            "model": model,
            "iterations": 0,
        }
    result["elapsed"] = round(time.time() - start, 1)
    return result


def run_copilot_agentic(query: str, model: str, tools: List[Dict]) -> Dict:
    """Run AgenticReasoningOrchestrator (Node.js SDK — 6-phase reasoning + MCP tools)."""
    from copilot_extension_orchestrator import AgenticReasoningOrchestrator

    start = time.time()
    try:
        orch = AgenticReasoningOrchestrator(auto_install=True)
        result = orch.orchestrate(query, model=model, mcp_tools=tools)
    except Exception as e:
        result = {
            "success": False,
            "mode": "copilot_sdk_agentic",
            "reasoning": [f"❌ {e}"],
            "phases": [],
            "tools_used": [],
            "tool_results": [],
            "final_answer": str(e),
            "model": model,
            "iterations": 0,
        }
    result["elapsed"] = round(time.time() - start, 1)
    return result


RUNNER_MAP = {
    "copilot_native": run_copilot_native,
    "copilot_extension": run_copilot_extension,
    "copilot_agentic": run_copilot_agentic,
}

# ============================================================================
# Session State
# ============================================================================

def init_state():
    defaults = {
        "history": [],
        "query": "",
        "selected_orch": "copilot_native",
        "last_result": None,
        "video_path": "",
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


# ============================================================================
# UI: Sidebar
# ============================================================================

def render_sidebar():
    with st.sidebar:
        st.markdown("# 🎛️ Orchestrator Studio")
        st.markdown("---")

        # ── Orchestrator Picker ──
        st.markdown("### 🔀 Select Orchestrator")
        orch_options = list(ORCHESTRATORS.keys())
        orch_labels = [ORCHESTRATORS[k]["label"] for k in orch_options]

        current_idx = orch_options.index(st.session_state["selected_orch"])
        selected_label = st.radio(
            "Orchestrator",
            orch_labels,
            index=current_idx,
            key="_orch_radio",
            label_visibility="collapsed",
        )
        selected_key = orch_options[orch_labels.index(selected_label)]
        st.session_state["selected_orch"] = selected_key

        orch_cfg = ORCHESTRATORS[selected_key]

        # ── Description ──
        st.markdown(f"*{orch_cfg['description']}*")

        # ── Auth Status ──
        st.markdown("### 🔑 Authentication")
        auth_ok, auth_msg = _check_auth(selected_key)
        dot_cls = "status-ok" if auth_ok else "status-err"
        color_cls = "auth-ok" if auth_ok else "auth-missing"
        st.markdown(
            f'<span class="status-dot {dot_cls}"></span>'
            f'<span class="{color_cls}">{auth_msg}</span>',
            unsafe_allow_html=True,
        )

        # ── Model Picker ──
        st.markdown("### 🧠 Model")
        models = orch_cfg["models"]
        default_model = orch_cfg["default_model"]
        default_idx = models.index(default_model) if default_model in models else 0
        model = st.selectbox(
            "Model", models, index=default_idx,
            key="_model_select", label_visibility="collapsed",
        )

        # ── Skills (discovered from .claude/skills/) ──
        st.markdown("### 🔧 Skills")
        discovered = discover_skills_from_dir()
        if discovered:
            st.markdown(
                f"✅ **{len(discovered)}** skills discovered from `.claude/skills/`"
            )
            with st.expander("Show skills", expanded=False):
                for s in discovered:
                    st.markdown(
                        f"- **{s['name']}**: {s['description'][:80]}"
                    )
        else:
            st.warning(
                "No skills found. Add SKILL.md files under `.claude/skills/`."
            )

        # MCP tools (needed for copilot_native / extension / agentic)
        tools = get_mcp_tools()

        # ── History ──
        st.markdown("### 📜 History")
        if st.session_state["history"]:
            for i, h in enumerate(reversed(st.session_state["history"][-10:])):
                icon = h.get("icon", "•")
                q = h.get("query", "")[:40]
                elapsed = h.get("elapsed", "?")
                success = h.get("success", False)
                status = "✅" if success else "❌"
                st.markdown(f"{icon} {q}… — {status} ({elapsed}s)")
        else:
            st.markdown("*No queries yet*")

        st.markdown("---")
        st.markdown(
            '<span style="color:#8b949e;font-size:0.75rem;">'
            'Powered by MCP Skills Server • March 2026</span>',
            unsafe_allow_html=True,
        )

    return selected_key, model, tools


# ============================================================================
# UI: Result Display
# ============================================================================

def render_result(result: Dict, orch_key: str):
    """Render orchestration result."""
    orch_cfg = ORCHESTRATORS.get(orch_key, {})
    icon = orch_cfg.get("icon", "•")
    label = orch_cfg.get("short", orch_key)
    color = orch_cfg.get("color", "#58a6ff")

    success = result.get("success", False)
    elapsed = result.get("elapsed", "?")
    model = result.get("model", "?")
    iterations = result.get("iterations", "?")
    tools_used = result.get("tools_used", [])
    final_answer = result.get("final_answer", "")
    reasoning = result.get("reasoning", [])
    tool_results = result.get("tool_results", [])
    phases = result.get("phases", [])

    # ── Metrics row ──
    metrics = {
        "Status": "✅ Success" if success else "❌ Failed",
        "Elapsed": f"{elapsed}s",
        "Model": str(model)[:25],
        "Iterations": str(iterations),
        "Tools Called": str(len(tools_used)),
    }
    if phases:
        metrics["Phases"] = str(len(phases))
    st.markdown(_metrics_html(metrics), unsafe_allow_html=True)

    # ── Tools badges ──
    if tools_used:
        st.markdown("**Tools used:**")
        st.markdown(_tools_html(tools_used), unsafe_allow_html=True)

    # ── Final Answer ──
    st.markdown("---")
    st.markdown(f"### {icon} Answer")
    if final_answer:
        st.markdown(final_answer)
    else:
        st.warning("No answer generated.")

    # ── Agentic Phases (6-phase reasoning breakdown) ──
    if phases:
        _PHASE_ICONS = {
            "UNDERSTAND": "🔍", "PLAN": "📋", "EXECUTE": "⚡",
            "REFLECT": "🪞", "SYNTHESIZE": "🔬", "EXPLAIN": "📊",
        }
        with st.expander(f"🧠 Reasoning Phases ({len(phases)} total)", expanded=True):
            for p in phases:
                name = p.get("phase", "")
                picon = next(
                    (v for k, v in _PHASE_ICONS.items() if name.upper().startswith(k)),
                    "▸",
                )
                dur = p.get("duration_ms", "?")
                st.markdown(
                    f'<div style="background:#21262d;border:1px solid #30363d;'
                    f'border-radius:8px;padding:0.6rem 1rem;margin:0.4rem 0">'
                    f'<strong style="color:{color}">{picon} {name}</strong>'
                    f' <span style="color:#8b949e;font-size:0.8rem">({dur}ms)</span>'
                    f'</div>',
                    unsafe_allow_html=True,
                )
                out = p.get("output", {})
                if isinstance(out, dict) and out:
                    details = []
                    # UNDERSTAND
                    if out.get("intent"):
                        details.append(f"**Intent:** {out['intent']}")
                    if out.get("capabilities_needed"):
                        caps = out["capabilities_needed"]
                        if isinstance(caps, list):
                            details.append(f"**Capabilities:** {', '.join(caps)}")
                    if out.get("complexity"):
                        details.append(f"**Complexity:** {out['complexity']}")
                    if out.get("confidence") is not None:
                        details.append(f"**Confidence:** {int(out['confidence'] * 100)}%")
                    if out.get("requires_tools") is not None:
                        details.append(f"**Requires tools:** {out['requires_tools']}")
                    if out.get("entities"):
                        for ek, ev in out["entities"].items():
                            details.append(f"**Entity:** {ek} = {ev}")
                    # PLAN
                    if out.get("plan_summary"):
                        details.append(f"**Plan:** {out['plan_summary']}")
                    if out.get("steps"):
                        for s in out["steps"]:
                            step_num = s.get("step", "?")
                            action = s.get("action", "?")
                            rationale = s.get("rationale", "")
                            details.append(f"  {step_num}. {action} — {rationale}")
                    if out.get("fallback"):
                        details.append(f"**Fallback:** {out['fallback']}")
                    # EXECUTE
                    if out.get("success") is not None and name.upper().startswith("EXECUTE"):
                        details.append(f"**Success:** {out['success']}")
                    if out.get("output_preview"):
                        details.append(f"**Output:** {out['output_preview']}")
                    if out.get("content"):
                        details.append(f"**Content:** {str(out['content'])[:500]}")
                    if out.get("error"):
                        details.append(f"**Error:** {out['error']}")
                    # REFLECT
                    if out.get("result_quality"):
                        details.append(f"**Quality:** {out['result_quality']}")
                    if out.get("result_summary"):
                        details.append(f"**Summary:** {out['result_summary']}")
                    if out.get("key_findings"):
                        for kf in out["key_findings"]:
                            details.append(f"  • {kf}")
                    if out.get("goals_met") is not None:
                        details.append(f"**Goals met:** {out['goals_met']}")
                    # SYNTHESIZE
                    if out.get("answer_length"):
                        details.append(f"**Answer length:** {out['answer_length']} chars")
                    if details:
                        st.markdown("  \n".join(details))

    # ── Reasoning Trace ──
    if reasoning:
        with st.expander("📋 Reasoning Trace", expanded=False):
            for step in reasoning:
                st.markdown(f'<div class="reasoning-step">{step}</div>', unsafe_allow_html=True)

    # ── Tool Results ──
    if tool_results:
        with st.expander(f"📦 Tool Results ({len(tool_results)})", expanded=False):
            for tr in tool_results:
                tool_name = tr.get("tool", "unknown")
                r = tr.get("result", {})
                s = "✅" if r.get("success") else "❌"
                st.markdown(f"**{s} {tool_name}**")
                # Show output preview
                output = r.get("output", r.get("answer", ""))
                if output:
                    st.code(str(output)[:2000], language="text")
                error = r.get("error", "")
                if error:
                    st.error(error[:500])

    # ── Raw JSON ──
    with st.expander("🔍 Raw JSON", expanded=False):
        st.json(result)


# ============================================================================
# UI: Main
# ============================================================================

def main():
    st.set_page_config(
        page_title="Orchestrator Studio",
        page_icon="🎛️",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    init_state()

    selected_orch, model, tools = render_sidebar()
    orch_cfg = ORCHESTRATORS[selected_orch]

    # ── Header ──
    st.markdown(
        f'<h1 style="margin-bottom:0">{orch_cfg["icon"]} Orchestrator Studio</h1>',
        unsafe_allow_html=True,
    )
    st.markdown(
        f'<p style="color:#8b949e;margin-top:0">'
        f'Active: <strong style="color:{orch_cfg["color"]}">{orch_cfg["label"]}</strong> '
        f'&nbsp;|&nbsp; Model: <strong>{model}</strong> '
        f'&nbsp;|&nbsp; Tools: <strong>{len(tools)}</strong> via MCP'
        f'</p>',
        unsafe_allow_html=True,
    )

    # ── Architecture card ──
    st.markdown(
        f'<div class="orch-card">'
        f'<div class="orch-title" style="color:{orch_cfg["color"]}">{orch_cfg["label"]}</div>'
        f'<div class="orch-desc">{orch_cfg["description"]}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    # ── How They Differ ──
    with st.expander("📐 How They Differ — Comparison Matrix", expanded=False):
        st.markdown(
            """
| | 🐙 GH Models + MCP | 🔷 Node.js Extension | 🧠 Node.js 6-Phase |
|---|---|---|---|
| **Language** | Python (async) | Node.js | Node.js |
| **LLM Backend** | GitHub Models API | GitHub Models API | GitHub Models API |
| **Tool Protocol** | MCP (JSON-RPC) | MCP auto-discovery + local skills | MCP auto-discovery + local skills |
| **Tool Routing** | Native `tool_calls` | Native `tool_calls` | SDK `prompt()` + direct API |
| **How tools work** | MCP schemas → OpenAI function defs; model returns `tool_calls` | MCP tools loaded via `--tools-json`; executed through `mcp_bridge.py` | MCP tools loaded via `--tools-json`; executed through `mcp_bridge.py` |
| **Reasoning** | Multi-turn loop (up to 5 iter) | Simple agentic loop | 6 explicit phases with timing |
| **Observability** | Reasoning trace + iterations | Reasoning trace | Full phase breakdown + structured JSON per phase |
| **Auth** | `GITHUB_TOKEN` | `gh auth token` | `gh auth token` |
| **Models** | GitHub Models (10) | GitHub Models (10) | GitHub Models (10) |
| **Best for** | Closest to real Copilot agent | Copilot Extension development | Explainable AI / auditing |
""",
            unsafe_allow_html=True,
        )

    # ── Video Input (optional) ──
    with st.expander("🎬 Attach a Video File (optional)", expanded=False):
        col_vid_upload, col_vid_pick = st.columns([1, 1])
        with col_vid_upload:
            uploaded = st.file_uploader(
                "Upload video", type=["mp4", "avi", "mkv", "mov", "webm"],
                key="_upload_video", label_visibility="collapsed",
            )
            if uploaded:
                dest = OUTPUT_DIR / uploaded.name
                dest.write_bytes(uploaded.getvalue())
                st.session_state["video_path"] = str(dest.relative_to(WORKSPACE_ROOT))
                st.caption(f"✅ Uploaded: {uploaded.name}")
        with col_vid_pick:
            known_videos = _find_videos()
            vid_choice = st.selectbox(
                "Or pick a workspace video",
                ["(none)"] + known_videos,
                key="_vid_pick",
            )
            if vid_choice and vid_choice != "(none)":
                st.session_state["video_path"] = vid_choice

        custom_vid = st.text_input(
            "Custom video path",
            value=st.session_state.get("video_path", ""),
            key="_vid_custom",
            placeholder="Data/Videos/my_video.mp4",
        )
        if custom_vid:
            st.session_state["video_path"] = custom_vid

        if st.session_state.get("video_path"):
            st.info(f"📹 Video: **{st.session_state['video_path']}** — will be included in the query automatically.")
        if st.button("🗑️ Clear video", key="_clear_vid"):
            st.session_state["video_path"] = ""
            st.rerun()

    # ── Query Input ──
    col_q, col_btn = st.columns([5, 1])
    with col_q:
        query = st.text_area(
            "Query",
            placeholder="Ask anything — the orchestrator will route to the right MCP skill…",
            height=100,
            key="_query_input",
            label_visibility="collapsed",
        )
    with col_btn:
        st.markdown("<br>", unsafe_allow_html=True)
        run_clicked = st.button("▶ Run", use_container_width=True)

    # ── Sample Queries ──
    st.markdown("**Quick examples:**")
    sample_cols = st.columns(4)
    samples = [
        "What is the weather in Tokyo?",
        "Plan packing for a trip to London",
        "Calculate 256 * 4 + 128",
        "Generate a flowchart diagram",
    ]
    for i, sample in enumerate(samples):
        with sample_cols[i]:
            if st.button(sample, key=f"sample_{i}", use_container_width=True):
                query = sample
                run_clicked = True

    # ── Execute ──
    if run_clicked and query and query.strip():
        query = query.strip()
        # Inject video path into query if set and not already mentioned
        video_path = st.session_state.get("video_path", "")
        if video_path and video_path not in query:
            query = f'{query}\nThe video file is at "{video_path}"'
        auth_ok, auth_msg = _check_auth(selected_orch)
        if not auth_ok and selected_orch != "copilot_extension":
            st.error(f"🔑 Authentication required: {auth_msg}")
            return

        st.markdown("---")
        with st.spinner(f"{orch_cfg['icon']} Running {orch_cfg['short']}…"):
            runner = RUNNER_MAP[selected_orch]
            try:
                result = runner(query, model, tools)
            except Exception as e:
                result = {
                    "success": False,
                    "reasoning": [f"❌ Error: {e}"],
                    "tools_used": [],
                    "tool_results": [],
                    "final_answer": f"Error: {e}",
                    "model": model,
                    "iterations": 0,
                    "elapsed": 0,
                }

        # Store in history
        st.session_state["history"].append({
            "query": query,
            "orch": selected_orch,
            "icon": orch_cfg["icon"],
            "model": model,
            "success": result.get("success", False),
            "elapsed": result.get("elapsed", 0),
            "timestamp": datetime.now().isoformat(),
        })
        st.session_state["last_result"] = result

        render_result(result, selected_orch)

    elif st.session_state.get("last_result"):
        # Show last result if no new query
        st.markdown("---")
        st.markdown("*Last result:*")
        render_result(
            st.session_state["last_result"],
            st.session_state.get("history", [{}])[-1].get("orch", selected_orch),
        )

    # ── Comparison mode ──
    st.markdown("---")
    with st.expander("⚖️ Compare All Orchestrators", expanded=False):
        st.markdown("Run the same query across all 4 orchestrators side-by-side.")
        compare_query = st.text_input(
            "Compare query",
            placeholder="Enter a query to run across all orchestrators…",
            key="_compare_input",
            label_visibility="collapsed",
        )
        if st.button("🔄 Run Comparison", key="compare_btn"):
            if compare_query and compare_query.strip():
                compare_query = compare_query.strip()
                cols = st.columns(len(ORCHESTRATORS))
                for i, (orch_key, orch_info) in enumerate(ORCHESTRATORS.items()):
                    with cols[i]:
                        st.markdown(
                            f'<div class="orch-card">'
                            f'<div class="orch-title" style="color:{orch_info["color"]}">'
                            f'{orch_info["icon"]} {orch_info["short"]}</div></div>',
                            unsafe_allow_html=True,
                        )
                        auth_ok, _ = _check_auth(orch_key)
                        if not auth_ok and orch_key not in ("copilot_extension", "copilot_agentic"):
                            st.warning(f"Auth missing for {orch_info['short']}")
                            continue
                        with st.spinner(f"Running {orch_info['short']}…"):
                            try:
                                compare_model = orch_info["default_model"]
                                runner = RUNNER_MAP[orch_key]
                                r = runner(compare_query, compare_model, tools)
                                # Quick summary
                                phase_count = len(r.get("phases", []))
                                summary_metrics = {
                                    "Status": "✅" if r.get("success") else "❌",
                                    "Time": f"{r.get('elapsed', '?')}s",
                                    "Tools": str(len(r.get("tools_used", []))),
                                }
                                if phase_count:
                                    summary_metrics["Phases"] = str(phase_count)
                                st.markdown(
                                    _metrics_html(summary_metrics),
                                    unsafe_allow_html=True,
                                )
                                answer = r.get("final_answer", "")
                                if answer:
                                    st.markdown(answer[:800])
                                else:
                                    st.warning("No answer")
                            except Exception as e:
                                st.error(f"Error: {e}")
            else:
                st.warning("Enter a query first.")


if __name__ == "__main__":
    main()
