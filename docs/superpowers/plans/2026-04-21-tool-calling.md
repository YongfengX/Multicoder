# Tool Calling for API Providers — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let `APIProvider` (MiniMax, Qwen, DashScope) read and edit project files directly via OpenAI-compatible function calling, so review tasks see real code instead of Claude's summaries and code tasks can apply changes themselves.

**Architecture:** New `multicoder/tools/` package owns tool schemas and filesystem tool implementations behind a single `execute_tool(name, args) -> str` dispatcher. `APIProvider` gains an optional `tools` constructor parameter; when set, `run()` enters a multi-turn loop (≤20 iterations) that posts `tool_calls`, dispatches to `execute_tool`, and appends `role: "tool"` messages until the model returns a plain message — whose content is written to `output_file` alongside a `.trace.json` audit file. `multicoder.py`'s `build_provider` accepts `task_type` and selects `get_tools_for_task("code")` (4 tools) or `"review"` (2 read-only tools). `tools=None` preserves the existing single-turn path bit-for-bit.

**Tech Stack:** Python 3.11+, `requests`, `pytest`, `unittest.mock`. No new dependencies.

---

## File Structure

**Create:**
- `multicoder/tools/__init__.py` — empty package marker
- `multicoder/tools/schemas.py` — OpenAI tool schemas + `get_tools_for_task`
- `multicoder/tools/filesystem.py` — path validation + 4 tool functions + `execute_tool`
- `tests/test_tools_filesystem.py` — filesystem tool tests
- `tests/test_tools_schemas.py` — schema selector tests
- `tests/test_api_provider_tool_calling.py` — tool-calling loop tests

**Modify:**
- `multicoder/providers/api_provider.py` — add `tools` param, extract `_call_api`, add loop
- `multicoder.py` — `build_provider` accepts `task_type`; pass through in `cmd_exec`

---

### Task 1: Create `multicoder/tools/` package

**Files:**
- Create: `multicoder/tools/__init__.py`

- [ ] **Step 1: Create the package marker**

Create `multicoder/tools/__init__.py` as an empty file:

```python
```

(File is empty on purpose — it only exists to mark `tools/` as an importable package.)

- [ ] **Step 2: Verify import works**

Run: `python3 -c "import multicoder.tools"`
Expected: no output, exit code 0.

- [ ] **Step 3: Commit**

```bash
git add multicoder/tools/__init__.py
git commit -m "feat(tools): create multicoder.tools package"
```

---

### Task 2: Tool schemas + `get_tools_for_task`

**Files:**
- Create: `multicoder/tools/schemas.py`
- Test: `tests/test_tools_schemas.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_tools_schemas.py`:

```python
from multicoder.tools.schemas import (
    get_tools_for_task,
    READ_FILE,
    WRITE_FILE,
    EDIT_FILE,
    LIST_DIRECTORY,
    CODE_TOOLS,
    REVIEW_TOOLS,
)


def test_code_task_returns_four_tools():
    tools = get_tools_for_task("code")
    assert len(tools) == 4
    names = {t["function"]["name"] for t in tools}
    assert names == {"read_file", "write_file", "edit_file", "list_directory"}


def test_review_task_returns_read_only_subset():
    tools = get_tools_for_task("review")
    assert len(tools) == 2
    names = {t["function"]["name"] for t in tools}
    assert names == {"read_file", "list_directory"}


def test_review_tools_are_subset_of_code_tools():
    review_names = {t["function"]["name"] for t in REVIEW_TOOLS}
    code_names = {t["function"]["name"] for t in CODE_TOOLS}
    assert review_names.issubset(code_names)


def test_unknown_task_type_defaults_to_code():
    # Any non-"review" string gets the full code toolset.
    assert get_tools_for_task("something_else") == CODE_TOOLS


def test_schemas_have_openai_shape():
    for schema in [READ_FILE, WRITE_FILE, EDIT_FILE, LIST_DIRECTORY]:
        assert schema["type"] == "function"
        assert "name" in schema["function"]
        assert "description" in schema["function"]
        assert schema["function"]["parameters"]["type"] == "object"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_tools_schemas.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'multicoder.tools.schemas'`.

- [ ] **Step 3: Write the implementation**

Create `multicoder/tools/schemas.py`:

