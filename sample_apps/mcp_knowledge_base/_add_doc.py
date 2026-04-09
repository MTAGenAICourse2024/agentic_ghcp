from mcp_kb_server import add_document, embed_document

doc = add_document(
    "OpenClaw - How to Use",
    (
        "OpenClaw is an open-source reinforcement learning framework for "
        "training game-playing agents. Install with pip install openclaw. "
        "Define your environment by subclassing BaseEnv, configure reward "
        "shaping in the YAML config, and launch training with "
        "openclaw train --config my_config.yaml. Use openclaw eval to run "
        "evaluation episodes. Key features: PPO and SAC algorithms, "
        "customizable observation spaces, built-in curriculum learning, "
        "and TensorBoard integration for monitoring training progress. "
        "Supports multi-agent scenarios and transfer learning between levels."
    ),
    "ai-frameworks",
)
print(f"Added: {doc['title']} [{doc['category']}] -> {doc['doc_id']}")
embed_document(doc["doc_id"])
print("Embedded and searchable.")
