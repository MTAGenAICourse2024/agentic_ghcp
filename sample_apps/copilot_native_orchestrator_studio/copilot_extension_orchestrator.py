"""
🔷 Copilot Extension Orchestrator — Python Wrapper
===================================================

Wraps the Node.js Copilot Extension (copilot_sdk_orchestrator/orchestrator.mjs)
for integration with the Streamlit showcase app.

This uses @copilot-extensions/preview-sdk — the official GitHub SDK
for building Copilot Extensions:
  - Request verification (signature validation)
  - SSE response formatting (ACK, text, done events)
  - Extension server endpoint (registrable with GitHub)

The LLM calls go through GitHub Models API with native function-calling,
authenticated via `gh auth token`.

Two operational modes:
  1. Orchestrate (CLI):  Python → subprocess → Node.js → JSON result
  2. Extension Server:   Start HTTP server for Copilot Chat integration

Author: Multimodal AI Platform
Date:   February 2026
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ensure emoji/unicode prints don't crash on Windows charmap consoles
try:
    sys.stdout.reconfigure(errors="replace")
    sys.stderr.reconfigure(errors="replace")
except Exception:
    pass

WORKSPACE_ROOT = Path(__file__).resolve().parent
EXTENSION_DIR = WORKSPACE_ROOT / "copilot_sdk_orchestrator"
ORCHESTRATOR_SCRIPT = EXTENSION_DIR / "orchestrator.mjs"
AGENTIC_SCRIPT = EXTENSION_DIR / "agentic_orchestrator.mjs"
NODE_MODULES = EXTENSION_DIR / "node_modules"


def _write_mcp_tools_json(tools: List[Dict]) -> Optional[str]:
    """Write MCP tool definitions to a temp JSON file for Node.js consumption.

    Returns the temp file path, or None if no tools provided.
    The caller should clean up the file after use.
    """
    if not tools:
        return None
    try:
        fd, path = tempfile.mkstemp(suffix=".json", prefix="mcp_tools_")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(tools, f, indent=2)
        return path
    except Exception:
        return None


class CopilotExtensionOrchestrator:
    """
    Python wrapper for the Node.js Copilot Extension orchestrator.

    Uses @copilot-extensions/preview-sdk for the Extension server protocol,
    and GitHub Models API for LLM reasoning with function-calling.

    Usage:
        orch = CopilotExtensionOrchestrator()
        result = orch.orchestrate("Analyze the image at test.png")
        print(result["final_answer"])
    """

    AVAILABLE_MODELS = ["gpt-4o-mini", "gpt-4o", "o3-mini"]
    DEFAULT_MODEL = "gpt-4o-mini"

    def __init__(self, auto_install: bool = True):
        """
        Initialize the orchestrator.

        Args:
            auto_install: Run `npm install` if node_modules is missing.
        """
        self._server_proc: Optional[subprocess.Popen] = None
        self._verify_prereqs(auto_install)

    # ── Prerequisites Check ───────────────────────────────────────────────

    def _verify_prereqs(self, auto_install: bool):
        """Verify Node.js, npm, and @copilot-extensions/preview-sdk."""
        # Check Node.js
        node = shutil.which("node")
        if not node:
            raise RuntimeError(
                "Node.js not found. Install from https://nodejs.org/ "
                "or via: winget install OpenJS.NodeJS"
            )

        # Check orchestrator script
        if not ORCHESTRATOR_SCRIPT.exists():
            raise RuntimeError(
                f"Orchestrator script not found: {ORCHESTRATOR_SCRIPT}\n"
                f"Expected at: copilot_sdk_orchestrator/orchestrator.mjs"
            )

        # Check/install dependencies
        if not NODE_MODULES.exists() or not (NODE_MODULES / "@copilot-extensions").exists():
            if auto_install:
                print("📦 Installing Copilot Extension SDK dependencies...")
                self._npm_install()
            else:
                raise RuntimeError(
                    "Node modules not installed. Run:\n"
                    "  cd copilot_sdk_orchestrator && npm install"
                )

    def _npm_install(self):
        """Run npm install in the extension directory."""
        try:
            result = subprocess.run(
                ["npm", "install", "--no-audit", "--no-fund"],
                cwd=str(EXTENSION_DIR),
                capture_output=True,
                text=True,
                timeout=120,
            )
            if result.returncode != 0:
                raise RuntimeError(f"npm install failed:\n{result.stderr[:500]}")
            print("✅ Copilot Extension SDK dependencies installed")
        except FileNotFoundError:
            raise RuntimeError("npm not found. Install Node.js first.")
        except subprocess.TimeoutExpired:
            raise RuntimeError("npm install timed out (120s)")

    # ── Orchestrate via CLI Mode ──────────────────────────────────────────

    def orchestrate(self, query: str, model: str = None, mcp_tools: List[Dict] = None) -> Dict[str, Any]:
        """
        Run orchestration via the Node.js Copilot Extension.

        Calls `node orchestrator.mjs --query "..." --model "..."` as a subprocess,
        parses the JSON output, and returns the result dict.

        Args:
            query: Natural language query to orchestrate.
            model: GitHub Models API model (default: gpt-4o-mini).
            mcp_tools: Optional list of MCP tool dicts [{name, description, inputSchema}]
                       to pass via --tools-json for dynamic tool discovery.

        Returns:
            Dict with: success, mode, reasoning, tools_used, tool_results,
            final_answer, model, iterations, auth_method.
        """
        model = model or self.DEFAULT_MODEL
        if model not in self.AVAILABLE_MODELS:
            stripped = model.replace("openai/", "")
            model = stripped if stripped in self.AVAILABLE_MODELS else self.DEFAULT_MODEL

        cmd = [
            "node", str(ORCHESTRATOR_SCRIPT),
            "--query", query,
            "--model", model,
            "--verbose",
        ]

        # Pass MCP tools as temp JSON file
        tools_json_path = _write_mcp_tools_json(mcp_tools) if mcp_tools else None
        if tools_json_path:
            cmd.extend(["--tools-json", tools_json_path])

        print(f"🔷 Copilot Extension: query='{query[:80]}', model={model}"
              f"{f', +{len(mcp_tools)} MCP tools' if mcp_tools else ''}", flush=True)
        start = time.time()

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
                cwd=str(WORKSPACE_ROOT),
                env={**os.environ},  # inherit env (for proxy, tokens)
            )
        except subprocess.TimeoutExpired:
            return {
                "success": False,
                "mode": "copilot_extension",
                "reasoning": ["❌ Node.js orchestration timed out (600s)"],
                "tools_used": [],
                "tool_results": [],
                "final_answer": "Orchestration timed out after 600 seconds.",
                "model": model,
                "iterations": 0,
                "auth_method": "unknown",
            }
        except FileNotFoundError:
            return {
                "success": False,
                "mode": "copilot_extension",
                "reasoning": ["❌ Node.js not found"],
                "tools_used": [],
                "tool_results": [],
                "final_answer": "Node.js not found. Install from https://nodejs.org/",
                "model": model,
                "iterations": 0,
                "auth_method": "none",
            }
        finally:
            # Clean up temp file
            if tools_json_path:
                try:
                    os.unlink(tools_json_path)
                except OSError:
                    pass

        elapsed = round(time.time() - start, 1)

        # Parse JSON from output (between __JSON_START__ and __JSON_END__)
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""

        json_match = re.search(
            r"__JSON_START__\s*\n(.*?)\n\s*__JSON_END__",
            stdout,
            re.DOTALL,
        )

        if json_match:
            try:
                result = json.loads(json_match.group(1))
                # Override mode to identify this orchestrator
                result["mode"] = "copilot_extension"
                result["elapsed"] = elapsed
                return result
            except json.JSONDecodeError as e:
                pass  # fall through to error case

        # Fallback if JSON parsing failed
        return {
            "success": proc.returncode == 0,
            "mode": "copilot_extension",
            "reasoning": [
                f"🔷 Copilot Extension completed in {elapsed}s",
                f"   Exit code: {proc.returncode}",
            ],
            "tools_used": [],
            "tool_results": [],
            "final_answer": stdout[:2000] if stdout else stderr[:2000],
            "model": model,
            "iterations": 0,
            "auth_method": "unknown",
            "elapsed": elapsed,
        }

    # ── Extension Server Management ───────────────────────────────────────

    def start_server(self, port: int = 8080) -> bool:
        """
        Start the Copilot Extension HTTP server in the background.

        This creates an endpoint that can be registered with GitHub
        as a Copilot Extension agent.

        Args:
            port: Port to listen on (default: 8080).

        Returns:
            True if server started successfully.
        """
        if self._server_proc and self._server_proc.poll() is None:
            print(f"⚠️ Extension server already running (PID {self._server_proc.pid})")
            return True

        cmd = ["node", str(ORCHESTRATOR_SCRIPT), "--serve", "--port", str(port)]

        try:
            self._server_proc = subprocess.Popen(
                cmd,
                cwd=str(WORKSPACE_ROOT),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env={**os.environ},
            )
            # Give it a moment to start
            time.sleep(2)

            if self._server_proc.poll() is not None:
                stderr = self._server_proc.stderr.read().decode()
                raise RuntimeError(f"Server exited immediately: {stderr[:500]}")

            print(f"✅ Copilot Extension server started on port {port} (PID {self._server_proc.pid})")
            return True

        except FileNotFoundError:
            raise RuntimeError("Node.js not found")
        except Exception as e:
            raise RuntimeError(f"Failed to start extension server: {e}")

    def stop_server(self):
        """Stop the Copilot Extension HTTP server."""
        if self._server_proc and self._server_proc.poll() is None:
            pid = self._server_proc.pid
            self._server_proc.terminate()
            try:
                self._server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._server_proc.kill()
            print(f"🛑 Extension server stopped (PID {pid})")
            self._server_proc = None
        else:
            print("ℹ️ No server running")

    def is_server_running(self) -> bool:
        """Check if the Extension server is running."""
        return self._server_proc is not None and self._server_proc.poll() is None

    def server_pid(self) -> Optional[int]:
        """Get the Extension server PID, or None."""
        if self.is_server_running():
            return self._server_proc.pid
        return None

    # ── List Skills ───────────────────────────────────────────────────────

    def list_skills(self) -> str:
        """List registered skills via the Node.js CLI."""
        try:
            result = subprocess.run(
                ["node", str(ORCHESTRATOR_SCRIPT), "--list-tools"],
                capture_output=True,
                text=True,
                timeout=15,
                cwd=str(WORKSPACE_ROOT),
            )
            return result.stdout or result.stderr
        except Exception as e:
            return f"Error listing skills: {e}"

    # ── Run and Print (CLI convenience) ───────────────────────────────────

    def run_and_print(self, query: str, model: str = None, verbose: bool = True):
        """Run orchestration and print formatted results."""
        result = self.orchestrate(query, model)

        print(f"\n{'='*60}")
        print("🔷 Copilot Extension Orchestrator Result")
        print(f"{'='*60}")
        print(f"  Success: {result.get('success')}")
        print(f"  Auth:    {result.get('auth_method', 'unknown')}")
        print(f"  Model:   {result.get('model', 'unknown')}")
        print(f"  Iters:   {result.get('iterations', 0)}")
        print(f"  Tools:   {', '.join(result.get('tools_used', [])) or 'none'}")
        print(f"  Elapsed: {result.get('elapsed', '?')}s")

        if verbose:
            print(f"\n📋 Reasoning:")
            for step in result.get("reasoning", []):
                print(f"  {step}")

        if result.get("final_answer"):
            print(f"\n💬 Final Answer:")
            answer = result["final_answer"]
            print(f"  {answer[:1000]}{'...' if len(answer) > 1000 else ''}")


# ============================================================================
# 🧠 Agentic Reasoning Orchestrator
# ============================================================================


class AgenticReasoningOrchestrator:
    """
    Python wrapper for the multi-phase agentic reasoning orchestrator.

    Uses @copilot-extensions/preview-sdk prompt() for explainable
    reasoning through 5 phases: UNDERSTAND → PLAN → EXECUTE → REFLECT → SYNTHESIZE.

    The SDK handles reasoning phases; direct API calls handle tool execution
    (due to a camelCase bug in the SDK's tools support).

    Usage:
        orch = AgenticReasoningOrchestrator()
        result = orch.orchestrate("Analyze the image at Data/Robot.jpg")
        for phase in result.get("phases", []):
            print(f"{phase['phase']}: {phase['duration_ms']}ms")
        print(result["final_answer"])
    """

    AVAILABLE_MODELS = ["gpt-4o-mini", "gpt-4o", "o3-mini"]
    DEFAULT_MODEL = "gpt-4o-mini"

    def __init__(self, auto_install: bool = True):
        self._server_proc: Optional[subprocess.Popen] = None
        self._verify_prereqs(auto_install)

    def _verify_prereqs(self, auto_install: bool):
        """Verify Node.js and the agentic orchestrator script."""
        node = shutil.which("node")
        if not node:
            raise RuntimeError(
                "Node.js not found. Install from https://nodejs.org/ "
                "or via: winget install OpenJS.NodeJS"
            )
        if not AGENTIC_SCRIPT.exists():
            raise RuntimeError(
                f"Agentic orchestrator not found: {AGENTIC_SCRIPT}\n"
                f"Expected at: copilot_sdk_orchestrator/agentic_orchestrator.mjs"
            )
        if not NODE_MODULES.exists() or not (NODE_MODULES / "@copilot-extensions").exists():
            if auto_install:
                print("📦 Installing Copilot Extension SDK dependencies...")
                try:
                    subprocess.run(
                        ["npm", "install", "--no-audit", "--no-fund"],
                        cwd=str(EXTENSION_DIR),
                        capture_output=True, text=True, timeout=120,
                    )
                    print("✅ Dependencies installed")
                except Exception as e:
                    raise RuntimeError(f"npm install failed: {e}")
            else:
                raise RuntimeError(
                    "Node modules not installed. Run:\n"
                    "  cd copilot_sdk_orchestrator && npm install"
                )

    # ── Orchestrate via CLI ───────────────────────────────────────────

    def orchestrate(self, query: str, model: str = None, mcp_tools: List[Dict] = None) -> Dict[str, Any]:
        """
        Run multi-phase agentic reasoning via the Node.js orchestrator.

        Calls `node agentic_orchestrator.mjs --query "..." --model "..." --explain`
        and parses the structured JSON output.

        Args:
            query: Natural language query to orchestrate.
            model: GitHub Models API model (default: gpt-4o-mini).
            mcp_tools: Optional list of MCP tool dicts [{name, description, inputSchema}]
                       to pass via --tools-json for dynamic tool discovery.

        Returns:
            Dict with: success, mode, phases (list of phase dicts),
            tools_used, tool_results, final_answer, model, elapsed.
            Each phase dict: {phase, timestamp, duration_ms, input_summary, output}
        """
        model = model or self.DEFAULT_MODEL
        if model not in self.AVAILABLE_MODELS:
            stripped = model.replace("openai/", "")
            model = stripped if stripped in self.AVAILABLE_MODELS else self.DEFAULT_MODEL

        cmd = [
            "node", str(AGENTIC_SCRIPT),
            "--query", query,
            "--model", model,
            "--explain",
        ]

        # Pass MCP tools as temp JSON file
        tools_json_path = _write_mcp_tools_json(mcp_tools) if mcp_tools else None
        if tools_json_path:
            cmd.extend(["--tools-json", tools_json_path])

        print(f"🧠 Agentic Reasoning: query='{query[:80]}', model={model}"
              f"{f', +{len(mcp_tools)} MCP tools' if mcp_tools else ''}", flush=True)
        start = time.time()

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=600,
                cwd=str(WORKSPACE_ROOT),
                env={**os.environ},
            )
        except subprocess.TimeoutExpired:
            return self._error_result("Orchestration timed out (600s)", model, time.time() - start)
        except FileNotFoundError:
            return self._error_result("Node.js not found", model, time.time() - start)
        finally:
            if tools_json_path:
                try:
                    os.unlink(tools_json_path)
                except OSError:
                    pass

        elapsed = round(time.time() - start, 1)
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""

        # Parse JSON from __JSON_START__ / __JSON_END__ delimiters
        json_match = re.search(
            r"__JSON_START__\s*\n(.*?)\n\s*__JSON_END__",
            stdout, re.DOTALL,
        )

        if json_match:
            try:
                result = json.loads(json_match.group(1))
                result["mode"] = "copilot_sdk_agentic"
                result["elapsed"] = elapsed
                return result
            except json.JSONDecodeError:
                pass

        # Fallback
        return {
            "success": proc.returncode == 0,
            "mode": "copilot_sdk_agentic",
            "phases": [],
            "reasoning": [f"🧠 Agentic Reasoning completed in {elapsed}s (exit {proc.returncode})"],
            "tools_used": [],
            "tool_results": [],
            "final_answer": stdout[:2000] if stdout else stderr[:2000],
            "model": model,
            "elapsed": elapsed,
        }

    def _error_result(self, msg: str, model: str, elapsed: float) -> Dict[str, Any]:
        return {
            "success": False,
            "mode": "copilot_sdk_agentic",
            "phases": [],
            "reasoning": [f"❌ {msg}"],
            "tools_used": [],
            "tool_results": [],
            "final_answer": msg,
            "model": model,
            "elapsed": round(elapsed, 1),
        }

    # ── Extension Server ──────────────────────────────────────────────

    def start_server(self, port: int = 8081) -> bool:
        """Start the agentic reasoning Extension server."""
        if self._server_proc and self._server_proc.poll() is None:
            print(f"⚠️ Server already running (PID {self._server_proc.pid})")
            return True

        cmd = ["node", str(AGENTIC_SCRIPT), "--serve", "--port", str(port)]
        try:
            self._server_proc = subprocess.Popen(
                cmd, cwd=str(WORKSPACE_ROOT),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env={**os.environ},
            )
            time.sleep(2)
            if self._server_proc.poll() is not None:
                stderr = self._server_proc.stderr.read().decode()
                raise RuntimeError(f"Server exited: {stderr[:500]}")
            print(f"✅ Agentic server started on port {port} (PID {self._server_proc.pid})")
            return True
        except Exception as e:
            raise RuntimeError(f"Failed to start server: {e}")

    def stop_server(self):
        if self._server_proc and self._server_proc.poll() is None:
            pid = self._server_proc.pid
            self._server_proc.terminate()
            try:
                self._server_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self._server_proc.kill()
            print(f"🛑 Agentic server stopped (PID {pid})")
            self._server_proc = None

    def is_server_running(self) -> bool:
        return self._server_proc is not None and self._server_proc.poll() is None

    # ── Run and Print ─────────────────────────────────────────────────

    def run_and_print(self, query: str, model: str = None, verbose: bool = True, full: bool = False):
        """Run orchestration and print formatted results with phase details."""
        result = self.orchestrate(query, model)

        print(f"\n{'='*60}")
        print("🧠 Agentic Reasoning Orchestrator Result")
        print(f"{'='*60}")
        print(f"  Success: {result.get('success')}")
        print(f"  Model:   {result.get('model', 'unknown')}")
        print(f"  Tools:   {', '.join(result.get('tools_used', [])) or 'none'}")
        print(f"  Elapsed: {result.get('elapsed', '?')}s")

        # Phase breakdown
        phases = result.get("phases", [])
        if phases and verbose:
            print(f"\n🧠 Reasoning Phases ({len(phases)} total):")
            phase_icons = {
                "UNDERSTAND": "🔍", "PLAN": "📋",
                "EXECUTE": "⚡", "REFLECT": "🪞", "SYNTHESIZE": "🔬",
            }
            for p in phases:
                name = p.get("phase", "")
                icon = next(
                    (v for k, v in phase_icons.items() if name.startswith(k)),
                    "▸"
                )
                print(f"\n  {icon} {name} ({p.get('duration_ms', '?')}ms)")
                out = p.get("output", {})
                if isinstance(out, dict):
                    # UNDERSTAND phase
                    if out.get("intent"):
                        print(f"      Intent: {out['intent']}")
                    if out.get("capabilities_needed"):
                        caps = out["capabilities_needed"]
                        if isinstance(caps, list):
                            print(f"      Capabilities: {', '.join(caps)}")
                    if out.get("complexity"):
                        print(f"      Complexity: {out['complexity']}")
                    if out.get("confidence") is not None:
                        print(f"      Confidence: {int(out['confidence'] * 100)}%")
                    if out.get("requires_tools") is not None:
                        print(f"      Requires tools: {out['requires_tools']}")
                    if out.get("entities"):
                        for ek, ev in out["entities"].items():
                            print(f"      Entity: {ek} = {ev}")
                    # PLAN phase
                    if out.get("plan_summary"):
                        print(f"      Plan: {out['plan_summary']}")
                    if out.get("steps"):
                        for s in out["steps"]:
                            step_num = s.get("step", "?")
                            action = s.get("action", "?")
                            rationale = s.get("rationale", "")
                            expected = s.get("expected_outcome", "")
                            print(f"        {step_num}. {action} — {rationale}")
                            if expected:
                                print(f"           Expected: {expected}")
                    if out.get("fallback"):
                        print(f"      Fallback: {out['fallback']}")
                    if out.get("estimated_complexity"):
                        print(f"      Est. complexity: {out['estimated_complexity']}")
                    # EXECUTE phase
                    if out.get("success") is not None:
                        print(f"      Success: {out['success']}")
                    if out.get("elapsed"):
                        print(f"      Elapsed: {out['elapsed']}s")
                    if out.get("output_preview"):
                        print(f"      Output: {out['output_preview']}")
                    if out.get("content"):
                        print(f"      Content: {str(out['content'])[:500]}")
                    if out.get("error"):
                        print(f"      Error: {out['error']}")
                    # REFLECT phase
                    if out.get("result_quality"):
                        print(f"      Quality: {out['result_quality']}")
                    if out.get("result_summary"):
                        print(f"      Summary: {out['result_summary']}")
                    if out.get("key_findings"):
                        for f in out["key_findings"]:
                            print(f"        • {f}")
                    if out.get("goals_met") is not None:
                        print(f"      Goals met: {out['goals_met']}")
                    if out.get("next_action"):
                        print(f"      Next action: {out['next_action']}")
                    if out.get("reasoning"):
                        print(f"      Reasoning: {out['reasoning']}")
                    # SYNTHESIZE phase
                    if out.get("answer_length"):
                        print(f"      Answer length: {out['answer_length']} chars")
                    if out.get("reason"):
                        print(f"      Reason: {out['reason']}")

        if result.get("final_answer"):
            print(f"\n💬 Final Answer:")
            answer = result["final_answer"]
            if full:
                print(f"  {answer}")
            else:
                print(f"  {answer[:1000]}{'...' if len(answer) > 1000 else ''}")


# ============================================================================
# CLI Entry Point
# ============================================================================

def main():
    """CLI for the Copilot Extension and Agentic Reasoning Orchestrators."""
    import argparse

    parser = argparse.ArgumentParser(
        description="🔷 Copilot Extension / 🧠 Agentic Reasoning Orchestrator"
    )
    parser.add_argument(
        "--query", "-q", type=str,
        help="Natural language query to orchestrate",
    )
    parser.add_argument(
        "--model", "-m", type=str, default="gpt-4o-mini",
        help="GitHub Models API model (default: gpt-4o-mini)",
    )
    parser.add_argument(
        "--agentic", action="store_true",
        help="Use the multi-phase agentic reasoning orchestrator",
    )
    parser.add_argument(
        "--serve", action="store_true",
        help="Start the Copilot Extension HTTP server",
    )
    parser.add_argument(
        "--port", type=int, default=8080,
        help="Extension server port (default: 8080, agentic: 8081)",
    )
    parser.add_argument(
        "--list-tools", action="store_true",
        help="List registered skills",
    )
    parser.add_argument(
        "--verbose", "-v", action="store_true", default=True,
        help="Verbose output",
    )
    parser.add_argument(
        "--full", "-f", action="store_true",
        help="Show full untruncated answer (default: truncate to 1000 chars)",
    )
    args = parser.parse_args()

    if args.agentic:
        orch = AgenticReasoningOrchestrator()
        if args.serve:
            port = args.port if args.port != 8080 else 8081
            print(f"Starting Agentic Reasoning server on port {port}...")
            orch.start_server(port)
            try:
                print("Press Ctrl+C to stop.")
                while orch.is_server_running():
                    time.sleep(1)
            except KeyboardInterrupt:
                orch.stop_server()
            return
        if not args.query:
            parser.print_help()
            return
        orch.run_and_print(args.query, args.model, args.verbose, args.full)
    else:
        orch = CopilotExtensionOrchestrator()
        if args.list_tools:
            print(orch.list_skills())
            return
        if args.serve:
            print(f"Starting Copilot Extension server on port {args.port}...")
            orch.start_server(args.port)
            try:
                print("Press Ctrl+C to stop.")
                while orch.is_server_running():
                    time.sleep(1)
            except KeyboardInterrupt:
                orch.stop_server()
            return
        if not args.query:
            parser.print_help()
            return
        orch.run_and_print(args.query, args.model, args.verbose)


if __name__ == "__main__":
    main()
