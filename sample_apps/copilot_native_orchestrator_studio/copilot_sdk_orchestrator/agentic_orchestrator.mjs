#!/usr/bin/env node
/**
 * 🧠 Copilot SDK — Agentic Reasoning Orchestrator
 * =================================================
 *
 * An explainable, multi-phase agentic orchestrator that uses
 * @copilot-extensions/preview-sdk for LLM reasoning and the
 * GitHub Models API for tool execution.
 *
 * KEY DIFFERENCE from orchestrator.mjs:
 *   orchestrator.mjs = simple loop (query → tool_calls → execute → answer)
 *   THIS FILE = multi-phase reasoning with explainability:
 *     1. UNDERSTAND — Parse intent, identify requirements
 *     2. PLAN — Create step-by-step execution plan with rationale
 *     3. EXECUTE — Run tools with the model choosing which to call
 *     4. REFLECT — Evaluate results, decide if goals are met
 *     5. SYNTHESIZE — Combine results into final answer
 *     6. EXPLAIN — Generate human-readable reasoning report
 *
 * SDK Usage:
 *   - prompt() for reasoning phases (UNDERSTAND, PLAN, REFLECT, SYNTHESIZE)
 *   - Direct API for EXECUTE phase (SDK has a camelCase bug with tools)
 *   - getFunctionCalls() for parsing tool call responses
 *   - createAckEvent/createTextEvent/createDoneEvent for Extension server
 *
 * CLI:
 *   node agentic_orchestrator.mjs --query "Analyze Robot.jpg"
 *   node agentic_orchestrator.mjs --query "..." --explain
 *   node agentic_orchestrator.mjs --serve --port 8081
 *
 * Author: Multimodal AI Platform
 * Date:   February 2026
 */