```python
"""OpenAI-compatible tool schemas for API provider tool calling."""

READ_FILE = {
    "type": "function",
    "function": {
        "name": "read_file",
        "description": "Read a text file from the project directory. Returns file contents as string.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Relative path from project root.",
                },
            },
            "required": ["path"],
        },
    },
}

WRITE_FILE = {
    "type": "function",
    "function": {
        "name": "write_file",
        "description": "Overwrite a file with new content. Creates the file if missing and creates parent directories as needed.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
    },
}

EDIT_FILE = {
    "type": "function",
    "function": {
        "name": "edit_file",
        "description": "Replace old_string with new_string in a file. old_string must appear exactly once.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "old_string": {"type": "string"},
                "new_string": {"type": "string"},
            },
            "required": ["path", "old_string", "new_string"],
        },
    },
}

LIST_DIRECTORY = {
    "type": "function",
    "function": {
        "name": "list_directory",
        "description": "List entries in a directory relative to the project root. Returns a JSON array of {name, type: 'file'|'dir'}.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {
                    "type": "string",
                    "description": "Relative path; defaults to '.'",
                },
            },
            "required": [],
        },
    },
}

CODE_TOOLS = [READ_FILE, WRITE_FILE, EDIT_FILE, LIST_DIRECTORY]
REVIEW_TOOLS = [READ_FILE, LIST_DIRECTORY]


def get_tools_for_task(task_type: str) -> list[dict]:
    """Select the tool set for a given task type.

    Review tasks get read-only tools; all other task types get the full set.
    """
    if task_type == "review":
        return REVIEW_TOOLS
    return CODE_TOOLS
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_tools_schemas.py -v`
Expected: all 5 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add multicoder/tools/schemas.py tests/test_tools_schemas.py
git commit -m "feat(tools): add OpenAI tool schemas and task-type selector"
```

---

### Task 3: Path validation helper (`_safe_path`)

**Files:**
- Create: `multicoder/tools/filesystem.py`
- Test: `tests/test_tools_filesystem.py`

- [ ] **Step 1: Write the failing test**

Create `tests/test_tools_filesystem.py`:

```python
import os
import tempfile
from pathlib import Path
import pytest


@pytest.fixture
def project_root(tmp_path, monkeypatch):
    """Reimport filesystem with tmp_path as the fixed PROJECT_ROOT."""
    monkeypatch.chdir(tmp_path)
    # Force re-import so PROJECT_ROOT = Path.cwd().resolve() picks up tmp_path.
    import importlib
    import multicoder.tools.filesystem as fs
    importlib.reload(fs)
    return tmp_path, fs


def test_safe_path_rejects_parent_traversal(project_root):
    _, fs = project_root
    with pytest.raises(fs.ToolError, match="escapes project directory"):
        fs._safe_path("../outside.txt")


def test_safe_path_rejects_absolute_outside(project_root):
    _, fs = project_root
    with pytest.raises(fs.ToolError, match="escapes project directory"):
        fs._safe_path("/etc/passwd")


def test_safe_path_accepts_relative_inside(project_root):
    root, fs = project_root
    (root / "a").mkdir()
    p = fs._safe_path("a/b.txt")
    assert p == (root / "a" / "b.txt").resolve()


def test_safe_path_rejects_symlink_escape(project_root):
    root, fs = project_root
    outside = tempfile.mkdtemp()
    link = root / "escape"
    link.symlink_to(outside)
    with pytest.raises(fs.ToolError, match="escapes project directory"):
        fs._safe_path("escape/foo.txt")
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_tools_filesystem.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'multicoder.tools.filesystem'`.

- [ ] **Step 3: Write the implementation**

Create `multicoder/tools/filesystem.py`:

```python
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
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_tools_filesystem.py -v`
Expected: 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add multicoder/tools/filesystem.py tests/test_tools_filesystem.py
git commit -m "feat(tools): add path validation helper for filesystem tools"
```

---

### Task 4: `read_file` tool

**Files:**
- Modify: `multicoder/tools/filesystem.py`
- Test: `tests/test_tools_filesystem.py` (append)

- [ ] **Step 1: Write the failing test**

Append to `tests/test_tools_filesystem.py`:

