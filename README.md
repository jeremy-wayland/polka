# Polka: Personal Ollama Knowledge Acquisition

> Local Ollama chatbot with Neo4j-backed memory to build a private, persistent personal knowledge base — all on your machine.

Start building your own knowledge-base via locally run models.

## Features

🤖 Local Ollama model integration (no API keys needed)
🧠 Persistent chat memory with Neo4j graph database
📊 Automatic session summarization and topic classification
🔍 Vector embeddings for semantic search
📝 Optional Obsidian vault synchronization
🔒 Complete privacy - all data stays local
⚡ Fast terminal interface for quick brainstorming

## Quick Start

```bash
# 1) Install prerequisites
brew install neo4j            # macOS
neo4j start                   # start Neo4j locally

# 2) Set up Python env and deps
python -m venv venv
source venv/bin/activate
pip install ollama neo4j

# 3) Pull an Ollama model and start the server
ollama serve                  # keep running in a background terminal
ollama pull qwen2:0.5b        # or llama3.2:3b / deepseek-r1:7b

# 4) Initialize Neo4j schema (in browser or cypher-shell)
# Neo4j Browser: open http://localhost:7474 and run the contents of schema.cypher
# Or via CLI:
# cypher-shell -u neo4j -p password < schema.cypher

# 5) Start chatting with memory
python main.py qwen2:0.5b
```

## Table of Contents

