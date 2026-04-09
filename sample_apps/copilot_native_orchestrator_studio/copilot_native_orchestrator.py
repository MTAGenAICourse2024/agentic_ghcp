"""
🐙 GitHub Copilot Native Orchestrator (GitHub Models API)
==========================================================

Native GitHub Copilot SDK orchestration using the GitHub Models API
with OpenAI-compatible function calling for MCP tool orchestration.

This is the "native" implementation that calls GitHub's Models API
directly (models.github.ai) with GITHUB_TOKEN authentication,
using the OpenAI function-calling protocol for tool selection.

Key Differences from ChAI-based Copilot Orchestrator:
  - Uses GitHub Models API (https://models.github.ai/inference/chat/completions)
  - Uses GITHUB_TOKEN for authentication (not CHAI_SDK_CLIENT_SECRET)
  - Uses OpenAI function-calling format (tool_calls) - no JSON prompt engineering
  - Uses httpx async client (no need for asyncio.to_thread)
  - Message-based conversation (system/user/assistant/tool roles)
  - Native tool_choice: "auto" for model-driven tool selection

Reference: https://github.com/github/awesome-copilot/tree/main/cookbook/copilot-sdk

Pattern (GitHub Copilot SDK Agentic Loop):
  1. Send user query + MCP tool definitions (OpenAI format) to GitHub Models API
  2. Model responds with tool_calls or text content
  3. Execute tool calls via MCP
  4. Feed results back as tool messages
  5. Repeat until model gives final text response

CLI Usage:
  python copilot_native_orchestrator.py --query "What is the weather in Tokyo?"
  python copilot_native_orchestrator.py --query "Calculate 2+2" --model "openai/gpt-4o"
  python copilot_native_orchestrator.py --list-tools

Author: WCS Skills MCP Client
Date: February 2026
"""

import json
import os
import re
import asyncio
from datetime import datetime
from typing import Any, Dict, List, Optional

# SSL certificate handling for enterprise environments
try:
    import truststore
    truststore.inject_into_ssl()
except ImportError:
    pass


# ============================================================================
# 🐙 GITHUB COPILOT NATIVE ORCHESTRATOR (GitHub Models API)
# ============================================================================

