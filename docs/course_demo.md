# Agentic Development with GitHub Copilot in VS Code

## Hands-On Course — 4 Modules with Live Demos

---

## Course Overview

This course teaches four primitives for customizing and extending GitHub Copilot into a full agentic development platform. Every example runs against code from the **MICA** (Multi-modal Intelligent Caption Agency) workspace.

| Module | Primitive | What You'll Build | Time |
|--------|-----------|-------------------|------|
| 1 | **Instructions** | Project-level rules that shape Copilot behavior | 20 min |
| 2 | **Skills & Agents** | Self-evaluating Mermaid generator + HLD agent | 30 min |
| 3 | **Copilot SDK** | Agentic orchestrator with function calling | 25 min |
| 4 | **MCP** | Redis knowledge base with semantic search | 25 min |

### Prerequisites

- VS Code with GitHub Copilot extension
- Node.js 18+, Python 3.10+
- Redis server (for Module 4)
- Clone: `git clone <mica-repo-url> && cd mica`

---

## Module 1: Copilot Instructions

> **Goal:** Teach Copilot your project's rules so it follows them in every interaction.

### Concept

Copilot instructions are markdown files that act as a persistent system prompt for your project. They're loaded automatically into every Copilot interaction.

| File | Scope | Loaded |
|------|-------|--------|
| `.github/copilot-instructions.md` | Entire workspace | Always |
| `.github/instructions/*.instructions.md` | Matching files via `applyTo` | When file pattern matches |

### Live Example: MICA's Instructions

Open `.github/copilot-instructions.md` and examine these real rules:

```markdown
## Diagram Preferences
1. **Prefer Mermaid diagrams** over static images
2. When an EMF or image file exists, also create
   a corresponding Mermaid version in the mermaid/ folder

## Mermaid Diagram Standards
- Use `flowchart TB` (top-to-bottom) for block diagrams
- Use `sequenceDiagram` for protocol/communication flows
- Use `classDef` for color-coding component types:
  - `register` — blue tones
  - `logic`    — orange tones
  - `interface` — green tones
  - `output`   — red tones
```

**Effect:** Every time Copilot generates documentation in this workspace, it automatically uses Mermaid diagrams with proper color-coding — without being asked.

### Instructions as Guardrails

The same file enforces pre-commit testing:

```markdown
## Pdf2Md Skill — Pre-Commit Testing

**Whenever you modify files under `.claude/skills/Pdf2Md-convert/`**,
you MUST run:

1. python -c "import ast; ..."       → Syntax OK
2. python test_watermark_extraction.py → All 7 tests passed
3. python test_watermark_integration.py → Integration test PASSED

**Do NOT commit if any test fails.**
```

**Effect:** Copilot will refuse to commit changes to skill files without running the full test suite first.

### Hands-On Exercise 1

**Create your own instruction file:**

1. Open `.github/copilot-instructions.md`
2. Add a rule at the bottom:
   ```markdown
   ## Code Style
   - Always use async/await instead of .then() chains
   - All Python functions must have type hints
   - Use descriptive variable names — no single letters except loop counters
   ```
3. Ask Copilot: *"Write a function that fetches data from an API and processes it"*
4. Verify it follows your rules (async/await, type hints, descriptive names)
5. Remove the rule and ask the same question — compare the difference

---

## Module 2: Skills & Agents

> **Goal:** Package domain expertise into reusable workflows with self-evaluation.

### Concept: Skills vs Agents

| | **Skills** | **Agents** |
|---|---|---|
| **What** | On-demand workflow with bundled scripts | Orchestrated persona with tool restrictions |
| **File** | `.github/skills/<name>/SKILL.md` | `.github/agents/<name>.agent.md` |
| **Activated** | When description keywords match the task | Via agent picker or subagent delegation |
| **Scope** | Single focused procedure | Multi-phase workflow |
| **Can invoke** | Its own bundled scripts | Skills, other agents, MCP servers |

> **Skills are the hands. Agents are the brain.**
> A skill knows *how* to do one thing well. An agent knows *when* to use which skill.

### Demo 2A: Math Compute Skill

A simple skill that computes mathematical expressions safely.

**File structure:**
```
.github/skills/math-compute/
├── SKILL.md              # Trigger: "calculate", "compute", "evaluate"
└── scripts/
    └── compute.py        # Safe AST-based math evaluator
```