```python
def test_read_file_returns_contents(project_root):
    root, fs = project_root
    (root / "hello.txt").write_text("hi there")
    assert fs.read_file("hello.txt") == "hi there"


def test_read_file_missing(project_root):
    _, fs = project_root
    with pytest.raises(fs.ToolError, match="Not a file"):
        fs.read_file("missing.txt")


def test_read_file_rejects_directory(project_root):
    root, fs = project_root
    (root / "subdir").mkdir()
    with pytest.raises(fs.ToolError, match="Not a file"):
        fs.read_file("subdir")


def test_read_file_rejects_escape(project_root):
    _, fs = project_root
    with pytest.raises(fs.ToolError, match="escapes project directory"):
        fs.read_file("../x")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_tools_filesystem.py -v -k read_file`
Expected: FAIL with `AttributeError: module 'multicoder.tools.filesystem' has no attribute 'read_file'`.

- [ ] **Step 3: Add `read_file` to `multicoder/tools/filesystem.py`**

Append to the file:

```python
def read_file(path: str) -> str:
    p = _safe_path(path)
    if not p.is_file():
        raise ToolError(f"Not a file: {path}")
    return p.read_text()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_tools_filesystem.py -v -k read_file`
Expected: 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add multicoder/tools/filesystem.py tests/test_tools_filesystem.py
git commit -m "feat(tools): add read_file"
```

---

### Task 5: `write_file` tool

**Files:**
- Modify: `multicoder/tools/filesystem.py`
- Test: `tests/test_tools_filesystem.py` (append)

- [ ] **Step 1: Write the failing test**

Append to `tests/test_tools_filesystem.py`:

```python
def test_write_file_creates_new(project_root):
    root, fs = project_root
    result = fs.write_file("out.txt", "body")
    assert (root / "out.txt").read_text() == "body"
    assert "Wrote" in result


def test_write_file_overwrites_existing(project_root):
    root, fs = project_root
    (root / "o.txt").write_text("old")
    fs.write_file("o.txt", "new")
    assert (root / "o.txt").read_text() == "new"


def test_write_file_creates_parent_dirs(project_root):
    root, fs = project_root
    fs.write_file("a/b/c.txt", "x")
    assert (root / "a" / "b" / "c.txt").read_text() == "x"


def test_write_file_rejects_escape(project_root):
    _, fs = project_root
    with pytest.raises(fs.ToolError, match="escapes project directory"):
        fs.write_file("../x.txt", "bad")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_tools_filesystem.py -v -k write_file`
Expected: FAIL with `AttributeError: ... 'write_file'`.

- [ ] **Step 3: Add `write_file` to `multicoder/tools/filesystem.py`**

Append:

```python
def write_file(path: str, content: str) -> str:
    p = _safe_path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return f"Wrote {len(content)} chars to {path}"
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_tools_filesystem.py -v -k write_file`
Expected: 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add multicoder/tools/filesystem.py tests/test_tools_filesystem.py
git commit -m "feat(tools): add write_file"
```

---

### Task 6: `edit_file` tool with uniqueness rule

**Files:**
- Modify: `multicoder/tools/filesystem.py`
- Test: `tests/test_tools_filesystem.py` (append)

- [ ] **Step 1: Write the failing test**

Append to `tests/test_tools_filesystem.py`:

```python
def test_edit_file_replaces_unique_match(project_root):
    root, fs = project_root
    (root / "f.txt").write_text("alpha beta gamma")
    fs.edit_file("f.txt", "beta", "BETA")
    assert (root / "f.txt").read_text() == "alpha BETA gamma"


def test_edit_file_rejects_no_match(project_root):
    root, fs = project_root
    (root / "f.txt").write_text("hello")
    with pytest.raises(fs.ToolError, match="not found"):
        fs.edit_file("f.txt", "missing", "x")


def test_edit_file_rejects_multiple_matches(project_root):
    root, fs = project_root
    (root / "f.txt").write_text("x x x")
    with pytest.raises(fs.ToolError, match="appears 3 times"):
        fs.edit_file("f.txt", "x", "y")


def test_edit_file_rejects_missing_file(project_root):
    _, fs = project_root
    with pytest.raises(fs.ToolError, match="Not a file"):
        fs.edit_file("missing.txt", "a", "b")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_tools_filesystem.py -v -k edit_file`
Expected: FAIL with `AttributeError: ... 'edit_file'`.

- [ ] **Step 3: Add `edit_file` to `multicoder/tools/filesystem.py`**

Append:

