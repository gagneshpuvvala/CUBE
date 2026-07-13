"""
NOVA Tool Registry -- Defines all available tools in OpenAI function-calling format.
These definitions are sent to the LLM so it knows what actions NOVA can perform.
"""


def _add_confidence(tool: dict) -> dict:
    # Removed _confidence parameter as it breaks strict JSON schemas for Groq/OpenRouter native tools
    return tool


def get_all_tools() -> list[dict]:
    """Return all tool definitions for LLM function calling."""
    tools = [
        # ─── Application Control ──────────────────────────
        {
            "type": "function",
            "function": {
                "name": "open_application",
                "description": (
                    "Open a desktop application by name. Examples: 'spotify', 'chrome', "
                    "'notepad', 'calculator', 'file explorer', 'vscode'"
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "app_name": {
                            "type": "string",
                            "description": "The name of the application to open.",
                        }
                    },
                    "required": ["app_name"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "close_application",
                "description": "Close a running desktop application by name.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "app_name": {
                            "type": "string",
                            "description": "The name of the application to close.",
                        }
                    },
                    "required": ["app_name"],
                },
            },
        },

        # ─── Keyboard & Mouse ─────────────────────────────
        {
            "type": "function",
            "function": {
                "name": "type_text",
                "description": (
                    "Type text using the keyboard. Optionally focus a specific window first."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {
                            "type": "string",
                            "description": "The text to type.",
                        },
                        "press_enter": {
                            "type": "boolean",
                            "description": "Whether to press Enter after typing.",
                        },
                        "window_title": {
                            "type": "string",
                            "description": "Optional window title to focus before typing.",
                        },
                    },
                    "required": ["text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "press_key",
                "description": (
                    "Press a keyboard key or key combination such as 'enter' or 'ctrl+l'."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "key": {
                            "type": "string",
                            "description": "The key or key combination to press.",
                        },
                        "window_title": {
                            "type": "string",
                            "description": "Optional window title to focus first.",
                        },
                    },
                    "required": ["key"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "click_position",
                "description": "Click the mouse at a specific position.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "x": {"type": "integer", "description": "X coordinate."},
                        "y": {"type": "integer", "description": "Y coordinate."},
                        "button": {
                            "type": "string",
                            "enum": ["left", "right", "middle"],
                            "description": "Mouse button to click.",
                        },
                        "window_title": {
                            "type": "string",
                            "description": (
                                "Optional window title to focus. If provided, x and y are "
                                "relative to the window's top-left."
                            ),
                        },
                    },
                    "required": ["x", "y"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "scroll",
                "description": "Scroll the mouse wheel up or down.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "direction": {
                            "type": "string",
                            "enum": ["up", "down"],
                            "description": "Scroll direction.",
                        },
                        "clicks": {
                            "type": "integer",
                            "description": "Number of scroll clicks (default 3).",
                        },
                    },
                    "required": ["direction"],
                },
            },
        },

        # ─── Screen Vision ────────────────────────────────
        {
            "type": "function",
            "function": {
                "name": "take_screenshot",
                "description": "Take a screenshot of the current screen and save it.",
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "describe_screen",
                "description": (
                    "Look at the current screen and describe what you see. "
                    "Use this when the user asks you to see their screen, look at something, "
                    "or when you need visual context to help them."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "question": {
                            "type": "string",
                            "description": "Optional specific question about what's on screen.",
                        },
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "find_on_screen",
                "description": (
                    "Find a specific UI element, button, or text on the screen. "
                    "Returns the approximate coordinates where it appears."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "description": {
                            "type": "string",
                            "description": "Description of the UI element to find (e.g., 'the red X button', 'the search bar', 'the play button').",
                        },
                    },
                    "required": ["description"],
                },
            },
        },

        # ─── File Operations ──────────────────────────────
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Read the contents of a file.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "The full path to the file to read.",
                        }
                    },
                    "required": ["file_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_file",
                "description": "Write content to a file, creating it if needed.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "The full path to the file to write.",
                        },
                        "content": {
                            "type": "string",
                            "description": "The content to write.",
                        },
                    },
                    "required": ["file_path", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "delete_file",
                "description": "Delete a file. Dangerous and should require confirmation.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "file_path": {
                            "type": "string",
                            "description": "The full path to the file to delete.",
                        }
                    },
                    "required": ["file_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_directory",
                "description": "List all files and folders in a directory.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "directory_path": {
                            "type": "string",
                            "description": "The full path to the directory to list.",
                        }
                    },
                    "required": ["directory_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "create_project",
                "description": "Generate a starter website, script, or Python project.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "project_type": {
                            "type": "string",
                            "enum": ["html_website", "python_script", "python_project"],
                            "description": "Type of project to generate.",
                        },
                        "project_name": {
                            "type": "string",
                            "description": "Name of the project folder.",
                        },
                        "requirements": {
                            "type": "string",
                            "description": "Description of what the project should do.",
                        },
                        "output_directory": {
                            "type": "string",
                            "description": (
                                "Directory to create the project in. Defaults to the Desktop."
                            ),
                        },
                    },
                    "required": ["project_type", "project_name", "requirements"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "run_python_code",
                "description": "Run a Python script inside NOVA's workspace directory.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "script_path": {
                            "type": "string",
                            "description": (
                                "Path to the Python file to run. It must live inside the "
                                "workspace directory."
                            ),
                        }
                    },
                    "required": ["script_path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "start_server",
                "description": (
                    "Start a local static file server for a website folder and return a localhost URL."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "directory_path": {
                            "type": "string",
                            "description": (
                                "Website folder to serve. If omitted, use the most recently created website."
                            ),
                        },
                        "port": {
                            "type": "integer",
                            "description": "Local port to use, such as 8080.",
                        },
                    },
                    "required": [],
                },
            },
        },

        # ─── Web & Search ─────────────────────────────────
        {
            "type": "function",
            "function": {
                "name": "search_web",
                "description": (
                    "Search the web and return actual results with titles, URLs, and snippets. "
                    "Use this when the user wants to find information online."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "The search query.",
                        }
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "open_url",
                "description": "Open a URL in the default web browser.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "url": {
                            "type": "string",
                            "description": "The URL to open.",
                        }
                    },
                    "required": ["url"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_webpage",
                "description": (
                    "Fetch and read the text content of a webpage. "
                    "Returns the page text without needing to open a browser."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "url": {
                            "type": "string",
                            "description": "The URL of the webpage to read.",
                        }
                    },
                    "required": ["url"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "browse_website",
                "description": (
                    "Open a website in a headless browser and optionally interact with it. "
                    "Can click buttons, fill forms, scroll, and read page content. "
                    "Use when you need to interact with a website beyond just reading it."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "url": {
                            "type": "string",
                            "description": "The URL to browse.",
                        },
                        "actions": {
                            "type": "array",
                            "description": "Optional list of actions to perform on the page.",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "type": {
                                        "type": "string",
                                        "enum": ["click", "type", "scroll", "wait", "screenshot"],
                                        "description": "The type of action.",
                                    },
                                    "selector": {
                                        "type": "string",
                                        "description": "CSS selector of the element (for click/type).",
                                    },
                                    "text": {
                                        "type": "string",
                                        "description": "Text to type (for type action).",
                                    },
                                    "direction": {
                                        "type": "string",
                                        "enum": ["up", "down"],
                                        "description": "Scroll direction.",
                                    },
                                    "seconds": {
                                        "type": "number",
                                        "description": "Seconds to wait (for wait action).",
                                    },
                                },
                            },
                        },
                    },
                    "required": ["url"],
                },
            },
        },

        # ─── System Control ───────────────────────────────
        {
            "type": "function",
            "function": {
                "name": "set_volume",
                "description": "Set the system volume level (0-100).",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "level": {
                            "type": "integer",
                            "description": "Volume level from 0 (mute) to 100 (max).",
                        }
                    },
                    "required": ["level"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_system_info",
                "description": (
                    "Get system information including OS, CPU, RAM, disk space, battery, and uptime."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_running_processes",
                "description": "List the top running processes sorted by memory usage.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "limit": {
                            "type": "integer",
                            "description": "Max number of processes to return (default 20).",
                        }
                    },
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "get_clipboard",
                "description": "Get the current text content of the clipboard.",
                "parameters": {
                    "type": "object",
                    "properties": {},
                    "required": [],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "set_clipboard",
                "description": "Copy text to the clipboard.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "text": {
                            "type": "string",
                            "description": "The text to copy to clipboard.",
                        }
                    },
                    "required": ["text"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "run_shell_command",
                "description": (
                    "Run a shell command on the system and return the output. "
                    "DANGEROUS — use only when explicitly requested by the user. "
                    "Always requires user confirmation before execution."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "command": {
                            "type": "string",
                            "description": "The shell command to execute.",
                        },
                        "timeout": {
                            "type": "integer",
                            "description": "Max seconds to wait for completion (default 30).",
                        },
                    },
                    "required": ["command"],
                },
            },
        },

        # ─── Memory ───────────────────────────────────────
        {
            "type": "function",
            "function": {
                "name": "remember_fact",
                "description": (
                    "Store a fact about the user for future reference. "
                    "Use this when the user tells you their name, preferences, schedule, "
                    "or any personal information you should remember."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "category": {
                            "type": "string",
                            "enum": ["personal", "preference", "habit", "schedule", "technical", "general"],
                            "description": "Category of the fact.",
                        },
                        "key": {
                            "type": "string",
                            "description": "Short label for the fact (e.g., 'name', 'favorite_color').",
                        },
                        "value": {
                            "type": "string",
                            "description": "The fact value (e.g., 'Gagnesh', 'blue').",
                        },
                    },
                    "required": ["category", "key", "value"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "recall_memory",
                "description": (
                    "Search NOVA's memory for information about the user or past conversations. "
                    "Use when the user asks 'what do you know about me' or similar."
                ),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {
                            "type": "string",
                            "description": "What to search for in memory.",
                        }
                    },
                    "required": ["query"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "forget_fact",
                "description": "Delete a specific fact from memory when the user asks you to forget something.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "key": {
                            "type": "string",
                            "description": "The fact key to forget.",
                        }
                    },
                    "required": ["key"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "remember_preference",
                "description": "Store a user preference or setting for future reuse.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "key": {
                            "type": "string",
                            "description": "Preference key.",
                        },
                        "value": {
                            "type": "string",
                            "description": "Preference value.",
                        },
                    },
                    "required": ["key", "value"],
                },
            },
        },

        # ─── User Interaction ─────────────────────────────
        {
            "type": "function",
            "function": {
                "name": "ask_user",
                "description": "Ask the user a clarifying question before proceeding.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "question": {
                            "type": "string",
                            "description": "The question to ask the user.",
                        }
                    },
                    "required": ["question"],
                },
            },
        },
    ]

    return [_add_confidence(tool) for tool in tools]


def get_tool_names() -> list[str]:
    """Return a list of all tool function names."""
    return [tool["function"]["name"] for tool in get_all_tools()]


def get_tool_by_name(name: str) -> dict | None:
    """Find a tool definition by its function name."""
    for tool in get_all_tools():
        if tool["function"]["name"] == name:
            return tool
    return None
