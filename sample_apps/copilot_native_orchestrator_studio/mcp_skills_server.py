"""
🔌 MCP Skills Server
====================
A Model Context Protocol (MCP) server that exposes WCS skills as tools.

This server implements the MCP specification, allowing any MCP-compatible
client to discover and execute skills.

Run this server with:
    python mcp_skills_server.py

Or use with MCP stdio transport:
    python -m mcp run mcp_skills_server.py

Author: WCS Skills MCP Server
Date: February 2026
"""

import asyncio
import json
import os
import sys
import subprocess
import tempfile
import re
import shlex
from pathlib import Path
from typing import Any, Optional, Sequence
from dotenv import load_dotenv

# Load environment variables from the correct location
# (important when running as MCP subprocess)
env_path = Path(__file__).parent / ".env"
load_dotenv(env_path)

# Also try loading from current working directory
load_dotenv()

# Suppress SSL warnings (Intel proxy intercepts SSL)
import urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# Debug: Print if CHAI_SDK_CLIENT_SECRET is set (to stderr so it doesn't interfere with MCP)
if os.environ.get("CHAI_SDK_CLIENT_SECRET"):
    print("✓ CHAI_SDK_CLIENT_SECRET is set", file=sys.stderr)
else:
    print("⚠ CHAI_SDK_CLIENT_SECRET is NOT set", file=sys.stderr)

# Debug: Print proxy settings
print(f"✓ HTTP_PROXY: {os.environ.get('HTTP_PROXY', 'NOT SET')}", file=sys.stderr)
print(f"✓ http_proxy: {os.environ.get('http_proxy', 'NOT SET')}", file=sys.stderr)

# MCP SDK imports
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import (
    Tool,
    TextContent,
    ImageContent,
    EmbeddedResource,
    LoggingLevel,
)

# ============================================================================
# 📁 CONFIGURATION
# ============================================================================

SKILLS_DIR = Path(__file__).parent / ".claude" / "skills"
MINIPYTHON = r"C:\MiniPython\python.exe"

# Fallback to system Python if MiniPython not available
if not os.path.exists(MINIPYTHON):
    MINIPYTHON = sys.executable

# ============================================================================
# � AUTO-DISCOVERY ENGINE — Scan .claude/skills/*/SKILL.md
# ============================================================================

def _parse_skill_frontmatter(skill_md_path: Path) -> dict:
    """
    Parse the YAML frontmatter from a SKILL.md file.
    Returns dict with 'name', 'description', and 'dir'.

    Handles two styles:
      1. Standard ``---`` YAML frontmatter at the top of the file
      2. Code-fenced  ````skill\\n---\\n…\\n---``  wrapper
    """
    try:
        text = skill_md_path.read_text(encoding="utf-8")
    except Exception:
        return {}

    yaml_block = ""
    if text.startswith("---"):
        # Style 1: raw ---\n…\n---
        parts = text.split("---", 2)
        if len(parts) >= 3:
            yaml_block = parts[1]
    elif text.lstrip().startswith("```"):
        # Style 2: ```skill\n---\n…\n--- (code fenced)
        m = re.search(r"---\s*\n(.*?)\n\s*---", text, re.DOTALL)
        if m:
            yaml_block = m.group(1)

    if not yaml_block.strip():
        return {}

    frontmatter = {}
    for line in yaml_block.strip().splitlines():
        if ":" in line:
            key, _, val = line.partition(":")
            frontmatter[key.strip()] = val.strip()
    
    frontmatter["dir"] = str(skill_md_path.parent)
    frontmatter["dir_name"] = skill_md_path.parent.name
    return frontmatter


def _find_skill_entry_point(skill_dir: Path) -> Optional[Path]:
    """
    Find the main executable script in a skill directory.
    Priority: run_*.py > *_cli.py > first .py with argparse or if __name__
    """
    py_files = sorted(skill_dir.glob("*.py"))
    
    # Priority 1: run_*.py
    for f in py_files:
        if f.name.startswith("run_"):
            return f
    
    # Priority 2: *_cli*.py
    for f in py_files:
        if "cli" in f.name.lower():
            return f
    
    # Priority 3: main script matching the directory name pattern
    dir_lower = skill_dir.name.lower().replace("-", "_")
    for f in py_files:
        if f.stem.lower().replace("-", "_") == dir_lower:
            return f
    
    # Priority 4: first .py that has argparse or __main__ guard
    for f in py_files:
        try:
            content = f.read_text(encoding="utf-8", errors="ignore")[:2000]
            if "argparse" in content or 'if __name__' in content:
                return f
        except Exception:
            continue
    
    # Priority 5: first .py file that isn't a utility
    for f in py_files:
        if not any(skip in f.name.lower() for skip in ("util", "helper", "config", "__")):
            return f
    
    return py_files[0] if py_files else None


def discover_skills() -> dict:
    """
    Scan .claude/skills/ for SKILL.md files and build a registry.
    Returns dict keyed by tool_name -> {name, description, dir, entry_point, dir_name}
    """
    registry = {}
    if not SKILLS_DIR.exists():
        return registry
    
    for skill_md in sorted(SKILLS_DIR.glob("*/SKILL.md")):
        meta = _parse_skill_frontmatter(skill_md)
        if not meta.get("name"):
            continue
        
        entry_point = _find_skill_entry_point(skill_md.parent)
        if not entry_point:
            print(f"⚠️ Skill '{meta['name']}' has no Python entry point, skipping", file=sys.stderr)
            continue
        
        # Tool name: lowercase, underscores, prefixed with skill_
        tool_name = "skill_" + re.sub(r"[^a-z0-9]+", "_", meta["dir_name"].lower()).strip("_")
        
        meta["entry_point"] = str(entry_point)
        meta["tool_name"] = tool_name
        registry[tool_name] = meta
        print(f"  ✅ Discovered: {tool_name} → {entry_point.name} ({meta.get('description', '')[:60]})", file=sys.stderr)
    
    return registry


# Build the registry at import time
print("🔍 Auto-discovering skills from SKILL.md files...", file=sys.stderr)
SKILL_REGISTRY = discover_skills()
print(f"📦 {len(SKILL_REGISTRY)} skills discovered", file=sys.stderr)


async def generic_skill_execute(tool_name: str, arguments: dict) -> dict:
    """
    Generic executor for any auto-discovered skill.
    Runs the skill's entry point as a subprocess, passing arguments as CLI flags.
    """
    meta = SKILL_REGISTRY.get(tool_name)
    if not meta:
        return {"error": f"Unknown skill: {tool_name}", "success": False}
    
    entry_point = meta["entry_point"]
    skill_dir = meta["dir"]
    
    if not os.path.exists(entry_point):
        return {"error": f"Skill entry point not found: {entry_point}", "success": False}
    
    # Build command: python <entry_point> --key value ...
    cmd = [MINIPYTHON, entry_point]
    for key, value in arguments.items():
        flag = f"--{key.replace('_', '-')}"
        if isinstance(value, bool):
            if value:
                cmd.append(flag)
        elif value is not None and str(value).strip():
            cmd.extend([flag, str(value)])
    
    try:
        print(f"🔧 Running: {' '.join(cmd[:6])}{'...' if len(cmd) > 6 else ''}", file=sys.stderr)
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                cmd, capture_output=True, text=True,
                encoding="utf-8", errors="replace",
                timeout=300,
                cwd=skill_dir,
                env={**os.environ}
            )
        )
        
        output = result.stdout.strip()
        errors = result.stderr.strip()
        
        # Try to parse as JSON if the output looks like JSON
        if output.startswith("{") or output.startswith("["):
            try:
                parsed = json.loads(output)
                if isinstance(parsed, dict):
                    parsed.setdefault("success", result.returncode == 0)
                    return parsed
            except json.JSONDecodeError:
                pass
        
        return {
            "success": result.returncode == 0,
            "output": output,
            "errors": errors if errors else None,
            "return_code": result.returncode
        }
        
    except subprocess.TimeoutExpired:
        return {"error": f"Skill '{tool_name}' timed out (300s)", "success": False}
    except Exception as e:
        return {"error": str(e), "success": False}


