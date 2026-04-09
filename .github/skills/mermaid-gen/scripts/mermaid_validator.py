#!/usr/bin/env python3
"""
Mermaid Diagram Validator & Scorer

Self-evaluation engine for the mermaid-gen skill.
Parses Mermaid syntax, checks quality metrics, and returns a score (0-10).

Usage:
    python mermaid_validator.py validate "flowchart TB\n  A-->B"
    python mermaid_validator.py validate-file diagram.mmd
    python mermaid_validator.py validate-file diagram.mmd --description "auth login flow"
"""

import re
import sys
import json


# ── Diagram type detection ──────────────────────────────────────────

DIAGRAM_TYPES = [
    "flowchart", "graph", "sequenceDiagram", "classDiagram",
    "stateDiagram", "erDiagram", "gantt", "pie", "gitgraph",
    "mindmap", "timeline", "sankey", "quadrantChart", "block",
]

DIAGRAM_RE = re.compile(
    r"^\s*(" + "|".join(DIAGRAM_TYPES) + r")\b",
    re.IGNORECASE | re.MULTILINE,
)


def detect_type(code: str) -> str | None:
    """Detect which Mermaid diagram type is used."""
    m = DIAGRAM_RE.search(code)
    return m.group(1) if m else None


# ── Node & edge extraction (flowchart/graph) ────────────────────────

NODE_DEF_RE = re.compile(
    r'([A-Za-z_][\w]*)\s*[\[\(\{"\|>]',
)

EDGE_PATTERNS = [
    # A -->|label| B  or  A --> B  (handles A[Label] --> B[Label])
    re.compile(r'([A-Za-z_][\w]*)(?:\s*[\[\(\{][^\]\)\}]*[\]\)\}])?\s*-->(?:\|[^|]*\|)?\s*([A-Za-z_][\w]*)'),
    # A ==>|label| B
    re.compile(r'([A-Za-z_][\w]*)(?:\s*[\[\(\{][^\]\)\}]*[\]\)\}])?\s*==>(?:\|[^|]*\|)?\s*([A-Za-z_][\w]*)'),
    # A ---|label| B
    re.compile(r'([A-Za-z_][\w]*)(?:\s*[\[\(\{][^\]\)\}]*[\]\)\}])?\s*---(?:\|[^|]*\|)?\s*([A-Za-z_][\w]*)'),
    # A -.->|label| B
    re.compile(r'([A-Za-z_][\w]*)(?:\s*[\[\(\{][^\]\)\}]*[\]\)\}])?\s*-\.->(?:\|[^|]*\|)?\s*([A-Za-z_][\w]*)'),
    # A -.- B
    re.compile(r'([A-Za-z_][\w]*)(?:\s*[\[\(\{][^\]\)\}]*[\]\)\}])?\s*-\.-\s*([A-Za-z_][\w]*)'),
]

LABEL_RE = re.compile(
    r'([A-Za-z_][\w]*)\s*'
    r'[\[\(\{]'
    r'["\[]?'
    r'([^"\]\)\}\>]*?)'
    r'["\]]?'
    r'[\]\)\}]',
)

CLASSDEF_RE = re.compile(r"classDef\s+\w+", re.IGNORECASE)
STYLE_RE = re.compile(r"style\s+\w+", re.IGNORECASE)
SUBGRAPH_RE = re.compile(r"subgraph\s+", re.IGNORECASE)
CLASS_ASSIGN_RE = re.compile(r"class\s+\w+", re.IGNORECASE)


def extract_nodes(code: str) -> set[str]:
    """Extract all node IDs from flowchart code."""
    nodes = set()
    for line in code.splitlines():
        line = line.strip()
        if not line or line.startswith("%%") or line.startswith("classDef") or line.startswith("class "):
            continue
        # Strip pipe-label content before scanning for nodes
        clean_line = re.sub(r'\|[^|]*\|', '--', line)
        # From edge definitions
        for pat in EDGE_PATTERNS:
            for m in pat.finditer(line):
                nodes.add(m.group(1))
                nodes.add(m.group(2))
        # From node definitions (on cleaned line to avoid false matches)
        for m in NODE_DEF_RE.finditer(clean_line):
            nodes.add(m.group(1))
    # Remove diagram keywords
    nodes -= {"flowchart", "graph", "subgraph", "end", "style", "classDef", "class",
              "TB", "TD", "BT", "RL", "LR"}
    return nodes


def extract_edges(code: str) -> list[tuple[str, str]]:
    """Extract all (source, target) edges."""
    edges = []
    skip_kw = {"flowchart", "graph", "subgraph", "end", "classDef", "class", "style"}
    for line in code.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("%"):
            continue
        if any(stripped.startswith(k) for k in ("classDef", "class ", "style ")):
            continue
        for pat in EDGE_PATTERNS:
            for m in pat.finditer(stripped):
                src, tgt = m.group(1), m.group(2)
                if src not in skip_kw and tgt not in skip_kw:
                    edges.append((src, tgt))
    return edges


