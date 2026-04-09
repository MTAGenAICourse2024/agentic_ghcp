# MCP Knowledge Base — Redis + Semantic Search

A self-contained MCP server that gives GitHub Copilot the ability to store, embed, and semantically search documents using Redis.

## Architecture

```
VS Code + Copilot Chat
    │
    │ JSON-RPC over stdio
    ▼
MCP Server (mcp_kb_server.py)
    ├── 5 MCP Tools (add, search, list, embed, stats)
    ├── TF-IDF Embedding Engine (256-dim, no ML dependencies)
    └── Redis Backend (docs, vectors, ID index)
```

## Prerequisites

- Python 3.10+
- Redis server running on `localhost:6379`

## Setup

```bash
# Install dependencies
pip install mcp redis

# Start Redis (Windows: open a separate terminal)
redis-server

# Seed the knowledge base with 8 sample documents
python seed_and_test.py
```

## VS Code Configuration

The server is auto-launched by Copilot via `.vscode/mcp.json`:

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

After seeding, restart VS Code so Copilot discovers the MCP server.

## MCP Tools

| Tool | Description |
|------|-------------|
| `add_document` | Store a new document (title, content, category) and auto-embed it |
| `search_documents` | Semantic search using cosine similarity on TF-IDF vectors |
| `list_documents` | List all documents with optional category filter |
| `embed_all` | Batch-embed all un-embedded documents |
| `get_stats` | Total docs, embedded count, category breakdown |

## Try It in Copilot Chat

```
"How many documents are stored?"          → get_stats
"Search for documents about error handling" → search_documents
"Add a doc about React hooks"              → add_document
"Embed all documents"                      → embed_all
"List documents in the python category"    → list_documents
```

## How It Works

1. **Storage** — Documents are stored as JSON in a Redis hash (`kb:docs`)
2. **Embedding** — Text is tokenized and converted to a 256-dimensional TF-IDF vector with L2 normalization (no ML model needed)
3. **Search** — Query text is embedded, cosine similarity is computed against all stored vectors, results with score > 0.1 are returned ranked
4. **Transport** — MCP uses JSON-RPC over stdio — no HTTP server, no port management

### Redis Key Schema

| Key | Type | Contents |
|-----|------|----------|
| `kb:docs` | Hash | `doc_id → JSON metadata` |
| `kb:emb:{doc_id}` | String | `{vector: [...], doc_id: "..."}` |
| `kb:emb_ids` | List | Ordered list of embedded doc IDs |

## Files

| File | Purpose |
|------|---------|
| `mcp_kb_server.py` | MCP server — tools, embedding engine, Redis backend |
| `seed_and_test.py` | Seeds 8 sample docs, runs semantic search validation |

## Sample Seed Documents

The seed script populates these 8 documents for testing:

| Title | Category |
|-------|----------|
| Python Async/Await Patterns | python |
| Redis Data Modeling Best Practices | database |
| MCP Server Architecture | architecture |
| Semantic Search with Embeddings | machine-learning |
| Error Handling in FastAPI | python |
| GitHub Copilot Extensions SDK | copilot |
| Docker Multi-Stage Builds | devops |
| Unit Testing Strategies | testing |
