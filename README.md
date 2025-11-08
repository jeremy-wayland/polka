# Local Ollama + Neo4j Chat Memory Setup Guide

## Overview

This guide helps you set up an interactive Ollama chat system with **persistent memory in Neo4j** and optional **Notion integration** for long-term storage—all running locally without Docker.

The `chat_memory.py` script works like `ollama run <model>` but automatically saves your conversations to Neo4j, so you can:
- Resume previous conversations anytime
- Search across all past chats
- Export conversations as JSON
- Optionally sync to Notion for archival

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

pip install ollama neo4j requests  # requests is for optional Notion sync
```

## Setup Steps

### Step 1: Initialize Neo4j Schema

Open Neo4j Browser at `http://localhost:7474`:
1. Login with `neo4j` / `password` (or your configured password)
2. Copy the entire content of `neo4j_schema.cypher`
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
python chat_memory.py deepseek-r1:7b

# Resume a previous session
python chat_memory.py deepseek-r1:7b session_20250108_120000_abc12345

# With a system prompt
python chat_memory.py deepseek-r1:7b --system "You are a Python expert"
```

## Chat Commands

Once in a chat session, you can use these commands:

| Command | Purpose |
|---------|---------|
| `/exit` | Exit the chat |
| `/help` | Show all commands |
| `/history` | View entire conversation history |
| `/sessions` | List recent sessions (last 10) |
| `/load <id>` | Resume a specific session |
| `/summary` | Show statistics about current session |
| `/export` | Export current session to JSON |

## Example Workflow

```bash
# Start new chat with Deepseek
python chat_memory.py deepseek-r1:7b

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
python chat_memory.py deepseek-r1:7b session_20250108_143022_f7a3c1d2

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

## Optional: Notion Integration for Long-Term Storage

### Setup Notion

1. Create an integration:
   - Go to https://www.notion.so/my-integrations
   - Click "Create new integration"
   - Give it a name (e.g., "Ollama Chat Archive")
   - Copy the "Internal Integration Token"

2. Create a Notion database:
   - Create a new full-page database in Notion
   - Add these columns:
     - `Session ID` (Title/Text)
     - `Created At` (Date)
     - `Message Count` (Number)
     - `Model` (Text)
     - `Chat Summary` (Rich Text)
     - `Tags` (Multi-select)
   - Get the database ID from the URL (long string of alphanumerics after `/`)

3. Share database with integration:
   - In Notion, open the database
   - Click the three dots "..."
   - Scroll to "Connections"
   - Click "Add connection" and select your integration

### Configure Environment

```bash
export NOTION_TOKEN="your_internal_integration_token"
export NOTION_DATABASE_ID="your_database_id"
```

### Sync Sessions to Notion

```bash
# Sync all sessions to Notion
python notion_sync.py

# Sync a specific session
python notion_sync.py session_20250108_143022_f7a3c1d2
```

Each session appears as a new page in your Notion database with:
- Session ID
- Creation date
- Number of messages
- Model used
- Conversation summary
- Automatic tags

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
# Edit NEO4J_PASSWORD in chat_memory.py if changed
```

### Messages not saving
1. Verify Neo4j schema was created (check in browser)
2. Make sure Neo4j credentials are correct in `chat_memory.py`
3. Check for errors in Neo4j logs

### Notion sync failing
1. Verify `NOTION_TOKEN` and `NOTION_DATABASE_ID` are set
2. Check that integration has access to database (share from Notion)
3. Verify database columns match (see setup step)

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
python chat_memory.py deepseek-r1:7b --system "You are an expert Python programmer with 10+ years experience. Provide detailed, production-ready code examples."

# Writing coach mode
python chat_memory.py deepseek-r1:7b --system "You are a professional writing coach specializing in technical writing. Help improve clarity and conciseness."

# Research assistant mode
python chat_memory.py deepseek-r1:7b --system "You are a research assistant helping with academic literature review and synthesis."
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
    Neo4j ──► notion_sync.py ──► Notion (Long-term archive)
```

## Support & Resources

- **Ollama**: https://ollama.com/library
- **Neo4j**: https://neo4j.com/developer/
- **Notion API**: https://developers.notion.com/

Happy chatting! 🚀
