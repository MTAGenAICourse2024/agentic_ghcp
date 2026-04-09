---
name: mermaid-gen
description: 'Generate and validate Mermaid diagrams from text descriptions. Self-evaluating: generates a diagram, validates syntax, checks quality (node count, connections, labels), scores it, and refines until quality threshold is met. Use when the user asks to create a flowchart, sequence diagram, class diagram, or any Mermaid diagram from a description. Triggers on: mermaid, flowchart, diagram, sequence diagram, generate diagram, visualize architecture, draw flow.'
argument-hint: 'A description of the diagram to generate, e.g. "user login authentication flow"'
---

# Self-Evaluating Mermaid Diagram Generator

## Purpose

Generate high-quality Mermaid diagrams from natural language descriptions using an
**iterative self-evaluation loop**: Generate → Validate → Score → Refine → Re-validate.

This skill demonstrates the **agentic self-evaluation pattern** — the output is not
accepted on the first attempt. Instead, it goes through automated quality checks and
is refined until it meets a minimum quality bar.

## When to Use
- User asks for a flowchart, sequence diagram, or architecture diagram
- Converting a text description into a visual Mermaid diagram
- Documenting code flows, API sequences, or system architectures
- Any request containing "mermaid", "flowchart", "diagram", "visualize"

## The Self-Evaluation Loop

```
┌─────────────┐
│  1. GENERATE │ ← Create initial Mermaid from description
└──────┬──────┘
       ▼
┌─────────────┐
│  2. VALIDATE │ ← Check syntax (does it parse?)
└──────┬──────┘
       ▼
┌─────────────┐
│  3. SCORE    │ ← Quality metrics (nodes, edges, labels, style)
└──────┬──────┘
       ▼
   Score ≥ 7?
   ┌──┴──┐
   │ YES  │ NO ──→ 4. REFINE ──→ back to VALIDATE
   └──┬───┘        (fix issues identified in scoring)
      ▼
┌─────────────┐
│  5. OUTPUT   │ ← Final validated diagram + quality report
└─────────────┘
```

Max refinement iterations: 3 (prevents infinite loops).

## Procedure

### Step 1: Generate Initial Diagram

Based on the user's description, create a Mermaid diagram following these conventions
(from the workspace's copilot-instructions.md):

- `flowchart TB` for block/architecture diagrams
- `sequenceDiagram` for protocol/communication flows
- `classDef` for color-coding:
  - `register` → blue tones
  - `logic` → orange tones
  - `interface` → green tones
  - `output` → red tones

### Step 2: Validate & Score

Run the validator script:

```bash
python .github/skills/mermaid-gen/scripts/mermaid_validator.py validate "MERMAID_CODE"
```

Or from a file:

```bash
python .github/skills/mermaid-gen/scripts/mermaid_validator.py validate-file diagram.mmd
```

The validator checks and scores (0-10):

| Check | Points | What It Measures |
|-------|--------|------------------|
| Syntax valid | 2 | Parses without errors |
| Has diagram type | 1 | flowchart, sequence, class, etc. |
| Node count ≥ 3 | 1 | Minimum meaningful complexity |
| Edge count ≥ 2 | 1 | Nodes are actually connected |
| All nodes labeled | 1 | No empty `A[""]` labels |
| No orphan nodes | 1 | Every node has ≥1 connection |
| Has styling | 1 | classDef or style directives |
| Subgraphs used | 1 | Logical grouping (when ≥6 nodes) |
| Description match | 1 | Key terms from description appear |

**Pass threshold: 7/10**

### Step 3: Refine (if score < 7)

The validator outputs specific issues. Fix them:
- "Orphan node: C" → Add a connection to/from C
- "Missing labels" → Add descriptive text in brackets
- "No styling" → Add classDef directives
- "Low node count" → Add missing concepts from description

### Step 4: Output

Return:
1. The final Mermaid code block
2. The quality report (score + checks)
3. Embed in markdown with the workspace's collapsible pattern

## Example

**Input:** "User authentication flow with login, MFA, and session management"

**Generated + Validated Output:**

```mermaid
flowchart TB
    A[User] -->|enters credentials| B[Login Form]
    B --> C{Validate Credentials}
    C -->|invalid| D[Error Message]
    D --> B
    C -->|valid| E{MFA Enabled?}
    E -->|yes| F[Send MFA Code]
    F --> G[Verify MFA]
    G -->|fail| D
    G -->|pass| H[Create Session]
    E -->|no| H
    H --> I[Set JWT Token]
    I --> J[Redirect to Dashboard]

    classDef interface fill:#4CAF50,color:#fff
    classDef logic fill:#FF9800,color:#fff
    classDef output fill:#F44336,color:#fff

    class A,B,F interface
    class C,E,G logic
    class D,J output
```

**Quality Report:** 10/10 ✓ — Syntax valid, 10 nodes, 11 edges, all labeled,
no orphans, styled, description terms matched (login, MFA, session).