async def generic_skill_execute_raw(tool_name: str, arguments: dict) -> dict:
    """
    Generic executor that handles raw CLI argument strings.
    If arguments contains '__raw_args__' (a list), those are passed directly.
    Otherwise falls back to generic_skill_execute().
    """
    meta = SKILL_REGISTRY.get(tool_name)
    if not meta:
        return {"error": f"Unknown skill: {tool_name}", "success": False}
    
    raw_args = arguments.get("__raw_args__")
    if not raw_args:
        return await generic_skill_execute(tool_name, arguments)
    
    entry_point = meta["entry_point"]
    skill_dir = meta["dir"]
    
    if not os.path.exists(entry_point):
        return {"error": f"Skill entry point not found: {entry_point}", "success": False}
    
    cmd = [MINIPYTHON, entry_point] + raw_args
    
    try:
        print(f"🔧 Running: {' '.join(cmd[:6])}{'...' if len(cmd) > 6 else ''}", file=sys.stderr)
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                cmd, capture_output=True, text=True,
                encoding="utf-8", errors="replace",
                timeout=300,
                cwd=skill_dir,
                env={**os.environ}
            )
        )
        
        output = result.stdout.strip()
        errors = result.stderr.strip()
        
        # Try to parse JSON output
        if output.startswith("{") or output.startswith("["):
            try:
                parsed = json.loads(output)
                if isinstance(parsed, dict):
                    parsed.setdefault("success", result.returncode == 0)
                    return parsed
            except json.JSONDecodeError:
                pass
        
        return {
            "success": result.returncode == 0,
            "output": output,
            "errors": errors if errors else None,
            "return_code": result.returncode
        }
        
    except subprocess.TimeoutExpired:
        return {"error": f"Skill '{tool_name}' timed out (300s)", "success": False}
    except Exception as e:
        return {"error": str(e), "success": False}


# ============================================================================
# 🛠️ SKILL IMPLEMENTATIONS (hardcoded — for skills needing custom logic)
# ============================================================================

async def image2mermaid_execute(image_path: str, quick_mode: bool = True, diagram_type: str = "") -> dict:
    """Convert an image to Mermaid diagram code"""
    skill_script = SKILLS_DIR / "Doc2Md-image2mermaid" / "image2mermaid.py"
    
    if not skill_script.exists():
        return {"error": f"Skill not found at {skill_script}", "success": False}
    
    if not os.path.exists(image_path):
        return {"error": f"Image file not found: {image_path}", "success": False}
    
    output_dir = tempfile.mkdtemp(prefix="mermaid_")
    cmd = [MINIPYTHON, str(skill_script), image_path, "-o", output_dir]
    
    if quick_mode:
        cmd.append("-q")
    if diagram_type:
        cmd.extend(["-t", diagram_type])
    
    try:
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                cmd, capture_output=True, text=True,
                encoding="utf-8", errors="replace",
                timeout=120,
                cwd=str(Path(__file__).parent)
            )
        )
        
        mermaid_files = list(Path(output_dir).glob("*.mermaid")) + list(Path(output_dir).glob("*.md"))
        
        if mermaid_files:
            with open(mermaid_files[0], 'r', encoding='utf-8') as f:
                mermaid_content = f.read()
            return {
                "success": True,
                "mermaid_code": mermaid_content,
                "output_file": str(mermaid_files[0]),
                "image_path": image_path
            }
        else:
            return {"success": False, "error": "No mermaid output generated", "stderr": result.stderr}
            
    except subprocess.TimeoutExpired:
        return {"error": "Skill execution timed out (120s)", "success": False}
    except Exception as e:
        return {"error": str(e), "success": False}


async def chai_assistant_execute(query: str, usecase: str = "WiFi_QnA") -> dict:
    """Query the ChAI Assistant"""
    import time as _time
    t0 = _time.time()
    skill_script = SKILLS_DIR / "ChAI-Assistant" / "ask_chai_tool.py"
    
    if not skill_script.exists():
        return {"error": f"Skill not found at {skill_script}", "success": False}
    
    client_secret = os.environ.get("CHAI_SDK_CLIENT_SECRET")
    if not client_secret:
        return {"error": "CHAI_SDK_CLIENT_SECRET not set", "success": False}
    
    cmd = [MINIPYTHON, str(skill_script), "--query", query, "--usecase", usecase]
    print(f"⏱️ chai_assistant_execute: python={MINIPYTHON}, usecase={usecase}", file=sys.stderr, flush=True)
    
    try:
        # Strip proxy vars — ChAI API requires direct connection
        env = {**os.environ, "CHAI_SDK_CLIENT_SECRET": client_secret}
        for proxy_key in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            env.pop(proxy_key, None)
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                cmd, capture_output=True, text=True,
                encoding="utf-8", errors="replace",
                timeout=150,
                cwd=str(Path(__file__).parent), env=env
            )
        )
        elapsed = _time.time() - t0
        print(f"⏱️ chai_assistant_execute: done in {elapsed:.1f}s, rc={result.returncode}", file=sys.stderr, flush=True)
        
        if result.returncode == 0:
            return {"success": True, "response": result.stdout.strip(), "usecase": usecase, "query": query}
        else:
            print(f"⏱️ chai stderr: {result.stderr[:500]}", file=sys.stderr, flush=True)
            return {"success": False, "error": result.stderr or "Unknown error"}
            
    except subprocess.TimeoutExpired:
        elapsed = _time.time() - t0
        print(f"⏱️ chai_assistant_execute: TIMEOUT after {elapsed:.1f}s", file=sys.stderr, flush=True)
        return {"error": "ChAI request timed out (150s)", "success": False}
    except Exception as e:
        return {"error": str(e), "success": False}


def chai_requirements_execute(query: str, product_type: str = "general") -> dict:
    """Execute ChAI Requirements Generation assistant"""
    usecase_map = {
        "wifi": "WiFi_Requirements",
        "bluetooth": "BT_Requirements",
        "general": "Req_Gen"
    }
    usecase = usecase_map.get(product_type.lower(), "Req_Gen")
    return chai_assistant_execute(query, usecase)


