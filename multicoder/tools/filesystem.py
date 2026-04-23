"""Filesystem tools exposed to API providers via OpenAI tool calling.

All paths are validated against PROJECT_ROOT (cwd at import time).
Tool errors never propagate — they are returned as strings to the model.
"""
from pathlib import Path


class ToolError(Exception):
    """User-visible tool error. Message is returned to the model."""


PROJECT_ROOT = Path.cwd().resolve()


def _safe_path(rel_path: str) -> Path:
    """Resolve rel_path under PROJECT_ROOT; reject traversal or absolute paths."""
    candidate = (PROJECT_ROOT / rel_path).resolve()
    try:
        candidate.relative_to(PROJECT_ROOT)
    except ValueError:
        raise ToolError(f"Path '{rel_path}' escapes project directory")
    return candidate


def read_file(path: str) -> str:
    p = _safe_path(path)
    if not p.is_file():
        raise ToolError(f"Not a file: {path}")
    return p.read_text()


def write_file(path: str, content: str) -> str:
    p = _safe_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return f"Wrote {len(content)} chars to {path}"


def edit_file(path: str, old_string: str, new_string: str) -> str:
    p = _safe_path(path)
    if not p.is_file():
        raise ToolError(f"Not a file: {path}")
    text = p.read_text()
    count = text.count(old_string)
    if count == 0:
        raise ToolError(f"old_string not found in {path}")
    if count > 1:
        raise ToolError(
            f"old_string appears {count} times in {path}; must be unique"
        )
    p.write_text(text.replace(old_string, new_string))
    return f"Edited {path}"


def list_directory(path: str = ".") -> list[dict]:
    p = _safe_path(path)
    if not p.is_dir():
        raise ToolError(f"Not a directory: {path}")
    return [
        {"name": entry.name, "type": "dir" if entry.is_dir() else "file"}
        for entry in sorted(p.iterdir())
    ]
