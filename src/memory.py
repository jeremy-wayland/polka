#!/usr/bin/env python3
"""
Interactive Ollama Chat with Neo4j Memory (No Docker)

This script provides a drop-in replacement for `ollama run <model>` that:
1. Maintains an interactive chat loop (like `ollama run`)
2. Saves all conversations to Neo4j
3. Loads previous conversations from Neo4j
4. Supports system prompts for role-based interactions

Usage:
    python chat_memory.py deepseek-r1:7b                    # New session
    python chat_memory.py deepseek-r1:7b <session_id>       # Resume session
    python chat_memory.py deepseek-r1:7b --system "You are a helpful assistant"
"""

import json
import os
import sys
from datetime import datetime
from typing import Dict, List, Optional
from uuid import uuid4

import ollama
from neo4j import GraphDatabase


class ChatMemory:
    """
    Manages chat history storage and retrieval from Neo4j.

    This class handles the persistence of chat sessions and messages
    in a Neo4j graph database, allowing for session resumption and
    conversation history management.
    """

    def __init__(
        self,
        neo4j_uri: str = "bolt://localhost:7687",
        neo4j_user: str = "neo4j",
        neo4j_password: str = "password",
        session_id: Optional[str] = None,
    ) -> None:
        """
        Initialize Neo4j connection and session.

        Args:
            neo4j_uri: URI for Neo4j database connection
            neo4j_user: Neo4j username
            neo4j_password: Neo4j password
            session_id: Optional existing session ID to resume
        """
        # Load from environment variables if not provided
        uri = os.environ.get("NEO4J_URI", neo4j_uri)
        user = os.environ.get("NEO4J_USER", neo4j_user)
        password = os.environ.get("NEO4J_PASSWORD", neo4j_password)

        self.driver = GraphDatabase.driver(uri, auth=(user, password))
        self.session_id = session_id or self._generate_session_id()
        self._init_graph()

    def _generate_session_id(self) -> str:
        """
        Generate a unique session ID.

        Returns:
            A string representing the new session ID
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        random_suffix = str(uuid4())[:8]
        return f"session_{timestamp}_{random_suffix}"

    def _init_graph(self) -> None:
        """
        Initialize the graph schema for storing conversations.

        Creates or updates the session node with initial metadata.
        """
        with self.driver.session() as session:
            session.run(
                """
                MERGE (s:Session {id: $session_id})
                ON CREATE SET 
                    s.created_at = datetime(),
                    s.updated_at = datetime(),
                    s.message_count = 0
                ON MATCH SET s.updated_at = datetime()
            """,
                session_id=self.session_id,
            )

    def add_message(
        self, role: str, content: str, model: Optional[str] = None
    ) -> None:
        """
        Save a message to Neo4j.

        Args:
            role: The role of the message sender (e.g., 'user', 'assistant')
            content: The message content
            model: Optional model name used for the response
        """
        message_id = str(uuid4())
        with self.driver.session() as session:
            session.run(
                """
                MATCH (s:Session {id: $session_id})
                CREATE (m:Message {
                    id: $message_id,
                    role: $role,
                    content: $content,
                    timestamp: datetime(),
                    model: $model
                })
                CREATE (s)-[:HAS_MESSAGE]->(m)
                SET s.message_count = s.message_count + 1,
                    s.updated_at = datetime()
            """,
                session_id=self.session_id,
                message_id=message_id,
                role=role,
                content=content,
                model=model,
            )

    def get_conversation_history(self) -> List[Dict[str, str]]:
        """
        Retrieve conversation history from Neo4j.

        Returns:
            List of message dictionaries with role, content, and timestamp
        """
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (s:Session {id: $session_id})-[:HAS_MESSAGE]->(m:Message)
                RETURN m.role as role, m.content as content, m.timestamp as timestamp
                ORDER BY m.timestamp ASC
            """,
                session_id=self.session_id,
            )

            return [
                {
                    "role": record["role"],
                    "content": record["content"],
                    "timestamp": str(record["timestamp"]),
                }
                for record in result
            ]

    def get_recent_sessions(self, limit: int = 10) -> List[Dict[str, str]]:
        """
        List recent sessions.

        Args:
            limit: Maximum number of sessions to return

        Returns:
            List of session dictionaries with id, created_at, and message_count
        """
        with self.driver.session() as session:
            result = session.run(
                """
                MATCH (s:Session)
                RETURN s.id as id, s.created_at as created_at, s.message_count as message_count
                ORDER BY s.created_at DESC
                LIMIT $limit
            """,
                limit=limit,
            )

            return [
                {
                    "id": record["id"],
                    "created_at": str(record["created_at"]),
                    "message_count": record["message_count"],
                }
                for record in result
            ]

    def session_exists(self, session_id: str) -> bool:
        """
        Check if a session exists.

        Args:
            session_id: The session ID to check

        Returns:
            True if the session exists, False otherwise
        """
        with self.driver.session() as session:
            result = session.run(
                "MATCH (s:Session {id: $id}) RETURN s.id", id=session_id
            )
            return result.single() is not None

    def close(self) -> None:
        """Close the Neo4j driver connection."""
        self.driver.close()