def packing_recommender_execute(weather_data: str, destination: str = "", trip_duration: str = "1 day") -> dict:
    """
    Generate packing recommendations based on weather conditions using LLM reasoning via ChAI.
    This demonstrates chained tool execution - gets weather, then uses LLM to reason about packing.
    """
    try:
        # Try LLM-based reasoning via ChAI (GPT-4)
        llm_result = _generate_packing_with_chai(weather_data, destination, trip_duration)
        
        # If ChAI succeeded, return it
        if llm_result and llm_result.get("success"):
            return llm_result
        
        # ChAI failed - include debug info in the fallback result
        chai_debug = llm_result.get("debug", []) if llm_result else ["ChAI returned None"]
        chai_error = llm_result.get("error", "Unknown") if llm_result else "No result"
        
        # Fallback to rule-based if LLM fails
        rules_result = _generate_packing_rules_based(weather_data, destination, trip_duration)
        rules_result["chai_attempted"] = True
        rules_result["chai_debug"] = chai_debug
        rules_result["chai_error"] = chai_error
        return rules_result
        
    except Exception as e:
        return {"error": str(e), "success": False}


def _generate_packing_with_chai(weather_data: str, destination: str, trip_duration: str) -> dict:
    """Use GPT-4 via ChAI to intelligently reason about weather and generate packing recommendations."""
    import requests
    import uuid
    
    debug_log = ["🤖 Attempting GPT-4 via ChAI..."]
    
    # Inject truststore for SSL handling on corporate networks
    try:
        import truststore
        truststore.inject_into_ssl()
        debug_log.append("✓ Truststore injected for SSL")
    except ImportError:
        debug_log.append("⚠️ Truststore not available")
    
    # Save and remove proxies (ChAI doesn't work with Intel proxy)
    saved_proxies = {}
    for key in ['HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy']:
        if key in os.environ:
            saved_proxies[key] = os.environ[key]
            del os.environ[key]
    
    debug_log.append(f"🔧 Removed {len(saved_proxies)} proxy settings")
    
    try:
        # Get ChAI credentials
        client_secret = os.environ.get("CHAI_SDK_CLIENT_SECRET")
        if not client_secret:
            debug_log.append("❌ CHAI_SDK_CLIENT_SECRET not found in environment")
            return {"success": False, "debug": debug_log, "error": "ChAI credentials not set"}
        
        debug_log.append("✓ ChAI credentials found")
        
        # ChAI API endpoint
        chai_url = "https://chai-api.intel.com/ask-ChAI"
        
        # Generate a chat_id for this session
        chat_id = str(uuid.uuid4())
        
        # Create a reasoning prompt for GPT-4
        prompt = f"""You are a helpful travel packing assistant. Based on the weather information provided, generate specific packing recommendations.

WEATHER INFORMATION:
{weather_data[:800]}

TRIP DETAILS:
- Destination: {destination or 'Not specified'}
- Duration: {trip_duration}

Please analyze this weather data and provide:

1. **WEATHER ANALYSIS**: What are the key weather conditions? (temperature, precipitation, wind, humidity)

2. **ESSENTIAL ITEMS**: Must-have items based on the weather

3. **CLOTHING**: Weather-appropriate clothing with specific reasoning (e.g., "Pack rain jacket because rain is expected")

4. **ACCESSORIES**: Helpful extras based on conditions

5. **PRO TIPS**: Practical advice for this specific weather

Be specific about WHY each item is needed based on the actual weather data provided. Keep your response concise and actionable."""

        # Prepare ChAI request - match the format from ask_chai in image2mermaid.py
        json_input = {
            "queries": [prompt],
            "assistant_name": "Chat Mode",
            "model_name": "GPT-4o",
            "client_secret": client_secret,
            "chat_id": chat_id,
            "agentic_flow": True
        }
        
        debug_log.append(f"📡 Sending to ChAI: {weather_data[:80]}...")
        
        # Make the request to ChAI - use data= with stringified input (new API format)
        response = requests.post(
            chai_url,
            data={"input": json.dumps(json_input)},  # Form data with stringified input
            verify=False,
            timeout=60
        )
        
        debug_log.append(f"📥 Response status: {response.status_code}")
        
        if response.status_code == 200:
            resp_json = response.json()
            answer = resp_json.get('answers', [None])[0]
            if answer:
                debug_log.append("✅ GPT-4 response received!")
                # Restore proxies before returning
                for key, value in saved_proxies.items():
                    os.environ[key] = value
                return {
                    "success": True,
                    "method": "🤖 GPT-4o via ChAI (intelligent reasoning)",
                    "chain_explanation": "📍 CHAINED EXECUTION: Weather data was sent to GPT-4 for intelligent analysis and personalized recommendations",
                    "weather_input_received": weather_data[:300] + "..." if len(weather_data) > 300 else weather_data,
                    "destination": destination or "your destination",
                    "trip_duration": trip_duration,
                    "llm_analysis": answer,
                    "debug": debug_log,
                    "note": "Recommendations generated using GPT-4 reasoning based on the specific weather conditions"
                }
            else:
                debug_log.append(f"⚠️ Empty answer from ChAI: {resp_json}")
        else:
            debug_log.append(f"❌ ChAI error: {response.text[:300]}")
        
        # Restore proxies before returning on failure
        for key, value in saved_proxies.items():
            os.environ[key] = value
        return {"success": False, "debug": debug_log, "error": f"ChAI returned status {response.status_code}"}
        
    except requests.exceptions.Timeout:
        debug_log.append("⏱️ Request timed out after 60s")
        # Restore proxies
        for key, value in saved_proxies.items():
            os.environ[key] = value
        return {"success": False, "debug": debug_log, "error": "Timeout"}
    except Exception as e:
        debug_log.append(f"💥 Exception: {str(e)}")
        # Restore proxies
        for key, value in saved_proxies.items():
            os.environ[key] = value
        return {"success": False, "debug": debug_log, "error": str(e)}


