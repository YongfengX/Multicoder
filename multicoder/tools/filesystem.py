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
