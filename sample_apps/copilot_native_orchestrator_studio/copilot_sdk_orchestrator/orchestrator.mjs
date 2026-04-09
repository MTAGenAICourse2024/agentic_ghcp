#!/usr/bin/env node
/**
 * 🔷 Copilot Extension Orchestrator
 * ==================================
 *
 * Packages the Multimodal AI Agent as a real GitHub Copilot Extension
 * using @copilot-extensions/preview-sdk for the Extension protocol,
 * and the GitHub Models API for LLM reasoning + function-calling.
 *
 * Two modes:
 *   --serve [--port 8080]     Start as HTTP server (Copilot Extension endpoint)
 *   --query "..."             CLI mode for local testing / showcase app
 *   --list-tools              List registered tools
 *
 * Architecture:
 *   ┌─────────────────────────────────────────────────────────┐
 *   │  GitHub Copilot Chat  (@multimodal-agent)               │
 *   │       ↓ POST (SSE)                                      │
 *   │  ┌──────────────────────────────────────────────────┐   │
 *   │  │  Extension Server (this file)                    │   │
 *   │  │  ├─ SDK: verify request, format SSE response     │   │
 *   │  │  ├─ GitHub Models API: LLM + function-calling    │   │
 *   │  │  └─ Local skills: Python subprocess execution    │   │
 *   │  └──────────────────────────────────────────────────┘   │
 *   └─────────────────────────────────────────────────────────┘
 *
 * Prerequisites:
 *   - `gh` CLI installed and authenticated
 *   - `npm install` in this directory
 *   - Python .venv with multimodal dependencies (for skill execution)
 *
 * Author: Multimodal AI Platform
 * Date:   February 2026
 */

import http from "node:http";
import { execSync, spawnSync } from "node:child_process";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { existsSync, readFileSync } from "node:fs";
import { parseArgs } from "node:util";

import dotenv from "dotenv";

// SDK imports — Extension protocol (verification + SSE response formatting)
import {
  createAckEvent,
  createTextEvent,
  createDoneEvent,
  createErrorsEvent,
  verifyRequestByKeyId,
  parseRequestBody,
  getUserMessage,
} from "@copilot-extensions/preview-sdk";

// Proxy-aware HTTP client
import fetch from "node-fetch";
import { HttpsProxyAgent } from "https-proxy-agent";

// ============================================================================
// Constants & Config
// ============================================================================

const __dirname = dirname(fileURLToPath(import.meta.url));
const WORKSPACE_ROOT = resolve(__dirname, "..");
const PYTHON_EXE = resolve(WORKSPACE_ROOT, ".venv", "Scripts", "python");

// Load .env from workspace root
dotenv.config({ path: resolve(WORKSPACE_ROOT, ".env") });

// Corporate proxy (Intel)
const PROXY_URL =
  process.env.HTTPS_PROXY ||
  process.env.https_proxy ||
  process.env.HTTP_PROXY ||
  process.env.http_proxy ||
  null;

// Disable TLS verification when behind corporate proxy
if (PROXY_URL) {
  process.env.NODE_TLS_REJECT_UNAUTHORIZED = "0";
}

const GITHUB_MODELS_API =
  "https://models.inference.ai.azure.com/chat/completions";
const DEFAULT_MODEL = "gpt-4o-mini";
const AVAILABLE_MODELS = ["gpt-4o-mini", "gpt-4o", "o3-mini"];
const MAX_ITERATIONS = 6;
const API_TIMEOUT_MS = 90_000;

// ============================================================================
// 🔧 Skill Definitions (mirrors Python orchestrator exactly)
// ============================================================================