def _generate_packing_rules_based(weather_data: str, destination: str, trip_duration: str) -> dict:
    """Fallback: Generate packing recommendations using rule-based logic."""
    import re
    
    # Parse weather information
    weather_lower = weather_data.lower()
    
    print(f"📋 Rules-based packing for weather data: {weather_data[:200]}...", file=sys.stderr)
    
    # Detect weather conditions from the data
    detected_conditions = []
    detected_temp = "unknown"
    
    # Try to extract actual temperature numbers
    temp_match = re.search(r'(\d+)\s*°?\s*[CF]', weather_data)
    if temp_match:
        temp_num = int(temp_match.group(1))
        print(f"📊 Extracted temperature: {temp_num}", file=sys.stderr)
        
        # Determine temperature category based on actual number (assuming Fahrenheit)
        if temp_num >= 80:
            detected_temp = "hot"
            detected_conditions.append(f"☀️ Hot weather detected ({temp_num}°)")
        elif temp_num >= 60:
            detected_temp = "mild"
            detected_conditions.append(f"🌤️ Mild weather detected ({temp_num}°)")
        elif temp_num >= 40:
            detected_temp = "cool"
            detected_conditions.append(f"🍂 Cool weather detected ({temp_num}°)")
        else:
            detected_temp = "cold"
            detected_conditions.append(f"❄️ Cold weather detected ({temp_num}°)")
    # Fallback to keyword detection if no temperature found
    elif any(word in weather_lower for word in ["cold", "freezing", "snow", "winter", "below zero", "ice", "frost"]):
        detected_temp = "cold"
        detected_conditions.append("❄️ Cold weather detected (keywords)")
    elif any(word in weather_lower for word in ["hot", "warm", "summer", "heat", "tropical", "humid", "sunny"]):
        detected_temp = "hot"
        detected_conditions.append("☀️ Hot weather detected (keywords)")
    elif any(word in weather_lower for word in ["cool", "mild", "spring", "fall", "autumn", "moderate"]):
        detected_temp = "mild"
        detected_conditions.append("🌤️ Mild weather detected")
    else:
        detected_temp = "mild"  # Default
        detected_conditions.append("🌡️ Assuming mild weather (no specific temp found)")
    
    # Precipitation detection
    if any(word in weather_lower for word in ["rain", "shower", "drizzle", "wet", "precipitation", "thunderstorm"]):
        detected_conditions.append("🌧️ Rain/precipitation expected")
    if any(word in weather_lower for word in ["wind", "windy", "breezy", "gusts"]):
        detected_conditions.append("💨 Windy conditions")
    if any(word in weather_lower for word in ["snow", "sleet", "blizzard"]):
        detected_conditions.append("🌨️ Snow expected")
    if any(word in weather_lower for word in ["sunny", "clear", "sunshine"]):
        detected_conditions.append("☀️ Sunny/clear skies")
    
    recommendations = {
        "success": True,
        "chain_explanation": "📍 CHAINED EXECUTION: Weather data was analyzed to generate these personalized recommendations",
        "weather_input_received": weather_data[:300] + "..." if len(weather_data) > 300 else weather_data,
        "detected_conditions": detected_conditions,
        "temperature_category": detected_temp,
        "destination": destination or "your destination",
        "trip_duration": trip_duration,
        "essentials": [],
        "clothing": [],
        "accessories": [],
        "reasoning": [],
        "tips": []
    }
    
    # Temperature-based recommendations using detected_temp
    if detected_temp == "cold":
        recommendations["reasoning"].append("🧊 COLD WEATHER: Packing warm, insulating items")
        recommendations["clothing"].extend([
            "Heavy winter coat",
            "Warm layers (thermal underwear)",
            "Wool sweater or fleece",
            "Winter boots",
            "Warm socks (2-3 pairs)",
            "Gloves and scarf"
        ])
        recommendations["accessories"].extend(["Hand warmers", "Lip balm", "Moisturizer"])
        recommendations["tips"].append("Dress in layers for temperature control")
        
    elif detected_temp == "hot":
        recommendations["reasoning"].append("🔥 HOT WEATHER: Packing light, breathable items")
        recommendations["clothing"].extend([
            "Light, breathable clothing",
            "Shorts and t-shirts",
            "Comfortable walking shoes",
            "Sandals",
            "Hat or cap",
            "Sunglasses"
        ])
        recommendations["accessories"].extend(["Sunscreen (SPF 30+)", "Water bottle", "Portable fan"])
        recommendations["tips"].append("Stay hydrated and avoid midday sun")
        
    else:  # mild
        recommendations["reasoning"].append("🌡️ MILD WEATHER: Packing versatile, layerable items")
        recommendations["clothing"].extend([
            "Light jacket or cardigan",
            "Long pants",
            "Comfortable walking shoes",
            "Layerable clothing (t-shirts + light sweater)"
        ])
        recommendations["tips"].append("Layer clothing for changing temperatures")
    
    # Weather condition recommendations
    if any(word in weather_lower for word in ["rain", "shower", "drizzle", "wet", "precipitation", "thunderstorm"]):
        recommendations["reasoning"].append("🌧️ RAIN EXPECTED: Adding rain protection items")
        recommendations["essentials"].extend(["Umbrella", "Rain jacket or poncho"])
        recommendations["accessories"].append("Waterproof bag for electronics")
        recommendations["tips"].append("Check weather updates regularly")
        
    if any(word in weather_lower for word in ["wind", "windy", "breezy", "gusts"]):
        recommendations["reasoning"].append("💨 WINDY CONDITIONS: Adding wind protection")
        recommendations["clothing"].append("Windbreaker jacket")
        recommendations["accessories"].append("Secure hat (not loose)")
        
    if any(word in weather_lower for word in ["humid", "humidity"]):
        recommendations["reasoning"].append("💧 HIGH HUMIDITY: Adding moisture management items")
        recommendations["accessories"].extend(["Anti-chafing gel", "Extra clothing for changes"])
        recommendations["tips"].append("Choose moisture-wicking fabrics")
    
    if any(word in weather_lower for word in ["sunny", "clear", "sunshine", "uv"]):
        recommendations["reasoning"].append("☀️ SUNNY CONDITIONS: Adding sun protection")
        if "Sunscreen (SPF 30+)" not in recommendations["accessories"]:
            recommendations["accessories"].append("Sunscreen (SPF 30+)")
        if "Sunglasses" not in recommendations["clothing"]:
            recommendations["clothing"].append("Sunglasses")
    
    # Universal essentials
    recommendations["essentials"].extend([
        "Phone charger",
        "ID and wallet",
        "Any required medications",
        "Face masks (if needed)"
    ])
    
    # Trip duration adjustments
    if "week" in trip_duration.lower() or int(re.search(r'\d+', trip_duration).group() if re.search(r'\d+', trip_duration) else 1) >= 7:
        recommendations["essentials"].extend(["Laundry detergent packets", "Extra toiletries"])
        recommendations["tips"].append("Consider doing laundry during your trip")
    
    # Add method indicator for rules-based
    recommendations["method"] = "📋 Rule-based logic (LLM fallback)"
    
    return recommendations


def calculator_execute(expression: str) -> dict:
    """Safe mathematical expression evaluator"""
    try:
        allowed_chars = set("0123456789+-*/.() ")
        if not all(c in allowed_chars for c in expression):
            return {"error": "Invalid characters in expression", "success": False}
        result = eval(expression)
        return {"success": True, "expression": expression, "result": result}
    except Exception as e:
        return {"error": str(e), "success": False}


# ============================================================================
# 📁 SHAREPOINT SKILL IMPLEMENTATIONS
# ============================================================================

# PowerShell 7 path for running Graph PowerShell scripts
PWSH_PATH = r"C:\Program Files\PowerShell\7\pwsh.exe"
SHAREPOINT_SCRIPT = SKILLS_DIR / "SharePoint-Access" / "sharepoint_graph.ps1"

async def sharepoint_list_execute(site_name: str, folder_path: str = "") -> dict:
    """List files and folders in a SharePoint document library."""
    if not SHAREPOINT_SCRIPT.exists():
        return {"error": f"Skill not found at {SHAREPOINT_SCRIPT}", "success": False}
    
    cmd = [PWSH_PATH, "-ExecutionPolicy", "Bypass", "-File", str(SHAREPOINT_SCRIPT),
           "-Action", "list", "-Site", site_name]
    if folder_path:
        cmd.extend(["-Path", folder_path])
    
    try:
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                cmd, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=60,
                cwd=str(Path(__file__).parent)
            )
        )
        
        # Parse JSON from stdout (ignore stderr which may have debug info)
        stdout = result.stdout.strip()
        if stdout:
            return json.loads(stdout)
        else:
            return {"success": False, "error": result.stderr or "No output from SharePoint skill"}
            
    except subprocess.TimeoutExpired:
        return {"error": "SharePoint request timed out (60s)", "success": False}
    except json.JSONDecodeError as e:
        return {"error": f"Failed to parse response: {e}", "stdout": result.stdout, "success": False}
    except Exception as e:
        return {"error": str(e), "success": False}


