# AgenticDev_GHCP — Agentic Development with GitHub Copilot

Hands-on code samples for the **Agentic Development with GitHub Copilot in VS Code** course.

Four modules covering Instructions, Skills, Copilot SDK, and MCP — each with runnable demos.

## Repository Structure

```
.github/
├── copilot-instructions.md              # Module 1: Workspace-level instructions
├── skills/
│   ├── math-compute/                    # Module 2A: Simple skill
│   │   ├── SKILL.md
│   │   └── scripts/compute.py
│   └── mermaid-gen/                     # Module 2B: Self-evaluating skill
│       ├── SKILL.md
│       └── scripts/mermaid_validator.py
├── agents/
│   └── hld-generator.agent.md           # Module 2C: Multi-phase agent
└── prompts/
    └── generate-hld.prompt.md           # Module 2C: Slash command

.vscode/
└── mcp.json                             # Module 4: MCP server config

sample_apps/
├── copilot_sdk_orchestrator/            # Module 3: Copilot Extensions SDK
│   ├── orchestrator.mjs                 #   Simple loop orchestrator
│   ├── agentic_orchestrator.mjs         #   6-phase reasoning orchestrator
│   └── package.json
└── mcp_knowledge_base/                  # Module 4: MCP demo
    ├── mcp_kb_server.py                 #   Redis + semantic search MCP server
    └── seed_and_test.py                 #   Seed DB + run search tests

docs/
├── course_demo.md                       # Full course walkthrough
└── agents_vs_skills.md                  # Agents vs Skills reference
```

## Quick Start

### Prerequisites