import http from "node:http";
import { execSync, spawnSync } from "node:child_process";
import { resolve, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { existsSync, readFileSync } from "node:fs";

import dotenv from "dotenv";
import {
  prompt as sdkPrompt,
  getFunctionCalls,
  createAckEvent,
  createTextEvent,
  createDoneEvent,
  createErrorsEvent,
  parseRequestBody,
  getUserMessage,
} from "@copilot-extensions/preview-sdk";
import _fetch from "node-fetch";
import { HttpsProxyAgent } from "https-proxy-agent";

// ============================================================================
// Constants
// ============================================================================

const __dirname = dirname(fileURLToPath(import.meta.url));
const WORKSPACE_ROOT = resolve(__dirname, "..");
const PYTHON_EXE = resolve(WORKSPACE_ROOT, ".venv", "Scripts", "python");

dotenv.config({ path: resolve(WORKSPACE_ROOT, ".env") });

const PROXY_URL =
  process.env.HTTPS_PROXY || process.env.https_proxy ||
  process.env.HTTP_PROXY || process.env.http_proxy || null;

if (PROXY_URL) process.env.NODE_TLS_REJECT_UNAUTHORIZED = "0";

const GITHUB_MODELS_API =
  "https://models.github.ai/inference/chat/completions";
const DEFAULT_MODEL = "gpt-4o-mini";
const MAX_TOOL_ITERATIONS = 4;

// ============================================================================
// Proxy-aware fetch
// ============================================================================

const proxyAgent = PROXY_URL ? new HttpsProxyAgent(PROXY_URL) : null;
const proxyFetch = (url, opts = {}) =>
  _fetch(url, { ...opts, ...(proxyAgent ? { agent: proxyAgent } : {}) });

// ============================================================================
// Auth
// ============================================================================

function getToken() {
  try {
    return execSync("gh auth token", { encoding: "utf-8", timeout: 10_000 }).trim();
  } catch { /* ignore */ }
  const t = process.env.GITHUB_TOKEN;
  if (t) return t;
  throw new Error("GitHub auth required. Run: gh auth login");
}

// ============================================================================
// Tool Definitions (same 6 skills)
// ============================================================================

const SKILLS = [
  {
    name: "analyze_image",
    description:
      "Analyze an image using Phi-3.5-Vision VLM on OpenVINO. " +
      "Returns detailed visual analysis.",
    script: "run_agentic_multimodal_pipeline.py",
    parameters: {
      type: "object",
      properties: {
        image: { type: "string", description: "Path to image file" },
        workflow: { type: "string", enum: ["comprehensive","quick","educational"], description: "Analysis depth" },
      },
      required: ["image"],
    },
  },
  {
    name: "generate_image",
    description:
      "Generate an image from a text prompt using Stable Diffusion on OpenVINO.",
    script: "run_agentic_multimodal_pipeline.py",
    parameters: {
      type: "object",
      properties: {
        prompt: { type: "string", description: "Text description of image to generate" },
        steps: { type: "integer", description: "Inference steps (default: 20)" },
        guidance: { type: "number", description: "Guidance scale (default: 7.5)" },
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
      "Transcribe audio/video to SRT/text using Whisper. " +
      "Dual-engine: auto-selects native Whisper (medium model) for Hebrew and non-English languages, " +
      "OpenVINO for English. Supports translation to English with --translate.",
    script: ".claude/skills/Audio-Transcription/audio_transcriber.py",
    parameters: {
      type: "object",
      properties: {
        input: { type: "string", description: "Path to audio/video file" },
        format: { type: "string", enum: ["srt","text","json"], description: "Output format (default: srt)" },
        language: { type: "string", description: "Language code, e.g. 'he' for Hebrew, 'ar' for Arabic, 'en' for English. Auto-selects best engine." },
        translate: { type: "boolean", description: "Set to true to translate non-English audio to English subtitles" },
      },
      required: ["input"],
    },
  },
  {
    name: "video_to_pdf",
    description:
      "Convert a video into a comprehensive PDF report with audio transcription " +
      "(Whisper dual-engine) and visual frame analysis (Phi-3.5 Vision VLM). " +
      "Produces a 3-section PDF: Visual Frame Analysis, Audio Transcription, Combined Timeline. " +
      "Auto-selects native Whisper + medium model for Hebrew/non-English. " +
      "Set translate=true to produce English subtitles from non-English audio. " +
      "Use srt= to skip transcription and use a pre-made SRT file.",
    script: ".claude/skills/Video-to-PDF/generate_video_pdf.py",
    parameters: {
      type: "object",
      properties: {
        input: { type: "string", description: "Path to video file" },
        output: { type: "string", description: "Output PDF file path (default: output/<name>_report.pdf)" },
        srt: { type: "string", description: "Path to existing SRT file (skips transcription)" },
        language: {
          type: "string",
          description: "Audio language code or name (en, he, Hebrew, ar, etc.). Default: en",
        },
        translate: {
          type: "boolean",
          description: "Translate non-English audio to English subtitles (default: false)",
        },
        frame_interval: {
          type: "integer",
          description: "Seconds between extracted frames (default: 10)",
        },
        skip_vlm: {
          type: "boolean",
          description: "Skip visual frame analysis, produce audio-only PDF (default: false)",
        },
      },
      required: ["input"],
    },
  },
  {
    name: "full_pipeline",
    description:
      "Full cross-modal pipeline: analyze image → generate inspired image → VLM evaluates → retry loop.",
    script: "run_agentic_multimodal_pipeline.py",
    parameters: {
      type: "object",
      properties: {
        image: { type: "string", description: "Source image for pipeline" },
        max_retries: { type: "integer", description: "Retry attempts (default: 2)" },
      },
      required: ["image"],
    },
    argBuilder: (a) => [
      "--image", a.image, "--generate",
      "--max-retries", String(a.max_retries ?? 2), "--report",
    ],
  },
  {
    name: "video_qa",
    description:
      "Ask questions about a video using its visual + auditory transcription. " +
      "Two-phase: (1) Transcribes video to structured Markdown via Video2Md skill " +
      "(frames + SRT), reusing existing transcriptions if available. " +
      "(2) Answers the user's question with [HH:MM:SS] timestamp citations " +
      "by searching the markdown and querying an LLM. " +
      "Supports Hebrew/non-English with --language and --translate. " +
      "Use --transcribe-only to prepare a video for later questions. " +
      "Use --md to ask about an already-transcribed video.",
    script: ".claude/skills/Video-QA/video_qa.py",
    parameters: {
      type: "object",
      properties: {
        video: { type: "string", description: "Path to video file" },
        md: { type: "string", description: "Path to existing Video2Md markdown (skips transcription)" },
        question: { type: "string", description: "Question to ask about the video" },
        language: { type: "string", description: "Audio language code (default: en). Use 'he' for Hebrew." },
        translate: { type: "boolean", description: "Translate non-English audio to English (default: false)" },
        capture_frequency: { type: "integer", description: "Seconds between frames (default: 30)" },
        srt_only: { type: "boolean", description: "Skip frame extraction, transcript-only (default: false)" },
        transcribe_only: { type: "boolean", description: "Only transcribe, don't answer (default: false)" },
        top_k: { type: "integer", description: "Max context sections for QA (default: 15)" },
      },
      required: ["video"],
    },
  },
  {
    name: "batch_process",
    description: "Process directory of media files through a pipeline.",
    script: ".claude/skills/MultiModal-Pipeline/batch_runner.py",
    parameters: {
      type: "object",
      properties: {
        input_dir: { type: "string", description: "Media directory" },
        pipeline: { type: "string", enum: ["video-to-pdf","analyze","generate","transcribe"] },
      },
      required: ["input_dir"],
    },
  },
];

const TOOL_DEFS = SKILLS.map((s) => ({
  type: "function",
  function: { name: s.name, description: s.description, parameters: s.parameters },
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
    console.warn(`\u26a0\ufe0f MCP tools file not found: ${jsonPath}`);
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
    TOOL_DEFS.push({
      type: "function",
      function: { name: skill.name, description: skill.description, parameters: skill.parameters },
    });
    added++;
  }
  if (added) console.log(`\ud83d\udd0c Loaded ${added} MCP tools (${SKILLS.length} total)`);
}

// ============================================================================
// Tool Execution (subprocess)
// ============================================================================

function executeSkill(name, args) {
  const skill = SKILL_MAP[name];
  if (!skill) return { success: false, error: `Unknown skill: ${name}`, output: "", elapsed: 0 };

  // ── MCP Bridge execution (for MCP-discovered tools) ──
  if (skill.script === "__MCP__") {
    const argsJson = JSON.stringify(args);
    console.log(`  \ud83d\udd0c MCP call: ${name}`);
    const start = Date.now();
    try {
      const r = spawnSync(PYTHON_EXE, [
        MCP_BRIDGE_SCRIPT, "--tool", name, "--args", argsJson,
      ], {
        cwd: WORKSPACE_ROOT, encoding: "utf-8", timeout: 600_000,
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
        };
      } catch {
        return {
          success: r.status === 0,
          output: output.slice(0, 30000),
          error: (r.stderr ?? "").slice(0, 4000),
          elapsed: parseFloat(elapsed),
        };
      }
    } catch (e) {
      return { success: false, error: e.message, output: "", elapsed: ((Date.now()-start)/1000).toFixed(1) };
    }
  }

  // ── Local script execution (hardcoded skills) ──
  const scriptPath = resolve(WORKSPACE_ROOT, skill.script);
  if (!existsSync(scriptPath))
    return { success: false, error: `Script not found: ${skill.script}`, output: "", elapsed: 0 };

  let cliArgs;
  if (skill.argBuilder) {
    cliArgs = skill.argBuilder(args);
  } else {
    cliArgs = [];
    for (const [k, v] of Object.entries(args)) {
      const flag = `--${k.replace(/_/g, "-")}`;
      if (typeof v === "boolean") { if (v) cliArgs.push(flag); }
      else { cliArgs.push(flag, String(v)); }
    }
  }

  const start = Date.now();
  try {
    const r = spawnSync(PYTHON_EXE, [scriptPath, ...cliArgs], {
      cwd: WORKSPACE_ROOT, encoding: "utf-8", timeout: 600_000,
    });
    const elapsed = ((Date.now() - start) / 1000).toFixed(1);
    return {
      success: r.status === 0,
      output: (r.stdout ?? "").slice(0, 30000),
      error: (r.stderr ?? "").slice(0, 4000),
      elapsed: parseFloat(elapsed),
    };
  } catch (e) {
    return { success: false, error: e.message, output: "", elapsed: ((Date.now()-start)/1000).toFixed(1) };
  }
}

// ============================================================================
// Phase Prompts
// ============================================================================

const UNDERSTAND_PROMPT = `You are an intent analyzer for a multimodal AI system.
Given a user request, produce a JSON object with exactly these fields:
{
  "intent": "<one-sentence summary of what the user wants>",
  "capabilities_needed": ["<list of capability names from: analyze_image, generate_image, transcribe_audio, video_to_pdf, full_pipeline, batch_process, or 'general_knowledge'>"],
  "entities": {"<key>": "<value>", ...},
  "complexity": "<simple|moderate|complex>",
  "requires_tools": true/false,
  "confidence": 0.0-1.0
}
IMPORTANT language detection rules:
- If the request mentions Hebrew, Israeli, or files from BM_Educational_Videos, include "language": "he" in entities
- If the request asks for translation to English, include "translate": true in entities
- If the request mentions Arabic, Chinese, Japanese, Korean, or Russian, include the ISO language code in entities

IMPORTANT video-to-PDF routing rules:
- If the user asks to "transcribe a video to PDF", "generate a PDF from video", "create a report from video", or mentions both video+PDF → use video_to_pdf (NOT transcribe_audio)
- video_to_pdf combines BOTH audio transcription AND visual frame analysis into a single PDF
- If the user only wants audio/SRT output (no PDF, no visual), use transcribe_audio instead
- For Hebrew videos going to PDF, set language="he" and translate=true if they want English output

IMPORTANT video Q&A routing rules:
- If the user asks a QUESTION about a video ("what is discussed?", "summarize this video", "who presented?", "what happens at minute 5?") → use video_qa
- video_qa transcribes the video to Markdown (reusing existing transcription) then answers with [HH:MM:SS] citations
- If the user just wants transcription/SRT without a question, use transcribe_audio
- If the user wants a PDF report, use video_to_pdf
- For Hebrew videos with questions, set language="he" and translate=true
Respond ONLY with valid JSON, no markdown fences.`;

const PLAN_PROMPT = `You are a planning agent for a multimodal AI system on Intel hardware with OpenVINO.
Given the user's request and the intent analysis, create an execution plan.
Produce a JSON object:
{
  "plan_summary": "<1-2 sentence description of the plan>",
  "steps": [
    {
      "step": 1,
      "action": "<tool_name or 'answer_directly'>",
      "rationale": "<why this tool/action is the right choice>",
      "args": {"<param>": "<value>", ...},
      "expected_outcome": "<what we expect to get back>"
    }
  ],
  "fallback": "<what to do if a step fails>",
  "estimated_complexity": "<low|medium|high>"
}
Respond ONLY with valid JSON, no markdown fences.`;

const REFLECT_PROMPT = `You are a reflection agent evaluating tool execution results.
Given the plan, the tool that was executed, its arguments, and its output,
evaluate the result and decide next steps.

IMPORTANT: You must evaluate whether the tool output ACTUALLY contains the
answer the user needs. Watch for these failure patterns:
- Output ends abruptly (truncated) without the actual answer content
- Output says "Answer received" but the answer text is missing or empty
- Output shows headers like "# Answer:" followed by nothing meaningful
- Tool succeeded (returncode 0) but the useful content is missing
- The answer is vague or says "timestamps were not explicitly provided"
  when the user specifically asked for timestamps

If the answer is incomplete or missing despite tool success, set:
  goals_met: false, result_quality: "poor", next_action: "modify_plan"
and suggest an alternative_tool in your reasoning (e.g., if video_qa gave
a truncated answer, suggest reading the .md or .srt file directly, or
trying a different tool like transcribe_audio).

Produce a JSON object:
{
  "tool_executed": "<tool_name>",
  "execution_successful": true/false,
  "result_quality": "<excellent|good|adequate|poor|failed>",
  "result_summary": "<1-2 sentence summary of what the tool produced>",
  "key_findings": ["<finding1>", "<finding2>", ...],
  "goals_met": true/false,
  "next_action": "<continue_plan|retry|modify_plan|complete>",
  "reasoning": "<why you made this assessment>",
  "alternative_tool": "<optional: suggest a different tool if goals not met>",
  "alternative_args": {}
}
Respond ONLY with valid JSON, no markdown fences.`;

const SYNTHESIZE_PROMPT = `You are a synthesis agent that combines all results into a clear, helpful final answer.
You have access to:
1. The original user request
2. The intent analysis
3. The execution plan
4. All tool results and reflections (if any tools were used)

Produce a comprehensive answer that:
- Directly addresses the user's request
- If tools were used, incorporates key findings from tool executions
- If no tools were used, answers the question using your knowledge about the system's capabilities
- Is well-structured with markdown formatting
- Highlights important results

IMPORTANT: When the tool produced structured data (SRT subtitles, transcriptions, JSON, code, etc.),
you MUST include the COMPLETE raw output in your answer — do NOT summarize or truncate it.
Wrap structured data in appropriate markdown code fences (e.g. \`\`\`srt, \`\`\`json).
Only summarize when the user explicitly asked for a summary or the output is purely narrative.

FILE PATHS: When a tool generates output files (clips, PDFs, SRTs, Markdown), ALWAYS include the
full file paths in your answer. The UI uses these paths to render clickable/playable inline viewers.
For video clips, list each clip with its path, timestamp range, and size. Example format:
- output/video_clips/clip_000130_000245.mp4 — [00:01:30 → 00:02:45] (2048 KB)

The system has these capabilities: image analysis (Phi-3.5 VLM), image generation (Stable Diffusion),
audio transcription (Whisper), video-to-PDF conversion, and batch processing — all running locally on Intel OpenVINO.

Use bullet points and headers for clarity when appropriate.`;

// ============================================================================
// 🧠 SDK-powered reasoning call
// ============================================================================

async function reason(systemPrompt, userContent, token, model) {
  try {
    const result = await sdkPrompt({
      token,
      model,
      endpoint: GITHUB_MODELS_API,
      request: { fetch: proxyFetch },
      // NOTE: Do NOT use `system:` param — SDK sends it as a top-level field
      // which models.github.ai rejects. Embed as a system message instead.
      messages: [
        { role: "system", content: systemPrompt },
        { role: "user", content: userContent },
      ],
    });
    const content = result?.message?.content ?? null;
    return { success: !!content, content };
  } catch (e) {
    return { success: false, content: null, error: e.message };
  }
}

function tryParseJson(text) {
  if (!text) return null;
  // Strip markdown fences if present
  const cleaned = text.replace(/^```(?:json)?\s*/m, "").replace(/\s*```$/m, "").trim();
  try { return JSON.parse(cleaned); } catch { return null; }
}

// ============================================================================
// Direct API call for tool execution (SDK has camelCase bug with tools)
// ============================================================================

async function callWithTools(messages, tools, token, model) {
  const resp = await proxyFetch(GITHUB_MODELS_API, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      model,
      messages,
      tools,
      tool_choice: "auto",
      temperature: 0.1,
      max_tokens: 4096,
    }),
    timeout: 90_000,
  });
  if (!resp.ok) {
    const text = await resp.text();
    throw new Error(`API ${resp.status}: ${text.slice(0, 500)}`);
  }
  const data = await resp.json();
  return data.choices[0].message;
}

// ============================================================================
// 🧠 MAIN: Agentic Reasoning Orchestration
// ============================================================================

export async function agenticOrchestrate(userQuery, model = DEFAULT_MODEL) {
  const startTime = Date.now();
  const token = getToken();

  // Explainability report — captures every phase
  const report = {
    query: userQuery,
    model,
    phases: [],
    tools_used: [],
    tool_results: [],
    final_answer: "",
    success: false,
    elapsed: 0,
  };

  function addPhase(name, input, output, durationMs) {
    report.phases.push({
      phase: name,
      timestamp: new Date().toISOString(),
      duration_ms: durationMs,
      input_summary: typeof input === "string" ? input.slice(0, 200) : JSON.stringify(input).slice(0, 200),
      output,
    });
    console.log(`  ✦ ${name} (${durationMs}ms)`);
  }

  console.log(`\n🧠 Agentic Reasoning Orchestrator`);
  console.log(`   Query: "${userQuery}"`);
  console.log(`   Model: ${model}`);
  console.log(`   SDK:   @copilot-extensions/preview-sdk`);
  console.log(`   Phases: UNDERSTAND → PLAN → EXECUTE → REFLECT → SYNTHESIZE`);
  console.log();

  // ── Phase 1: UNDERSTAND ────────────────────────────────────────────
  let t0 = Date.now();
  const understandResult = await reason(UNDERSTAND_PROMPT, userQuery, token, model);
  const understanding = tryParseJson(understandResult.content) ?? {
    intent: userQuery,
    capabilities_needed: ["general_knowledge"],
    requires_tools: false,
    confidence: 0.5,
    complexity: "simple",
    entities: {},
  };
  addPhase("UNDERSTAND", userQuery, understanding, Date.now() - t0);

  // ── Phase 2: PLAN ──────────────────────────────────────────────────
  t0 = Date.now();
  const planInput = `User request: "${userQuery}"\n\nIntent analysis:\n${JSON.stringify(understanding, null, 2)}\n\nAvailable tools: ${SKILLS.map(s => `${s.name}: ${s.description}`).join("\n")}`;
  const planResult = await reason(PLAN_PROMPT, planInput, token, model);
  const plan = tryParseJson(planResult.content) ?? {
    plan_summary: "Execute user request directly",
    steps: [{ step: 1, action: "answer_directly", rationale: "No tools needed", args: {}, expected_outcome: "Direct answer" }],
    fallback: "Provide best-effort answer",
    estimated_complexity: "low",
  };
  addPhase("PLAN", planInput, plan, Date.now() - t0);

  // ── Phase 3: EXECUTE ───────────────────────────────────────────────
  // Only if the plan calls for tools
  const toolSteps = (plan.steps ?? []).filter(
    (s) => s.action && s.action !== "answer_directly" && SKILL_MAP[s.action]
  );

  if (toolSteps.length > 0) {
    // Build messages for tool-calling API
    const systemMsg = {
      role: "system",
      content:
        "You are a multimodal AI assistant. Execute the plan by calling the appropriate tools. " +
        `Plan: ${plan.plan_summary}\n\n` +
        "RETRY STRATEGY: If a tool returns an incomplete, truncated, or vague answer " +
        "(e.g., says 'timestamps were not explicitly provided' when asked for timestamps, " +
        "or the output ends abruptly), try an ALTERNATIVE tool:\n" +
        "- Use 'transcribe_audio' to get the full .srt transcript\n" +
        "- Use 'video_to_markdown' for structured .md with timestamps\n" +
        "- Use 'video_to_pdf' for audio + visual timeline report\n" +
        "Do NOT give up after one tool fails — try alternatives.",
    };
    const userMsg = { role: "user", content: userQuery };
    let messages = [systemMsg, userMsg];

    let executionDone = false;
    for (let iter = 0; iter < MAX_TOOL_ITERATIONS && !executionDone; iter++) {
      t0 = Date.now();

      let response;
      try {
        response = await callWithTools(messages, TOOL_DEFS, token, model);
      } catch (e) {
        addPhase("EXECUTE (error)", `Iteration ${iter + 1}`, { error: e.message }, Date.now() - t0);
        break;
      }

      if (!response.tool_calls || response.tool_calls.length === 0) {
        // Model decided to answer directly instead of calling tools
        if (response.content) {
          addPhase("EXECUTE (direct)", `Iteration ${iter + 1}`, { content: response.content }, Date.now() - t0);
        }
        break;
      }

      // Process tool calls
      messages.push({
        role: "assistant",
        content: response.content ?? null,
        tool_calls: response.tool_calls,
      });

      for (const tc of response.tool_calls) {
        const fnName = tc.function.name;
        let fnArgs;
        try { fnArgs = JSON.parse(tc.function.arguments); } catch { fnArgs = {}; }

        console.log(`  🔧 ${fnName}(${JSON.stringify(fnArgs).slice(0, 120)})`);

        const toolResult = executeSkill(fnName, fnArgs);
        report.tools_used.push(fnName);
        report.tool_results.push({ tool: fnName, args: fnArgs, result: toolResult });

        addPhase(
          `EXECUTE: ${fnName}`,
          fnArgs,
          { success: toolResult.success, elapsed: toolResult.elapsed, output_preview: toolResult.output.slice(0, 3000) },
          Date.now() - t0
        );

        messages.push({
          role: "tool",
          content: JSON.stringify({
            success: toolResult.success,
            output: toolResult.output.slice(0, 20000),
            error: toolResult.error ? toolResult.error.slice(0, 2000) : null,
          }),
          tool_call_id: tc.id,
        });

        // ── Phase 4: REFLECT (after each tool) ─────────────────────
        t0 = Date.now();
        const reflectInput =
          `Tool: ${fnName}\nArgs: ${JSON.stringify(fnArgs)}\n` +
          `Success: ${toolResult.success}\n` +
          `Output (first 15000 chars): ${toolResult.output.slice(0, 15000)}\n` +
          `Error: ${toolResult.error || "none"}\n\n` +
          `Original plan: ${plan.plan_summary}`;

        const reflectResult = await reason(REFLECT_PROMPT, reflectInput, token, model);
        const reflection = tryParseJson(reflectResult.content) ?? {
          tool_executed: fnName,
          execution_successful: toolResult.success,
          result_quality: toolResult.success ? "adequate" : "failed",
          result_summary: "See raw output",
          key_findings: [],
          goals_met: toolResult.success,
          next_action: "complete",
          reasoning: "Unable to parse reflection",
        };
        addPhase("REFLECT", reflectInput.slice(0, 200), reflection, Date.now() - t0);

        // If reflection says goals are met or we should stop, break BOTH loops
        if (reflection.next_action === "complete" || reflection.goals_met) {
          executionDone = true;
          break;
        }

        // ── Retry / Re-plan with alternative tool ──────────────────
        if (reflection.next_action === "modify_plan" || reflection.next_action === "retry") {
          const altTool = reflection.alternative_tool;
          const altArgs = reflection.alternative_args || {};
          if (altTool && SKILL_MAP[altTool]) {
            console.log(`  🔄 REFLECT suggested alternative: ${altTool}`);
            // Inject a re-plan guidance message so the model tries the alt tool
            messages.push({
              role: "user",
              content:
                `The previous tool (${fnName}) did not fully answer the question. ` +
                `The reflection agent suggests trying "${altTool}" instead. ` +
                `Reason: ${reflection.reasoning}\n` +
                `Please call ${altTool} with appropriate arguments to get a better answer.` +
                (Object.keys(altArgs).length > 0
                  ? `\nSuggested args: ${JSON.stringify(altArgs)}`
                  : ""),
            });
          } else {
            // Generic re-try guidance
            messages.push({
              role: "user",
              content:
                `The previous tool (${fnName}) produced an incomplete result: ${reflection.reasoning}. ` +
                `Please try a different approach or tool to answer the original question: "${userQuery}"`,
            });
          }
          console.log(`  🔄 Re-planning after incomplete result from ${fnName}`);
          // Continue the loop — the model will get another chance to call tools
        }
      }
    }
  } else {
    addPhase("EXECUTE (skipped)", "No tool steps in plan", { reason: "Plan uses answer_directly" }, 0);
  }

  // ── Phase 5: SYNTHESIZE ──────────────────────────────────────────
  t0 = Date.now();
  const synthInput = [
    `Original request: "${userQuery}"`,
    `\nIntent: ${JSON.stringify(understanding, null, 2)}`,
    `\nPlan: ${JSON.stringify(plan, null, 2)}`,
    `\nTool results:`,
    ...report.tool_results.map(
      (tr) =>
        `  ${tr.tool}: success=${tr.result.success}, elapsed=${tr.result.elapsed}s\n` +
        `    Output: ${tr.result.output.slice(0, 50000)}`
    ),
    report.tool_results.length === 0 ? "  (no tools executed)" : "",
    `\nPhase reflections:`,
    ...report.phases
      .filter((p) => p.phase === "REFLECT")
      .map((p) => `  ${JSON.stringify(p.output)}`),
  ].join("\n");

  const synthResult = await reason(SYNTHESIZE_PROMPT, synthInput, token, model);
  report.final_answer = synthResult.content ?? "Unable to synthesize answer.";
  addPhase("SYNTHESIZE", "All phases combined", { answer_length: report.final_answer.length }, Date.now() - t0);

  // ── Finalize ───────────────────────────────────────────────────────
  report.success = true;
  report.elapsed = ((Date.now() - startTime) / 1000).toFixed(1);
  report.mode = "copilot_sdk_agentic";

  return report;
}

// ============================================================================
// 📊 Format Explainability Report
// ============================================================================

function formatExplainability(report) {
  const lines = [];
  lines.push("╔══════════════════════════════════════════════════════════════╗");
  lines.push("║  🧠 Agentic Reasoning — Explainability Report              ║");
  lines.push("╠══════════════════════════════════════════════════════════════╣");
  lines.push(`║  Query:   ${report.query.slice(0, 48).padEnd(48)} ║`);
  lines.push(`║  Model:   ${report.model.padEnd(48)} ║`);
  lines.push(`║  Elapsed: ${String(report.elapsed + "s").padEnd(48)} ║`);
  lines.push(`║  Tools:   ${(report.tools_used.join(", ") || "none").slice(0, 48).padEnd(48)} ║`);
  lines.push("╚══════════════════════════════════════════════════════════════╝");
  lines.push("");

  for (const phase of report.phases) {
    const icon =
      phase.phase.startsWith("UNDERSTAND") ? "🔍" :
      phase.phase.startsWith("PLAN") ? "📋" :
      phase.phase.startsWith("EXECUTE") ? "⚡" :
      phase.phase.startsWith("REFLECT") ? "🪞" :
      phase.phase.startsWith("SYNTHESIZE") ? "🔬" : "▸";

    lines.push(`${icon} ${phase.phase} (${phase.duration_ms}ms)`);

    const out = phase.output;
    if (typeof out === "object" && out !== null) {
      // Show key fields
      if (out.intent) lines.push(`   Intent: ${out.intent}`);
      if (out.capabilities_needed) lines.push(`   Capabilities: ${out.capabilities_needed.join(", ")}`);
      if (out.confidence != null) lines.push(`   Confidence: ${(out.confidence * 100).toFixed(0)}%`);
      if (out.plan_summary) lines.push(`   Plan: ${out.plan_summary}`);
      if (out.steps) {
        for (const s of out.steps) {
          lines.push(`   ${s.step}. ${s.action} — ${s.rationale ?? ""}`);
        }
      }
      if (out.result_quality) lines.push(`   Quality: ${out.result_quality}`);
      if (out.result_summary) lines.push(`   Summary: ${out.result_summary}`);
      if (out.key_findings?.length) {
        for (const f of out.key_findings) lines.push(`     • ${f}`);
      }
      if (out.reasoning) lines.push(`   Reasoning: ${out.reasoning}`);
      if (out.next_action) lines.push(`   Next: ${out.next_action}`);
      if (out.success != null) lines.push(`   Success: ${out.success}`);
      if (out.elapsed) lines.push(`   Elapsed: ${out.elapsed}s`);
      if (out.answer_length) lines.push(`   Answer length: ${out.answer_length} chars`);
    }
    lines.push("");
  }

  return lines.join("\n");
}

// ============================================================================
// 🌐 Extension Server Mode
// ============================================================================

async function getRequestBody(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    req.on("data", (c) => chunks.push(c));
    req.on("end", () => resolve(Buffer.concat(chunks).toString("utf-8")));
    req.on("error", reject);
  });
}