**Try it — run in terminal:**
```powershell
python .github/skills/math-compute/scripts/compute.py "cos(60)*sin(35)"
# Expression: cos(60)*sin(35)
# Result:     0.2867882181755231

python .github/skills/math-compute/scripts/compute.py "sqrt(144) + 2^10"
# Expression: sqrt(144) + 2^10
# Result:     1036.0

python .github/skills/math-compute/scripts/compute.py "5! + comb(10,3)"
# Expression: 5! + comb(10,3)
# Result:     240

python .github/skills/math-compute/scripts/compute.py "pi * 3^2"
# Expression: pi * 3^2
# Result:     28.274333882308138
```

**Then ask Copilot:** *"compute cos(60)*sin(35)"* — it activates the skill because the description contains "compute".

### Demo 2B: Self-Evaluating Mermaid Skill

This is the key pattern: **generate → validate → score → refine**.

**File structure:**
```
.github/skills/mermaid-gen/
├── SKILL.md                     # Self-evaluation loop procedure
└── scripts/
    └── mermaid_validator.py     # Scores diagrams 0-10 on 9 checks
```

**The scoring criteria (9 checks, 10 points):**

| Check | Points | What It Measures |
|-------|--------|------------------|
| Syntax valid | 2 | No bracket mismatches |
| Has diagram type | 1 | `flowchart`, `sequenceDiagram`, etc. |
| Node count ≥ 3 | 1 | Minimum complexity |
| Edge count ≥ 2 | 1 | Nodes are connected |
| All nodes labeled | 1 | No empty `[""]` labels |
| No orphan nodes | 1 | Every node has ≥1 connection |
| Has styling | 1 | `classDef` or `style` directives |
| Subgraphs used | 1 | Grouping when ≥6 nodes |
| Description match | 1 | Key terms appear in diagram |

**Pass threshold: 7/10.** Below that → refine and re-validate.

**Try it — test a GOOD diagram:**
```powershell
python .github/skills/mermaid-gen/scripts/mermaid_validator.py validate `
  "flowchart TB
    A[User] -->|request| B[API Server]
    B --> C{Auth Check}
    C -->|valid| D[Process]
    C -->|invalid| E[Reject]
    D --> F[Response]
    classDef logic fill:#FF9800,color:#fff
    classDef interface fill:#4CAF50,color:#fff
    class A,B interface
    class C logic" `
  --description "user authentication request flow"
```

**Expected output:**
```
Score: 9/10 — PASS
  ✓ Syntax valid        ✓ Has diagram type (flowchart)
  ✓ Node count >= 3     ✓ Edge count >= 2
  ✓ All nodes labeled   ✓ No orphan nodes
  ✓ Has styling         ✗ Subgraphs (>= 6 nodes)
  ✓ Description match
```

**Test a BAD diagram to see refinement feedback:**
```powershell
python .github/skills/mermaid-gen/scripts/mermaid_validator.py validate `
  "A --> B" --description "complex authentication system"
```

**Expected output:**
```
Score: 2/10 — NEEDS REFINEMENT
  ✗ Syntax valid           ✗ Has diagram type
  ✗ Node count >= 3        ✗ Edge count >= 2
  ✗ All nodes labeled      ✗ Has styling
  ✗ Description match

Issues to fix:
  → No diagram type declaration found
  → Only 2 nodes found — add more components
  → Add descriptive labels
  → Missing description terms: authentication, complex, system
```

The skill uses this feedback to iteratively improve the diagram — up to 3 refinement rounds.

### Demo 2C: HLD Generator Agent

The agent orchestrates across multiple phases, invoking the mermaid skill.

**Files:**
```
.github/agents/hld-generator.agent.md    # Agent definition
.github/prompts/generate-hld.prompt.md   # Slash command shortcut
```

**Agent frontmatter:**
```yaml
description: 'High-Level Design document generator...'
tools: [read, search, edit, web]
```

**5-phase workflow:**
```
DISCOVER → search codebase for relevant files
OUTLINE  → structure document sections
DIAGRAM  → invoke mermaid-gen skill (self-evaluating!)
WRITE    → assemble markdown with all sections
REVIEW   → self-check every component is documented
```

