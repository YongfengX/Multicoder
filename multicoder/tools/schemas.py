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
                "path": {
                    "type": "string",
                    "description": "Relative path from project root.",
                },
                "content": {
                    "type": "string",
                    "description": "File contents to write.",
                },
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
                "path": {
                    "type": "string",
                    "description": "Relative path from project root.",
                },
                "old_string": {
                    "type": "string",
                    "description": "String to find and replace. Must appear exactly once in the file.",
                },
                "new_string": {
                    "type": "string",
                    "description": "Replacement string.",
                },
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
