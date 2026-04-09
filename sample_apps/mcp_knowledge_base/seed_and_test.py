"""
Demo seed script — Populates the knowledge base with sample documents
and tests semantic search to verify the MCP server's data pipeline.

Usage:
    python seed_and_test.py

Requires: redis-server running on localhost:6379
"""

import json
import sys
import os

# Add parent for imports
sys.path.insert(0, os.path.dirname(__file__))
from mcp_kb_server import (
    add_document, embed_document, embed_all_documents,
    search_documents, get_all_documents, get_redis, REDIS_PREFIX,
)

# ── Sample documents ─────────────────────────────────────────────────

DOCS = [
    {
        "title": "Python Async/Await Patterns",
        "content": (
            "Python's async/await syntax enables cooperative multitasking. "
            "Use asyncio.gather() to run coroutines concurrently. "
            "Always use async context managers for resources like database "
            "connections. Avoid mixing sync and async code — use "
            "asyncio.to_thread() for blocking calls."
        ),
        "category": "python",
    },
    {
        "title": "Redis Data Modeling Best Practices",
        "content": (
            "Use hash types for structured objects. Keep key names short "
            "but descriptive with colon-separated namespaces (e.g., "
            "user:1234:profile). Set TTLs on cache entries. Use Redis "
            "Streams for event sourcing. Avoid storing large blobs — "
            "store file paths instead."
        ),
        "category": "database",
    },
    {
        "title": "MCP Server Architecture",
        "content": (
            "Model Context Protocol servers communicate via JSON-RPC over "
            "stdio. Define tools with inputSchema for type-safe parameters. "
            "Use list_tools() to advertise capabilities and call_tool() to "
            "handle invocations. MCP servers run as subprocesses managed "
            "by the IDE — no HTTP required."
        ),
        "category": "architecture",
    },
    {
        "title": "Semantic Search with Embeddings",
        "content": (
            "Convert text to dense vectors using models like "
            "all-MiniLM-L6-v2 (384 dimensions). Store vectors alongside "
            "metadata in Redis. At query time, embed the query, compute "
            "cosine similarity against all stored vectors, and return "
            "top-K results. Normalize vectors for fast dot-product scoring."
        ),
        "category": "machine-learning",
    },
    {
        "title": "Error Handling in FastAPI",
        "content": (
            "Use HTTPException for expected errors with status codes. "
            "Register exception_handler for custom error responses. "
            "Validate input with Pydantic models — never trust client data. "
            "Log errors with structured logging (JSON format). Return "
            "consistent error shapes: {detail, status_code, type}."
        ),
        "category": "python",
    },
    {
        "title": "GitHub Copilot Extensions SDK",
        "content": (
            "Build Copilot extensions with @copilot-extensions/preview-sdk. "
            "Use createTextEvent for SSE streaming, verifyRequestByKeyId "
            "for security. Define tools as function-calling schemas — the "
            "LLM decides when to invoke them. Support both HTTP server mode "
            "and CLI mode for testing."
        ),
        "category": "copilot",
    },
    {
        "title": "Docker Multi-Stage Builds",
        "content": (
            "Use multi-stage builds to keep images small. First stage "
            "installs build dependencies and compiles. Second stage copies "
            "only the built artifacts into a slim base image. Pin base "
            "image versions. Use .dockerignore to exclude node_modules "
            "and .git directories."
        ),
        "category": "devops",
    },
    {
        "title": "Unit Testing Strategies",
        "content": (
            "Test behavior, not implementation. Use arrange-act-assert "
            "pattern. Mock external dependencies at system boundaries. "
            "Prefer pytest fixtures over setUp/tearDown. Use parametrize "
            "for data-driven tests. Keep tests fast — no network calls. "
            "Aim for 80% code coverage as a guideline, not a target."
        ),
        "category": "testing",
    },
]


def main():
    # Check Redis connection
    r = get_redis()
    if not r:
        print("ERROR: Redis not available. Start redis-server first.")
        sys.exit(1)

    print("=" * 60)
    print("MCP Knowledge Base — Seed & Test Demo")
    print("=" * 60)

    # Clear previous demo data
    keys = r.keys(f"{REDIS_PREFIX}:*")
    if keys:
        r.delete(*keys)
        print(f"\nCleared {len(keys)} previous keys.")

    # Step 1: Add documents
    print(f"\n--- Step 1: Adding {len(DOCS)} documents ---")
    for doc_data in DOCS:
        doc = add_document(doc_data["title"], doc_data["content"], doc_data["category"])
        print(f"  + {doc['title']} [{doc['category']}] -> {doc['doc_id']}")

    # Step 2: Embed all
    print("\n--- Step 2: Generating embeddings ---")
    count = embed_all_documents()
    print(f"  Embedded {count} documents.")

    # Step 3: Verify
    docs = get_all_documents()
    embedded = sum(1 for d in docs if d.get("embedded") == "yes")
    print(f"  Total: {len(docs)}, Searchable: {embedded}")

    # Step 4: Test semantic search
    print("\n--- Step 3: Semantic Search Tests ---")
    queries = [
        "How do I handle errors in Python web apps?",
        "What is the best way to store data in Redis?",
        "How does MCP protocol work?",
        "How to write good unit tests?",
        "Building AI search with vector embeddings",
    ]

    for query in queries:
        results = search_documents(query, top_k=3)
        print(f"\n  Q: \"{query}\"")
        if results:
            for i, r in enumerate(results, 1):
                doc = r.get("document", {})
                print(f"     {i}. {doc.get('title', '?')} "
                      f"(score: {r['score']:.3f}, cat: {doc.get('category', '?')})")
        else:
            print("     No results.")

    print("\n" + "=" * 60)
    print("Demo complete. Knowledge base is ready for MCP queries.")
    print("=" * 60)
    print("\nNext: Configure .vscode/mcp.json and ask Copilot:")
    print('  "Search for documents about error handling"')
    print('  "How many documents are stored?"')
    print('  "Add a document about React hooks best practices"')


if __name__ == "__main__":
    main()