- VS Code with GitHub Copilot extension
- Node.js 18+
- Python 3.10+
- Redis server (for Module 4)
- GitHub CLI (`gh`) — [install guide](https://cli.github.com/)

### GitHub Copilot SDK Authentication (Module 3)

The Copilot SDK orchestrators call the **GitHub Models API** for LLM inference. Authentication is resolved in order:

1. **`gh` CLI** (preferred) — run `gh auth login` once, the code calls `gh auth token` automatically
2. **`GITHUB_TOKEN` env var** — set in your shell or in a `.env` file inside `sample_apps/copilot_native_orchestrator_studio/copilot_sdk_orchestrator/`

Your token needs the **`models:read`** scope. To add it via `gh`:

```bash
gh auth refresh --scopes models:read
```

Or generate a fine-grained PAT at https://github.com/settings/tokens with **Models → Read** permission.

### Setup

```bash
# Clone this repo
git clone <repo-url> && cd AgenticDev_GHCP

# Module 3: Copilot SDK
cd sample_apps/copilot_native_orchestrator_studio/copilot_sdk_orchestrator
npm install
node orchestrator.mjs --list-tools      # expect 6 tools
node agentic_orchestrator.mjs --list-tools  # expect 7 tools
cd ../..

# Module 4: MCP Knowledge Base
pip install mcp redis
redis-server &  # start Redis (Windows: start redis-server in a separate terminal)
python sample_apps/mcp_knowledge_base/seed_and_test.py
```

Open the `AgenticDev_GHCP` folder in VS Code — Copilot will auto-discover:
- Instructions from `.github/copilot-instructions.md`
- Skills from `.github/skills/`
- Agents from `.github/agents/`
- MCP servers from `.vscode/mcp.json`

## Module 1: Copilot Instructions

**Goal:** Customize Copilot behavior with project-level rules.

Open `.github/copilot-instructions.md` — these rules are **always active**. Try asking Copilot to generate documentation and observe it auto-applies Mermaid diagram conventions.

```
# Key sections in copilot-instructions.md:
- Diagram Preferences (prefer Mermaid)
- Mermaid Diagram Standards (classDef color coding)
- Pre-commit Testing (enforced test checklists)
```

## Module 2: Skills & Agents

### 2A: Math Compute Skill

```bash
python .github/skills/math-compute/scripts/compute.py "cos(60)*sin(35)"
# Result: 0.2867882181755231

python .github/skills/math-compute/scripts/compute.py "sqrt(144) + 2^10"
# Result: 1036.0

python .github/skills/math-compute/scripts/compute.py "5! + comb(10,3)"
# Result: 240
```

Or ask Copilot: *"compute pi * 3^2"*

### 2B: Self-Evaluating Mermaid Skill

```bash
# Good diagram → PASS (9/10)
python .github/skills/mermaid-gen/scripts/mermaid_validator.py validate \
  "flowchart TB
    A[User] -->|request| B[API Server]
    B --> C{Auth Check}
    C -->|valid| D[Process]
    C -->|invalid| E[Reject]
    D --> F[Response]
    classDef logic fill:#FF9800,color:#fff
    class C logic" \
  --description "user authentication request flow"

# Bad diagram → NEEDS REFINEMENT (2/10)
python .github/skills/mermaid-gen/scripts/mermaid_validator.py validate \
  "A --> B" --description "complex authentication system"
```

### 2C: HLD Generator Agent

The HLD Generator demonstrates a **three-layer architecture** that separates persona, task entry points, and execution logic:

| Layer | Location | Purpose | Consumed By |
|-------|----------|---------|-------------|
| **Agent** | `.github/agents/hld-generator.agent.md` | Persona + orchestration logic (5-phase workflow: Discover → Outline → Diagram → Write → Review) | GitHub Copilot Chat |
| **Prompts** | `.github/prompts/generate-hld.prompt.md` | Reusable task-specific entry point with `{{ input }}` parameter | Copilot Chat (`/generate-hld` slash command) |
| **Skills** | `.github/skills/mermaid-gen/` | Executable Python scripts for diagram generation and self-validation | Agent runtime (called by the agent during the Diagram phase) |

- **Agent** defines *who* (an expert software architect) and *how* (the 5-phase workflow with self-evaluation checks).
- **Prompt** defines *what* — a parameterized template users invoke via `/generate-hld <topic>`.
- **Skill** provides the *tools* — the mermaid validator that the agent calls to score and refine diagrams.

In Copilot Chat, switch to the `hld-generator` agent or use `/generate-hld`.

## Module 3: GitHub Copilot SDK

```bash
cd sample_apps/copilot_native_orchestrator_studio/copilot_sdk_orchestrator
npm install
node orchestrator.mjs --list-tools          # 6 tools
node agentic_orchestrator.mjs --list-tools  # 7 tools (6-phase reasoning)
```

Key concepts in the code:
- `orchestrator.mjs` — simple query → tool_calls → execute → answer loop
- `agentic_orchestrator.mjs` — UNDERSTAND → PLAN → EXECUTE → REFLECT → SYNTHESIZE → EXPLAIN

## Module 4: MCP — Model Context Protocol

```bash
# Start Redis, then seed the knowledge base
pip install mcp redis
python sample_apps/mcp_knowledge_base/seed_and_test.py
```

Restart VS Code. The MCP server auto-launches via `.vscode/mcp.json`. Ask Copilot:
- *"How many documents are stored?"* → `get_stats`
- *"Search for documents about error handling"* → `search_documents`
- *"Add a doc about React hooks"* → `add_document`

## Demo Scenarios

Ready-made prompts to paste into Copilot Chat and see each module in action.

### Sequence Diagram — Instructions + Skill in Action

This demo showcases **two modules working together**:

1. **Copilot Instructions** (Module 1) — The workspace-level rules in `.github/copilot-instructions.md` tell Copilot to *prefer Mermaid diagrams* and follow specific standards (`sequenceDiagram` for communication flows, `classDef` color-coding). When you ask for "a diagram", Copilot automatically chooses Mermaid — no need to specify the format.

2. **Mermaid-Gen Skill** (Module 2B) — Once Copilot decides to generate Mermaid, the `mermaid-gen` skill activates its **self-evaluating loop**: Generate → Validate → Score → Refine. The skill calls the validator script, checks the score against a 7/10 threshold, and iterates up to 3 times until quality passes. You get a validated diagram, not a first draft.

**Try it** — paste this prompt into Copilot Chat:

> Generate a sequence diagram for a coffee shop order with three participants: Customer, Cashier, and Barista.
>
> Flow:
> 1. Customer orders a latte from the Cashier
> 2. Cashier asks for size; Customer says Medium
> 3. Cashier states the price ($4.50) and collects payment
> 4. Cashier gives a receipt and passes the order to the Barista
> 5. Barista prepares the drink and calls the Customer to pick it up

Notice: you asked for "a sequence diagram" — not "a Mermaid sequence diagram". The **instructions** made the Mermaid choice. The **skill** validated the output.

### Math Computation (Math Skill)

The `math-compute` skill handles trig, logarithms, combinatorics, factorials, and more — all with degrees as the default angle unit.

**Basic trig:**
> Compute cos(60) * sin(35)

**Chained operations — logarithms + powers:**
> Calculate log(1000) + 2^10 - sqrt(256)

**Factorials and combinatorics — how many 5-card poker hands?**
> Compute comb(52, 5)

**Inverse trig — what angle has a sine of 0.5?**
> Evaluate asin(0.5) + acos(0.5)

**Nested functions — natural log of e raised to a power:**
> Calculate ln(e^5) * ceil(3.2) + floor(7.9)

**Hyperbolic functions — signal processing formula:**
> Compute (sinh(2) + cosh(2)) / e^2

**Multi-step engineering formula — decibel conversion:**
> Calculate 10 * log(50/0.001)

### High-Level Design (HLD Agent + Prompt + Skill)

This demo exercises all three layers of the HLD architecture working together:

1. **Prompt** (`/generate-hld`) — provides the parameterized entry point
2. **Agent** (`hld-generator`) — runs the 5-phase workflow: Discover → Outline → Diagram → Write → Review
3. **Skill** (`mermaid-gen`) — validates each generated diagram through the self-evaluation loop

**Try it** — paste this prompt into Copilot Chat:

> Create an HLD for the MCP Knowledge Base server in `sample_apps/mcp_knowledge_base/`

**What the agent produces:**

| Output | Description |
|--------|-------------|
| Architecture diagram | Mermaid `flowchart TB` with 4 subgraphs (IDE, MCP Server, Embedding Engine, Redis), 15 nodes, `classDef` color-coding |
| Data flow diagram | Mermaid `sequenceDiagram` showing Add Document and Semantic Search flows with actual Redis commands |
| Component table | 12 components mapped to specific files and line numbers |
| Design decisions | 6 decisions traced to code evidence (stdio over HTTP, TF-IDF over ML, auto-embed on add, etc.) |
| API contracts | All 5 MCP tools with parameter schemas matching `list_tools()` definitions |

See the generated output: [`output/hld_mcp-knowledge-base-server.md`](output/hld_mcp-knowledge-base-server.md)

The agent **self-evaluated** before delivering: verified all diagram nodes appear in the component table, all data flows match actual code paths, and no placeholder text remains.

### MCP Knowledge Base

> Search for documents about error handling

## Course Materials

- [Full Course Walkthrough](docs/course_demo.md)
- [Agents vs Skills Comparison](docs/agents_vs_skills.md)

## License

Course samples for educational purposes.