const SKILLS = [
  {
    name: "analyze_image",
    description:
      "Analyze an image using Phi-3.5-Vision VLM on OpenVINO. " +
      "Returns detailed visual analysis with descriptions, objects, " +
      "colors, composition, and more.",
    script: "run_agentic_multimodal_pipeline.py",
    parameters: {
      type: "object",
      properties: {
        image: {
          type: "string",
          description: "Path to the image file to analyze",
        },
        workflow: {
          type: "string",
          enum: ["comprehensive", "quick", "educational"],
          description: "Analysis depth (default: comprehensive)",
        },
        device: {
          type: "string",
          enum: ["GPU", "CPU"],
          description: "Inference device (default: GPU)",
        },
      },
      required: ["image"],
    },
  },
  {
    name: "generate_image",
    description:
      "Generate an image from a text prompt using Stable Diffusion " +
      "(dreamlike-anime) on OpenVINO. Returns path to generated PNG.",
    script: "run_agentic_multimodal_pipeline.py",
    parameters: {
      type: "object",
      properties: {
        prompt: {
          type: "string",
          description: "Text description of the image to generate",
        },
        steps: {
          type: "integer",
          description: "Inference steps (10-50, default: 20)",
        },
        guidance: {
          type: "number",
          description: "Guidance scale (1-20, default: 7.5)",
        },
        sd_device: {
          type: "string",
          enum: ["CPU", "GPU"],
          description: "Stable Diffusion device (default: CPU)",
        },
      },
      required: ["prompt"],
    },
    argBuilder: (a) => [
      "--prompt", a.prompt,
      "--steps", String(a.steps ?? 20),
      "--guidance", String(a.guidance ?? 7.5),
      "--sd-device", a.sd_device ?? "CPU",
    ],
  },
  {
    name: "transcribe_audio",
    description:
      "Transcribe audio or video files to SRT, text, or JSON using " +
      "OpenVINO Whisper. Supports CPU, GPU, and NPU devices.",
    script: ".claude/skills/Audio-Transcription/audio_transcriber.py",
    parameters: {
      type: "object",
      properties: {
        input: {
          type: "string",
          description: "Path to audio or video file",
        },
        format: {
          type: "string",
          enum: ["srt", "text", "json"],
          description: "Output format (default: srt)",
        },
        model: {
          type: "string",
          description: "Whisper model (default: whisper-base)",
        },
        device: {
          type: "string",
          enum: ["CPU", "GPU", "NPU"],
          description: "Inference device (default: CPU)",
        },
      },
      required: ["input"],
    },
  },
  {
    name: "video_to_pdf",
    description:
      "Convert a video to a PDF report with parallel audio " +
      "transcription and visual analysis, SRT fusion, and timeline PDF.",
    script: "video_to_pdf_cli.py",
    parameters: {
      type: "object",
      properties: {
        input: {
          type: "string",
          description: "Path to input video file",
        },
        output: {
          type: "string",
          description: "Output directory (default: output_pdf)",
        },
      },
      required: ["input"],
    },
  },
  {
    name: "full_pipeline",
    description:
      "Run the full cross-modal pipeline: analyze image with VLM → " +
      "generate inspired image with SD → VLM evaluates → refine → " +
      "retry loop. Produces a JSON report.",
    script: "run_agentic_multimodal_pipeline.py",
    parameters: {
      type: "object",
      properties: {
        image: {
          type: "string",
          description: "Source image for the pipeline",
        },
        max_retries: {
          type: "integer",
          description: "Cross-modal retry attempts (0-5, default: 2)",
        },
        steps: {
          type: "integer",
          description: "SD inference steps (default: 20)",
        },
        guidance: {
          type: "number",
          description: "Guidance scale (default: 7.5)",
        },
      },
      required: ["image"],
    },
    argBuilder: (a) => [
      "--image", a.image,
      "--generate",
      "--max-retries", String(a.max_retries ?? 2),
      "--steps", String(a.steps ?? 20),
      "--guidance", String(a.guidance ?? 7.5),
      "--report",
    ],
  },
  {
    name: "batch_process",
    description:
      "Process an entire directory of media files through a chosen " +
      "pipeline (video-to-pdf, analyze, generate, transcribe).",
    script: ".claude/skills/MultiModal-Pipeline/batch_runner.py",
    parameters: {
      type: "object",
      properties: {
        input_dir: {
          type: "string",
          description: "Directory containing media files",
        },
        output_dir: {
          type: "string",
          description: "Output directory (default: batch_output)",
        },
        pipeline: {
          type: "string",
          enum: ["video-to-pdf", "analyze", "generate", "transcribe"],
          description: "Which pipeline to run",
        },
        parallel: {
          type: "integer",
          description: "Parallel workers (1-4, default: 1)",
        },
      },
      required: ["input_dir"],
    },
  },
];