**Try it in Copilot Chat:**
1. Switch to the `hld-generator` agent in the agent picker
2. Type: *"Create an HLD for the MICA orchestration layer"*
3. Or use the slash command: `/generate-hld the Redis embedding pipeline`

**What happens:**
- Agent searches `backend/orchestrator_factory.py`, `director_orchestrator.py`, etc.
- Generates architecture flowchart → passes to mermaid-gen → validated 9/10
- Builds component table from actual code
- Produces `output/hld_orchestration.md` with verified diagrams

### Hands-On Exercise 2

1. Run the mermaid validator against both the good and bad diagrams above
2. Ask Copilot: *"Create a flowchart of the MICA agent workflow"*
3. Observe the skill activation in Copilot's output
4. Try `/generate-hld` for your own project module

---

## Module 3: GitHub Copilot SDK

> **Goal:** Build a custom agentic app with function calling and multi-phase reasoning.

### Concept

The `@copilot-extensions/preview-sdk` lets you build Copilot Extensions — custom tools that integrate into Copilot Chat with LLM reasoning, function calling, and SSE streaming.

**Architecture:**
```
GitHub Copilot Chat (@your-agent)
       ↓ POST (SSE)
┌──────────────────────────────┐
│  Extension Server            │
│  ├─ SDK: verify, format SSE  │
│  ├─ GitHub Models API: LLM   │
│  └─ Local skills: subprocess │
└──────────────────────────────┘
```

### The Sample App

Located at: `sample_apps/copilot_native_orchestrator_studio/copilot_sdk_orchestrator/`

**Two variants:**

| File | Architecture | Phases |
|------|-------------|--------|
| `orchestrator.mjs` | Simple loop | query → tool_calls → execute → answer |
| `agentic_orchestrator.mjs` | Multi-phase | UNDERSTAND → PLAN → EXECUTE → REFLECT → SYNTHESIZE → EXPLAIN |

### Demo 3A: List Registered Tools

```powershell
cd sample_apps/copilot_native_orchestrator_studio/copilot_sdk_orchestrator
npm install
node orchestrator.mjs --list-tools
```

**Output — 6 AI skills as function-calling tools:**
```
🔧 6 registered skills:
  • analyze_image    — VLM visual analysis (OpenVINO)
  • generate_image   — Stable Diffusion generation
  • transcribe_audio — Whisper transcription (dual-engine)
  • video_to_pdf     — Video → PDF report
  • full_pipeline    — Cross-modal analyze → generate → evaluate loop
  • batch_process    — Directory batch processing
```

### Demo 3B: SDK Core Imports

```javascript
// The SDK provides both Extension protocol helpers
// and LLM reasoning primitives:

import {
  createAckEvent,          // Acknowledge receipt
  createTextEvent,         // Stream text via SSE
  createDoneEvent,         // Signal completion
  verifyRequestByKeyId,    // Verify Copilot signatures
  parseRequestBody,        // Parse incoming request
  getUserMessage,          // Extract user's message
} from "@copilot-extensions/preview-sdk";

// For the agentic variant:
import {
  prompt as sdkPrompt,    // LLM reasoning call
  getFunctionCalls,        // Parse tool_calls from response
} from "@copilot-extensions/preview-sdk";
```

### Demo 3C: Tool Definitions (Function Calling Schema)

```javascript
// Each skill = a tool the LLM can invoke
const SKILLS = [
  {
    name: "analyze_image",
    description: "Analyze an image using VLM on OpenVINO.",
    script: "run_agentic_multimodal_pipeline.py",
    parameters: {
      type: "object",
      properties: {
        image: {
          type: "string",
          description: "Path to the image file",
        },
        workflow: {
          type: "string",
          enum: ["comprehensive", "quick", "educational"],
        },
      },
      required: ["image"],
    },
  },
  // ... 5 more skills
];
```

**Key insight:** You define the schema — the LLM autonomously decides which tool to call based on the user's request.

### Demo 3D: Agentic Reasoning (6-Phase)

```javascript
// The agentic_orchestrator.mjs adds explainable reasoning:
// Phase 1: UNDERSTAND — Parse intent
// Phase 2: PLAN      — Create execution plan
// Phase 3: EXECUTE   — LLM chooses tools, we run them
// Phase 4: REFLECT   — Are goals met?
// Phase 5: SYNTHESIZE — Combine results
// Phase 6: EXPLAIN   — Human-readable reasoning report
```

