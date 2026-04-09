# Agents vs Skills in GitHub Copilot

## At a Glance

| | **Skills** | **Agents** |
|---|---|---|
| **What** | On-demand workflow with bundled scripts | Orchestrated persona with tool restrictions |
| **File** | `.github/skills/<name>/SKILL.md` | `.github/agents/<name>.agent.md` |
| **Activated** | When description keywords match the task | Via agent picker or subagent delegation |
| **Scope** | Single focused procedure | Multi-phase workflow across multiple tools |
| **Can invoke** | Its own bundled scripts | Skills, other agents, MCP servers |
| **Self-evaluates** | Yes — built-in validation loops | Yes — review phase checks its own output |
| **Example** | `mermaid-gen`: generate → validate → refine | `hld-generator`: discover → outline → diagram → write → review |

## How They Work Together

```mermaid
flowchart TB
    subgraph Skills[Skills - On-Demand Workflows]
        S1[SKILL.md] -->|defines| S2[Procedure Steps]
        S2 -->|references| S3[Bundled Scripts]
        S2 -->|references| S4[Templates and Assets]
        S3 -->|executes| S5[Self-Evaluation Loop]
        S5 -->|score < 7| S2
        S5 -->|score >= 7| S6[Final Output]
    end
    subgraph Agents[Agents - Orchestrated Personas]
        A1[agent.md] -->|configures| A2[Tool Restrictions]
        A1 -->|configures| A3[Role and Constraints]
        A3 -->|guides| A4[Multi-Phase Workflow]
        A4 -->|invokes| A5[Skills]
        A4 -->|invokes| A6[Other Agents]
        A4 -->|uses| A7[MCP Servers]
    end
    U[User Request] -->|activates| Skills
    U -->|delegates to| Agents
    A5 -->|loads| S1

    classDef interface fill:#2E7D32,color:#fff
    classDef logic fill:#E65100,color:#fff
    classDef output fill:#C62828,color:#fff
    classDef register fill:#1565C0,color:#fff
    class U interface
    class S1,A1 register
    class S2,S5,A3,A4 logic
    class S6 output
```

## When to Use Which

**Use a Skill when:**
- You have a repeatable procedure (generate diagram, compute formula, convert file)
- The task needs bundled assets (scripts, templates, reference docs)
- You want a self-evaluation loop baked into the workflow
- Example: *"Create a Mermaid diagram from this description"* → `mermaid-gen` skill

**Use an Agent when:**
- The task requires multiple phases with different capabilities
- You need to restrict which tools are available (read-only research vs full edit)
- The workflow orchestrates across skills, MCP servers, and subagents
- Example: *"Generate an HLD for the auth system"* → `hld-generator` agent calls `mermaid-gen` skill

## Live Example from This Workspace

### The Skill: `mermaid-gen`

```
.github/skills/mermaid-gen/
├── SKILL.md                    # Procedure + quality criteria
└── scripts/
    └── mermaid_validator.py    # Scores diagrams 0-10
```

The skill defines a **generate → validate → refine** loop:

```bash
# Validator scores the diagram on 9 quality checks
$ python .github/skills/mermaid-gen/scripts/mermaid_validator.py \
    validate "flowchart TB ..." --description "auth flow"

Score: 9/10 — PASS
  ✓ Syntax valid        ✓ Node count >= 3
  ✓ Edge count >= 2     ✓ All nodes labeled
  ✓ No orphan nodes     ✓ Has styling
  ✗ Subgraphs           ✓ Description match
```

### The Agent: `hld-generator`

```yaml
# .github/agents/hld-generator.agent.md (frontmatter)
description: 'High-Level Design document generator...'
tools: [read, search, edit, web]
```

The agent runs 5 phases and **calls the skill** for diagrams:

```
Phase 1: DISCOVER → search codebase for relevant files
Phase 2: OUTLINE  → structure the document sections
Phase 3: DIAGRAM  → invoke mermaid-gen skill (self-evaluating)
Phase 4: WRITE    → assemble markdown with all sections
Phase 5: REVIEW   → self-check: every component documented?
```

### The Prompt: `generate-hld`

```yaml
# .github/prompts/generate-hld.prompt.md
description: 'Generate a High-Level Design document...'
agent: 'hld-generator'
```

Type `/generate-hld the Redis embedding pipeline` in chat — it routes to the agent, which invokes the skill.

## The Key Insight

> **Skills are the hands. Agents are the brain.**
>
> A skill knows *how* to do one thing well (generate a diagram, compute a formula).
> An agent knows *when* to use which skill and *how* to combine results into a coherent output.
