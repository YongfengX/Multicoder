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