```python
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_tools_filesystem.py -v -k edit_file`
Expected: 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add multicoder/tools/filesystem.py tests/test_tools_filesystem.py
git commit -m "feat(tools): add edit_file with uniqueness guard"
```

---

### Task 7: `list_directory` tool

**Files:**
- Modify: `multicoder/tools/filesystem.py`
- Test: `tests/test_tools_filesystem.py` (append)

- [ ] **Step 1: Write the failing test**

Append to `tests/test_tools_filesystem.py`:

```python
def test_list_directory_returns_entries(project_root):
    root, fs = project_root
    (root / "a.txt").write_text("")
    (root / "sub").mkdir()
    entries = fs.list_directory(".")
    assert {"name": "a.txt", "type": "file"} in entries
    assert {"name": "sub", "type": "dir"} in entries


def test_list_directory_default_path(project_root):
    root, fs = project_root
    (root / "x").write_text("")
    # No argument == current directory (project root).
    entries = fs.list_directory()
    names = [e["name"] for e in entries]
    assert "x" in names


def test_list_directory_rejects_file(project_root):
    root, fs = project_root
    (root / "f.txt").write_text("")
    with pytest.raises(fs.ToolError, match="Not a directory"):
        fs.list_directory("f.txt")


def test_list_directory_sorted(project_root):
    root, fs = project_root
    for name in ["c", "a", "b"]:
        (root / name).write_text("")
    entries = fs.list_directory(".")
    names = [e["name"] for e in entries]
    assert names == sorted(names)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_tools_filesystem.py -v -k list_directory`
Expected: FAIL with `AttributeError: ... 'list_directory'`.

- [ ] **Step 3: Add `list_directory` to `multicoder/tools/filesystem.py`**

Append:

```python
def list_directory(path: str = ".") -> list[dict]:
    p = _safe_path(path)
    if not p.is_dir():
        raise ToolError(f"Not a directory: {path}")
    return [
        {"name": entry.name, "type": "dir" if entry.is_dir() else "file"}
        for entry in sorted(p.iterdir())
    ]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_tools_filesystem.py -v -k list_directory`
Expected: 4 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add multicoder/tools/filesystem.py tests/test_tools_filesystem.py
git commit -m "feat(tools): add list_directory"
```

---

### Task 8: `execute_tool` dispatcher

**Files:**
- Modify: `multicoder/tools/filesystem.py`
- Test: `tests/test_tools_filesystem.py` (append)

- [ ] **Step 1: Write the failing test**

Append to `tests/test_tools_filesystem.py`:

```python
def test_execute_tool_read_file(project_root):
    root, fs = project_root
    (root / "a.txt").write_text("hello")
    assert fs.execute_tool("read_file", {"path": "a.txt"}) == "hello"


def test_execute_tool_list_directory_returns_json(project_root):
    import json
    root, fs = project_root
    (root / "a").write_text("")
    out = fs.execute_tool("list_directory", {"path": "."})
    parsed = json.loads(out)
    assert any(e["name"] == "a" for e in parsed)


def test_execute_tool_unknown_tool_returns_error(project_root):
    _, fs = project_root
    out = fs.execute_tool("nope", {})
    assert out.startswith("ERROR:")
    assert "unknown tool" in out


def test_execute_tool_bad_args_returns_error(project_root):
    _, fs = project_root
    out = fs.execute_tool("read_file", {"wrong_arg": "x"})
    assert out.startswith("ERROR:")


def test_execute_tool_tool_error_stringified(project_root):
    _, fs = project_root
    out = fs.execute_tool("read_file", {"path": "../escape"})
    assert out.startswith("ERROR:")
    assert "escapes project directory" in out


def test_execute_tool_never_raises(project_root):
    _, fs = project_root
    # Trigger every failure path we know of; none should raise.
    for call in [
        ("read_file", {"path": "nope"}),
        ("write_file", {"path": "../x", "content": "y"}),
        ("edit_file", {"path": "missing", "old_string": "a", "new_string": "b"}),
        ("list_directory", {"path": "../.."}),
        ("ghost", {}),
    ]:
        result = fs.execute_tool(*call)
        assert isinstance(result, str)
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_tools_filesystem.py -v -k execute_tool`
Expected: FAIL with `AttributeError: ... 'execute_tool'`.

- [ ] **Step 3: Add dispatcher to `multicoder/tools/filesystem.py`**

