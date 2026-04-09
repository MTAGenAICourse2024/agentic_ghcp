#!/usr/bin/env python3
"""
🔌 MCP Bridge — CLI tool-execution proxy for Node.js orchestrators
===================================================================

Allows the Node.js orchestrators (orchestrator.mjs, agentic_orchestrator.mjs)
to execute MCP-discovered tools by calling this script as a subprocess:

    python mcp_bridge.py --tool video_qa --args '{"video":"clip.mp4","question":"What happens?"}'

The bridge:
  1. Connects to mcp_skills_server.py via stdio (JSON-RPC)
  2. Calls `call_tool(name, arguments)` on the MCP server
  3. Prints a JSON result to stdout

This is the "glue" that lets Node.js function-calling reach all MCP skills
without the Node.js code needing to know about MCP protocol details.

Author: WCS Engineering
Date:   March 2026
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

# Enterprise SSL
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass

WORKSPACE_ROOT = Path(__file__).resolve().parent
MCP_SERVER_SCRIPT = WORKSPACE_ROOT / "mcp_skills_server.py"

# Use the same Python as us
PYTHON_EXE = sys.executable


async def call_mcp_tool(tool_name: str, arguments: dict) -> dict:
    """Call a tool via the MCP skills server."""
    import time as _time
    t0 = _time.time()
    def _log(msg):
        print(f"[bridge {_time.time()-t0:.1f}s] {msg}", file=sys.stderr, flush=True)

    try:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
    except ImportError:
        return {"success": False, "error": "mcp package not installed. Run: pip install mcp"}

    server_params = StdioServerParameters(
        command=PYTHON_EXE,
        args=[str(MCP_SERVER_SCRIPT)],
        env={**os.environ},
    )

    try:
        _log("connecting to MCP server...")
        async with stdio_client(server_params) as (read, write):
            _log("stdio connected, initializing session...")
            async with ClientSession(read, write) as session:
                await session.initialize()
                _log(f"session ready, calling {tool_name}...")
                result = await asyncio.wait_for(
                    session.call_tool(tool_name, arguments),
                    timeout=300.0,
                )
                _log(f"call_tool returned")
                if result.content:
                    for content in result.content:
                        if hasattr(content, "text"):
                            try:
                                return json.loads(content.text)
                            except json.JSONDecodeError:
                                return {"success": True, "output": content.text}
                return {"success": False, "error": "No result returned from MCP"}
    except asyncio.TimeoutError:
        _log("TIMEOUT")
        return {"success": False, "error": f"MCP call_tool('{tool_name}') timed out (300s)"}
    except Exception as e:
        _log(f"ERROR: {e}")
        return {"success": False, "error": f"MCP call_tool('{tool_name}') failed: {e}"}


def main():
    parser = argparse.ArgumentParser(description="MCP Bridge — execute MCP tools from CLI")
    parser.add_argument("--tool", required=True, help="MCP tool name to execute")
    parser.add_argument("--args", default="{}", help="JSON string of tool arguments")
    parser.add_argument("--list", action="store_true", help="List available MCP tools and exit")
    args = parser.parse_args()

    if args.list:
        # List mode — discover tools
        async def _discover():
            from mcp import ClientSession, StdioServerParameters
            from mcp.client.stdio import stdio_client
            server_params = StdioServerParameters(
                command=PYTHON_EXE,
                args=[str(MCP_SERVER_SCRIPT)],
                env={**os.environ},
            )
            async with stdio_client(server_params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    resp = await session.list_tools()
                    return [
                        {"name": t.name, "description": t.description, "inputSchema": t.inputSchema}
                        for t in resp.tools
                    ]
        tools = asyncio.run(_discover())
        print(json.dumps(tools, indent=2))
        return

    # Parse arguments
    try:
        tool_args = json.loads(args.args)
    except json.JSONDecodeError as e:
        print(json.dumps({"success": False, "error": f"Invalid JSON args: {e}"}))
        sys.exit(1)

    # Execute tool
    result = asyncio.run(call_mcp_tool(args.tool, tool_args))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