// Convert skills to OpenAI function-calling tool definitions
const TOOL_DEFINITIONS = SKILLS.map((s) => ({
  type: "function",
  function: {
    name: s.name,
    description: s.description,
    parameters: s.parameters,
  },
}));

const SKILL_MAP = Object.fromEntries(SKILLS.map((s) => [s.name, s]));

// ============================================================================
// MCP Tool Loading (dynamic, from --tools-json)
// ============================================================================

const MCP_BRIDGE_SCRIPT = resolve(WORKSPACE_ROOT, "mcp_bridge.py");

/**
 * Load MCP-discovered tools from a JSON file and merge into SKILLS.
 * Each entry: { name, description, inputSchema }.
 * Tools whose names already exist in SKILL_MAP are skipped (local override).
 */
function loadMcpTools(jsonPath) {
  if (!existsSync(jsonPath)) {
    console.warn(`⚠️ MCP tools file not found: ${jsonPath}`);
    return;
  }
  const data = JSON.parse(readFileSync(jsonPath, "utf-8"));
  let added = 0;
  for (const tool of data) {
    if (SKILL_MAP[tool.name]) continue; // local skill takes precedence
    const skill = {
      name: tool.name,
      description: tool.description || "",
      script: "__MCP__", // sentinel — executeSkill routes through mcp_bridge
      parameters: tool.inputSchema || { type: "object", properties: {}, required: [] },
    };
    SKILLS.push(skill);
    SKILL_MAP[skill.name] = skill;
    TOOL_DEFINITIONS.push({
      type: "function",
      function: { name: skill.name, description: skill.description, parameters: skill.parameters },
    });
    added++;
  }
  if (added) console.log(`🔌 Loaded ${added} MCP tools (${SKILLS.length} total)`);
}

// ============================================================================
// Helper: gh auth token
// ============================================================================

function getGhToken() {
  // 1. Try gh auth token (preferred)
  try {
    const result = execSync("gh auth token", {
      encoding: "utf-8",
      timeout: 10_000,
      stdio: ["pipe", "pipe", "pipe"],
    }).trim();
    if (result) return result;
  } catch {
    // gh not available or not authenticated
  }

  // 2. Fallback to env var
  const token = process.env.GITHUB_TOKEN;
  if (token) return token;

  throw new Error(
    "GitHub authentication required.\n" +
      "Run: gh auth login\n" +
      "Or set GITHUB_TOKEN in your .env file."
  );
}

// ============================================================================
// Helper: Proxy-aware fetch
// ============================================================================

function createProxyFetch() {
  if (!PROXY_URL) return fetch;

  const agent = new HttpsProxyAgent(PROXY_URL);
  return (url, opts = {}) => fetch(url, { ...opts, agent });
}

const proxyFetch = createProxyFetch();

// ============================================================================
// Helper: Call GitHub Models API (direct, with proxy support)
// ============================================================================

async function callModelsApi(messages, tools, model, token) {
  const payload = {
    model,
    messages,
    temperature: 0.1,
    max_tokens: 2000,
  };

  if (tools && tools.length > 0) {
    payload.tools = tools;
    payload.tool_choice = "auto";
  }

  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), API_TIMEOUT_MS);

  try {
    const resp = await proxyFetch(GITHUB_MODELS_API, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });

    if (!resp.ok) {
      const text = await resp.text();
      throw new Error(`GitHub Models API ${resp.status}: ${text.slice(0, 500)}`);
    }

    const data = await resp.json();
    const choice = data.choices[0].message;
    return {
      content: choice.content ?? null,
      tool_calls: choice.tool_calls ?? null,
      model: data.model ?? model,
    };
  } finally {
    clearTimeout(timeout);
  }
}

// ============================================================================
// Helper: Execute local Python skill via subprocess
// ============================================================================

