"""Meta command utilities for the minimal AI Terminal.

This module provides a small, focused API for handling the interactive
":" prefixed commands used in `ai_terminal.py`. Responsibilities:

    - Parsing CLI args relevant to the terminal (`--model` only for purity)
    - Maintaining ephemeral command state (model, messages, system prompt)
    - Implementing meta commands: :help, :history, :model <name>, :clear, :q
    - Centralizing model change logic and validation against local Ollama list

Session resume (`--session`) and legacy slash commands were intentionally
removed for conceptual simplicity and to reinforce a single-session mental
model. The terminal persists the current run to Neo4j but does not restore
prior runs inside the REPL.

All functions are short and single‑purpose; higher level orchestration stays
inside `ai_terminal.py`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Sequence, Tuple

import ollama


@dataclass
class CommandState:
    """Ephemeral state for the terminal meta command layer.

    Attributes:
        model: Current Ollama model name in use for chat turns.
        messages: In‑memory conversation messages list (system/user/assistant).
        system_prompt: The fixed system prompt injected at start and on clear.
    """

    model: str
    messages: List[dict]
    system_prompt: str


def parse_args(argv: Sequence[str]) -> Tuple[str]:
    """Parse minimal CLI arguments.

    Supported args:
        --model <name>   Change starting model

    Args:
        argv: Raw argument vector (typically `sys.argv[1:]`).

    Returns:
        A tuple containing (model_override or ""). Empty string means use env defaults.
    """
    model = ""
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--model" and i + 1 < len(argv):
            model = argv[i + 1].strip()
            i += 2
            continue
        i += 1
    return (model,)


def print_help() -> None:
    """Print meta command help block."""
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


def print_history(messages: List[dict]) -> None:
    """Render conversation history excluding system messages.

    Args:
        messages: Full in‑memory message list.
    """
    filtered = [m for m in messages if m.get("role") != "system"]
    print("\n" + "=" * 60)
    print("CONVERSATION HISTORY (this run)")
    print("=" * 60)
    for i, m in enumerate(filtered, 1):
        role = (m.get("role") or "?").upper()
        content = m.get("content", "")
        if len(content) > 200:
            content = content[:200] + "..."
        print(f"{i}. [{role}] {content}")
    print("=" * 60 + "\n")


def _list_local_models() -> List[str]:
    """Return locally available Ollama model names or empty list on failure."""
    try:
        listing = ollama.list()
        return [m.model for m in listing.models if getattr(m, "model", None)]
    except Exception:
        return []


def change_model(state: CommandState, requested: str) -> None:
    """Attempt to change the active model in state.

    Args:
        state: Current command state (mutated if successful).
        requested: Desired model name.
    """
    available = _list_local_models()
    if not available:
        print("⚠️  Cannot list models (Ollama unavailable).")
        return
    if requested in available:
        state.model = requested
        print(f"Model changed to: {state.model}")
    else:
        print(f"Model '{requested}' not available. Options: {', '.join(available)}")


def clear_conversation(state: CommandState) -> None:
    """Clear conversation messages preserving the system prompt."""
    state.messages.clear()
    state.messages.append({"role": "system", "content": state.system_prompt})
    print("🧹 Conversation memory cleared")


def handle_meta(cmd: str, state: CommandState) -> bool:
    """Dispatch a meta command.

    Args:
        cmd: Raw command string beginning with ':'
        state: Current terminal state (mutated as needed)

    Returns:
        False if the REPL should terminate, True otherwise.
    """
    parts = cmd.strip().split()
    verb = parts[0]

    if verb in (":q", ":quit", ":exit"):
        print("👋 Goodbye!")
        return False
    if verb in (":help", ":h"):
        print_help()
        return True
    if verb == ":history":
        print_history(state.messages)
        return True
    if verb == ":clear":
        clear_conversation(state)
        return True
    if verb == ":model" and len(parts) > 1:
        change_model(state, parts[1])
        return True

    print(f"Unknown meta command: {verb}")
    print("Type :help for available commands")
    return True


__all__ = [
    "CommandState",
    "parse_args",
    "print_help",
    "print_history",
    "change_model",
    "clear_conversation",
    "handle_meta",
]