async function handleRequest(req, res) {
  if (req.method !== "POST") {
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({
      name: "Multimodal AI Agent (Agentic Reasoning)",
      description: "Explainable multi-phase agentic orchestrator with Copilot Extensions SDK",
      version: "1.0.0",
      phases: ["UNDERSTAND", "PLAN", "EXECUTE", "REFLECT", "SYNTHESIZE"],
      skills: SKILLS.map((s) => s.name),
    }));
    return;
  }

  const body = await getRequestBody(req);

  res.writeHead(200, {
    "Content-Type": "text/event-stream",
    "Cache-Control": "no-cache",
    Connection: "keep-alive",
  });

  res.write(createAckEvent());

  let userMessage;
  try {
    const payload = parseRequestBody(body);
    userMessage = getUserMessage(payload);
  } catch {
    try {
      const plain = JSON.parse(body);
      userMessage = plain.query || plain.message ||
        (plain.messages && plain.messages[plain.messages.length - 1]?.content) || "";
    } catch { userMessage = body; }
  }

  if (!userMessage) {
    res.write(createErrorsEvent([{
      type: "agent", code: "EMPTY", message: "No message", identifier: "agentic",
    }]));
    res.write(createDoneEvent());
    res.end();
    return;
  }

  try {
    // Stream phase updates as they happen
    const origLog = console.log;
    console.log = (...args) => {
      const text = args.join(" ");
      origLog(text);
      if (text.includes("✦") || text.includes("🔧")) {
        res.write(createTextEvent(`> ${text.trim()}\n\n`));
      }
    };

    const report = await agenticOrchestrate(userMessage);
    console.log = origLog;

    // Send explainability report
    res.write(createTextEvent("\n---\n\n### 🧠 Reasoning Phases\n\n"));

    for (const phase of report.phases) {
      const icon =
        phase.phase.startsWith("UNDERSTAND") ? "🔍" :
        phase.phase.startsWith("PLAN") ? "📋" :
        phase.phase.startsWith("EXECUTE") ? "⚡" :
        phase.phase.startsWith("REFLECT") ? "🪞" :
        phase.phase.startsWith("SYNTHESIZE") ? "🔬" : "▸";
      res.write(createTextEvent(`${icon} **${phase.phase}** (${phase.duration_ms}ms)\n\n`));
    }

    if (report.tools_used.length > 0) {
      res.write(createTextEvent(`\n**Tools used:** ${report.tools_used.join(", ")}\n\n---\n\n`));
    }

    res.write(createTextEvent(report.final_answer));
  } catch (e) {
    res.write(createErrorsEvent([{
      type: "agent", code: "ERROR", message: e.message, identifier: "agentic",
    }]));
  }

  res.write(createDoneEvent());
  res.end();
}

