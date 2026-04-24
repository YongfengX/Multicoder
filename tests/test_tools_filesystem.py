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
