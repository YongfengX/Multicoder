# Tool Calling for API Providers — Design Spec

**Date:** 2026-04-21
**Status:** Approved (pending implementation)

## Motivation

Currently `APIProvider` (MiniMax, Qwen, DashScope) runs a single-turn request: the task file contents become one user message, the assistant's reply becomes the output. The thinker (Claude) has to paste or summarize source code into the task file before the API model can see it. Two problems:

1. **Hallucination in review.** When Claude summarizes code for MiniMax to review, MiniMax reviews the summary rather than the real code and reports issues that don't exist.
2. **Round-tripping in code tasks.** The API model can only produce diffs/snippets as text; Claude has to read them back and apply them, which defeats much of the point of delegating.

Giving API providers tool-calling access to the filesystem lets them read the real code directly, and for code tasks, write/edit files themselves.

## Scope

Extend `APIProvider` to support OpenAI-compatible tool calling with a fixed, task-type-dependent toolset, scoped to the project directory. CLI providers (codex) are unaffected — they already have filesystem access via their own runtime. The `current` provider type (Claude itself) is unaffected.

Out of scope:
- Shell execution (`run_bash`) — deliberately excluded for safety.
- Search tools (`grep`/`search_files`) — may be added later; not needed for first iteration.
- Streaming output — tracked separately.
- Tool calling for CLI providers — they don't need it.

## Design

### Core decisions

| Decision | Value |
|---|---|
| Tool set (code tasks) | `read_file`, `write_file`, `edit_file`, `list_directory` |
| Tool set (review tasks) | `read_file`, `list_directory` (read-only subset) |
| Security scope | Project directory only (`cwd` and subdirs); absolute paths and `..` escapes rejected |
| Output contract | Final assistant message → `output_file`; full trace → `output_file.trace.json` |
| Max iterations | 20 (exceeding raises `ProviderError(transient=False)` → fallback) |
| Opt-in mechanism | Implicit via `task_type` at `build_provider` time; no config flag needed |

### Module layout

```
multicoder/
  tools/
    __init__.py
    filesystem.py     # 4 tool functions + path validation + execute_tool dispatcher
    schemas.py        # OpenAI tool schemas + get_tools_for_task()
  providers/
    api_provider.py   # extended with tools parameter + tool-calling loop
multicoder.py         # build_provider passes task_type → schema selection
```

**Separation of concerns:**
- `filesystem.py` — pure functions over args dicts; no awareness of HTTP or message formats.
- `schemas.py` — pure data; OpenAI JSON schemas and the `get_tools_for_task("code"|"review")` selector.
- `api_provider.py` — protocol layer: multi-turn loop, `tool_call` dispatch into `filesystem.py`, trace accumulation.

### Tool schemas (`schemas.py`)

Four OpenAI-format function definitions with minimal descriptions. Selector:

```python
CODE_TOOLS    = [READ_FILE, WRITE_FILE, EDIT_FILE, LIST_DIRECTORY]
REVIEW_TOOLS  = [READ_FILE, LIST_DIRECTORY]

def get_tools_for_task(task_type: str) -> list[dict]:
    return REVIEW_TOOLS if task_type == "review" else CODE_TOOLS
```

Schema parameters:
- `read_file(path)` → file contents
- `write_file(path, content)` → overwrite/create file; creates parent dirs
- `edit_file(path, old_string, new_string)` → replace exact match; `old_string` must appear exactly once
- `list_directory(path=".")` → `[{name, type: "file"|"dir"}, ...]`

### `filesystem.py` contract