Append:

```python
import json as _json

_DISPATCH = {
    "read_file": read_file,
    "write_file": write_file,
    "edit_file": edit_file,
    "list_directory": list_directory,
}


def execute_tool(name: str, args: dict) -> str:
    """Dispatch a tool call. Never raises — all errors become string results."""
    fn = _DISPATCH.get(name)
    if fn is None:
        return f"ERROR: unknown tool '{name}'"
    try:
        result = fn(**args)
    except ToolError as e:
        return f"ERROR: {e}"
    except TypeError as e:
        return f"ERROR: bad arguments: {e}"
    except Exception as e:  # noqa: BLE001
        return f"ERROR: {type(e).__name__}: {e}"
    if isinstance(result, str):
        return result
    return _json.dumps(result)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/test_tools_filesystem.py -v`
Expected: all filesystem tests PASS (including earlier tasks).

- [ ] **Step 5: Commit**

```bash
git add multicoder/tools/filesystem.py tests/test_tools_filesystem.py
git commit -m "feat(tools): add execute_tool dispatcher"
```

---

### Task 9: Refactor `APIProvider.run` to extract `_call_api` (no behavior change)

Preserves single-turn behavior; splits HTTP + error classification out of `run()` so Task 10's loop can reuse it.

**Files:**
- Modify: `multicoder/providers/api_provider.py`
- Existing test: `tests/test_providers.py` (no changes — regression guard)

- [ ] **Step 1: Confirm existing tests pass before refactor**

Run: `pytest tests/test_providers.py -v`
Expected: all existing `test_api_provider_*` tests PASS.

- [ ] **Step 2: Replace `multicoder/providers/api_provider.py` with the refactored version**

Overwrite `multicoder/providers/api_provider.py`:

```python
import requests
from pathlib import Path
from .base import BaseProvider, ProviderError

TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}
NON_TRANSIENT_STATUS_CODES = {400, 401, 403}


class APIProvider(BaseProvider):
    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None,
        timeout: int = 120,
        tools: list[dict] | None = None,
    ):
        if not api_key:
            raise ProviderError("API key is required but not provided", transient=False)
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key = api_key
        self.timeout = timeout
        self.tools = tools

    @property
    def model_info(self) -> str:
        return self.model

    def run(self, task_file: str, output_file: str) -> None:
        task_content = Path(task_file).read_text()
        messages = [{"role": "user", "content": task_content}]

        # Single-turn path (preserved exactly).
        msg = self._call_api(messages)
        content = msg.get("content") or ""
        Path(output_file).write_text(content)

    def _call_api(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        """POST to chat/completions and return the assistant message.

        Raises ProviderError on HTTP/network failures, with the existing
        transient/non-transient classification.
        """
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "messages": messages,
        }
        if tools:
            payload["tools"] = tools

        try:
            response = requests.post(url, headers=headers, json=payload, timeout=self.timeout)
        except requests.exceptions.Timeout:
            raise ProviderError(
                f"API request timed out after {self.timeout}s: {self.base_url}",
                transient=True,
            )
        except requests.exceptions.ConnectionError:
            raise ProviderError(
                f"Connection error: {self.base_url}",
                transient=True,
            )

        if response.status_code in TRANSIENT_STATUS_CODES:
            raise ProviderError(
                f"API error {response.status_code}: {response.text[:300]}",
                transient=True,
            )
        if response.status_code in NON_TRANSIENT_STATUS_CODES:
            raise ProviderError(
                f"API error {response.status_code}: {response.text[:300]}",
                transient=False,
            )
        if response.status_code != 200:
            raise ProviderError(
                f"Unexpected API status {response.status_code}: {response.text[:300]}",
                transient=False,
            )

        data = response.json()
        return data["choices"][0]["message"]
```

- [ ] **Step 3: Run existing tests to confirm no regression**

Run: `pytest tests/test_providers.py -v`
Expected: all existing tests still PASS.

- [ ] **Step 4: Commit**

```bash
git add multicoder/providers/api_provider.py
git commit -m "refactor(api_provider): extract _call_api and add tools constructor param"
```

---

### Task 10: Tool-calling loop in `APIProvider.run`

**Files:**
- Modify: `multicoder/providers/api_provider.py`
- Create: `tests/test_api_provider_tool_calling.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_api_provider_tool_calling.py`:

