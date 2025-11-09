"""
Shared command handling for chat applications.

This module contains common command handlers used across different chat interfaces.
"""

from datetime import datetime
from typing import Dict, List

from .memory import ChatMemory


def handle_command_exit() -> bool:
    """
    Handle the /exit command.

    Returns:
        True to indicate the chat loop should exit
    """
    print("👋 Ending session...")
    return True


def handle_command_help() -> None:
    """Handle the /help command."""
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
    import json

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
        import ollama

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