function executeSkill(skillName, args) {
  const skill = SKILL_MAP[skillName];
  if (!skill) {
    return { success: false, error: `Unknown skill: ${skillName}`, output: "", elapsed: 0 };
  }

  // ── MCP Bridge execution (for MCP-discovered tools) ──
  if (skill.script === "__MCP__") {
    const argsJson = JSON.stringify(args);
    console.log(`  🔌 MCP call: ${skillName}`);
    const start = Date.now();
    try {
      const r = spawnSync(PYTHON_EXE, [
        MCP_BRIDGE_SCRIPT, "--tool", skillName, "--args", argsJson,
      ], {
        cwd: WORKSPACE_ROOT, encoding: "utf-8", timeout: 600_000,
        stdio: ["pipe", "pipe", "pipe"],
      });
      const elapsed = ((Date.now() - start) / 1000).toFixed(1);
      let output = (r.stdout ?? "").trim();
      // Try to parse JSON result from bridge
      try {
        const parsed = JSON.parse(output);
        return {
          success: parsed.success !== false,
          output: parsed.output || parsed.answer || JSON.stringify(parsed, null, 2),
          error: parsed.error || (r.stderr || "").slice(0, 2000),
          elapsed: parseFloat(elapsed),
          returncode: r.status,
        };
      } catch {
        return {
          success: r.status === 0,
          output: output.slice(0, 4000),
          error: (r.stderr ?? "").slice(0, 2000),
          elapsed: parseFloat(elapsed),
          returncode: r.status,
        };
      }
    } catch (e) {
      return { success: false, error: e.message, output: "", elapsed: ((Date.now()-start)/1000).toFixed(1) };
    }
  }

  // ── Local script execution (hardcoded skills) ──
  const scriptPath = resolve(WORKSPACE_ROOT, skill.script);
  if (!existsSync(scriptPath)) {
    return { success: false, error: `Script not found: ${skill.script}`, output: "", elapsed: 0 };
  }

  // Build CLI args
  let cliArgs;
  if (skill.argBuilder) {
    cliArgs = skill.argBuilder(args);
  } else {
    cliArgs = [];
    for (const [k, v] of Object.entries(args)) {
      const flag = `--${k.replace(/_/g, "-")}`;
      if (typeof v === "boolean") {
        if (v) cliArgs.push(flag);
      } else {
        cliArgs.push(flag, String(v));
      }
    }
  }

  const cmd = [PYTHON_EXE, scriptPath, ...cliArgs];
  console.log(`  ▶ Executing: ${cmd.slice(0, 5).join(" ")}...`);
  const start = Date.now();

  try {
    const result = spawnSync(cmd[0], cmd.slice(1), {
      cwd: WORKSPACE_ROOT,
      encoding: "utf-8",
      timeout: 600_000,
      stdio: ["pipe", "pipe", "pipe"],
    });

    const elapsed = ((Date.now() - start) / 1000).toFixed(1);
    return {
      success: result.status === 0,
      output: (result.stdout ?? "").slice(0, 4000),
      error: (result.stderr ?? "").slice(0, 2000),
      elapsed: parseFloat(elapsed),
      returncode: result.status,
    };
  } catch (e) {
    const elapsed = ((Date.now() - start) / 1000).toFixed(1);
    return { success: false, error: e.message, output: "", elapsed: parseFloat(elapsed) };
  }
}

// ============================================================================
// System Prompt
// ============================================================================

const SYSTEM_PROMPT = `You are a multimodal AI assistant running on an Intel workstation \
with OpenVINO acceleration. You have access to local tools for:
- Image analysis (Phi-3.5-Vision VLM)
- Image generation (Stable Diffusion)
- Audio transcription (Whisper)
- Video-to-PDF conversion
- Full cross-modal pipelines
- Batch processing

Select the most appropriate tool for the user's request. \
For multi-step tasks, call tools in sequence. \
After receiving tool results, synthesize a clear answer.

IMPORTANT: Always prefer calling a tool over answering from \
general knowledge when the request involves local files or \
media processing.`;

// ============================================================================
// 🔷 Core: Agentic Orchestration Loop
// ============================================================================