```powershell
# Try the agentic variant with explain flag:
node agentic_orchestrator.mjs --list-tools
# 🔧 7 skills (includes video_qa)
```

### Hands-On Exercise 3

1. Run `node orchestrator.mjs --list-tools` — verify 6 tools appear
2. Read through `orchestrator.mjs` lines 1-50 (architecture comment)
3. Read the tool definition for `analyze_image` — note the JSON Schema
4. Compare `orchestrator.mjs` (simple loop) vs `agentic_orchestrator.mjs` (6-phase)
5. Discuss: When would you use simple vs agentic orchestration?

---

## Module 4: MCP — Model Context Protocol

> **Goal:** Connect Copilot to a Redis database with semantic search via MCP.

### Concept

MCP (Model Context Protocol) lets you expose external tools to Copilot through a simple subprocess protocol. No HTTP, no REST — just JSON-RPC over stdin/stdout.

```
VS Code reads .vscode/mcp.json
    → Launches your server as subprocess
    → Communicates via stdin/stdout
    → Copilot discovers tools automatically
    → Routes user questions to the right tool
```

### The Demo App

A self-contained knowledge base with 5 MCP tools:

```
sample_apps/mcp_knowledge_base/
├── mcp_kb_server.py      # MCP server (5 tools, ~350 lines)
└── seed_and_test.py       # Populates DB + runs search tests
```

**Tools exposed:**

| Tool | What It Does |
|------|-------------|
| `add_document` | Store a document with title, content, category |
| `search_documents` | Semantic search via cosine similarity |
| `list_documents` | List all docs with embedding status |
| `embed_all` | Generate embeddings for unindexed docs |
| `get_stats` | Total docs, embedded count, categories |

### Demo 4A: Seed the Knowledge Base

```powershell
cd AgenticDev_GHCP
python sample_apps/mcp_knowledge_base/seed_and_test.py
```

**Expected output:**
```
============================================================
MCP Knowledge Base — Seed & Test Demo
============================================================

--- Step 1: Adding 8 documents ---
  + Python Async/Await Patterns [python]
  + Redis Data Modeling Best Practices [database]
  + MCP Server Architecture [architecture]
  + Semantic Search with Embeddings [machine-learning]
  + Error Handling in FastAPI [python]
  + GitHub Copilot Extensions SDK [copilot]
  + Docker Multi-Stage Builds [devops]
  + Unit Testing Strategies [testing]

--- Step 2: Generating embeddings ---
  Embedded 8 documents.

--- Step 3: Semantic Search Tests ---

  Q: "How do I handle errors in Python web apps?"
     1. Error Handling in FastAPI (score: 0.381)
     2. Python Async/Await Patterns (score: 0.165)

  Q: "What is the best way to store data in Redis?"
     1. Semantic Search with Embeddings (score: 0.398)
     2. Redis Data Modeling Best Practices (score: 0.319)

  Q: "How does MCP protocol work?"
     1. MCP Server Architecture (score: 0.266)
```

### Demo 4B: The MCP Server Code (Key Patterns)

**1. Tool Definition:**
```python
from mcp.server import Server
from mcp.types import Tool, TextContent

app = Server("knowledge-base")

@app.list_tools()
async def list_tools():
    return [
        Tool(
            name="search_documents",
            description="Semantic search over the knowledge base",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language search query",
                    },
                    "top_k": {
                        "type": "integer",
                        "default": 5,
                    },
                },
                "required": ["query"],
            },
        ),
    ]
```

**2. Tool Handler:**
```python
@app.call_tool()
async def call_tool(name: str, arguments: dict):
    if name == "search_documents":
        query_vec = embed_text(arguments["query"])
        # cosine similarity against all stored vectors
        results = search_documents(arguments["query"])
        return [TextContent(type="text", text=format_results(results))]
```

**3. Embedding Engine (lightweight, no ML model):**
```python
def embed_text(text: str) -> list[float]:
    """TF-IDF-style 256-dim vector — runs anywhere."""
    tokens = tokenize(text)
    vec = [0.0] * 256
    for word, count in Counter(tokens).items():
        idx = VOCAB_INDEX.get(word)
        if idx is not None:
            vec[idx] = 1.0 + math.log(count)
    # L2 normalize
    norm = math.sqrt(sum(v * v for v in vec))
    return [v / norm for v in vec] if norm > 0 else vec
```