function serve(port = 8081) {
  http.createServer(handleRequest).listen(port, () => {
    console.log(`
╔══════════════════════════════════════════════════════════════╗
║  🧠 Agentic Reasoning — Copilot Extension Server           ║
╠══════════════════════════════════════════════════════════════╣
║  Endpoint:  http://localhost:${String(port).padEnd(5)}                         ║
║  Protocol:  Copilot Extensions SSE                          ║
║  SDK:       @copilot-extensions/preview-sdk v5              ║
║  Phases:    UNDERSTAND → PLAN → EXECUTE → REFLECT →         ║
║             SYNTHESIZE (with explainability)                ║
║  Skills:    ${String(SKILLS.length).padEnd(2)} registered                                ║
╚══════════════════════════════════════════════════════════════╝
`);
  });
}

// ============================================================================
// 🖥️ CLI
// ============================================================================

async function cli(query, model, explain) {
  const report = await agenticOrchestrate(query, model);

  if (explain) {
    console.log("\n" + formatExplainability(report));
  }

  console.log("\n💬 Final Answer:");
  console.log(report.final_answer);

  console.log("\n__JSON_START__");
  console.log(JSON.stringify(report, null, 2));
  console.log("__JSON_END__");
}

// ============================================================================
// Entry Point
// ============================================================================

