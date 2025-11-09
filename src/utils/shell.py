#!/usr/bin/env python3
"""
Shell utility functions for safe command execution and output handling.
"""

import os
import re
import subprocess
import shlex
from typing import Tuple


def trim_for_model(s: str, limit: int) -> Tuple[str, bool, int]:
    """Trim text to byte limit while preserving UTF-8 boundaries."""
    b = s.encode("utf-8")
    if len(b) <= limit:
        return s, False, 0
    trimmed = b[:limit]
    while trimmed and (trimmed[-1] & 0xC0) == 0x80:  # end on UTF-8 boundary
        trimmed = trimmed[:-1]
    return trimmed.decode("utf-8", errors="ignore"), True, len(b) - len(trimmed)


def print_block(title: str, body: str, trim_at: int = 6000):
    """Print a titled block with optional truncation for readability."""
    print(f"\n\033[1m{title}\033[0m")
    to_show = body
    if len(body.encode("utf-8")) > trim_at:
        to_show, _, _ = trim_for_model(body, trim_at)
        to_show += "\n[output truncated]"
    print(to_show if to_show.strip() else "(no output)")


def run_shell_command(
    cmd: str, cwd: str, timeout: int = 60
) -> Tuple[int, str, str]:
    """Execute a shell command safely with timeout and encoding handling."""
    env = os.environ.copy()
    env.setdefault("LC_ALL", "en_US.UTF-8")
    env.setdefault("LANG", "en_US.UTF-8")

    # Use zsh with login semantics for consistent macOS behavior
    full_cmd = f"/bin/zsh -lc {shlex.quote(cmd)}"

    try:
        proc = subprocess.run(
            full_cmd,
            shell=True,
            capture_output=True,
            text=True,
            cwd=cwd,
            timeout=timeout,
            env=env,
        )
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as e:
        stdout = e.stdout.decode() if e.stdout else ""
        stderr = e.stderr.decode() if e.stderr else ""
        return (
            124,
            stdout,
            stderr + f"\n[timeout after {timeout}s]",
        )
    except Exception as e:
        return 1, "", f"[runner error] {e}"


# Patterns for detecting dangerous commands
DANGEROUS_PATTERNS = [
    r"\bsudo\b",
    r"\brm\s+-[^\n]*rf\b.*(/|\b/(Users|Applications|System|Library)\b)",
    r"\bdiskutil\s+(eraseDisk|eraseVolume|apfs|partitionDisk)\b",
    r"\bdd\s+if=",
    r"\bmkfs\b",
    r"\bshutdown\b",
    r"\breboot\b",
    r"curl\s+[^|]+\|\s*(sudo\s+)?(bash|sh|zsh)",
    r"\bchown\s+-R\s+root\b",
    r"chmod\s+-R\s+7{3}\s+/",
    r"launchctl\s+(bootout|boot)\s+system",
]


def looks_dangerous(cmd: str) -> bool:
    """Check if a command matches dangerous patterns."""
    s = cmd.strip()
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, s, flags=re.IGNORECASE):
            return True
    return False


def is_delete_command(cmd: str) -> Tuple[bool, list]:
    """Check if command is a delete operation and extract target files."""
    s = cmd.strip()

    # Match rm commands (including variants)
    rm_match = re.match(r"\s*rm\s+(.+)", s, re.IGNORECASE)
    if rm_match:
        args = rm_match.group(1).strip()
        files = []
        parts = args.split()
        for part in parts:
            if not part.startswith("-"):  # Skip flags like -f, -r, etc.
                files.append(part)
        return True, files

    # Match other delete operations
    delete_patterns = [
        r"\s*(rmdir|unlink)\s+(.+)",  # rmdir, unlink
        r"\s*trash\s+(.+)",  # trash command
    ]

    for pattern in delete_patterns:
        match = re.match(pattern, s, re.IGNORECASE)
        if match:
            files = [f.strip() for f in match.group(2).split()]
            return True, files

    return False, []


def resolve_path(cwd: str, path: str) -> str:
    """Resolve path relative to current working directory with ~ expansion."""
    path = os.path.expanduser(path)
    if not os.path.isabs(path):
        path = os.path.normpath(os.path.join(cwd, path))
    return os.path.realpath(path)


def prompt_str(cwd: str) -> str:
    """Generate a terminal prompt string showing current directory."""
    base = cwd if cwd != "/" else ""
    tail = os.path.basename(base) if base else "/"
    return f"\033[1mai:{tail}\033[0m % "
