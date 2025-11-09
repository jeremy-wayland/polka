#!/usr/bin/env python3
"""
Terminal tools for file operations, git status, and Python evaluation.
"""

import os
import re
import json
import hashlib
import subprocess
from typing import Dict, List, Optional, Any
from pathlib import Path

from .shell import run_shell_command, trim_for_model, resolve_path


def read_file_tool(
    path: str, cwd: str, max_bytes: int = 8192
) -> Dict[str, Any]:
    """Read file content with size limits and safety checks."""
    try:
        resolved_path = resolve_path(cwd, path)

        # Basic safety checks
        if not os.path.exists(resolved_path):
            return {"error": "file_not_found", "path": resolved_path}

        if not os.path.isfile(resolved_path):
            return {"error": "not_a_file", "path": resolved_path}

        # Check file size
        file_size = os.path.getsize(resolved_path)
        if file_size > max_bytes * 2:  # Allow reading up to 2x the limit
            return {
                "error": "file_too_large",
                "size": file_size,
                "max_bytes": max_bytes,
                "path": resolved_path,
            }

        # Read and potentially trim content
        with open(resolved_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()

        if len(content.encode("utf-8")) > max_bytes:
            content, was_trimmed, trimmed_bytes = trim_for_model(
                content, max_bytes
            )
            return {
                "content": content,
                "path": resolved_path,
                "size": file_size,
                "truncated": was_trimmed,
                "truncated_bytes": trimmed_bytes,
            }

        return {
            "content": content,
            "path": resolved_path,
            "size": file_size,
            "truncated": False,
        }

    except UnicodeDecodeError:
        return {"error": "binary_file", "path": resolved_path}
    except PermissionError:
        return {"error": "permission_denied", "path": resolved_path}
    except Exception as e:
        return {"error": "read_error", "message": str(e), "path": resolved_path}


def list_dir_tool(path: str, cwd: str) -> Dict[str, Any]:
    """List directory contents with file type information."""
    try:
        resolved_path = resolve_path(cwd, path)

        if not os.path.exists(resolved_path):
            return {"error": "path_not_found", "path": resolved_path}

        if not os.path.isdir(resolved_path):
            return {"error": "not_a_directory", "path": resolved_path}

        items = []
        try:
            for item in sorted(os.listdir(resolved_path)):
                if item.startswith("."):
                    continue  # Skip hidden files for safety

                item_path = os.path.join(resolved_path, item)
                is_dir = os.path.isdir(item_path)

                items.append(
                    {
                        "name": item,
                        "type": "directory" if is_dir else "file",
                        "path": item_path,
                    }
                )

        except PermissionError:
            return {"error": "permission_denied", "path": resolved_path}

        return {"path": resolved_path, "items": items, "count": len(items)}

    except Exception as e:
        return {"error": "list_error", "message": str(e), "path": resolved_path}


def grep_tool(
    pattern: str,
    path: str,
    cwd: str,
    case_sensitive: bool = True,
    max_matches: int = 50,
) -> Dict[str, Any]:
    """Search for pattern in files using grep-like functionality."""
    try:
        resolved_path = resolve_path(cwd, path)

        if not os.path.exists(resolved_path):
            return {"error": "path_not_found", "path": resolved_path}

        # Build grep command
        flags = [] if case_sensitive else ["-i"]
        flags.extend(["-n", "-H"])  # line numbers and filenames

        if os.path.isdir(resolved_path):
            flags.extend(["-r", "--max-depth=6"])  # recursive with depth limit

        cmd_parts = ["grep"] + flags + [pattern, resolved_path]
        cmd = " ".join(cmd_parts)

        exit_code, stdout, stderr = run_shell_command(cmd, cwd, timeout=30)

        # Parse grep output
        matches = []
        if stdout:
            lines = stdout.strip().split("\n")[:max_matches]  # Limit results
            for line in lines:
                if ":" in line:
                    parts = line.split(":", 2)
                    if len(parts) >= 3:
                        matches.append(
                            {
                                "file": parts[0],
                                "line": parts[1],
                                "content": parts[2],
                            }
                        )

        return {
            "pattern": pattern,
            "path": resolved_path,
            "matches": matches,
            "match_count": len(matches),
            "exit_code": exit_code,
            "truncated": len(matches) >= max_matches,
        }

    except Exception as e:
        return {"error": "grep_error", "message": str(e)}


def git_status_tool(cwd: str) -> Dict[str, Any]:
    """Get git repository status information."""
    try:
        # Check if we're in a git repo
        exit_code, stdout, stderr = run_shell_command(
            "git rev-parse --git-dir", cwd, timeout=10
        )
        if exit_code != 0:
            return {
                "error": "not_git_repo",
                "message": "Not in a git repository",
            }

        # Get branch info
        exit_code, branch, _ = run_shell_command(
            "git branch --show-current", cwd, timeout=10
        )
        current_branch = branch.strip() if exit_code == 0 else "unknown"

        # Get status summary
        exit_code, status_output, _ = run_shell_command(
            "git status --porcelain", cwd, timeout=15
        )

        staged = []
        unstaged = []
        untracked = []

        if status_output:
            for line in status_output.strip().split("\n"):
                if len(line) >= 3:
                    status_code = line[:2]
                    filename = line[3:]

                    if status_code[0] != " " and status_code[0] != "?":
                        staged.append(filename)
                    if status_code[1] != " ":
                        unstaged.append(filename)
                    if status_code == "??":
                        untracked.append(filename)

        return {
            "branch": current_branch,
            "staged": staged,
            "unstaged": unstaged,
            "untracked": untracked,
            "staged_count": len(staged),
            "unstaged_count": len(unstaged),
            "untracked_count": len(untracked),
            "clean": len(staged) == 0
            and len(unstaged) == 0
            and len(untracked) == 0,
        }

    except Exception as e:
        return {"error": "git_error", "message": str(e)}


def git_diff_tool(
    path: Optional[str], cwd: str, max_bytes: int = 8192
) -> Dict[str, Any]:
    """Get git diff output for a file or entire repository."""
    try:
        # Check if we're in a git repo
        exit_code, _, _ = run_shell_command(
            "git rev-parse --git-dir", cwd, timeout=10
        )
        if exit_code != 0:
            return {
                "error": "not_git_repo",
                "message": "Not in a git repository",
            }

        # Build diff command
        cmd = "git diff"
        if path:
            resolved_path = resolve_path(cwd, path)
            # Make path relative to git root for git command
            exit_code, git_root, _ = run_shell_command(
                "git rev-parse --show-toplevel", cwd, timeout=10
            )
            if exit_code == 0:
                git_root = git_root.strip()
                try:
                    rel_path = os.path.relpath(resolved_path, git_root)
                    cmd += f" {rel_path}"
                except ValueError:
                    cmd += f" {resolved_path}"
            else:
                cmd += f" {resolved_path}"

        exit_code, diff_output, stderr = run_shell_command(cmd, cwd, timeout=30)

        # Trim output if needed
        if diff_output and len(diff_output.encode("utf-8")) > max_bytes:
            diff_output, was_trimmed, trimmed_bytes = trim_for_model(
                diff_output, max_bytes
            )
        else:
            was_trimmed, trimmed_bytes = False, 0

        return {
            "path": path,
            "diff": diff_output,
            "exit_code": exit_code,
            "truncated": was_trimmed,
            "truncated_bytes": trimmed_bytes,
            "has_changes": bool(diff_output.strip()) if diff_output else False,
        }

    except Exception as e:
        return {"error": "git_diff_error", "message": str(e)}


def python_eval_tool(code: str, cwd: str) -> Dict[str, Any]:
    """Safely evaluate Python code with restrictions."""
    try:
        # Basic safety checks
        if len(code) > 400:
            return {"error": "code_too_long", "max_length": 400}

        # Check for dangerous patterns
        dangerous_patterns = [
            r"__\w+__",  # dunder methods
            r"import\s+(os|sys|subprocess|shutil|glob)",
            r"from\s+(os|sys|subprocess|shutil|glob)",
            r"open\s*\(",
            r"exec\s*\(",
            r"eval\s*\(",
            r"compile\s*\(",
            r"__import__",
        ]

        for pattern in dangerous_patterns:
            if re.search(pattern, code, re.IGNORECASE):
                return {"error": "unsafe_code", "pattern": pattern}

        # Create a restricted environment
        import sys
        from io import StringIO

        # Capture stdout
        old_stdout = sys.stdout
        sys.stdout = captured_output = StringIO()

        try:
            # Create restricted globals (only safe builtins)
            safe_builtins = {
                "abs",
                "all",
                "any",
                "bin",
                "bool",
                "chr",
                "dict",
                "dir",
                "divmod",
                "enumerate",
                "filter",
                "float",
                "format",
                "hex",
                "int",
                "len",
                "list",
                "map",
                "max",
                "min",
                "oct",
                "ord",
                "pow",
                "range",
                "reversed",
                "round",
                "set",
                "slice",
                "sorted",
                "str",
                "sum",
                "tuple",
                "type",
                "zip",
                "print",
            }

            restricted_globals = {
                "__builtins__": {
                    name: getattr(__builtins__, name)
                    for name in safe_builtins
                    if hasattr(__builtins__, name)
                }
            }

            # Execute the code
            exec(code, restricted_globals, {})

            # Get the output
            output = captured_output.getvalue()

            return {"code": code, "output": output, "success": True}

        finally:
            sys.stdout = old_stdout

    except Exception as e:
        return {
            "code": code,
            "error": "execution_error",
            "message": str(e),
            "success": False,
        }


def file_info_tool(path: str, cwd: str) -> Dict[str, Any]:
    """Get file metadata including size, modification time, and hash."""
    try:
        resolved_path = resolve_path(cwd, path)

        if not os.path.exists(resolved_path):
            return {"error": "file_not_found", "path": resolved_path}

        stat = os.stat(resolved_path)

        # Calculate hash for files (not directories)
        file_hash = None
        if os.path.isfile(resolved_path):
            try:
                with open(resolved_path, "rb") as f:
                    # Only hash first 64KB for performance
                    content = f.read(65536)
                    full_hash = hashlib.sha256(content).hexdigest()
                    file_hash = full_hash[:8]  # First 8 chars
            except Exception:
                file_hash = "unavailable"

        return {
            "path": resolved_path,
            "size": stat.st_size,
            "modified": stat.st_mtime,
            "is_file": os.path.isfile(resolved_path),
            "is_dir": os.path.isdir(resolved_path),
            "hash": file_hash,
            "permissions": oct(stat.st_mode)[-3:],
        }

    except Exception as e:
        return {"error": "info_error", "message": str(e), "path": resolved_path}