- [Overview](#overview)
- [Prerequisites](#prerequisites)
- [Setup Steps](#setup-steps)
- [Chat Commands](#chat-commands)
- [Example Workflow](#example-workflow)
- [Neo4j Querying](#neo4j-querying)
- [Optional: Obsidian Integration for Long-Term Storage](#optional-obsidian-integration-for-long-term-storage)
- [Troubleshooting](#troubleshooting)
- [Performance Tips](#performance-tips)
- [Database Maintenance](#database-maintenance)
- [Advanced: Custom System Prompts](#advanced-custom-system-prompts)
- [Architecture Overview](#architecture-overview)
- [Knowledge Base & Neo4j Graph](#knowledge-base--neo4j-graph)
- [Support & Resources](#support--resources)

## Overview

This guide helps you set up an interactive Ollama chat system with **persistent memory in Neo4j** and optional **Obsidian integration** for long-term storage—all running locally without Docker.

The `main.py` script works like `ollama run <model>` but automatically saves your conversations to Neo4j, so you can:

- Resume previous conversations anytime
- Search across all past chats
- Export conversations as JSON
- Optionally sync to Obsidian for archival

## Prerequisites

### 1. Install Ollama

- Download from https://ollama.com
- Verify installation:
  ```bash
  ollama --version
  ollama list  # Should show no models initially
  ```

### 2. Install Neo4j Locally

**Option A: Using Homebrew (macOS)**

```bash
brew install neo4j
neo4j start
```

**Option B: Using Docker (any platform)**

```bash
docker run --name neo4j -d \
  -p 7474:7474 -p 7687:7687 \
  -e NEO4J_AUTH=neo4j/password \
  neo4j:latest
```

**Option C: Download Neo4j Desktop**

- https://neo4j.com/download/
- Create a new project and start the DBMS

### 3. Install Python Dependencies

```bash
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

pip install ollama neo4j  # No requests needed for Obsidian
```

### 4. Pull Embedding Model

```bash
ollama pull mxbai-embed-large:latest
```

## Setup Steps

### Step 1: Initialize Neo4j Schema

Open Neo4j Browser at `http://localhost:7474`:

1. Login with `neo4j` / `password` (or your configured password)
2. Copy the entire content of `schema.cypher`
3. Paste it into the browser and click the play button to run all queries

This creates:

- `Session` nodes to store conversation sessions
- `Message` nodes to store individual messages
- Relationships connecting them
- Indices for fast querying

### Step 2: Pull Your First Ollama Model

```bash
# Start Ollama in background (it stays running)
ollama serve

# In a new terminal, pull a model
# Small models (good for CPU):
ollama pull qwen2:0.5b      # 0.5B parameters
ollama pull llama3.2:3b     # 3B parameters

# Medium models (good for GPU/high-end CPU):
ollama pull deepseek-r1:7b  # 7B parameters
ollama pull mistral         # 7B parameters

# Verify installation
ollama list
```

### Step 3: Start Chatting with Memory

```bash
# New session
python main.py deepseek-r1:7b

# Resume a previous session
python main.py deepseek-r1:7b session_20250108_120000_abc12345

# With a system prompt
python main.py deepseek-r1:7b --system "You are a Python expert"

# Skip Obsidian sync
python main.py deepseek-r1:7b --no-obsidian
```

## Chat Commands

Once in a chat session, you can use these commands:

| Command      | Purpose                               |
| ------------ | ------------------------------------- |
| `/exit`      | Exit the chat                         |
| `/help`      | Show all commands                     |
| `/history`   | View entire conversation history      |
| `/sessions`  | List recent sessions (last 10)        |
| `/load <id>` | Resume a specific session             |
| `/summary`   | Show statistics about current session |
| `/export`    | Export current session to JSON        |

## Example Workflow

```bash
# Start new chat with Deepseek
python main.py deepseek-r1:7b

You: What are the best practices for async Python?
Assistant: [response saved automatically to Neo4j]

You: Can you give me an example?
Assistant: [response saved automatically]

You: /history
# Shows all messages in this session

You: /summary
# Shows statistics like total messages, avg length, etc.

You: /exit
# Session ID is printed: session_20250108_143022_f7a3c1d2

# Later, resume same session:
python main.py deepseek-r1:7b session_20250108_143022_f7a3c1d2

You: What was your first suggestion?
Assistant: [Can see conversation history from before!]
```

## Neo4j Querying

Access Neo4j Browser at `http://localhost:7474` to run custom queries:

### View all sessions

```cypher
MATCH (s:Session)
RETURN s.id, s.message_count, s.created_at
ORDER BY s.created_at DESC
```

### View messages in a session

```cypher
MATCH (s:Session {id: "session_20250108_143022_f7a3c1d2"})-[:HAS_MESSAGE]->(m:Message)
RETURN m.role, m.content, m.timestamp
ORDER BY m.timestamp ASC
```

### Search for specific topics

```cypher
MATCH (m:Message)
WHERE m.content CONTAINS "Python"
MATCH (s:Session)-[:HAS_MESSAGE]->(m)
RETURN s.id, m.role, m.content
ORDER BY m.timestamp DESC
LIMIT 20
```

### Get session statistics

```cypher
MATCH (s:Session {id: "session_20250108_143022_f7a3c1d2"})-[:HAS_MESSAGE]->(m:Message)
WITH s, count(m) as total_messages,
     sum(CASE WHEN m.role = 'user' THEN 1 ELSE 0 END) as user_msgs
RETURN s.id, s.created_at, total_messages, user_msgs
```

## Optional: Obsidian Integration for Long-Term Storage

### Setup Obsidian

1. Create or open an Obsidian vault:

   - Download Obsidian from https://obsidian.md
   - Create a new vault or open an existing one
   - Note the vault path (e.g., `/Users/yourname/Documents/Obsidian/MyVault`)

### Configure Environment

```bash
export OBSIDIAN_VAULT_PATH="/path/to/your/obsidian/vault"
```

### Sync Sessions to Obsidian

```bash
# Sync all sessions to Obsidian
python src/storage.py

# Sync a specific session
python src/storage.py session_20250108_143022_f7a3c1d2
```

Each session creates a markdown file in your vault (e.g., `session_20250108_143022_f7a3c1d2.md`) with:

- Frontmatter metadata (session_id, created_at, message_count, model, topics)
- Session summary
- List of topics

## Troubleshooting

### "Cannot connect to Ollama"

```bash
# Make sure Ollama is running
ollama serve

# Test connectivity
curl http://localhost:11434/api/tags
```

### "Model not found"

```bash
# List available models
ollama list

# Pull the model you want
ollama pull deepseek-r1:7b
```

### "Cannot connect to Neo4j"

```bash
# Check if Neo4j is running
neo4j status

# Verify Neo4j browser works
# Go to http://localhost:7474

# Check credentials (default: neo4j / password)
# Edit NEO4J_PASSWORD in main.py if changed
```

### Messages not saving

1. Verify Neo4j schema was created (check in browser)
2. Make sure Neo4j credentials are correct in `main.py`
3. Check for errors in Neo4j logs

### Obsidian sync failing

1. Verify `OBSIDIAN_VAULT_PATH` is set to a valid directory
2. Ensure the directory is writable
3. Check that the vault path exists

## Performance Tips

### For CPU-only systems

- Use smaller models: `qwen2:0.5b` (500M), `llama3.2:3b` (3B)
- Reduce context window: `ollama run deepseek-r1:7b /set parameter num_ctx 2048`

### For systems with GPU

- Use larger models: `deepseek-r1:7b`, `mistral`, `neural-chat`
- Set larger context: `ollama run deepseek-r1:7b /set parameter num_ctx 8192`

### Neo4j Memory

- Allocate adequate memory: Neo4j needs RAM for indices
- Start with: `export NEO4J_HEAP_SIZE=2G`

## Database Maintenance

### Clean up old sessions

```cypher
# Delete sessions older than 90 days
MATCH (s:Session)
WHERE s.created_at < datetime() - duration('P90D')
DETACH DELETE s
```

### Export all sessions for backup

```bash
# Run in Neo4j Browser, export as CSV
MATCH (s:Session)-[:HAS_MESSAGE]->(m:Message)
RETURN s.id, s.created_at, m.role, m.content, m.timestamp
ORDER BY m.timestamp
```

## Advanced: Custom System Prompts

Create role-specific chat profiles:

```bash
# Python expert mode
python main.py deepseek-r1:7b --system "You are an expert Python programmer with 10+ years experience. Provide detailed, production-ready code examples."

# Writing coach mode
python main.py deepseek-r1:7b --system "You are a professional writing coach specializing in technical writing. Help improve clarity and conciseness."

# Research assistant mode
python main.py deepseek-r1:7b --system "You are a research assistant helping with academic literature review and synthesis."
```

Each maintains separate chat history, so you can switch between roles and contexts.

## Architecture Overview

```
┌─────────────────────────────────────┐
│  chat_memory.py (CLI Interface)     │
│  - Interactive chat loop            │
│  - Command parsing                  │
│  - Session management               │
└────────────┬────────────────────────┘
             │
    ┌────────┴────────┐
    ▼                 ▼
┌─────────────┐  ┌──────────────┐
│   Ollama    │  │    Neo4j     │
│ (Local LLM) │  │  (Chat DB)   │
└─────────────┘  └──────────────┘
    │                 ▲
    └─────────────────┘
         Messages
    Saved/Retrieved

Optional:
    Neo4j ──► src/storage.py ──► Obsidian (Long-term archive)
```

## Knowledge Base & Neo4j Graph

This project builds a personal knowledge base by distilling each chat session into a Neo4j graph. The interactive assistant remains fast and focused; graph updates happen after responses or during post-processing.

Principles

- Grounded only in current-session content; avoid speculation.
- Concise, source-attributable summaries; minimize PII.
- Never store secrets (API keys, passwords, tokens).
- Treat distillation as background work; never slow the chat loop.

Entities (suggested labels)

- `Session`, `Message`, `Concept`, `Project`, `Task`, `Decision`, `Question`, `Source`/`Document`, `Summary`, `Topic`.

Relationships (examples)

- `HAS_MESSAGE`, `HAS_SUMMARY`, `HAS_TOPIC`, `REFERENCES`, `DEPENDS_ON`, `PART_OF`, `CLARIFIES`, `FOLLOW_UP`, `ALTERNATIVE_TO`, `SUPERSEDED_BY`, `CREATED`, `DECIDES`, `RESOLVES`, `BLOCKED_BY`, `REFERENCES_TOPIC`.

Workflow (distillation)

1. Identify salient entities from the session.
2. Extract key relationships between them.
3. Produce a minimal fact set (triples) and a short narrative session summary (2–4 sentences).
4. Map to the schema in `schema.cypher` (prefer existing labels/relationships; extend cautiously if needed).
5. De-duplicate by normalized names or stable identifiers across sessions.

Formatting Guidelines (conceptual)

- Triple: `(Label:name) -[RELATIONSHIP]-> (Label:name)`.
- Add properties only when materially useful (e.g., `status="open"`, `decision_date`).
- Avoid raw large text; prefer distilled summaries and tags.

Open Questions Handling

- Record unresolved items as `Question` with `status="open"` and `RELATES_TO` a relevant entity.
- When resolved, set `status="answered"` and link via `ANSWERED_BY` to a `Decision` or `Explanation`.

Quality Heuristics

- High signal density; no verbose paraphrases.
- Consistent naming (kebab-case or Title Case consistently).
- Reuse stable identifiers when the same entity reappears.

Failure Modes to Avoid

- Over-aggregation (merging distinct concepts prematurely).
- Fragmentation (duplicate nodes for the same concept).
- Hallucinated external facts not present in the session.

Implementation Notes

- Behavior guidance is injected from `AGENTS.md` (kept concise to fit the system prompt).
- Post-processing (summary, topics, optional Obsidian sync) is implemented in `src/storage.py`.
- See `schema.cypher` for indices and canonical labels/relationships.

## Support & Resources

- **Ollama**: https://ollama.com/library
- **Neo4j**: https://neo4j.com/developer/
- **Obsidian**: https://obsidian.md/

Happy chatting! 🚀