class CopilotNativeOrchestrator:
    """
    Native GitHub Copilot orchestration using GitHub Models API.

    Uses the OpenAI-compatible function-calling protocol provided by
    GitHub's Models API (models.github.ai) with native tool_calls
    support — no JSON prompt engineering needed.

    Architecture:
        User Query → GitHub Models API (with tool definitions)
                   → Model returns tool_calls
                   → Execute via MCP
                   → Feed results back as tool messages
                   → Model synthesizes final response
    """

    # GitHub Models API endpoint
    GITHUB_MODELS_API = "https://models.github.ai/inference/chat/completions"
    DEFAULT_MODEL = "openai/gpt-4o-mini"
    AVAILABLE_MODELS = [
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
    MAX_ITERATIONS = 5
    API_TIMEOUT = 120.0  # seconds

    def __init__(self, mcp_client, tools: List[Dict]):
        self.mcp_client = mcp_client
        self.raw_tools = tools
        self.tool_definitions = self._build_tool_definitions(tools)
        self.github_token = os.environ.get("GITHUB_TOKEN")

    # ── Tool Definition Builder (OpenAI Function-Calling Format) ─────────
    def _build_tool_definitions(self, tools: List[Dict]) -> List[Dict]:
        """
        Convert MCP tool schemas to OpenAI function-calling format.

        This is the native format used by GitHub Models API and the
        Copilot SDK — no JSON prompt engineering needed.

        MCP Schema → OpenAI Function Definition:
            {"type": "function", "function": {"name": ..., "description": ..., "parameters": ...}}
        """
        definitions = []
        for t in tools:
            schema = t.get("inputSchema", {"type": "object", "properties": {}})
            if not isinstance(schema, dict):
                schema = {"type": "object", "properties": {}}

            # Ensure the schema has required fields
            if "type" not in schema:
                schema["type"] = "object"
            if "properties" not in schema:
                schema["properties"] = {}

            definitions.append({
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t.get("description", "")[:500],
                    "parameters": schema,
                }
            })
        return definitions

    # ── System Prompt ────────────────────────────────────────────────────
    def _system_prompt(self) -> str:
        """System message for the GitHub Models API conversation."""
        return """You are a helpful AI assistant with access to MCP (Model Context Protocol) tools.
Your role is to analyze the user's request, select the appropriate tool(s), and provide a comprehensive response.

## Tool Selection Guidelines:
- For weather queries: use `web_search` to look up weather
- For packing/travel queries: FIRST call `web_search` for weather, THEN call `packing_recommender` with the weather data
- For math calculations: use `calculator`
- For text analysis: use `text_analyzer`
- For image-to-diagram conversion: use `image2mermaid`
- For general knowledge/web queries: use `web_search`

## Rules:
- Select the MOST SPECIFIC tool for the query
- For multi-step queries, call tools in sequence
- Always explain your reasoning
- Synthesize tool results into clear, helpful responses
- If a tool fails, explain the error and suggest alternatives"""

    # ── Main Orchestration Loop ──────────────────────────────────────────
    async def orchestrate(self, user_input: str, model: str = None) -> Dict[str, Any]:
        """
        Main orchestration entry point — GitHub Copilot SDK native agentic loop.

        Uses the OpenAI function-calling protocol with GitHub Models API:
          1. Send user query + tool definitions (OpenAI format)
          2. Model responds with tool_calls or content
          3. Execute tool calls via MCP
          4. Feed results back as tool role messages
          5. Repeat until model returns text content

        Args:
            user_input: The user's natural language query
            model: GitHub Models API model (e.g., "openai/gpt-4o-mini")

        Returns:
            Dict with success, reasoning, tools_used, tool_results, final_answer, model
        """
        model = model or self.DEFAULT_MODEL
        if model not in self.AVAILABLE_MODELS:
            model = self.DEFAULT_MODEL

        messages = [
            {"role": "system", "content": self._system_prompt()},
            {"role": "user", "content": user_input},
        ]
        reasoning: List[str] = [f"🐙 Copilot Native started (GitHub Models API: {model})"]
        tools_used: List[str] = []
        tool_results: List[Dict] = []
        final_answer = ""
        actual_model = model
        iteration = 0

        print(f"🐙 CopilotNativeOrchestrator: query='{user_input}', model={model}", flush=True)

        for iteration in range(self.MAX_ITERATIONS):
            reasoning.append(f"🔄 Iteration {iteration + 1}/{self.MAX_ITERATIONS}")

            try:
                response = await self._call_github_models(messages, model)
            except Exception as e:
                reasoning.append(f"❌ GitHub Models API call failed: {str(e)}")
                reasoning.append("⚠️ Falling back to smart routing...")
                return await self._fallback_orchestrate(
                    user_input, reasoning, tools_used, tool_results
                )

            content = response.get("content")
            tool_calls = response.get("tool_calls")
            actual_model = response.get("model", model)

            if tool_calls:
                # Model wants to call tools (OpenAI function-calling protocol)
                # Add the assistant message with tool_calls to conversation
                assistant_msg = {"role": "assistant", "content": None, "tool_calls": tool_calls}
                messages.append(assistant_msg)

                for tc in tool_calls:
                    fn_name = tc["function"]["name"]
                    tc_id = tc.get("id", f"call_{iteration}_{fn_name}")

                    try:
                        fn_args = json.loads(tc["function"]["arguments"])
                    except (json.JSONDecodeError, TypeError):
                        fn_args = {"query": tc["function"].get("arguments", user_input)}

                    reasoning.append(
                        f"🔧 Calling: {fn_name}({json.dumps(fn_args, ensure_ascii=False)[:200]})"
                    )
                    tools_used.append(fn_name)

                    # Execute via MCP
                    try:
                        result = await self.mcp_client.call_tool(fn_name, fn_args)
                        tool_results.append({
                            "tool": fn_name,
                            "result": result,
                            "timestamp": datetime.now().isoformat(),
                        })
                        success = result.get("success", False)
                        reasoning.append(
                            f"  ✅ {fn_name}: {'success' if success else 'returned error'}"
                        )
                    except Exception as e:
                        result = {"success": False, "error": str(e)}
                        tool_results.append({
                            "tool": fn_name,
                            "result": result,
                            "timestamp": datetime.now().isoformat(),
                        })
                        reasoning.append(f"  ❌ {fn_name} exception: {str(e)[:150]}")

                    # Add tool result to conversation (OpenAI tool message format)
                    messages.append({
                        "role": "tool",
                        "content": json.dumps(result, ensure_ascii=False)[:4000],
                        "tool_call_id": tc_id,
                    })
            else:
                # Model returned text content — final response
                final_answer = content or ""
                reasoning.append("🎯 Agent synthesized final response")
                break
        else:
            reasoning.append("⚠️ Max iterations reached")
            if tool_results:
                final_answer = json.dumps(
                    tool_results[-1].get("result", {}), indent=2
                )

        return {
            "success": bool(
                tool_results and any(tr["result"].get("success") for tr in tool_results)
            ) or bool(final_answer),
            "mode": "copilot_native",
            "reasoning": reasoning,
            "tools_used": tools_used,
            "tool_results": tool_results,
            "final_answer": final_answer,
            "model": actual_model,
            "iterations": min(iteration + 1, self.MAX_ITERATIONS),
        }

    # ── GitHub Models API Caller ─────────────────────────────────────────
    async def _call_github_models(self, messages: List[Dict], model: str) -> Dict:
        """
        Call GitHub Models API with OpenAI function-calling protocol.

        Uses httpx async client for non-blocking HTTP.
        Handles corporate proxies via HTTPS_PROXY / HTTP_PROXY env vars.

        Args:
            messages: OpenAI-format conversation messages
            model: GitHub Models API model name

        Returns:
            Dict with 'content', 'tool_calls', and 'model' keys
        """
        import httpx

        if not self.github_token:
            raise RuntimeError(
                "GITHUB_TOKEN not set. Set it in your environment or .env file."
            )

        proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY")
        transport = (
            httpx.AsyncHTTPTransport(proxy=proxy, verify=False) if proxy else None
        )

        async with httpx.AsyncClient(
            transport=transport,
            verify=False,
            timeout=self.API_TIMEOUT,
        ) as client:
            # Clean messages: remove None content fields that confuse the API
            clean_messages = []
            for m in messages:
                msg = {k: v for k, v in m.items() if v is not None}
                clean_messages.append(msg)

            payload = {
                "model": model,
                "messages": clean_messages,
                "tools": self.tool_definitions,
                "tool_choice": "auto",
                "temperature": 0.1,
            }

            print(f"  🌐 Calling GitHub Models API: {model}", flush=True)
            resp = await client.post(
                self.GITHUB_MODELS_API,
                json=payload,
                headers={
                    "Authorization": f"Bearer {self.github_token}",
                    "Content-Type": "application/json",
                },
            )
            resp.raise_for_status()
            data = resp.json()

            choice = data["choices"][0]["message"]
            return {
                "content": choice.get("content"),
                "tool_calls": choice.get("tool_calls"),
                "model": data.get("model", model),
            }

    # ── Fallback: Smart Routing ──────────────────────────────────────────
    async def _fallback_orchestrate(
        self,
        user_input: str,
        reasoning: List[str],
        tools_used: List[str],
        tool_results: List[Dict],
    ) -> Dict[str, Any]:
        """
        Fallback orchestration when GitHub Models API is unavailable.
        Uses enhanced regex routing with multi-step awareness.
        """
        reasoning.append("🧠 Using smart routing fallback (no GitHub Models API)")
        user_lower = user_input.lower()

        # Determine which tools to call based on keyword analysis
        tool_plan: List[Dict] = []

        # Packing queries -> weather + packing_recommender chain
        if any(kw in user_lower for kw in ["pack", "bring", "wear", "take"]) and \
           any(kw in user_lower for kw in ["for", "to", "in", "trip"]):
            dest_match = re.search(
                r'(?:for|to|in)\s+([A-Za-z][A-Za-z\s]*?)(?:\s*[,\?]|\s+(?:next|this|today)|$)',
                user_lower,
            )
            dest = dest_match.group(1).strip().title() if dest_match else "Tel Aviv"
            tool_plan.append({
                "tool": "web_search",
                "args": {"query": f"weather in {dest}", "num_results": 5},
            })
            tool_plan.append({
                "tool": "packing_recommender",
                "args": {"weather_data": "__CHAIN__", "destination": dest},
            })

        elif any(kw in user_lower for kw in ["weather", "temperature", "forecast"]):
            tool_plan.append({
                "tool": "web_search",
                "args": {"query": user_input, "num_results": 5},
            })


        elif re.search(r'\d+\s*[\+\-\*\/]\s*\d+', user_input) or "calculate" in user_lower:
            expr = re.search(r'[\d\s\+\-\*\/\.\(\)]+', user_input)
            tool_plan.append({
                "tool": "calculator",
                "args": {"expression": expr.group().strip() if expr else "0"},
            })

        elif "analyze" in user_lower and "text" in user_lower:
            tool_plan.append({
                "tool": "text_analyzer",
                "args": {"text": user_input, "analysis_type": "summary"},
            })

        elif "?" in user_input or user_lower.startswith(
            ("what", "who", "when", "where", "why", "how")
        ):
            tool_plan.append({
                "tool": "web_search",
                "args": {"query": user_input, "num_results": 5},
            })

        else:
            tool_plan.append({
                "tool": "web_search",
                "args": {"query": user_input, "num_results": 5},
            })

        reasoning.append(
            f"📋 Plan: {' → '.join(t['tool'] for t in tool_plan)}"
        )

        # Execute the plan
        final_answer = ""
        for step in tool_plan:
            tool_name = step["tool"]
            args = step["args"]

            # Chain: inject weather data from previous step
            if args.get("weather_data") == "__CHAIN__" and tool_results:
                last = tool_results[-1]["result"]
                if "weather_data" in last:
                    wd = last["weather_data"]
                    args["weather_data"] = (
                        f"Location: {wd.get('location', '')}. "
                        f"Temp: {wd.get('temp_c', '')}C. "
                        f"Condition: {wd.get('condition', '')}."
                    )
                elif "results" in last:
                    snippets = " ".join(
                        r.get("snippet", "")
                        for r in last.get("results", [])[:3]
                    )
                    args["weather_data"] = snippets[:500]
                else:
                    args["weather_data"] = "Weather data unavailable"

            reasoning.append(f"⚙️ Executing: {tool_name}")
            tools_used.append(tool_name)

            try:
                result = await self.mcp_client.call_tool(tool_name, args)
                tool_results.append({
                    "tool": tool_name,
                    "result": result,
                    "timestamp": datetime.now().isoformat(),
                })
                reasoning.append(
                    f"  ✅ {tool_name}: {'success' if result.get('success') else 'error'}"
                )
                final_answer = json.dumps(result, indent=2)
            except Exception as e:
                result = {"success": False, "error": str(e)}
                tool_results.append({
                    "tool": tool_name,
                    "result": result,
                    "timestamp": datetime.now().isoformat(),
                })
                reasoning.append(f"  ❌ {tool_name}: {str(e)[:100]}")

        reasoning.append("🎯 Smart routing complete")

        return {
            "success": any(tr["result"].get("success") for tr in tool_results),
            "mode": "copilot_native",
            "reasoning": reasoning,
            "tools_used": tools_used,
            "tool_results": tool_results,
            "final_answer": final_answer,
            "model": "smart-routing-fallback",
            "iterations": 1,
        }