def print_help() -> None:
    """Print available commands."""
    print(
        """
╔════════════════════════════════════════════════════════════╗
║           Available Commands in Chat                       ║
╚════════════════════════════════════════════════════════════╝
/exit              - Exit the chat
/history           - Show current conversation history
/sessions          - List recent sessions (last 10)
/load <id>         - Load a previous session by ID
/summary           - Show session statistics
/export            - Export current session to JSON
/help              - Show this help message
    """
    )


def handle_command_exit() -> bool:
    """
    Handle the /exit command.

    Returns:
        True to indicate the chat loop should exit
    """
    print("👋 Goodbye!")
    return True


def handle_command_help() -> None:
    """Handle the /help command."""
    print_help()


def handle_command_history(memory: ChatMemory) -> None:
    """Handle the /history command."""
    history = memory.get_conversation_history()
    print("\n" + "=" * 60)
    print("CONVERSATION HISTORY")
    print("=" * 60)
    for i, msg in enumerate(history, 1):
        role = msg["role"].upper()
        content = (
            msg["content"][:100] + "..."
            if len(msg["content"]) > 100
            else msg["content"]
        )
        print(f"{i}. [{role}] {content}")
    print("=" * 60 + "\n")


def handle_command_sessions(memory: ChatMemory) -> None:
    """Handle the /sessions command."""
    sessions = memory.get_recent_sessions()
    print("\n" + "=" * 60)
    print("RECENT SESSIONS")
    print("=" * 60)
    for s in sessions:
        marker = "👉 " if s["id"] == memory.session_id else "   "
        print(
            f"{marker}{s['id']}: {s['created_at']} ({s['message_count']} msgs)"
        )
    print("=" * 60 + "\n")


def handle_command_load(
    memory: ChatMemory, command: str, messages: List[Dict[str, str]]
) -> None:
    """Handle the /load command."""
    session_to_load = command.split("/load ", 1)[1]
    if memory.session_exists(session_to_load):
        memory.session_id = session_to_load
        messages[:] = [m for m in messages if m.get("role") == "system"]
        previous = memory.get_conversation_history()
        messages.extend(previous)
        print(
            f"✅ Loaded session {session_to_load} ({len(previous)} messages)\n"
        )
    else:
        print(f"❌ Session {session_to_load} not found\n")


def handle_command_summary(memory: ChatMemory) -> None:
    """Handle the /summary command."""
    history = memory.get_conversation_history()
    session_data = memory.get_recent_sessions()
    current_session = [s for s in session_data if s["id"] == memory.session_id][
        0
    ]

    print("\n" + "=" * 60)
    print("SESSION STATISTICS")
    print("=" * 60)
    print(f"Session ID: {memory.session_id}")
    print(f"Created: {current_session['created_at']}")
    print(f"Messages: {current_session['message_count']}")

    user_msgs = [m for m in history if m["role"] == "user"]
    assistant_msgs = [m for m in history if m["role"] == "assistant"]
    print(f"User messages: {len(user_msgs)}")
    print(f"Assistant messages: {len(assistant_msgs)}")

    if user_msgs:
        avg_user_len = sum(len(m["content"]) for m in user_msgs) / len(
            user_msgs
        )
        print(f"Avg user message length: {avg_user_len:.0f} chars")
    if assistant_msgs:
        avg_assistant_len = sum(
            len(m["content"]) for m in assistant_msgs
        ) / len(assistant_msgs)
        print(f"Avg assistant message length: {avg_assistant_len:.0f} chars")

    print("=" * 60 + "\n")


def handle_command_export(memory: ChatMemory) -> None:
    """Handle the /export command."""
    history = memory.get_conversation_history()
    export_data = {
        "session_id": memory.session_id,
        "exported_at": datetime.now().isoformat(),
        "message_count": len(history),
        "messages": history,
    }

    filename = f"export_{memory.session_id}.json"
    with open(filename, "w") as f:
        json.dump(export_data, f, indent=2)

    print(f"✅ Exported to {filename}\n")