def extract_labels(code: str) -> dict[str, str]:
    """Extract node_id → label text mapping."""
    labels = {}
    for m in LABEL_RE.finditer(code):
        node_id = m.group(1)
        label = m.group(2).strip()
        if node_id not in {"flowchart", "graph", "subgraph", "classDef", "class", "style"}:
            labels[node_id] = label
    return labels


def find_orphans(nodes: set[str], edges: list[tuple[str, str]]) -> set[str]:
    """Find nodes with zero connections."""
    connected = set()
    for src, tgt in edges:
        connected.add(src)
        connected.add(tgt)
    return nodes - connected


# ── Syntax validation ───────────────────────────────────────────────

BRACKET_PAIRS = {"(": ")", "[": "]", "{": "}"}


def check_syntax(code: str) -> list[str]:
    """Check for common syntax errors. Returns list of issues."""
    issues = []

    # Check diagram type
    if not detect_type(code):
        issues.append("No diagram type declaration found (e.g., 'flowchart TB')")

    # Check bracket balancing in node definitions
    for i, line in enumerate(code.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("%%"):
            continue
        # Simple bracket balance check
        stack = []
        for ch in stripped:
            if ch in BRACKET_PAIRS:
                stack.append(BRACKET_PAIRS[ch])
            elif ch in BRACKET_PAIRS.values():
                if stack and stack[-1] == ch:
                    stack.pop()

    # Check subgraph/end balance
    subgraph_count = len(SUBGRAPH_RE.findall(code))
    end_count = sum(1 for line in code.splitlines() if line.strip().lower() == "end")
    if subgraph_count != end_count:
        issues.append(f"Unbalanced subgraph/end: {subgraph_count} subgraphs but {end_count} 'end' keywords")

    # Check for empty labels
    if re.search(r'\[\s*"\s*"\s*\]|\[\s*\]', code):
        issues.append("Empty label found: ['\"\"'] or []")

    return issues


# ── Scoring ─────────────────────────────────────────────────────────

def score_diagram(code: str, description: str = "") -> dict:
    """
    Score a Mermaid diagram on 10 quality criteria.
    Returns dict with score, max_score, checks, and issues.
    """
    checks = []
    issues = []
    total = 0

    # 1. Syntax valid (2 points)
    syntax_issues = check_syntax(code)
    if not syntax_issues:
        checks.append(("Syntax valid", 2, 2, "PASS"))
        total += 2
    else:
        checks.append(("Syntax valid", 0, 2, "FAIL"))
        issues.extend(syntax_issues)

    # 2. Has diagram type (1 point)
    dtype = detect_type(code)
    if dtype:
        checks.append(("Has diagram type", 1, 1, f"PASS ({dtype})"))
        total += 1
    else:
        checks.append(("Has diagram type", 0, 1, "FAIL"))
        issues.append("Add a diagram type declaration")

    # 3. Node count >= 3 (1 point)
    nodes = extract_nodes(code)
    if len(nodes) >= 3:
        checks.append(("Node count >= 3", 1, 1, f"PASS ({len(nodes)} nodes)"))
        total += 1
    else:
        checks.append(("Node count >= 3", 0, 1, f"FAIL ({len(nodes)} nodes)"))
        issues.append(f"Only {len(nodes)} nodes found — add more components")

    # 4. Edge count >= 2 (1 point)
    edges = extract_edges(code)
    if len(edges) >= 2:
        checks.append(("Edge count >= 2", 1, 1, f"PASS ({len(edges)} edges)"))
        total += 1
    else:
        checks.append(("Edge count >= 2", 0, 1, f"FAIL ({len(edges)} edges)"))
        issues.append(f"Only {len(edges)} connections — nodes should be connected")

    # 5. All nodes labeled (1 point)
    labels = extract_labels(code)
    unlabeled = nodes - set(labels.keys())
    empty_labels = [k for k, v in labels.items() if not v]
    if not unlabeled and not empty_labels:
        checks.append(("All nodes labeled", 1, 1, "PASS"))
        total += 1
    else:
        detail = []
        if unlabeled:
            detail.append(f"unlabeled: {', '.join(sorted(unlabeled))}")
        if empty_labels:
            detail.append(f"empty labels: {', '.join(empty_labels)}")
        checks.append(("All nodes labeled", 0, 1, f"FAIL ({'; '.join(detail)})"))
        issues.append(f"Add descriptive labels: {'; '.join(detail)}")

    # 6. No orphan nodes (1 point)
    orphans = find_orphans(nodes, edges)
    if not orphans:
        checks.append(("No orphan nodes", 1, 1, "PASS"))
        total += 1
    else:
        checks.append(("No orphan nodes", 0, 1, f"FAIL (orphans: {', '.join(sorted(orphans))})"))
        issues.append(f"Orphan nodes (no connections): {', '.join(sorted(orphans))}")

    # 7. Has styling (1 point)
    has_classdef = bool(CLASSDEF_RE.search(code))
    has_style = bool(STYLE_RE.search(code))
    has_class_assign = bool(CLASS_ASSIGN_RE.search(code))
    if has_classdef or has_style:
        checks.append(("Has styling", 1, 1, "PASS"))
        total += 1
    else:
        checks.append(("Has styling", 0, 1, "FAIL"))
        issues.append("Add classDef or style directives for visual clarity")

    # 8. Subgraphs used when >= 6 nodes (1 point)
    has_subgraph = bool(SUBGRAPH_RE.search(code))
    if len(nodes) >= 6:
        if has_subgraph:
            checks.append(("Subgraphs (>= 6 nodes)", 1, 1, "PASS"))
            total += 1
        else:
            checks.append(("Subgraphs (>= 6 nodes)", 0, 1, "FAIL"))
            issues.append("Diagram has 6+ nodes — use subgraphs for logical grouping")
    else:
        checks.append(("Subgraphs (< 6 nodes)", 1, 1, "PASS (not required)"))
        total += 1

    # 9. Description keyword match (1 point)
    if description:
        desc_words = set(re.findall(r'\b[a-z]{3,}\b', description.lower()))
        stop_words = {"the", "and", "for", "with", "from", "that", "this", "have", "are", "was"}
        desc_words -= stop_words
        code_lower = code.lower()
        all_labels_text = " ".join(labels.values()).lower()
        matched = [w for w in desc_words if w in code_lower or w in all_labels_text]
        match_ratio = len(matched) / max(len(desc_words), 1)
        if match_ratio >= 0.3:
            checks.append(("Description match", 1, 1, f"PASS ({len(matched)}/{len(desc_words)} terms)"))
            total += 1
        else:
            missing = desc_words - set(matched)
            checks.append(("Description match", 0, 1, f"FAIL ({len(matched)}/{len(desc_words)} terms)"))
            issues.append(f"Missing description terms: {', '.join(sorted(missing)[:5])}")
    else:
        checks.append(("Description match", 1, 1, "PASS (no description)"))
        total += 1

    return {
        "score": total,
        "max_score": 10,
        "passed": total >= 7,
        "grade": "PASS" if total >= 7 else "NEEDS REFINEMENT",
        "checks": checks,
        "issues": issues,
        "stats": {
            "nodes": len(nodes),
            "edges": len(edges),
            "orphans": len(orphans),
            "has_styling": has_classdef or has_style,
            "has_subgraphs": has_subgraph,
            "diagram_type": dtype,
        },
    }


# ── CLI ─────────────────────────────────────────────────────────────

def format_report(result: dict) -> str:
    """Format the scoring result as a readable report."""
    lines = []
    lines.append(f"Score: {result['score']}/{result['max_score']} — {result['grade']}")
    lines.append("")
    lines.append("Checks:")
    for name, earned, possible, detail in result["checks"]:
        mark = "✓" if earned == possible else "✗"
        lines.append(f"  {mark} {name}: {detail}")

    if result["issues"]:
        lines.append("")
        lines.append("Issues to fix:")
        for issue in result["issues"]:
            lines.append(f"  → {issue}")

    stats = result["stats"]
    lines.append("")
    lines.append(f"Stats: {stats['nodes']} nodes, {stats['edges']} edges, "
                 f"type={stats['diagram_type']}, "
                 f"styling={'yes' if stats['has_styling'] else 'no'}, "
                 f"subgraphs={'yes' if stats['has_subgraphs'] else 'no'}")

    return "\n".join(lines)


def main():
    if len(sys.argv) < 2:
        print("Usage:")
        print('  python mermaid_validator.py validate "flowchart TB\\n  A-->B"')
        print('  python mermaid_validator.py validate-file diagram.mmd [--description "..."]')
        print('  python mermaid_validator.py validate-file diagram.mmd --json')
        sys.exit(1)

    cmd = sys.argv[1]
    description = ""
    output_json = False

    # Parse optional flags
    args = sys.argv[2:]
    remaining = []
    i = 0
    while i < len(args):
        if args[i] == "--description" and i + 1 < len(args):
            description = args[i + 1]
            i += 2
        elif args[i] == "--json":
            output_json = True
            i += 1
        else:
            remaining.append(args[i])
            i += 1

    if cmd == "validate":
        if not remaining:
            print("Error: provide Mermaid code as argument")
            sys.exit(1)
        code = remaining[0].replace("\\n", "\n")

    elif cmd == "validate-file":
        if not remaining:
            print("Error: provide a file path")
            sys.exit(1)
        with open(remaining[0], "r", encoding="utf-8") as f:
            code = f.read()
        # Strip markdown fences if present
        code = re.sub(r"^```mermaid\s*\n", "", code)
        code = re.sub(r"\n```\s*$", "", code)

    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)

    result = score_diagram(code, description)

    if output_json:
        # Convert tuples to lists for JSON serialization
        result["checks"] = [list(c) for c in result["checks"]]
        print(json.dumps(result, indent=2))
    else:
        print(format_report(result))

    sys.exit(0 if result["passed"] else 1)


if __name__ == "__main__":
    main()
