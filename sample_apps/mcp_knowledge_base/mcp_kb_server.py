"""
MCP Demo — Knowledge Base with Redis + Semantic Search

A self-contained demo for the Agentic Development course.
Shows how to build an MCP server that:
  1. Stores documents in Redis
  2. Generates embeddings (simulated — no model dependency)
  3. Searches via cosine similarity
  4. Exposes everything as MCP tools for Copilot

Setup:
  pip install mcp redis
  redis-server          (must be running)

VS Code config (.vscode/mcp.json):
  {
    "servers": {
      "knowledge-base": {
        "command": "python",
        "args": ["sample_apps/mcp_knowledge_base/mcp_kb_server.py"]
      }
    }
  }

Then in Copilot Chat:
  "Add a document about Python async patterns"
  "Search for documents about error handling"
  "How many documents are stored?"
  "Embed all documents"
"""

import asyncio
import hashlib
import json
import math
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path

# ── MCP SDK ──────────────────────────────────────────────────────────

try:
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    from mcp.types import Tool, TextContent
except ImportError:
    print("MCP package not installed. Run: pip install mcp", file=sys.stderr)
    sys.exit(1)

# ── Redis ────────────────────────────────────────────────────────────

try:
    import redis
except ImportError:
    print("Redis package not installed. Run: pip install redis", file=sys.stderr)
    sys.exit(1)

REDIS_PREFIX = "kb"  # key prefix for this demo
REDIS_HOST = os.environ.get("REDIS_HOST", "localhost")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))


def get_redis():
    """Get a Redis connection. Returns None if unavailable."""
    try:
        r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT,
                        decode_responses=True, socket_connect_timeout=5)
        r.ping()
        return r
    except Exception as e:
        return None


# ══════════════════════════════════════════════════════════════════════
# Lightweight Embedding Engine (no ML dependencies)
#
# For the course demo we use TF-IDF-style vectors so the demo runs
# anywhere without downloading models.  In production, swap this for
# sentence-transformers or OpenAI embeddings for much better results.
# ══════════════════════════════════════════════════════════════════════

# Build a fixed 256-dim vocabulary from common English + tech terms
_VOCAB_WORDS = (
    "the a an is are was were be been being have has had do does did "
    "will would shall should may might can could "
    "and or but not no nor for with from by at to in on of "
    "this that these those it its he she they we you i my your our their "
    "what which who whom how when where why "
    "all each every both few many much some any no "
    "function class method variable type return value error exception "
    "async await promise callback event handler listener "
    "server client request response api endpoint route middleware "
    "database query table index key store cache redis "
    "file read write path directory create delete update "
    "test unit integration mock assert expect "
    "python javascript typescript node react angular vue "
    "import export module package library framework "
    "string number boolean array object list dict set tuple "
    "if else elif switch case default loop for while break continue "
    "try catch finally throw raise error warning log debug info "
    "http https get post put patch delete status header body json xml "
    "docker container image build deploy kubernetes pod service "
    "git commit push pull branch merge rebase clone fork "
    "security auth token jwt session cookie password hash encrypt "
    "machine learning model train inference embedding vector "
    "search similarity cosine distance score rank result "
    "agent skill tool workflow pipeline orchestrator "
    "mcp protocol stdio server tools resources context "
    "copilot extension sdk chat completion stream "
    "architecture design pattern component system module "
    "data flow input output process transform filter map reduce "
    "performance optimization cache memory cpu gpu latency "
    "document text content description title summary category tag"
).split()

# Deduplicate and create index
_VOCAB = list(dict.fromkeys(_VOCAB_WORDS))[:256]
_WORD_TO_IDX = {w: i for i, w in enumerate(_VOCAB)}
_DIM = len(_VOCAB)


def _tokenize(text: str) -> list[str]:
    """Simple whitespace + punctuation tokenizer."""
    return re.findall(r'[a-z]+', text.lower())