async function orchestrate(userQuery, model = DEFAULT_MODEL) {
  if (!AVAILABLE_MODELS.includes(model)) {
    const stripped = model.replace("openai/", "");
    model = AVAILABLE_MODELS.includes(stripped) ? stripped : DEFAULT_MODEL;
  }

  // Authenticate
  let token, authMethod;
  try {
    token = getGhToken();
    authMethod = process.env.GITHUB_TOKEN ? "GITHUB_TOKEN" : "gh auth token";
  } catch (e) {
    return {
      success: false,
      reasoning: [`❌ Authentication failed: ${e.message}`],
      tools_used: [],
      tool_results: [],
      final_answer: e.message,
      model,
      iterations: 0,
      auth_method: "none",
    };
  }

  const reasoning = [
    "🔷 Copilot Extension Orchestrator started",
    `   Auth: ${authMethod}`,
    `   Model: ${model}`,
    `   Skills: ${SKILLS.length} registered`,
    `   SDK: @copilot-extensions/preview-sdk`,
  ];
  const toolsUsed = [];
  const toolResults = [];
  let finalAnswer = "";
  let actualModel = model;

  const messages = [
    { role: "system", content: SYSTEM_PROMPT },
    { role: "user", content: userQuery },
  ];

  console.log(
    `🔷 Copilot Extension Orchestrator: query='${userQuery}', model=${model}`
  );

  let iteration = 0;
  for (; iteration < MAX_ITERATIONS; iteration++) {
    reasoning.push(`🔄 Iteration ${iteration + 1}/${MAX_ITERATIONS}`);

    // Call GitHub Models API
    let response;
    try {
      response = await callModelsApi(messages, TOOL_DEFINITIONS, model, token);
    } catch (e) {
      reasoning.push(`❌ API call failed: ${e.message}`);
      finalAnswer = `GitHub Models API error: ${e.message}`;
      break;
    }

    actualModel = response.model ?? model;

    if (response.tool_calls && response.tool_calls.length > 0) {
      // Model wants to call tools — native OpenAI function-calling
      const assistantMsg = {
        role: "assistant",
        content: null,
        tool_calls: response.tool_calls,
      };
      messages.push(assistantMsg);

      for (const tc of response.tool_calls) {
        const fnName = tc.function.name;
        const tcId = tc.id ?? `call_${iteration}_${fnName}`;
        let fnArgs;
        try {
          fnArgs = JSON.parse(tc.function.arguments);
        } catch {
          fnArgs = {};
        }

        reasoning.push(
          `🔧 Tool call: ${fnName}(${JSON.stringify(fnArgs).slice(0, 200)})`
        );
        toolsUsed.push(fnName);

        // Execute locally
        const result = executeSkill(fnName, fnArgs);
        toolResults.push({
          tool: fnName,
          args: fnArgs,
          result,
          timestamp: new Date().toISOString(),
        });

        const status = result.success ? "✅" : "❌";
        reasoning.push(`  ${status} ${fnName} completed in ${result.elapsed}s`);

        // Feed result back as tool message
        messages.push({
          role: "tool",
          content: JSON.stringify({
            success: result.success,
            output: result.output.slice(0, 3000),
            error: result.error ? result.error.slice(0, 500) : null,
          }),
          tool_call_id: tcId,
        });
      }
    } else {
      // Model returned text — final answer
      finalAnswer = response.content ?? "";
      reasoning.push("🎯 Model synthesized final response");
      break;
    }
  }

  if (iteration >= MAX_ITERATIONS) {
    reasoning.push("⚠️ Max iterations reached");
    if (toolResults.length > 0) {
      const last = toolResults[toolResults.length - 1].result;
      finalAnswer = last.output || JSON.stringify(last, null, 2);
    }
  }

  return {
    success: Boolean(finalAnswer) || toolResults.some((tr) => tr.result.success),
    mode: "copilot_extension",
    reasoning,
    tools_used: toolsUsed,
    tool_results: toolResults,
    final_answer: finalAnswer,
    model: actualModel,
    iterations: Math.min(iteration + 1, MAX_ITERATIONS),
    auth_method: authMethod,
  };
}

// ============================================================================
// 🌐 Extension Server Mode (Copilot Extension HTTP endpoint)
// ============================================================================

async function getRequestBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    req.on("data", (chunk) => chunks.push(chunk));
    req.on("end", () => resolve(Buffer.concat(chunks).toString("utf-8")));
    req.on("error", reject);
  });
}