def process_user_input(
    user_input: str,
    memory: ChatMemory,
    messages: List[Dict[str, str]],
    model: str,
) -> bool:
    """
    Process user input and handle commands.

    Args:
        user_input: The user's input string
        memory: The ChatMemory instance
        messages: The conversation messages list
        model: The model name

    Returns:
        True if the chat should exit, False otherwise
    """
    if not user_input:
        return False

    # Handle special commands
    if user_input.lower() == "/exit":
        return handle_command_exit()
    if user_input.lower() == "/help":
        handle_command_help()
        return False
    if user_input.lower() == "/history":
        handle_command_history(memory)
        return False
    if user_input.lower() == "/summary":
        handle_command_summary(memory)
        return False
    if user_input.lower().startswith("/load "):
        handle_command_load(memory, user_input, messages)
        return False
    if user_input.lower() == "/sessions":
        handle_command_sessions(memory)
        return False
    if user_input.lower() == "/export":
        handle_command_export(memory)
        return False

    # Regular chat message
    messages.append({"role": "user", "content": user_input})
    memory.add_message("user", user_input, model=model)

    # Get response from Ollama
    try:
        print("\n⏳ Thinking...")
        response = ollama.chat(model=model, messages=messages, stream=False)
        assistant_message = response.message.content or ""

        # Save assistant message
        messages.append({"role": "assistant", "content": assistant_message})
        memory.add_message("assistant", assistant_message, model=model)

        print(f"\nAssistant: {assistant_message}\n")

    except Exception as e:
        print(f"\n❌ Error getting response: {e}\n")
        # Remove the last user message if we couldn't get a response
        messages.pop()
        with memory.driver.session() as session:
            session.run(
                """
                MATCH (s:Session {id: $session_id})-[:HAS_MESSAGE]->(m:Message {content: $content})
                DELETE m
                SET s.message_count = s.message_count - 1
            """,
                session_id=memory.session_id,
                content=user_input,
            )

    return False


def chat_with_memory(
    model: str,
    session_id: Optional[str] = None,
    system_prompt: Optional[str] = None,
) -> None:
    """
    Main chat loop with Neo4j memory.

    Args:
        model: The Ollama model name to use
        session_id: Optional existing session ID to resume
        system_prompt: Optional system prompt for the conversation
    """
    # Initialize memory
    memory = ChatMemory(session_id=session_id)

    # Verify session exists if specified
    if session_id and not memory.session_exists(memory.session_id):
        print(f"❌ Session {session_id} not found!")
        memory.close()
        return

    print(f"\n🧠 Chat with {model}")
    print(f"📝 Session: {memory.session_id}")
    print("💡 Type '/help' for available commands\n")

    messages: List[Dict[str, str]] = []

    # Add system prompt if provided
    if system_prompt:
        messages.append({"role": "system", "content": system_prompt})
        print(f"🔧 System prompt: {system_prompt}\n")

    # Load previous messages if using existing session
    if session_id:
        previous = memory.get_conversation_history()
        # Filter out system messages from Neo4j (they're not stored with role 'system')
        messages.extend(previous)
        print(f"📖 Loaded {len(previous)} previous messages\n")

    try:
        while True:
            user_input = input("You: ").strip()
            if process_user_input(user_input, memory, messages, model):
                break
    except KeyboardInterrupt:
        print("\n\n👋 Goodbye!")
    finally:
        memory.close()


def main() -> None:
    """
    Main entry point for the chat application.

    Parses command line arguments, verifies the Ollama model,
    and starts the chat loop.
    """
    if len(sys.argv) < 2:
        print(
            "Usage: python chat_memory.py <model> [session_id] [--system 'prompt']"
        )
        print("Examples:")
        print("  python chat_memory.py deepseek-r1:7b")
        print(
            "  python chat_memory.py deepseek-r1:7b session_20250108_120000_abc12345"
        )
        print(
            "  python chat_memory.py deepseek-r1:7b --system 'You are a Python expert'"
        )
        sys.exit(1)

    model = sys.argv[1]
    session_id = None
    system_prompt = None

    # Parse additional arguments
    for i, arg in enumerate(sys.argv[2:], start=2):
        if arg == "--system" and i + 1 < len(sys.argv):
            system_prompt = sys.argv[i + 1]
        elif not arg.startswith("--") and session_id is None:
            session_id = arg

    # Verify Ollama is running and model exists
    try:
        available_models = ollama.list()
        model_names = [
            m.model
            for m in available_models.models
            if getattr(m, "model", None) and isinstance(m.model, str)
        ]

        if model not in model_names:
            print(f"❌ Model '{model}' not found locally")
            print(f"Available models: {', '.join(model_names)}")
            print(f"\nTo download a model, run: ollama pull {model}")
            sys.exit(1)

    except Exception as e:
        print(f"❌ Cannot connect to Ollama: {e}")
        print("Make sure Ollama is running: ollama serve")
        sys.exit(1)

    # Start chat
    chat_with_memory(model, session_id, system_prompt)


if __name__ == "__main__":
    main()