def embed_text(text: str) -> list[float]:
    """
    Generate a TF-IDF-style embedding vector for a text string.
    Returns a normalized vector of length _DIM (256).
    """
    tokens = _tokenize(text)
    if not tokens:
        return [0.0] * _DIM

    # Term frequency
    counts = Counter(tokens)
    vec = [0.0] * _DIM
    for word, count in counts.items():
        idx = _WORD_TO_IDX.get(word)
        if idx is not None:
            # TF with sublinear scaling
            vec[idx] = 1.0 + math.log(count)

    # L2 normalize
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]

    return vec


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Cosine similarity between two vectors."""
    dot = sum(x * y for x, y in zip(a, b))
    return dot  # already normalized


# ══════════════════════════════════════════════════════════════════════
# Document Store (Redis-backed)
# ══════════════════════════════════════════════════════════════════════

def add_document(title: str, content: str, category: str = "general") -> dict:
    """Store a document in Redis and return its metadata."""
    r = get_redis()
    if not r:
        return {"error": "Redis not available"}

    doc_id = f"doc:{int(time.time())}_{hashlib.md5(title.encode()).hexdigest()[:8]}"
    doc = {
        "doc_id": doc_id,
        "title": title,
        "content": content,
        "category": category,
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "embedded": "no",
    }
    r.hset(f"{REDIS_PREFIX}:docs", doc_id, json.dumps(doc))
    return doc


def get_all_documents() -> list[dict]:
    """Retrieve all documents from Redis."""
    r = get_redis()
    if not r:
        return []
    raw = r.hgetall(f"{REDIS_PREFIX}:docs")
    return [json.loads(v) for v in raw.values()]


def embed_document(doc_id: str) -> bool:
    """Generate and store embedding for a single document."""
    r = get_redis()
    if not r:
        return False

    raw = r.hget(f"{REDIS_PREFIX}:docs", doc_id)
    if not raw:
        return False

    doc = json.loads(raw)
    text = f"{doc['title']} {doc['content']}"
    vector = embed_text(text)

    # Store embedding
    r.set(f"{REDIS_PREFIX}:emb:{doc_id}", json.dumps({"vector": vector, "doc_id": doc_id}))

    # Track in list
    existing = r.lrange(f"{REDIS_PREFIX}:emb_ids", 0, -1)
    if doc_id not in existing:
        r.rpush(f"{REDIS_PREFIX}:emb_ids", doc_id)

    # Update document
    doc["embedded"] = "yes"
    r.hset(f"{REDIS_PREFIX}:docs", doc_id, json.dumps(doc))
    return True


def embed_all_documents() -> int:
    """Embed all un-embedded documents. Returns count of newly embedded."""
    docs = get_all_documents()
    count = 0
    for doc in docs:
        if doc.get("embedded") != "yes":
            if embed_document(doc["doc_id"]):
                count += 1
    return count


def search_documents(query: str, top_k: int = 5) -> list[dict]:
    """Semantic search over embedded documents."""
    r = get_redis()
    if not r:
        return []

    query_vec = embed_text(query)
    emb_ids = r.lrange(f"{REDIS_PREFIX}:emb_ids", 0, -1)

    scored = []
    for doc_id in emb_ids:
        raw = r.get(f"{REDIS_PREFIX}:emb:{doc_id}")
        if not raw:
            continue
        record = json.loads(raw)
        stored_vec = record["vector"]
        score = cosine_similarity(query_vec, stored_vec)
        scored.append({"doc_id": doc_id, "score": score})

    scored.sort(key=lambda x: x["score"], reverse=True)
    results = scored[:top_k]

    # Enrich with document metadata
    for res in results:
        raw = r.hget(f"{REDIS_PREFIX}:docs", res["doc_id"])
        if raw:
            res["document"] = json.loads(raw)

    return [r for r in results if r["score"] > 0.1]


# ══════════════════════════════════════════════════════════════════════
# MCP Server
# ══════════════════════════════════════════════════════════════════════

app = Server("knowledge-base")


@app.list_tools()
async def list_tools():
    return [
        Tool(
            name="add_document",
            description=(
                "Add a new document to the knowledge base. "
                "Stores it in Redis with title, content, and category."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "title": {
                        "type": "string",
                        "description": "Document title",
                    },
                    "content": {
                        "type": "string",
                        "description": "Document content / body text",
                    },
                    "category": {
                        "type": "string",
                        "description": "Category tag (e.g. 'python', 'architecture', 'testing')",
                        "default": "general",
                    },
                },
                "required": ["title", "content"],
            },
        ),
        Tool(
            name="search_documents",
            description=(
                "Semantic search over the knowledge base using "
                "cosine similarity on document embeddings. "
                "Returns the most relevant documents for a query."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Natural language search query",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Number of results to return (default 5)",
                        "default": 5,
                    },
                },
                "required": ["query"],
            },
        ),
        Tool(
            name="list_documents",
            description=(
                "List all documents in the knowledge base with their "
                "titles, categories, and embedding status."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "category": {
                        "type": "string",
                        "description": "Filter by category (optional)",
                        "default": "",
                    },
                },
            },
        ),
        Tool(
            name="embed_all",
            description=(
                "Generate embeddings for all documents that haven't been "
                "embedded yet. Run this after adding new documents to make "
                "them searchable."
            ),
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="get_stats",
            description=(
                "Get statistics about the knowledge base: total documents, "
                "embedded count, categories breakdown."
            ),
            inputSchema={"type": "object", "properties": {}},
        ),
    ]


@app.call_tool()
async def call_tool(name: str, arguments: dict):
    try:
        if name == "add_document":
            return await _handle_add(arguments)
        elif name == "search_documents":
            return await _handle_search(arguments)
        elif name == "list_documents":
            return await _handle_list(arguments)
        elif name == "embed_all":
            return await _handle_embed_all(arguments)
        elif name == "get_stats":
            return await _handle_stats(arguments)
        else:
            return [TextContent(type="text", text=f"Unknown tool: {name}")]
    except Exception as e:
        return [TextContent(type="text", text=f"Error: {e}")]


async def _handle_add(args: dict):
    title = args.get("title", "")
    content = args.get("content", "")
    category = args.get("category", "general")

    if not title or not content:
        return [TextContent(type="text", text="Both 'title' and 'content' are required.")]

    doc = add_document(title, content, category)
    if "error" in doc:
        return [TextContent(type="text", text=f"Failed: {doc['error']}")]

    # Auto-embed the new document
    embed_document(doc["doc_id"])

    return [TextContent(type="text", text=(
        f"Document added and embedded.\n"
        f"- ID: `{doc['doc_id']}`\n"
        f"- Title: {doc['title']}\n"
        f"- Category: {doc['category']}\n"
        f"- Timestamp: {doc['timestamp']}\n"
        f"- Searchable: yes"
    ))]


async def _handle_search(args: dict):
    query = args.get("query", "")
    top_k = args.get("top_k", 5)

    if not query:
        return [TextContent(type="text", text="Please provide a search query.")]

    results = search_documents(query, top_k)

    if not results:
        return [TextContent(type="text", text=f"No results for: '{query}'")]

    lines = [f"**Search: '{query}'** — {len(results)} result(s)\n"]
    for i, r in enumerate(results, 1):
        doc = r.get("document", {})
        lines.append(
            f"### {i}. {doc.get('title', '?')} (score: {r['score']:.3f})\n"
            f"- Category: {doc.get('category', '?')}\n"
            f"- Content: {doc.get('content', '')[:300]}\n"
        )

    return [TextContent(type="text", text="\n".join(lines))]


async def _handle_list(args: dict):
    category = args.get("category", "")
    docs = get_all_documents()

    if category:
        docs = [d for d in docs if d.get("category") == category]

    if not docs:
        return [TextContent(type="text", text="No documents in the knowledge base.")]

    lines = [f"**{len(docs)} document(s):**\n"]
    for d in docs:
        embedded = "yes" if d.get("embedded") == "yes" else "no"
        lines.append(
            f"- **{d['title']}** [{d.get('category', '?')}] "
            f"(embedded: {embedded}, {d.get('timestamp', '')})"
        )

    return [TextContent(type="text", text="\n".join(lines))]


async def _handle_embed_all(args: dict):
    count = embed_all_documents()
    return [TextContent(type="text", text=(
        f"Embedded {count} new document(s). "
        f"All documents are now searchable."
    ))]


async def _handle_stats(args: dict):
    docs = get_all_documents()
    embedded = sum(1 for d in docs if d.get("embedded") == "yes")
    categories = Counter(d.get("category", "general") for d in docs)

    cat_lines = "\n".join(f"  - {cat}: {cnt}" for cat, cnt in categories.most_common())

    return [TextContent(type="text", text=(
        f"**Knowledge Base Stats**\n"
        f"- Total documents: {len(docs)}\n"
        f"- Embedded (searchable): {embedded}\n"
        f"- Categories:\n{cat_lines}"
    ))]


# ══════════════════════════════════════════════════════════════════════
# Entry point
# ══════════════════════════════════════════════════════════════════════

async def main():
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