async def sharepoint_search_execute(site_name: str, query: str) -> dict:
    """Search for files in a SharePoint site."""
    if not SHAREPOINT_SCRIPT.exists():
        return {"error": f"Skill not found at {SHAREPOINT_SCRIPT}", "success": False}
    
    cmd = [PWSH_PATH, "-ExecutionPolicy", "Bypass", "-File", str(SHAREPOINT_SCRIPT),
           "-Action", "search", "-Site", site_name, "-Query", query]
    
    try:
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                cmd, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=60,
                cwd=str(Path(__file__).parent)
            )
        )
        
        stdout = result.stdout.strip()
        if stdout:
            return json.loads(stdout)
        else:
            return {"success": False, "error": result.stderr or "No output from SharePoint skill"}
            
    except subprocess.TimeoutExpired:
        return {"error": "SharePoint search timed out (60s)", "success": False}
    except json.JSONDecodeError as e:
        return {"error": f"Failed to parse response: {e}", "success": False}
    except Exception as e:
        return {"error": str(e), "success": False}


async def sharepoint_download_execute(site_name: str, file_path: str, output_dir: str = ".") -> dict:
    """Download a file from SharePoint."""
    if not SHAREPOINT_SCRIPT.exists():
        return {"error": f"Skill not found at {SHAREPOINT_SCRIPT}", "success": False}
    
    cmd = [PWSH_PATH, "-ExecutionPolicy", "Bypass", "-File", str(SHAREPOINT_SCRIPT),
           "-Action", "download", "-Site", site_name, "-File", file_path, "-Output", output_dir]
    
    try:
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                cmd, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=120,
                cwd=str(Path(__file__).parent)
            )
        )
        
        stdout = result.stdout.strip()
        if stdout:
            return json.loads(stdout)
        else:
            return {"success": False, "error": result.stderr or "No output from SharePoint skill"}
            
    except subprocess.TimeoutExpired:
        return {"error": "SharePoint download timed out (120s)", "success": False}
    except json.JSONDecodeError as e:
        return {"error": f"Failed to parse response: {e}", "success": False}
    except Exception as e:
        return {"error": str(e), "success": False}


async def sharepoint_read_execute(site_name: str, file_path: str) -> dict:
    """Read text content from a SharePoint file."""
    if not SHAREPOINT_SCRIPT.exists():
        return {"error": f"Skill not found at {SHAREPOINT_SCRIPT}", "success": False}
    
    cmd = [PWSH_PATH, "-ExecutionPolicy", "Bypass", "-File", str(SHAREPOINT_SCRIPT),
           "-Action", "read", "-Site", site_name, "-File", file_path]
    
    try:
        result = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                cmd, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=60,
                cwd=str(Path(__file__).parent)
            )
        )
        
        stdout = result.stdout.strip()
        if stdout:
            return json.loads(stdout)
        else:
            return {"success": False, "error": result.stderr or "No output from SharePoint skill"}
            
    except subprocess.TimeoutExpired:
        return {"error": "SharePoint read timed out (60s)", "success": False}
    except json.JSONDecodeError as e:
        return {"error": f"Failed to parse response: {e}", "success": False}
    except Exception as e:
        return {"error": str(e), "success": False}


def text_analyzer_execute(text: str, analysis_type: str = "summary") -> dict:
    """Analyze text properties"""
    word_count = len(text.split())
    char_count = len(text)
    sentence_count = len(re.split(r'[.!?]+', text.strip())) if text.strip() else 0
    
    result = {
        "success": True,
        "word_count": word_count,
        "character_count": char_count,
        "sentence_count": sentence_count,
        "analysis_type": analysis_type
    }
    
    if analysis_type == "sentiment":
        positive = ["good", "great", "excellent", "happy", "love", "amazing"]
        negative = ["bad", "terrible", "hate", "awful", "sad", "poor"]
        text_lower = text.lower()
        pos = sum(1 for w in positive if w in text_lower)
        neg = sum(1 for w in negative if w in text_lower)
        result["sentiment"] = "positive" if pos > neg else "negative" if neg > pos else "neutral"
    elif analysis_type == "keywords":
        words = re.findall(r'\b[a-zA-Z]{4,}\b', text.lower())
        word_freq = {}
        for w in words:
            word_freq[w] = word_freq.get(w, 0) + 1
        top = sorted(word_freq.items(), key=lambda x: x[1], reverse=True)[:5]
        result["keywords"] = [w[0] for w in top]
    else:
        result["summary"] = f"Text contains {word_count} words in {sentence_count} sentences."
    
    return result


