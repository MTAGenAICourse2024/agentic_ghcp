---
description: 'Generate a High-Level Design document for a system or feature. Analyzes the codebase, produces architecture diagrams, component tables, and data flows.'
agent: 'hld-generator'
argument-hint: 'System or feature to design, e.g. "the Redis embedding pipeline"'
---

Create a High-Level Design document for: {{ input }}

## Requirements

1. **Analyze the codebase** — search for all files related to the topic
2. **Architecture diagram** — Mermaid flowchart with labeled components and classDef styling
3. **Component table** — Name, Purpose, Technology, Key Files
4. **Data flow diagram** — Mermaid sequence diagram for the primary use case
5. **Design decisions** — Why were key technical choices made (evidence from code)
6. **Self-evaluate** — Verify all diagrams render, all components are documented, no orphan nodes

Save the output as `output/hld_{{ input | slugify }}.md`