async function handleExtensionRequest(req, res) {
  // Only accept POST
  if (req.method !== "POST") {
    res.writeHead(req.method === "GET" ? 200 : 405, {
      "Content-Type": "application/json",
    });
    res.end(
      JSON.stringify({
        name: "Multimodal AI Agent",
        description:
          "Intel OpenVINO multimodal agent — image analysis, generation, " +
          "audio transcription, video-to-PDF, and more.",
        version: "1.0.0",
        skills: SKILLS.map((s) => s.name),
      })
    );
    return;
  }

  const body = await getRequestBody(req);

  // Verify request signature (if provided — skip in local dev)
  const signature = req.headers["github-public-key-signature"];
  const keyId = req.headers["github-public-key-identifier"];

  if (signature && keyId) {
    try {
      const token = getGhToken();
      const { isValid } = await verifyRequestByKeyId(body, signature, keyId, {
        token,
      });
      if (!isValid) {
        res.writeHead(401, { "Content-Type": "application/json" });
        res.end(JSON.stringify({ error: "Request verification failed" }));
        return;
      }
    } catch (e) {
      console.warn(`⚠️ Verification skipped: ${e.message}`);
      // Continue anyway — may be local dev without internet for key fetch
    }
  }

  // Set SSE headers for Copilot Extension protocol
  res.writeHead(200, {
    "Content-Type": "text/event-stream",
    "Cache-Control": "no-cache",
    Connection: "keep-alive",
    "X-Copilot-Extension": "multimodal-ai-agent",
  });

  // ACK — tell Copilot Chat we're processing
  res.write(createAckEvent());

  // Parse user message
  let userMessage;
  try {
    const payload = parseRequestBody(body);
    userMessage = getUserMessage(payload);
  } catch (e) {
    // Fallback: try plain JSON body
    try {
      const plain = JSON.parse(body);
      userMessage =
        plain.query ||
        plain.message ||
        (plain.messages && plain.messages[plain.messages.length - 1]?.content) ||
        "";
    } catch {
      userMessage = body;
    }
  }

  if (!userMessage) {
    res.write(
      createErrorsEvent([
        {
          type: "agent",
          code: "EMPTY_MESSAGE",
          message: "No user message found in request",
          identifier: "multimodal-agent",
        },
      ])
    );
    res.write(createDoneEvent());
    res.end();
    return;
  }

  // Extract model from request (if specified)
  let model = DEFAULT_MODEL;
  try {
    const parsed = JSON.parse(body);
    if (parsed.model) model = parsed.model;
  } catch {
    // ignore
  }

  // Orchestrate
  try {
    const result = await orchestrate(userMessage, model);

    // Stream reasoning steps as markdown blockquotes
    for (const step of result.reasoning) {
      res.write(createTextEvent(`> ${step}\n\n`));
    }

    // Tool results summary
    if (result.tools_used.length > 0) {
      res.write(
        createTextEvent(
          `\n**Tools used:** ${result.tools_used.join(", ")}\n\n---\n\n`
        )
      );
    }

    // Final answer
    if (result.final_answer) {
      res.write(createTextEvent(result.final_answer));
    }
  } catch (e) {
    console.error("Orchestration error:", e);
    res.write(
      createErrorsEvent([
        {
          type: "agent",
          code: "ORCHESTRATION_ERROR",
          message: e.message,
          identifier: "multimodal-agent",
        },
      ])
    );
  }

  // Done — end the SSE stream
  res.write(createDoneEvent());
  res.end();
}

function serve(port = 8080) {
  const server = http.createServer(handleExtensionRequest);
  server.listen(port, () => {
    console.log(`
╔══════════════════════════════════════════════════════════════╗
║  🔷 Copilot Extension Server — Multimodal AI Agent         ║
╠══════════════════════════════════════════════════════════════╣
║  Endpoint:  http://localhost:${String(port).padEnd(5)}                         ║
║  Protocol:  GitHub Copilot Extensions (SSE)                 ║
║  SDK:       @copilot-extensions/preview-sdk v5              ║
║  Auth:      gh auth token → GitHub Models API               ║
║  Skills:    ${String(SKILLS.length).padEnd(2)} registered                                ║
║  Proxy:     ${(PROXY_URL || "none").slice(0, 44).padEnd(44)} ║
╠══════════════════════════════════════════════════════════════╣
║  Register at:                                               ║
║  github.com/settings/apps → Copilot Extensions              ║
║                                                              ║
║  Local test:                                                ║
║  curl -X POST http://localhost:${String(port).padEnd(5)} \\                    ║
║    -H "Content-Type: application/json" \\                    ║
║    -d '{"query":"Analyze test.png"}'                        ║
╚══════════════════════════════════════════════════════════════╝
`);
  });
  return server;
}