```python
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from multicoder.providers.api_provider import APIProvider
from multicoder.providers.base import ProviderError


def _mock_response(message: dict, status_code: int = 200):
    r = MagicMock()
    r.status_code = status_code
    r.json.return_value = {"choices": [{"message": message}]}
    return r


def _run_provider(provider, task_text):
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False) as tf:
        tf.write(task_text)
        tf.flush()
        task_path = tf.name
    out_path = task_path + ".out"
    provider.run(task_file=task_path, output_file=out_path)
    result = Path(out_path).read_text()
    trace_path = Path(out_path + ".trace.json")
    trace = json.loads(trace_path.read_text()) if trace_path.exists() else None
    os.unlink(task_path)
    os.unlink(out_path)
    if trace_path.exists():
        os.unlink(trace_path)
    return result, trace


def test_single_turn_unchanged_when_tools_none():
    """tools=None preserves old single-turn behavior; no trace file written."""
    provider = APIProvider(
        base_url="https://api.example.com/v1",
        model="test-model",
        api_key="k",
        tools=None,
    )
    mock = _mock_response({"content": "plain answer"})
    with patch("multicoder.providers.api_provider.requests.post", return_value=mock):
        result, trace = _run_provider(provider, "hi")
    assert result == "plain answer"
    assert trace is None


def test_loop_terminates_on_plain_message(tmp_path, monkeypatch):
    """Two-turn exchange: tool_call → tool result → plain message wins."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "target.txt").write_text("file body")

    # Reload filesystem so PROJECT_ROOT picks up tmp_path.
    import importlib, multicoder.tools.filesystem as fs
    importlib.reload(fs)
    monkeypatch.setattr(
        "multicoder.providers.api_provider.execute_tool", fs.execute_tool
    )

    from multicoder.tools.schemas import CODE_TOOLS
    provider = APIProvider(
        base_url="https://api.example.com/v1",
        model="test-model",
        api_key="k",
        tools=CODE_TOOLS,
    )

    responses = [
        _mock_response({
            "content": None,
            "tool_calls": [{
                "id": "call_1",
                "function": {
                    "name": "read_file",
                    "arguments": json.dumps({"path": "target.txt"}),
                },
            }],
        }),
        _mock_response({"content": "final answer"}),
    ]
    with patch("multicoder.providers.api_provider.requests.post", side_effect=responses):
        result, trace = _run_provider(provider, "read target.txt")
    assert result == "final answer"
    assert trace is not None
    assert any(entry.get("tool") == "read_file" for entry in trace)


def test_loop_raises_on_iteration_cap(tmp_path, monkeypatch):
    """Model that never stops calling tools hits 20-iteration cap."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.txt").write_text("x")
    import importlib, multicoder.tools.filesystem as fs
    importlib.reload(fs)
    monkeypatch.setattr(
        "multicoder.providers.api_provider.execute_tool", fs.execute_tool
    )

    from multicoder.tools.schemas import CODE_TOOLS
    provider = APIProvider(
        base_url="https://api.example.com/v1",
        model="test-model",
        api_key="k",
        tools=CODE_TOOLS,
    )
    infinite = _mock_response({
        "content": None,
        "tool_calls": [{
            "id": "call_x",
            "function": {
                "name": "read_file",
                "arguments": json.dumps({"path": "a.txt"}),
            },
        }],
    })
    with patch("multicoder.providers.api_provider.requests.post", return_value=infinite):
        with pytest.raises(ProviderError) as exc:
            _run_provider(provider, "loop forever")
    assert exc.value.transient is False
    assert "20 iterations" in str(exc.value)


def test_tool_error_reaches_model_as_string(tmp_path, monkeypatch):
    """A bad tool call returns an ERROR string; loop continues and terminates."""
    monkeypatch.chdir(tmp_path)
    import importlib, multicoder.tools.filesystem as fs
    importlib.reload(fs)
    monkeypatch.setattr(
        "multicoder.providers.api_provider.execute_tool", fs.execute_tool
    )

    from multicoder.tools.schemas import CODE_TOOLS
    provider = APIProvider(
        base_url="https://api.example.com/v1",
        model="test-model",
        api_key="k",
        tools=CODE_TOOLS,
    )
    responses = [
        _mock_response({
            "content": None,
            "tool_calls": [{
                "id": "c1",
                "function": {
                    "name": "read_file",
                    "arguments": json.dumps({"path": "../escape"}),
                },
            }],
        }),
        _mock_response({"content": "gave up"}),
    ]
    captured_messages = []

    def fake_post(url, headers, json, timeout):
        captured_messages.append(list(json["messages"]))
        return responses.pop(0)

    with patch("multicoder.providers.api_provider.requests.post", side_effect=fake_post):
        result, trace = _run_provider(provider, "try escape")
    assert result == "gave up"
    # Second request must have seen the ERROR tool result in messages.
    second_msgs = captured_messages[1]
    tool_msg = [m for m in second_msgs if m.get("role") == "tool"][0]
    assert tool_msg["content"].startswith("ERROR:")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/test_api_provider_tool_calling.py -v`