const args = process.argv.slice(2);
const flags = {};
for (let i = 0; i < args.length; i++) {
  const a = args[i];
  if (a === "--serve") flags.serve = true;
  else if (a === "--explain" || a === "-e") flags.explain = true;
  else if (a === "--list-tools") flags.listTools = true;
  else if ((a === "--query" || a === "-q") && args[i+1]) flags.query = args[++i];
  else if ((a === "--model" || a === "-m") && args[i+1]) flags.model = args[++i];
  else if ((a === "--port" || a === "-p") && args[i+1]) flags.port = parseInt(args[++i], 10);  else if (a === "--tools-json" && args[i+1]) flags.toolsJson = args[++i];
}

// Load MCP tools if --tools-json was provided
if (flags.toolsJson) {
  loadMcpTools(flags.toolsJson);}

if (flags.listTools) {
  console.log(`🔧 ${SKILLS.length} skills:`);
  for (const s of SKILLS) console.log(`  • ${s.name}: ${s.description.slice(0, 70)}`);
} else if (flags.serve) {
  serve(flags.port || 8081);
} else if (flags.query) {
  cli(flags.query, flags.model || DEFAULT_MODEL, flags.explain ?? true);
} else {
  console.log("Usage:");
  console.log("  node agentic_orchestrator.mjs --query 'your request' [--explain]");
  console.log("  node agentic_orchestrator.mjs --serve [--port 8081]");
  console.log("  node agentic_orchestrator.mjs --list-tools");
}