**4. VS Code Configuration (`.vscode/mcp.json`):**
```json
{
  "servers": {
    "knowledge-base": {
      "command": "python",
      "args": ["sample_apps/mcp_knowledge_base/mcp_kb_server.py"]
    }
  }
}
```

### Demo 4C: Use via Copilot Chat

After seeding, restart VS Code to activate the MCP server. Then in Copilot Chat:

| You type... | MCP tool called | What happens |
|-------------|----------------|--------------|
| *"How many documents are stored?"* | `get_stats` | Returns count + categories |
| *"Find docs about error handling"* | `search_documents` | Semantic search → ranked results |
| *"Add a doc about React hooks best practices"* | `add_document` | Stores + auto-embeds |
| *"List all Python documents"* | `list_documents` | Filtered by category |
| *"Embed any new documents"* | `embed_all` | Indexes unembedded entries |

Copilot automatically routes to the right tool based on your natural language.

### Comparison: Demo vs Production

| Aspect | Demo (`mcp_kb_server.py`) | Production (`mcp_mica_redis_server.py`) |
|--------|--------------------------|----------------------------------------|
| Embedding | TF-IDF (256-dim, no deps) | all-MiniLM-L6-v2 via OpenVINO (384-dim) |
| Content | Text documents | Multi-modal (image + audio + text) |
| Tools | 5 (CRUD + search) | 6 (+ `ask_images` Q&A) |
| Model | None required | Requires sentence-transformers model |
| Use case | Course demo | Production media gallery |

### Hands-On Exercise 4

1. Run `python sample_apps/mcp_knowledge_base/seed_and_test.py` — verify 8 docs seeded
2. Restart VS Code (or reload window) to activate the MCP server
3. In Copilot Chat: *"How many documents are stored?"*
4. In Copilot Chat: *"Search for documents about semantic search"*
5. In Copilot Chat: *"Add a document titled 'WebSocket Best Practices' about real-time communication patterns"*
6. In Copilot Chat: *"Search for real-time"* — verify the new doc appears

---

## Summary: The Four Primitives

```mermaid
flowchart TB
    subgraph Always-On
        I[Instructions] -->|shapes| B[Copilot Behavior]
    end
    subgraph On-Demand
        SK[Skills] -->|executes| W[Workflows]
        AG[Agents] -->|orchestrates| SK
        AG -->|connects| MCP[MCP Servers]
    end
    U[Developer] -->|configures| I
    U -->|invokes| AG
    MCP -->|exposes| DB[(Redis / APIs / Data)]

    classDef interface fill:#2E7D32,color:#fff
    classDef logic fill:#E65100,color:#fff
    classDef register fill:#1565C0,color:#fff
    class U interface
    class I,SK,AG register
    class W,B,MCP logic
```

| Primitive | File | Purpose | Key Insight |
|-----------|------|---------|-------------|
| **Instructions** | `copilot-instructions.md` | Project conventions | Always-on system prompt |
| **Skills** | `SKILL.md` + scripts | Repeatable workflows | Self-evaluating with test loops |
| **Agents** | `.agent.md` | Multi-phase orchestration | Invoke skills + agents + MCP |
| **MCP** | `mcp.json` + server | External data integration | Copilot auto-routes questions |

### Files Created in This Course

```
.github/
├── copilot-instructions.md          # Module 1 (pre-existing)
├── skills/
│   ├── math-compute/
│   │   ├── SKILL.md                 # Module 2A
│   │   └── scripts/compute.py
│   └── mermaid-gen/
│       ├── SKILL.md                 # Module 2B
│       └── scripts/mermaid_validator.py
├── agents/
│   └── hld-generator.agent.md       # Module 2C
└── prompts/
    └── generate-hld.prompt.md       # Module 2C

sample_apps/
├── copilot_sdk_orchestrator/        # Module 3
│   ├── orchestrator.mjs
│   └── agentic_orchestrator.mjs
└── mcp_knowledge_base/              # Module 4
    ├── mcp_kb_server.py
    └── seed_and_test.py

.vscode/mcp.json                     # Module 4 config
output/agents_vs_skills.md           # Reference doc
Agentic_Development_Copilot_Course.pptx  # Slide deck
```
