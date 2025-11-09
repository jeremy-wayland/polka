#!/usr/bin/env python3
"""Unified Chat Entry Point

This lightweight runner:
1. Reads agent instructions from AGENTS.md (optional) and injects as a system prompt.
2. Starts or resumes a Neo4j-backed chat session.
3. On exit, automatically summarizes the session, classifies topics, upserts graph nodes/relationships, and syncs to Notion if configured.

Environment variables:
  NEO4J_URI (default bolt://localhost:7687)
  NEO4J_USER (default neo4j)
  NEO4J_PASSWORD (default mollybingy)
  NOTION_TOKEN, NOTION_DATABASE_ID (optional; if absent, Notion sync is skipped)
  TOPIC_MODEL (optional; model for summary/topic classification; defaults in storage.py)

Usage:
  python main.py <model>                # start new session
  python main.py <model> <session_id>   # resume existing session
  python main.py <model> --system "You are a helpful assistant"
  python main.py <model> <session_id> --no-notion

If --system is omitted and stdin is interactive, you'll be prompted
to enter a custom system prompt (press Enter to skip).

Commands inside chat: /exit /help /history /sessions /load <id> /summary /export
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

import ollama

from src.commands import process_user_input
from src.memory import ChatMemory

try:
    from src.storage import ObsidianSync
except Exception:  # storage may not be needed if user skips obsidian
    ObsidianSync = None  # type: ignore

AGENTS_FILE = Path(__file__).parent / "AGENTS.md"


def read_agents_instructions(max_chars: int = 3000) -> Optional[str]:
    """
    Read agent instructions from the AGENTS.md file.

    Args:
        max_chars: Maximum number of characters to read

    Returns:
        The content of the AGENTS.md file or None if not found
    """
    if not AGENTS_FILE.exists():
        return None
    try:
        text = AGENTS_FILE.read_text(encoding="utf-8")
        if len(text) > max_chars:
            text = text[: max_chars - 3] + "..."
        return text
    except Exception:
        return None


def verify_model(model: str) -> None:
    """
    Verify that the specified Ollama model is available.

    Args:
        model: The model name to verify

    Raises:
        SystemExit: If the model is not found or Ollama is not running
    """
    try:
        available_models = ollama.list()
        names: List[str] = [
            m.model
            for m in available_models.models
            if getattr(m, "model", None) and isinstance(m.model, str)
        ]
        if model not in names:
            print(
                f"❌ Model '{model}' not found locally. Available: {', '.join(names)}"
            )
            print(f"To download: ollama pull {model}")
            sys.exit(1)
    except Exception as e:
        print(f"❌ Cannot connect to Ollama: {e}")
        print("Start Ollama: ollama serve")
        sys.exit(1)


def chat_loop(
    model: str, memory: ChatMemory, base_system_prompts: List[str]
) -> None:
    """
    Main chat loop for interactive conversation.

    Args:
        model: The Ollama model name to use
        memory: The ChatMemory instance for persistence
        base_system_prompts: List of system prompts to inject
    """
    messages: List[Dict[str, str]] = []
    # Inject system prompts first
    for prompt in base_system_prompts:
        if prompt:
            messages.append({"role": "system", "content": prompt})
    if base_system_prompts:
        print(f"🔧 Injected {len(base_system_prompts)} system context blocks\n")

    # Load previous conversation if resuming
    if memory.session_id and memory.session_exists(memory.session_id):
        prev = memory.get_conversation_history()
        messages.extend(prev)
        if prev:
            print(f"📖 Loaded {len(prev)} previous messages\n")

    print(f"🧠 Chat started (session: {memory.session_id}) | model: {model}")
    print("Type '/help' for commands\n")

    try:
        while True:
            user_input = input("You: ").strip()
            if process_user_input(user_input, memory, messages, model):
                break
    except KeyboardInterrupt:
        print("\n👋 Ending session...")
    finally:
        memory.close()


def post_process(
    session_id: str,
    neo4j_uri: str,
    neo4j_user: str,
    neo4j_password: str,
    skip_obsidian: bool,
) -> None:
    """
    Perform post-session processing including summarization, topic classification,
    and optional Obsidian synchronization.

    Args:
        session_id: The session ID to process
        neo4j_uri: Neo4j database URI
        neo4j_user: Neo4j username
        neo4j_password: Neo4j password
        skip_obsidian: Whether to skip Obsidian synchronization
    """
    if ObsidianSync is None:
        print(
            "ℹ️ storage module unavailable; skipping summary/topic/Obsidian sync"
        )
        return
    try:
        syncer = ObsidianSync(
            neo4j_uri=neo4j_uri,
            neo4j_user=neo4j_user,
            neo4j_password=neo4j_password,
        )
        if skip_obsidian:
            # Perform graph updates only (summary + topics) by calling internal steps manually
            data = syncer.get_session_data(session_id)
            if not data:
                print("⚠️ Session data not found for post-process")
                return
            summary = syncer.generate_summary(data["messages"])  # type: ignore
            topics = syncer.classify_topics(data["messages"])  # type: ignore
            syncer.upsert_topics_for_session(session_id, topics)
            syncer.upsert_summary_for_session(session_id, summary, topics)
            print("✅ Graph updated (summary + topics) without Obsidian")
        else:
            syncer.sync_session(session_id)
        syncer.close()
    except Exception as e:
        print(f"⚠️ Post-process failed: {e}")


def main() -> None:
    """
    Main entry point for the chat application.

    Parses command line arguments, initializes memory and chat components,
    runs the chat loop, and performs post-session processing.
    """
    if len(sys.argv) < 2:
        print(
            "Usage: python main.py <model> [session_id] [--system 'prompt'] [--no-obsidian]"
        )
        sys.exit(1)

    model = sys.argv[1]
    session_id: Optional[str] = None
    system_prompt: Optional[str] = None
    skip_obsidian = False

    args = sys.argv[2:]
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--system" and i + 1 < len(args):
            system_prompt = args[i + 1]
            i += 2
            continue
        if arg == "--no-obsidian":
            skip_obsidian = True
            i += 1
            continue
        if not arg.startswith("--") and session_id is None:
            session_id = arg
            i += 1
            continue
        i += 1

    verify_model(model)

    neo4j_uri = (
        sys.argv.__contains__("--neo4j-uri")
        and os.environ.get("NEO4J_URI", "bolt://localhost:7687")
        or os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    )
    neo4j_user = os.environ.get("NEO4J_USER", "neo4j")
    neo4j_password = os.environ.get("NEO4J_PASSWORD", "mollybingy")

    agents_text = read_agents_instructions()
    # If no system prompt provided via CLI, ask interactively (TTY only)
    if system_prompt is None and sys.stdin.isatty():
        try:
            print(
                "🧩 Enter system prompt/context (optional). Press Enter to skip."
            )
            entered = input("> ").strip()
            if entered:
                system_prompt = entered
                print("🔧 Using custom system prompt provided interactively\n")
            else:
                print(
                    "ℹ️ No custom system prompt provided; proceeding without\n"
                )
        except (KeyboardInterrupt, EOFError):
            print("\nℹ️ Skipping custom system prompt\n")
    base_prompts = [p for p in [agents_text, system_prompt] if p]

    memory = ChatMemory(
        neo4j_uri=neo4j_uri,
        neo4j_user=neo4j_user,
        neo4j_password=neo4j_password,
        session_id=session_id,
    )

    try:
        chat_loop(model, memory, base_prompts)
    finally:
        # After chat ends, run summarization/topic classification + Obsidian sync
        post_process(
            memory.session_id,
            neo4j_uri,
            neo4j_user,
            neo4j_password,
            skip_obsidian,
        )


if __name__ == "__main__":
    import os
    from dotenv import load_dotenv

    load_dotenv()
    main()
