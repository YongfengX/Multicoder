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