def web_search_execute(query: str, num_results: int = 5) -> dict:
    """Search the web - Weather API first, then DuckDuckGo, then Google"""
    query_clean = query.strip()
    query_lower = query_clean.lower()
    
    # Debug - show ALL proxy settings
    print(f"[DEBUG] web_search_execute: query='{query_clean}'", file=sys.stderr)
    print(f"[DEBUG] Proxy settings:", file=sys.stderr)
    print(f"  HTTP_PROXY: {os.environ.get('HTTP_PROXY', 'NOT SET')}", file=sys.stderr)
    print(f"  HTTPS_PROXY: {os.environ.get('HTTPS_PROXY', 'NOT SET')}", file=sys.stderr)
    print(f"  http_proxy: {os.environ.get('http_proxy', 'NOT SET')}", file=sys.stderr)
    print(f"  https_proxy: {os.environ.get('https_proxy', 'NOT SET')}", file=sys.stderr)
    
    # Inject truststore for SSL handling on corporate networks
    try:
        import truststore
        truststore.inject_into_ssl()
    except ImportError:
        pass
    
    # Method 0: Weather API for weather queries
    if any(word in query_lower for word in ["weather", "temperature", "rain", "sunny", "forecast", "wetaher"]):
        print(f"[DEBUG] Detected weather query", file=sys.stderr)
        try:
            import requests
            import re
            
            # Airport/city code mapping
            airport_codes = {
                'tlv': 'Tel Aviv',
                'jfk': 'New York',
                'lax': 'Los Angeles',
                'sfo': 'San Francisco',
                'ord': 'Chicago',
                'lhr': 'London',
                'cdg': 'Paris',
                'nrt': 'Tokyo',
                'hnd': 'Tokyo',
                'hkg': 'Hong Kong',
                'sin': 'Singapore',
                'dxb': 'Dubai',
                'hnl': 'Honolulu',
                'mia': 'Miami',
                'sea': 'Seattle',
                'den': 'Denver',
                'bos': 'Boston',
            }
            
            # Extract location more robustly
            location = None
            
            # Pattern 0: Check for airport codes first
            for code, city in airport_codes.items():
                if code in query_lower.split():
                    location = city
                    print(f"[DEBUG] Airport code matched: '{code}' -> '{city}'", file=sys.stderr)
                    break
            
            # Pattern 1: "weather in <location>"
            if not location:
                match = re.search(r'(?:weather|temperature|forecast)\s+(?:in|at|for)\s+([A-Za-z\s]+?)(?:\s*[,\?]|\s+today|\s+tomorrow|\s+this|\s+next|\s+now|\s+what|$)', query_lower)
                if match:
                    location = match.group(1).strip()
                    print(f"[DEBUG] Pattern 1 matched: '{location}'", file=sys.stderr)
            
            # Pattern 2: "<location> weather"
            if not location:
                match = re.search(r'^([A-Za-z\s]+?)\s+weather', query_lower)
                if match:
                    location = match.group(1).strip()
                    print(f"[DEBUG] Pattern 2 matched: '{location}'", file=sys.stderr)
            
            # Pattern 3: Look for known city names
            if not location:
                cities = ['london', 'paris', 'tokyo', 'new york', 'seattle', 'hawaii', 'honolulu', 
                         'los angeles', 'san francisco', 'chicago', 'miami', 'boston', 'denver',
                         'tel aviv', 'berlin', 'rome', 'madrid', 'sydney', 'melbourne', 'toronto',
                         'hong kong', 'singapore', 'dubai', 'mumbai', 'delhi', 'bangkok', 'seoul']
                for city in cities:
                    if city in query_lower:
                        location = city
                        print(f"[DEBUG] Pattern 3 (city list) matched: '{location}'", file=sys.stderr)
                        break
            
            # Default if no location found
            if not location or len(location) < 2:
                location = "Tel Aviv"
                print(f"[DEBUG] No location found, using default: '{location}'", file=sys.stderr)
            
            # Capitalize properly
            location = location.title()
            print(f"[DEBUG] Final extracted location: '{location}'", file=sys.stderr)
            
            # Use proxy for external sites (Intel corporate network)
            proxy = os.environ.get('HTTP_PROXY') or os.environ.get('HTTPS_PROXY')
            print(f"[DEBUG] Proxy: {proxy}", file=sys.stderr)
            proxies = {"http": proxy, "https": proxy} if proxy else None
            
            # --- Primary: Open-Meteo API (free, no key, works through Intel proxy) ---
            weather_result = None
            try:
                from urllib.parse import quote_plus
                print(f"[DEBUG] Trying Open-Meteo API for '{location}'...", file=sys.stderr)
                
                # Step 1: Geocode location name to lat/lon
                geo_url = f"https://geocoding-api.open-meteo.com/v1/search?name={quote_plus(location)}&count=1"
                geo_resp = requests.get(geo_url, timeout=15, proxies=proxies, verify=False)
                geo_data = geo_resp.json()
                
                if "results" in geo_data and len(geo_data["results"]) > 0:
                    geo = geo_data["results"][0]
                    lat = geo["latitude"]
                    lon = geo["longitude"]
                    city_name = geo.get("name", location)
                    country_name = geo.get("country", "")
                    print(f"[DEBUG] Geocoded: {city_name}, {country_name} ({lat}, {lon})", file=sys.stderr)
                    
                    # Step 2: Get current weather
                    weather_url = (
                        f"https://api.open-meteo.com/v1/forecast?"
                        f"latitude={lat}&longitude={lon}"
                        f"&current_weather=true"
                        f"&hourly=relativehumidity_2m"
                        f"&timezone=auto"
                    )
                    w_resp = requests.get(weather_url, timeout=15, proxies=proxies, verify=False)
                    w_data = w_resp.json()
                    print(f"[DEBUG] Open-Meteo response status: {w_resp.status_code}", file=sys.stderr)
                    
                    if "current_weather" in w_data:
                        cw = w_data["current_weather"]
                        temp_c = cw.get("temperature", "N/A")
                        temp_f = round(float(temp_c) * 9/5 + 32, 1) if temp_c != "N/A" else "N/A"
                        wind = cw.get("windspeed", "N/A")
                        
                        # Map WMO weather codes to descriptions
                        wmo_codes = {
                            0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
                            45: "Foggy", 48: "Depositing rime fog",
                            51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
                            61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
                            71: "Slight snowfall", 73: "Moderate snowfall", 75: "Heavy snowfall",
                            80: "Slight rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
                            85: "Slight snow showers", 86: "Heavy snow showers",
                            95: "Thunderstorm", 96: "Thunderstorm with slight hail", 99: "Thunderstorm with heavy hail"
                        }
                        weather_code = cw.get("weathercode", -1)
                        condition = wmo_codes.get(weather_code, f"Code {weather_code}")
                        
                        # Try to get humidity from hourly data
                        humidity = "N/A"
                        if "hourly" in w_data and "relativehumidity_2m" in w_data["hourly"]:
                            h_values = w_data["hourly"]["relativehumidity_2m"]
                            if h_values:
                                humidity = h_values[0]  # Current hour
                        
                        weather_info = f"🌡️ **Weather in {city_name}, {country_name}**\n\n"
                        weather_info += f"- Temperature: {temp_c}°C ({temp_f}°F)\n"
                        weather_info += f"- Condition: {condition}\n"
                        weather_info += f"- Humidity: {humidity}%\n"
                        weather_info += f"- Wind: {wind} km/h"
                        
                        weather_result = {
                            "success": True,
                            "query": query,
                            "source": "Open-Meteo Weather API",
                            "num_results": 1,
                            "results": [{
                                "title": f"Weather in {city_name}, {country_name}",
                                "snippet": weather_info,
                                "url": f"https://open-meteo.com/"
                            }],
                            "weather_data": {
                                "location": f"{city_name}, {country_name}",
                                "temp_c": str(temp_c),
                                "temp_f": str(temp_f),
                                "condition": condition,
                                "humidity": str(humidity),
                                "wind_kmph": str(wind)
                            }
                        }
                        print(f"[DEBUG] Open-Meteo success: {temp_c}°C, {condition}", file=sys.stderr)
                else:
                    print(f"[DEBUG] Open-Meteo geocoding found no results for '{location}'", file=sys.stderr)
            except Exception as e:
                print(f"[DEBUG] Open-Meteo failed: {e}", file=sys.stderr)
            
            if weather_result:
                return weather_result
            
            # --- Fallback: wttr.in (may not work on all corporate networks) ---
            try:
                print(f"[DEBUG] Falling back to wttr.in...", file=sys.stderr)
                weather_url = f"http://wttr.in/{location}?format=j1"
                print(f"[DEBUG] Weather URL: {weather_url}", file=sys.stderr)
                
                response = requests.get(
                    weather_url, 
                    timeout=15,
                    headers={'User-Agent': 'curl/7.68.0'},
                    proxies=proxies
                )
                print(f"[DEBUG] wttr.in response status: {response.status_code}", file=sys.stderr)
                
                if response.status_code == 200:
                    data = response.json()
                    current = data.get("current_condition", [{}])[0]
                    area = data.get("nearest_area", [{}])[0]
                    
                    temp_c = current.get("temp_C", "N/A")
                    temp_f = current.get("temp_F", "N/A")
                    condition = current.get("weatherDesc", [{}])[0].get("value", "N/A")
                    humidity = current.get("humidity", "N/A")
                    wind = current.get("windspeedKmph", "N/A")
                    city_name = area.get("areaName", [{}])[0].get("value", location)
                    country_name = area.get("country", [{}])[0].get("value", "")
                    
                    weather_info = f"🌡️ **Weather in {city_name}, {country_name}**\n\n"
                    weather_info += f"- Temperature: {temp_c}°C ({temp_f}°F)\n"
                    weather_info += f"- Condition: {condition}\n"
                    weather_info += f"- Humidity: {humidity}%\n"
                    weather_info += f"- Wind: {wind} km/h"
                    
                    return {
                        "success": True,
                        "query": query,
                        "source": "wttr.in Weather API",
                        "num_results": 1,
                        "results": [{
                            "title": f"Weather in {city_name}, {country_name}",
                            "snippet": weather_info,
                            "url": f"https://wttr.in/{location}"
                        }],
                        "weather_data": {
                            "location": f"{city_name}, {country_name}",
                            "temp_c": temp_c,
                            "temp_f": temp_f,
                            "condition": condition,
                            "humidity": humidity,
                            "wind_kmph": wind
                        }
                    }
            except Exception as e:
                print(f"[DEBUG] wttr.in failed: {e}", file=sys.stderr)
            
        except Exception as e:
            print(f"[DEBUG] Weather lookup failed: {e}", file=sys.stderr)
    
    # Method 1: DuckDuckGo HTML scrape (works reliably through corporate proxy)
    try:
        import requests
        import urllib3
        urllib3.disable_warnings()
        from urllib.parse import quote_plus, unquote, urlparse, parse_qs
        from bs4 import BeautifulSoup
        
        print(f"[DEBUG] Trying DuckDuckGo HTML scrape...", file=sys.stderr)
        
        proxy = os.environ.get('HTTP_PROXY') or os.environ.get('HTTPS_PROXY')
        proxies = {"http": proxy, "https": proxy} if proxy else None
        
        ddg_url = 'https://html.duckduckgo.com/html/?q=' + quote_plus(query_clean)
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
        }
        
        response = requests.get(ddg_url, headers=headers, timeout=15, proxies=proxies, verify=False)
        print(f"[DEBUG] DDG HTML status: {response.status_code}, length: {len(response.text)}", file=sys.stderr)
        
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # DuckDuckGo HTML results: class="result__a" for title links
            result_links = soup.find_all('a', class_='result__a')
            # Snippets: class="result__snippet"
            result_snippets = soup.find_all('a', class_='result__snippet')
            
            if result_links:
                formatted_results = []
                for i, a_tag in enumerate(result_links[:num_results]):
                    title = a_tag.get_text().strip()
                    href = a_tag.get('href', '')
                    
                    # DDG wraps URLs in redirect: //duckduckgo.com/l/?uddg=<encoded_url>
                    if 'uddg=' in href:
                        parsed = urlparse(href)
                        qs = parse_qs(parsed.query)
                        real_url = unquote(qs.get('uddg', [href])[0])
                    else:
                        real_url = href
                    
                    # Get matching snippet if available
                    snippet = ""
                    if i < len(result_snippets):
                        snippet = result_snippets[i].get_text().strip()
                    
                    formatted_results.append({
                        "title": title,
                        "snippet": snippet,
                        "url": real_url
                    })
                
                print(f"[DEBUG] DDG HTML found {len(formatted_results)} results", file=sys.stderr)
                return {
                    "success": True,
                    "query": query,
                    "source": "DuckDuckGo",
                    "num_results": len(formatted_results),
                    "results": formatted_results
                }
            else:
                print(f"[DEBUG] DDG HTML: no result__a elements found", file=sys.stderr)
    except Exception as e:
        print(f"[DEBUG] DuckDuckGo HTML scrape failed: {e}", file=sys.stderr)
    
    # Method 2: DuckDuckGo library fallback
    try:
        from duckduckgo_search import DDGS
        print(f"[DEBUG] Trying DuckDuckGo library fallback...", file=sys.stderr)
        
        proxy = os.environ.get('HTTP_PROXY') or os.environ.get('HTTPS_PROXY')
        with DDGS(proxy=proxy) as ddgs:
            results = list(ddgs.text(query_clean, max_results=num_results))
        
        if results:
            formatted_results = []
            for r in results:
                formatted_results.append({
                    "title": r.get("title", ""),
                    "snippet": r.get("body", ""),
                    "url": r.get("href", "")
                })
            
            print(f"[DEBUG] DDG library found {len(formatted_results)} results", file=sys.stderr)
            return {
                "success": True,
                "query": query,
                "source": "DuckDuckGo",
                "num_results": len(formatted_results),
                "results": formatted_results
            }
        else:
            print(f"[DEBUG] DuckDuckGo library returned 0 results", file=sys.stderr)
    except Exception as e:
        print(f"[DEBUG] DuckDuckGo library failed: {e}", file=sys.stderr)
    
    # Method 3: Return error instead of opening browser (browser is disruptive for MCP)
    # The browser fallback causes issues when used via MCP subprocess
    return {
        "success": False,
        "query": query,
        "error": "Web search APIs unavailable. Weather API, DuckDuckGo, and Google all failed. Check network/proxy settings.",
        "results": []
    }