Expected: FAIL — either `ImportError` for `execute_tool` in api_provider, or `AssertionError` because current `run()` ignores `tools`.

- [ ] **Step 3: Implement the loop**

Modify `multicoder/providers/api_provider.py`. Add import at the top:

```python
import json
from ..tools.filesystem import execute_tool
```

Add module constant:

```python
MAX_ITERATIONS = 20
```

Replace the body of `run()` with:

```python
    def run(self, task_file: str, output_file: str) -> None:
        task_content = Path(task_file).read_text()
        messages = [{"role": "user", "content": task_content}]

        if not self.tools:
            msg = self._call_api(messages)
            Path(output_file).write_text(msg.get("content") or "")
            return

        trace: list[dict] = []
        for iteration in range(MAX_ITERATIONS):
            msg = self._call_api(messages, tools=self.tools)
            messages.append(msg)
            trace.append({"iteration": iteration, "message": msg})

            tool_calls = msg.get("tool_calls")
            if not tool_calls:
                Path(output_file).write_text(msg.get("content") or "")
                Path(output_file + ".trace.json").write_text(
                    json.dumps(trace, indent=2, default=str)
                )
                return

            for call in tool_calls:
                name = call["function"]["name"]
                try:
                    args = json.loads(call["function"]["arguments"] or "{}")
                except json.JSONDecodeError as e:
                    result = f"ERROR: invalid JSON arguments: {e}"
                else:
                    result = execute_tool(name, args)
                messages.append({
                    "role": "tool",
                    "tool_call_id": call["id"],
                    "content": result,
                })
                trace.append({
                    "iteration": iteration,
                    "tool": name,
                    "args": call["function"].get("arguments"),
                    "result": result[:500],
                })

        raise ProviderError(
            f"Tool-calling loop exceeded {MAX_ITERATIONS} iterations",
            transient=False,
        )
```

- [ ] **Step 4: Run all provider tests**

Run: `pytest tests/test_api_provider_tool_calling.py tests/test_providers.py -v`
Expected: all new tests PASS and all existing single-turn tests still PASS.

- [ ] **Step 5: Commit**

```bash
git add multicoder/providers/api_provider.py tests/test_api_provider_tool_calling.py
git commit -m "feat(api_provider): add tool-calling loop with trace and iteration cap"
```

---

### Task 11: Wire `task_type` through `build_provider` and `cmd_exec`

**Files:**
- Modify: `multicoder.py`

- [ ] **Step 1: Update `build_provider` signature**

Open `/Users/feierkang/Desktop/UCSD/Multicoder/multicoder.py`. Replace the existing `build_provider` function (lines 25–50) with:

```python
def build_provider(provider_name: str, config: dict, task_type: str | None = None):
    """Instantiate a provider from config.

    For `type: "api"` providers, task_type selects the tool set exposed to the
    model (CODE_TOOLS for code/default tasks, REVIEW_TOOLS for review).
    If task_type is None, the provider is built in single-turn mode.
    """
    from multicoder.tools.schemas import get_tools_for_task

    pconfig = get_provider_config(config, provider_name)
    ptype = pconfig["type"]

    if ptype == "current":
        raise ConfigError(
            f"Provider '{provider_name}' has type 'current' and cannot be called externally. "
            "It should be handled by the skill layer, not multicoder.py."
        )
    elif ptype == "cli":
        return CLIProvider(
            command=pconfig["command"],
            timeout=pconfig.get("timeout", 300)
        )
    elif ptype == "api":
        api_key_env = pconfig.get("api_key_env", "")
        api_key = os.environ.get(api_key_env)
        tools = get_tools_for_task(task_type) if task_type else None
        return APIProvider(
            base_url=pconfig["base_url"],
            model=pconfig["model"],
            api_key=api_key,
            timeout=pconfig.get("timeout", 120),
            tools=tools,
        )
    else:
        raise ConfigError(f"Unknown provider type: {ptype}")
```

