#!/usr/bin/env python3
"""
AI Terminal - Minimal idea workshop REPL with Neo4j session memory.

This simplified terminal focuses on fast iteration for brainstorming and
prompt workshopping. It keeps memory limited to the current session only
and generates a summary and topics at the end.

Usage:
    uv run python -m src.cli.ai_terminal [--model MODEL] [--session SESSION_ID]

Environment Variables:
    TERMINAL_MODEL: Default model (default: deepseek-r1:7b)
    TERMINAL_SUMMARY_MODEL: Model for summarization & topics (default: qwen2:0.5b)
"""

import os
import sys
import platform
from typing import List, Optional
from dotenv import load_dotenv

load_dotenv()  # Load environment variables from .env file

try:
    import readline  # for arrow key history on macOS
except ImportError:
    readline = None

import ollama

from .terminal_memory import TerminalMemory
from ..utils.shell import prompt_str, print_block


# Configuration defaults
DEFAULT_MODEL = os.getenv("DEFAULT_MODEL", "deepseek-r1:7b")
DEFAULT_SUMMARY_MODEL = os.getenv("DEFAULT_SUMMARY_MODEL", "qwen2:0.5b")
PRINT_TRIM_AT = 4000


BANNER = f"""\
╔═══════════════════════════════════════════════════════════════════╗
║                   Jeremy's AI Terminal (Minimal)                  ║
║            Sparring Partner • Single-session memory               ║
╠═══════════════════════════════════════════════════════════════════╣
║  Chat to explore ideas. No tools, no shell.                       ║
║                                                                   ║
║  Commands: :help • :history • :model <name> • :clear • :q         ║
╚═══════════════════════════════════════════════════════════════════╝
"""

SYSTEM_PROMPT = """\
You are an expert brainstorming and ideation assistant.
Help the user workshop ideas, write prompts, and think through approaches.
Keep responses concise and actionable. Ask a brief clarifying question
only when it will significantly improve the next step.
Avoid using tools or producing commands; stay within the conversation.
"""


def _print_help() -> None:
    print(
        """
Meta Commands:
  :help           Show this help
  :q              Quit terminal
  :history        Show this run's conversation
  :model NAME     Switch to a different Ollama model
  :clear          Clear conversation memory for this run
        """
    )


def _print_history(messages: List[dict]) -> None:
    print("\n" + "=" * 60)
    print("CONVERSATION HISTORY (this run)")
    print("=" * 60)
    for i, m in enumerate([x for x in messages if x["role"] != "system"], 1):
        role = m["role"].upper()
        content = m["content"]
        if len(content) > 200:
            content = content[:200] + "..."
        print(f"{i}. [{role}] {content}")
    print("=" * 60 + "\n")

    # No tool calls in minimal mode


def main():
    """Main terminal loop (minimal)."""
    if platform.system() != "Darwin":
        print("This terminal is designed for macOS", file=sys.stderr)
        sys.exit(2)

    # Configuration from environment and args
    model = os.environ.get("TERMINAL_MODEL", DEFAULT_MODEL)
    summary_model = os.environ.get(
        "TERMINAL_SUMMARY_MODEL", DEFAULT_SUMMARY_MODEL
    )

    session_id = None

    # Simple argument parsing
    i = 1
    while i < len(sys.argv):
        arg = sys.argv[i]
        if arg == "--model" and i + 1 < len(sys.argv):
            model = sys.argv[i + 1]
            i += 2
        elif arg == "--session" and i + 1 < len(sys.argv):
            session_id = sys.argv[i + 1]
            i += 2
        else:
            i += 1

    # Verify Ollama connection and model
    try:
        available_models = ollama.list()
        model_names = [
            m.model
            for m in available_models.models
            if hasattr(m, "model") and m.model
        ]
        if model not in model_names:
            print(
                f"❌ Model '{model}' not found. Available: {', '.join(model_names)}"
            )
            print(f"Download with: ollama pull {model}")
            sys.exit(1)
    except Exception as e:
        print(f"❌ Cannot connect to Ollama: {e}")
        print("Start Ollama with: ollama serve")
        sys.exit(1)

    # Initialize memory
    neo4j_uri = os.environ.get("NEO4J_URI", "bolt://localhost:7687")
    neo4j_user = os.environ.get("NEO4J_USER", "neo4j")
    neo4j_password = os.environ.get("NEO4J_PASSWORD", "password")
    memory = TerminalMemory(
        neo4j_uri=neo4j_uri,
        neo4j_user=neo4j_user,
        neo4j_password=neo4j_password,
        session_id=session_id,
    )
    cwd = os.getcwd()

    print(BANNER)
    print(f"🧠 Session: {memory.session_id}")
    print(f"🤖 Model: {model} | 💾 Memory: Neo4j")
    print(f"📁 CWD: {cwd}\n")

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    def handle_meta_command(cmd: str) -> bool:
        """Handle minimal meta commands."""
        nonlocal model

        parts = cmd.strip().split()

        if parts[0] in (":q", ":quit", ":exit"):
            print("👋 Goodbye!")
            return False

        elif parts[0] in (":help", ":h"):
            _print_help()

        elif parts[0] == ":model" and len(parts) > 1:
            new_model = parts[1]
            try:
                available_models = ollama.list()
                model_names = [
                    m.model
                    for m in available_models.models
                    if hasattr(m, "model") and m.model
                ]
                if new_model in model_names:
                    model = new_model
                    print(f"Model changed to: {model}")
                else:
                    print(
                        f"Model '{new_model}' not available. Options: {', '.join(model_names)}"
                    )
            except Exception as e:
                print(f"Error checking models: {e}")

        elif parts[0] == ":history":
            _print_history(messages)

        elif parts[0] == ":clear":
            messages.clear()
            messages.append({"role": "system", "content": SYSTEM_PROMPT})
            print("🧹 Conversation memory cleared")

        else:
            print(f"Unknown meta command: {parts[0]}")
            print("Type :help for available commands")

        return True

    # Main interaction loop
    try:
        while True:
            try:
                user_input = input(prompt_str(cwd)).strip()

                if not user_input:
                    continue

                # Handle meta commands
                if user_input.startswith(":"):
                    if not handle_meta_command(user_input):
                        break
                    continue

                # Add user message
                messages.append({"role": "user", "content": user_input})
                memory.add_message("user", user_input, model)

                # Call model once per turn
                try:
                    response = ollama.chat(
                        model=model,
                        messages=messages,
                        stream=False,
                    )

                    assistant_content = (response.message.content or "").strip()

                    if assistant_content:
                        messages.append(
                            {"role": "assistant", "content": assistant_content}
                        )
                        memory.add_message(
                            "assistant", assistant_content, model
                        )
                        print_block(
                            "🤖 Assistant", assistant_content, PRINT_TRIM_AT
                        )

                except Exception as e:
                    print(f"❌ Error: {e}")

            except KeyboardInterrupt:
                print("\n👋 Goodbye!")
                break

    finally:
        # Generate session summary and topics on exit
        try:
            print("\n🔄 Generating session summary and topics...")
            summary = memory.summarize_session(summary_model)
            if summary:
                print_block("📋 Final Summary", summary, PRINT_TRIM_AT)
            topics = memory.classify_topics(summary_model)
            if topics:
                memory.upsert_topics_for_session(topics)
                print_block("🏷️ Topics", " • ".join(topics), PRINT_TRIM_AT)
        except Exception as e:
            print(f"⚠️  Could not generate summary: {e}")

        memory.close()


if __name__ == "__main__":
    main()