# ============================================================================
# 🖥️ CLI ENTRY POINT
# ============================================================================

async def _cli_main():
    """CLI for testing the GitHub Copilot Native orchestrator."""
    import argparse
    from mcp_skills_client import MCPSkillsClient

    parser = argparse.ArgumentParser(
        description="🐙 GitHub Copilot Native Orchestrator CLI"
    )
    parser.add_argument("--query", "-q", type=str, help="User query to orchestrate")
    parser.add_argument(
        "--model", "-m",
        type=str,
        default="openai/gpt-4o-mini",
        help="GitHub Models API model (default: openai/gpt-4o-mini)",
    )
    parser.add_argument("--list-tools", action="store_true", help="List MCP tools")
    parser.add_argument("--verbose", "-v", action="store_true", help="Verbose output")
    args = parser.parse_args()

    async with MCPSkillsClient() as client:
        tools = await client.discover_tools()
        if not tools:
            print("❌ No tools discovered")
            return

        if args.list_tools:
            print(f"\n🔧 {len(tools)} MCP tools:")
            for t in tools:
                print(f"  • {t['name']}: {t.get('description', '')[:80]}")
            return

        if not args.query:
            parser.print_help()
            return

        orchestrator = CopilotNativeOrchestrator(client, tools)
        result = await orchestrator.orchestrate(args.query, model=args.model)

        print(f"\n{'='*60}")
        print(f"🐙 Copilot Native Result (GitHub Models API)")
        print(f"{'='*60}")
        print(f"  Success: {result['success']}")
        print(f"  Model:   {result['model']}")
        print(f"  Iters:   {result['iterations']}")
        print(f"  Tools:   {', '.join(result['tools_used']) or 'none'}")

        if args.verbose:
            print(f"\n📋 Reasoning:")
            for step in result["reasoning"]:
                print(f"  {step}")

        if result["final_answer"]:
            print(f"\n💬 Final Answer:")
            answer = result["final_answer"]
            if len(answer) > 500:
                print(f"  {answer[:500]}...")
            else:
                print(f"  {answer}")

        if result["tool_results"]:
            print(f"\n📦 Tool Results:")
            for tr in result["tool_results"]:
                r = tr["result"]
                success = r.get("success", False)
                print(f"  {'✅' if success else '❌'} {tr['tool']}:")
                summary = json.dumps(r, ensure_ascii=False)[:300]
                print(f"    {summary}")


if __name__ == "__main__":
    asyncio.run(_cli_main())