- [ ] **Step 2: Update `cmd_exec` to pass `task_type`**

In `cmd_exec` (around line 53), replace the loop that builds providers:

Before:
```python
    for name in chain_names:
        try:
            providers.append((name, build_provider(name, config)))
        except (ProviderError, ConfigError) as e:
            skipped.append((name, str(e)))
```

After:
```python
    task_type = args.task_type or "code"
    for name in chain_names:
        try:
            providers.append((name, build_provider(name, config, task_type=task_type)))
        except (ProviderError, ConfigError) as e:
            skipped.append((name, str(e)))
```

- [ ] **Step 3: Run the full test suite**

Run: `pytest -v`
Expected: all tests PASS (nothing should regress; no new tests for this wiring task — covered by existing test_cli.py integration with args parsing, plus manual verification).

- [ ] **Step 4: Smoke-test the CLI with `--help`**

Run: `python3 multicoder.py exec --help`
Expected: help text prints without error; confirms import chain is intact.

- [ ] **Step 5: Commit**

```bash
git add multicoder.py
git commit -m "feat(cli): pass task_type into build_provider so API providers get tools"
```

---

### Task 12: Update installer file list

**Files:**
- Modify: `install.sh`

- [ ] **Step 1: Add new tool files to the installer**

Open `/Users/feierkang/Desktop/UCSD/Multicoder/install.sh`. In the `FILES=(...)` array (around line 52), add three lines so the installer downloads the new package:

```bash
    "multicoder/tools/__init__.py"
    "multicoder/tools/schemas.py"
    "multicoder/tools/filesystem.py"
```

The updated array should look like:

```bash
FILES=(
    "multicoder.py"
    "multicoder/__init__.py"
    "multicoder/config.py"
    "multicoder/fallback.py"
    "multicoder/session.py"
    "multicoder/providers/__init__.py"
    "multicoder/providers/base.py"
    "multicoder/providers/cli_provider.py"
    "multicoder/providers/api_provider.py"
    "multicoder/tools/__init__.py"
    "multicoder/tools/schemas.py"
    "multicoder/tools/filesystem.py"
    ".env.example"
    ".multicoder.json"
)
```

- [ ] **Step 2: Verify the installer still parses**

Run: `bash -n install.sh`
Expected: no output, exit code 0 (syntax check passes).

- [ ] **Step 3: Commit**

```bash
git add install.sh
git commit -m "chore(install): ship multicoder.tools package"
```

---

### Task 13: Full regression run

- [ ] **Step 1: Run the whole suite**

Run: `pytest -v`
Expected: all tests PASS (test_cli, test_config, test_fallback, test_providers, test_session, test_tools_filesystem, test_tools_schemas, test_api_provider_tool_calling).

- [ ] **Step 2: Check git log**

Run: `git log --oneline -15`
Expected: chronological commits from Task 1 through Task 12, clean history.

- [ ] **Step 3: No commit needed for this task** — it's verification only.

---

## Summary of spec coverage

| Spec section | Implemented in |
|---|---|
| Module layout (tools package) | Tasks 1, 2, 3 |
| Tool schemas + `get_tools_for_task` | Task 2 |
| `_safe_path` + security scope | Task 3 |
| `read_file` | Task 4 |
| `write_file` | Task 5 |
| `edit_file` + uniqueness | Task 6 |
| `list_directory` | Task 7 |
| `execute_tool` dispatcher (never raises) | Task 8 |
| `APIProvider` `tools` param + `_call_api` extraction | Task 9 |
| Tool-calling loop + trace + iteration cap | Task 10 |
| Backward compatibility (single-turn preserved) | Tasks 9, 10 (test `test_single_turn_unchanged_when_tools_none`) |
| `build_provider(task_type=...)` wiring | Task 11 |
| Installer ships new package | Task 12 |
| Test strategy (schemas, filesystem, tool-calling loop) | Tasks 2, 3–8, 10 |