# ============================================================================
# 🔌 MCP SERVER SETUP
# ============================================================================

# Create the MCP server
server = Server("wcs-skills-server")


@server.list_tools()
async def list_tools() -> list[Tool]:
    """
    List all available tools (MCP tools/list handler).
    This is called by MCP clients to discover available tools.
    Includes both hardcoded tools and auto-discovered skills.
    """
    tools = [
        Tool(
            name="image2mermaid",
            description="Convert a diagram image (PNG, JPG, etc.) to Mermaid diagram code using AI vision. Use this when the user wants to convert an image to mermaid, create a mermaid diagram from an image, or turn a picture/diagram/flowchart into code.",
            inputSchema={
                "type": "object",
                "properties": {
                    "image_path": {
                        "type": "string",
                        "description": "Full path to the image file to convert"
                    },
                    "quick_mode": {
                        "type": "boolean",
                        "description": "Use quick single-step conversion (faster)",
                        "default": True
                    },
                    "diagram_type": {
                        "type": "string",
                        "description": "Hint for diagram type (flowchart TB, sequenceDiagram, etc.)",
                        "default": ""
                    }
                },
                "required": ["image_path"]
            }
        ),
        Tool(
            name="packing_recommender",
            description="Generate packing recommendations based on weather conditions. Use this for chained tool execution after getting weather information. Helps users decide what to pack for their trip based on weather forecasts.",
            inputSchema={
                "type": "object",
                "properties": {
                    "weather_data": {
                        "type": "string",
                        "description": "Weather information or forecast (temperature, conditions, etc.)"
                    },
                    "destination": {
                        "type": "string",
                        "description": "Destination location (optional)",
                        "default": ""
                    },
                    "trip_duration": {
                        "type": "string",
                        "description": "Duration of the trip (e.g., '3 days', '1 week')",
                        "default": "1 day"
                    }
                },
                "required": ["weather_data"]
            }
        ),
        Tool(
            name="calculator",
            description="Perform mathematical calculations. Use when the user wants to calculate, compute, or do math operations.",
            inputSchema={
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "description": "Mathematical expression to evaluate (e.g., '2 + 2', '10 * 5')"
                    }
                },
                "required": ["expression"]
            }
        ),
        Tool(
            name="text_analyzer",
            description="Analyze text for various properties like word count, sentiment, or keywords.",
            inputSchema={
                "type": "object",
                "properties": {
                    "text": {
                        "type": "string",
                        "description": "The text to analyze"
                    },
                    "analysis_type": {
                        "type": "string",
                        "description": "Type of analysis: summary, sentiment, or keywords",
                        "enum": ["summary", "sentiment", "keywords"],
                        "default": "summary"
                    }
                },
                "required": ["text"]
            }
        ),
        Tool(
            name="web_search",
            description="Search the web for general knowledge questions. Use this when the user asks about topics NOT related to Intel products - such as history, science, current events, definitions, 'what is', 'who is', 'how does', general facts, etc.",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query"
                    },
                    "num_results": {
                        "type": "integer",
                        "description": "Number of results to return (default 5)",
                        "default": 5
                    }
                },
                "required": ["query"]
            }
        ),
        Tool(
            name="sharepoint_list",
            description="List files and folders in a SharePoint document library. Use to browse corporate SharePoint sites and see available documents.",
            inputSchema={
                "type": "object",
                "properties": {
                    "site_name": {
                        "type": "string",
                        "description": "SharePoint site name (e.g., 'WCGBCPSYSIS')"
                    },
                    "folder_path": {
                        "type": "string",
                        "description": "Path to folder within the document library (e.g., 'SAS Documents')",
                        "default": ""
                    }
                },
                "required": ["site_name"]
            }
        ),
        Tool(
            name="sharepoint_search",
            description="Search for documents in a SharePoint site. Use to find specific files or documents by name or content.",
            inputSchema={
                "type": "object",
                "properties": {
                    "site_name": {
                        "type": "string",
                        "description": "SharePoint site name (e.g., 'WCGBCPSYSIS')"
                    },
                    "query": {
                        "type": "string",
                        "description": "Search query to find documents"
                    }
                },
                "required": ["site_name", "query"]
            }
        ),
        Tool(
            name="sharepoint_download",
            description="Download a file from SharePoint to local storage. Use when user needs to get a file from SharePoint.",
            inputSchema={
                "type": "object",
                "properties": {
                    "site_name": {
                        "type": "string",
                        "description": "SharePoint site name (e.g., 'WCGBCPSYSIS')"
                    },
                    "file_path": {
                        "type": "string",
                        "description": "Path to file within the document library (e.g., 'SAS Documents/report.pdf')"
                    },
                    "output_dir": {
                        "type": "string",
                        "description": "Local directory to save the downloaded file",
                        "default": "."
                    }
                },
                "required": ["site_name", "file_path"]
            }
        ),
        Tool(
            name="sharepoint_read",
            description="Read the text content of a file from SharePoint. Use for text-based files (txt, md, csv, etc.) when you need to see file contents.",
            inputSchema={
                "type": "object",
                "properties": {
                    "site_name": {
                        "type": "string",
                        "description": "SharePoint site name (e.g., 'WCGBCPSYSIS')"
                    },
                    "file_path": {
                        "type": "string",
                        "description": "Path to file within the document library (e.g., 'SAS Documents/notes.txt')"
                    }
                },
                "required": ["site_name", "file_path"]
            }
        )
    ]
    
    # ----- Auto-discovered skills from .claude/skills/*/SKILL.md -----
    for tool_name, meta in SKILL_REGISTRY.items():
        # Skip skills that are already covered by hardcoded tools above
        hardcoded_skills = {
            "skill_doc2md_image2mermaid",   # covered by image2mermaid tool
            "skill_chai_assistant",          # covered by chai_* tools
        }
        if tool_name in hardcoded_skills:
            continue
        
        tools.append(Tool(
            name=tool_name,
            description=(
                f"{meta.get('description', meta.get('name', tool_name))}. "
                f"[Auto-discovered from .claude/skills/{meta.get('dir_name', '')}]"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "args": {
                        "type": "string",
                        "description": (
                            f"Command-line arguments to pass to the skill script. "
                            f"Entry point: {Path(meta.get('entry_point', '')).name}. "
                            f"Use --help to see available options. "
                            f"Example: '--image path/to/file.jpg --workflow quick'"
                        )
                    }
                },
                "required": ["args"]
            }
        ))
    
    return tools


