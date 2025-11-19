#!/usr/bin/env python3
"""AI Terminal - Minimal idea workshop REPL with Neo4j session memory.

This terminal focuses on fast iteration for brainstorming and prompt
workshopping. It keeps memory limited to the current run and generates a
summary with topics on exit. Legacy slash commands and session resume were
removed for conceptual simplicity.

Usage:
    uv run python -m polka.cli.ai_terminal [--model MODEL]

Environment Variables:
    TERMINAL_MODEL: Default chat model (fallback: DEFAULT_MODEL)
    TERMINAL_SUMMARY_MODEL: Model for summarization & topics (fallback: DEFAULT_SUMMARY_MODEL)
"""

import os
import sys
import platform
from typing import List, Optional
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()  # Load environment variables from .env file

try:
    import readline  # for arrow key history on macOS
except ImportError:
    readline = None

import ollama

from .terminal_memory import TerminalMemory
from .meta_commands import CommandState, handle_meta, parse_args
from ..utils.shell import prompt_str, print_block


# Configuration defaults
DEFAULT_MODEL = os.getenv("DEFAULT_MODEL", "deepseek-r1:7b")
DEFAULT_SUMMARY_MODEL = os.getenv("DEFAULT_SUMMARY_MODEL", "qwen2:0.5b")
USER = os.getenv("USER", "user")
PRINT_TRIM_AT = 4000


BANNER = f"""\
╔═══════════════════════════════════════════════════════════════════╗
║                   {USER}'s AI Terminal (Minimal)                  ║
║            Sparring Partner • Single-session memory               ║
╠═══════════════════════════════════════════════════════════════════╣
║  Chat to explore ideas. No tools, no shell.                       ║
║                                                                   ║
║  Commands: :help • :history • :model <name> • :clear • :q         ║
╚═══════════════════════════════════════════════════════════════════╝
"""

SYSTEM_PROMPT = (
    "You are an expert brainstorming and ideation assistant.\n"
    "Help the user workshop ideas, write prompts, and think through approaches.\n"
    "Keep responses concise and actionable. Ask a brief clarifying question\n"
    "only when it will significantly improve the next step.\n"
    "Avoid using tools or producing commands; stay within the conversation."
)


def _load_agents_instructions(max_chars: int = 3000) -> Optional[str]:
    """Read `USER.md` and `AGENTS.md` from repo root, truncated.

    Args:
        max_chars: Maximum number of characters to include from combined files.

    Returns:
        Combined content or None if neither file is found or readable.
    """
    root = Path(__file__).resolve().parents[2]
    agents_path = root / "AGENTS.md"
    about_me_path = root / "USER.md"
    try:
        parts: list[str] = []

        # Prefer USER context first if available
        if about_me_path.exists():
            parts.append(about_me_path.read_text(encoding="utf-8"))

        # Include agent instructions if available
        if agents_path.exists():
            parts.append(agents_path.read_text(encoding="utf-8"))

        if not parts:
            return None

        text = "\n\n".join(parts)
        if len(text) > max_chars:
            text = text[: max_chars - 3] + "..."
        return text
    except Exception:
        return None


def main():
    """Main terminal loop (minimal)."""
    if platform.system() != "Darwin":
        print("This terminal is designed for macOS", file=sys.stderr)
        sys.exit(2)

    # Configuration from environment and args
    model = os.environ.get("TERMINAL_MODEL", DEFAULT_MODEL)
    summary_model = os.environ.get("TERMINAL_SUMMARY_MODEL", DEFAULT_SUMMARY_MODEL)

    # Minimal CLI args (purity: no session resume)
    (cli_model,) = parse_args(sys.argv[1:])
    if cli_model:
        model = cli_model

    # Verify Ollama connection and model
    try:
        available_models = ollama.list()
        model_names = [
            m.model for m in available_models.models if hasattr(m, "model") and m.model
        ]
        if model not in model_names:
            print(f"❌ Model '{model}' not found. Available: {', '.join(model_names)}")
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
        session_id=None,
    )
    cwd = os.getcwd()

    print(BANNER)
    print(f"🧠 Session: {memory.session_id}")
    print(f"🤖 Model: {model} | 💾 Memory: Neo4j")
    print(f"📁 CWD: {cwd}\n")

    # Build combined system prompt: AGENTS.md + terminal system prompt
    agents = _load_agents_instructions()
    if agents:
        combined_prompt = agents.strip() + "\n\n" + SYSTEM_PROMPT
    else:
        combined_prompt = SYSTEM_PROMPT

    messages: List[dict] = [{"role": "system", "content": combined_prompt}]
    state = CommandState(model=model, messages=messages, system_prompt=combined_prompt)

    # Main interaction loop
    try:
        while True:
            try:
                user_input = input(prompt_str(cwd)).strip()

                if not user_input:
                    continue

                # Handle meta commands
                if user_input.startswith(":"):
                    if not handle_meta(user_input, state):
                        break
                    continue

                # Add user message
                state.messages.append({"role": "user", "content": user_input})
                memory.add_message("user", user_input, state.model)

                # Call model once per turn
                try:
                    response = ollama.chat(
                        model=state.model,
                        messages=state.messages,
                        stream=False,
                    )

                    assistant_content = (response.message.content or "").strip()

                    if assistant_content:
                        state.messages.append(
                            {"role": "assistant", "content": assistant_content}
                        )
                        memory.add_message("assistant", assistant_content, state.model)
                        print_block("🤖 Assistant", assistant_content, PRINT_TRIM_AT)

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