- `PROJECT_ROOT = Path.cwd().resolve()` locked at module import time. The `multicoder` wrapper script already `cd`s to the user's project root, so this is correct.
- `_safe_path(rel)` resolves under `PROJECT_ROOT` (expanding `..` and symlinks via `Path.resolve()`) then verifies prefix via `relative_to()`. Any escape raises `ToolError`.
- `edit_file` rejects non-unique `old_string` matches (count must equal 1), mirroring Claude Code's Edit tool semantics.
- `execute_tool(name, args) -> str` is the single entry point called by `api_provider`. It **never raises** — all errors (unknown tool, bad args, `ToolError`, unexpected exceptions) are stringified and returned as the tool's result so the model can observe and recover.
- Non-string results (e.g. `list_directory`) are JSON-serialized before return.

### `api_provider.py` loop

New `tools` constructor parameter (default `None` for backward compatibility):

- `tools is None` → existing single-turn path, unchanged.
- `tools` is a non-empty list → enter tool-calling loop.

Loop shape:
1. POST `messages` + `tools` to `{base_url}/chat/completions`.
2. Append assistant message to `messages`; append to `trace`.
3. If no `tool_calls` → write assistant `content` to `output_file`, write `trace` to `output_file + ".trace.json"`, return.
4. Otherwise: for each tool call, run `execute_tool(name, json.loads(args))`, append a `role: "tool"` message with `tool_call_id` and result. Append to trace (truncate result to 500 chars in trace only; full result stays in `messages`).
5. Repeat up to `MAX_ITERATIONS = 20`; exceeding raises `ProviderError(f"Tool-calling loop exceeded 20 iterations", transient=False)` → fallback fires.

Existing HTTP error classification (429/5xx transient, 400/401/403 non-transient) is extracted to a `_call_api(messages, tools=None)` helper and reused on every iteration.

### `multicoder.py` wiring

`build_provider(provider_name, config, task_type=None)` gains a `task_type` parameter. For `type: "api"` providers:

```python
tools = get_tools_for_task(task_type) if task_type else None
return APIProvider(..., tools=tools)
```

`cmd_exec` passes `args.task_type` when constructing providers. CLI providers ignore `task_type`.

### Output contract

For a task writing to `output_file=report.md`:
- `report.md` — final assistant message content (the report or change summary).
- `report.md.trace.json` — list of `{iteration, message}` and `{iteration, tool, args, result}` entries, in order.

This keeps the existing contract: Claude still reads `output_file` to get the executor's conclusion. The trace is optional audit evidence.

### Security

- All paths flow through `_safe_path`. `Path.resolve()` followed by `relative_to(PROJECT_ROOT)` is the chokepoint.
- Symlinks pointing outside the project are blocked because `resolve()` expands them before the prefix check.
- No filesystem operation outside the project directory is possible through the tool interface.
- Shell execution is not exposed.

### Backward compatibility

- `APIProvider(tools=None)` preserves current single-turn behavior bit-for-bit.
- `build_provider` defaults `task_type=None`, so any existing call site that doesn't pass it gets single-turn.
- Config file schema is unchanged — no new fields required.
- CLI providers and the `current` provider type are untouched.

## Testing

- `tests/test_tools_filesystem.py` — path traversal rejection (`..`, absolute paths, symlink escapes); happy-path read/write/edit/list; `edit_file` uniqueness rule (zero matches and multiple matches both error); non-existent file errors; `execute_tool` never raises.
- `tests/test_tools_schemas.py` — `get_tools_for_task("code")` returns 4 tools, `"review")` returns 2; review tools are a subset.
- `tests/test_api_provider_tool_calling.py` — mock `requests.post` to script multi-turn exchanges: single-turn (tools=None) unchanged; two-turn ending with text message writes output and trace; tool_call args with bad JSON still reach model as error string; iteration cap triggers `ProviderError(transient=False)`.

Integration tests against real APIs are not written; verified manually via `/multicoder` after implementation.

## Non-goals

- No retry logic inside the tool-calling loop for tool errors — errors return to the model as strings, and the model chooses whether to retry. HTTP-level retries remain in the outer fallback layer.
- No per-provider opt-out. If a configured API provider doesn't support tool calling and the request includes `tools`, the resulting HTTP error falls through the normal error classification and triggers fallback to the next provider.