// ============================================================================
// 🖥️ CLI Mode (for local testing & showcase app integration)
// ============================================================================

async function cli(query, model, listTools, verbose) {
  if (listTools) {
    console.log(`\n🔧 ${SKILLS.length} registered skills:`);
    for (const s of SKILLS) {
      console.log(`  • ${s.name}: ${s.description.slice(0, 80)}`);
      const props = s.parameters.properties ?? {};
      for (const [pname, pinfo] of Object.entries(props)) {
        const req = (s.parameters.required ?? []).includes(pname);
        console.log(
          `      - ${pname} (${pinfo.type ?? "?"}${req ? " REQUIRED" : ""}): ${(pinfo.description ?? "").slice(0, 60)}`
        );
      }
    }
    return;
  }

  if (!query) {
    console.error("Usage: node orchestrator.mjs --query 'your question'");
    console.error("       node orchestrator.mjs --serve [--port 8080]");
    console.error("       node orchestrator.mjs --list-tools");
    process.exit(1);
  }

  const result = await orchestrate(query, model);

  if (verbose) {
    console.log("\n" + "=".repeat(60));
    console.log("🔷 Copilot Extension Orchestrator Result");
    console.log("=".repeat(60));
    console.log(`  Success: ${result.success}`);
    console.log(`  Auth:    ${result.auth_method}`);
    console.log(`  Model:   ${result.model}`);
    console.log(`  Iters:   ${result.iterations}`);
    console.log(`  Tools:   ${result.tools_used.join(", ") || "none"}`);

    console.log("\n📋 Reasoning:");
    for (const step of result.reasoning) {
      console.log(`  ${step}`);
    }

    if (result.final_answer) {
      console.log("\n💬 Final Answer:");
      const ans = result.final_answer;
      console.log(`  ${ans.length > 1000 ? ans.slice(0, 1000) + "..." : ans}`);
    }

    if (result.tool_results.length > 0) {
      console.log("\n📦 Tool Results:");
      for (const tr of result.tool_results) {
        const r = tr.result;
        const status = r.success ? "✅" : "❌";
        console.log(`  ${status} ${tr.tool} (${r.elapsed ?? "?"}s)`);
        if (r.output) console.log(`    Output: ${r.output.slice(0, 300)}`);
        if (r.error) console.log(`    Error: ${r.error.slice(0, 200)}`);
      }
    }
  }

  // Always output JSON (machine-readable, used by Python wrapper)
  console.log("\n__JSON_START__");
  console.log(JSON.stringify(result, null, 2));
  console.log("__JSON_END__");
}

// ============================================================================
// Main Entry Point
// ============================================================================

const args = process.argv.slice(2);
const flags = {};
for (let i = 0; i < args.length; i++) {
  const arg = args[i];
  if (arg === "--serve") flags.serve = true;
  else if (arg === "--list-tools") flags.listTools = true;
  else if (arg === "--verbose" || arg === "-v") flags.verbose = true;
  else if ((arg === "--query" || arg === "-q") && args[i + 1])
    flags.query = args[++i];
  else if ((arg === "--model" || arg === "-m") && args[i + 1])
    flags.model = args[++i];
  else if ((arg === "--port" || arg === "-p") && args[i + 1])
    flags.port = parseInt(args[++i], 10);
  else if (arg === "--tools-json" && args[i + 1])
    flags.toolsJson = args[++i];
}

// Load MCP tools if --tools-json was provided
if (flags.toolsJson) {
  loadMcpTools(flags.toolsJson);
}

if (flags.serve) {
  serve(flags.port || 8080);
} else {
  cli(flags.query, flags.model || DEFAULT_MODEL, flags.listTools, flags.verbose);
}