@server.call_tool()
async def call_tool(name: str, arguments: dict) -> Sequence[TextContent | ImageContent | EmbeddedResource]:
    """
    Execute a tool (MCP tools/call handler).
    This is called by MCP clients to execute a specific tool.
    """
    try:
        if name == "image2mermaid":
            result = await image2mermaid_execute(
                image_path=arguments["image_path"],
                quick_mode=arguments.get("quick_mode", True),
                diagram_type=arguments.get("diagram_type", "")
            )
        elif name == "packing_recommender":
            result = packing_recommender_execute(
                weather_data=arguments["weather_data"],
                destination=arguments.get("destination", ""),
                trip_duration=arguments.get("trip_duration", "1 day")
            )
        elif name == "calculator":
            result = calculator_execute(arguments["expression"])
        elif name == "text_analyzer":
            result = text_analyzer_execute(
                text=arguments["text"],
                analysis_type=arguments.get("analysis_type", "summary")
            )
        elif name == "web_search":
            result = web_search_execute(
                query=arguments["query"],
                num_results=arguments.get("num_results", 5)
            )
        elif name == "sharepoint_list":
            result = await sharepoint_list_execute(
                site_name=arguments["site_name"],
                folder_path=arguments.get("folder_path", "")
            )
        elif name == "sharepoint_search":
            result = await sharepoint_search_execute(
                site_name=arguments["site_name"],
                query=arguments["query"]
            )
        elif name == "sharepoint_download":
            result = await sharepoint_download_execute(
                site_name=arguments["site_name"],
                file_path=arguments["file_path"],
                output_dir=arguments.get("output_dir", ".")
            )
        elif name == "sharepoint_read":
            result = await sharepoint_read_execute(
                site_name=arguments["site_name"],
                file_path=arguments["file_path"]
            )
        elif name in SKILL_REGISTRY:
            # --- Auto-discovered skill: run via generic executor ---
            # Parse the 'args' string into individual arguments
            raw_args = arguments.get("args", "")
            if isinstance(raw_args, str) and raw_args.strip():
                try:
                    parsed_args = shlex.split(raw_args)
                except ValueError:
                    parsed_args = raw_args.split()
                # Convert to dict for generic_skill_execute
                arg_dict = {"__raw_args__": parsed_args}
            else:
                arg_dict = arguments
            result = await generic_skill_execute_raw(name, arg_dict)
        else:
            result = {"error": f"Unknown tool: {name}", "success": False}
        
        return [TextContent(type="text", text=json.dumps(result, indent=2))]
        
    except Exception as e:
        return [TextContent(type="text", text=json.dumps({"error": str(e), "success": False}))]


# ============================================================================
# 🚀 SERVER ENTRY POINT
# ============================================================================

async def main():
    """Run the MCP server using stdio transport"""
    print("🔌 Starting WCS Skills MCP Server...", file=sys.stderr)
    print(f"📁 Skills directory: {SKILLS_DIR}", file=sys.stderr)
    print(f"🐍 Python executable: {MINIPYTHON}", file=sys.stderr)
    
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options()
        )


if __name__ == "__main__":
    asyncio.run(main())
