"""
NOVA Task Planner -- Converts natural language into structured execution plans.
Only creates plans for actual tasks, not conversation.
"""

import json
import logging
import re
from pathlib import Path
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

from core.config import Config

logger = logging.getLogger("nova.planner")


class StepStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"
    WAITING_CONFIRMATION = "waiting_confirmation"


@dataclass
class TaskStep:
    """A single step in a task plan."""
    action: str
    params: dict = field(default_factory=dict)
    description: str = ""
    requires_confirmation: bool = False
    confidence: float = 1.0
    status: StepStatus = StepStatus.PENDING
    result: Optional[str] = None
    error: Optional[str] = None
    tool_call_id: Optional[str] = None

    def to_dict(self) -> dict:
        return {
            "action": self.action,
            "params": self.params,
            "description": self.description,
            "requires_confirmation": self.requires_confirmation,
            "status": self.status.value,
            "result": self.result,
            "error": self.error,
        }


@dataclass
class TaskPlan:
    """A structured execution plan with multiple steps."""
    original_request: str
    steps: list[TaskStep] = field(default_factory=list)
    clarification_needed: Optional[str] = None
    is_conversational: bool = False
    response_text: Optional[str] = None

    @property
    def is_complete(self) -> bool:
        if not self.steps:
            return True
        return all(
            s.status in (StepStatus.SUCCESS, StepStatus.SKIPPED)
            for s in self.steps
        )

    @property
    def has_failed(self) -> bool:
        return any(s.status == StepStatus.FAILED for s in self.steps)

    @property
    def current_step(self) -> Optional[TaskStep]:
        for step in self.steps:
            if step.status == StepStatus.PENDING:
                return step
        return None

    def summary(self) -> str:
        """Compact one-line summary for logs (not the old plan UI)."""
        if not self.steps:
            return ""
        return " · ".join(s.description for s in self.steps)


# Actions that require user confirmation before execution
DANGEROUS_ACTIONS = {
    "delete_file",
    "close_application",
    "run_shell_command",
    "lock_screen",
}


class TaskPlanner:
    """
    Converts natural language requests into structured TaskPlans.
    Only creates action plans for real tasks, not conversation.
    """

    def __init__(self, llm, memory=None):
        self._llm = llm
        self._memory = memory

    def classify_intent(self, user_message: str) -> str:
        """
        Use the LLM to classify the user's intent into: CHAT or ACTION.
        This runs quickly before full planning to avoid tool hallucination on simple chats.
        """
        sys_prompt = (
            "You are an intent classifier for a desktop AI assistant. "
            "Categorize the user's message as either 'ACTION' (if they want to open an app, "
            "write code, search the web, click something, or manage files) or "
            "'CHAT' (if they just want to talk, ask a general question, or need a conversational reply).\n\n"
            "Reply with exactly one word: ACTION or CHAT."
        )
        try:
            resp = self._llm.chat(user_message, context_messages=[{"role": "system", "content": sys_prompt}])
            result = resp.content.strip().upper()
            if "ACTION" in result:
                return "ACTION"
            return "CHAT"
        except Exception as e:
            logger.error(f"Intent classification failed: {e}")
            from core.routing import needs_action_tools
            return "ACTION" if needs_action_tools(user_message) else "CHAT"

    def create_plan(self, user_message: str, tools: list[dict],
                    context_messages: list[dict] = None) -> TaskPlan:
        """
        Analyze user input and create a TaskPlan.
        Returns conversational response for chat, action plan for tasks.
        """
        direct_plan = self._maybe_build_direct_plan(user_message)
        if direct_plan is not None:
            return direct_plan

        # Check memory for similar past workflows
        if self._memory:
            similar = self._memory.find_similar_workflow(user_message)
            if similar:
                logger.info(f"Found similar workflow: {similar['trigger']}")

        # Let the LLM decide what to do
        response = self._llm.chat(
            user_message=user_message,
            tools=tools,
            context_messages=context_messages,
            tool_choice="auto",
        )

        plan = TaskPlan(original_request=user_message)
        ask_user_questions: list[str] = []

        if response.error:
            plan.is_conversational = True
            plan.response_text = response.content or f"Error: {response.error}"
            return plan

        # If the LLM returned tool calls, build execution steps
        if response.has_tool_calls:
            for tc in response.tool_calls:
                func = tc["function"]
                if func["name"] != "ask_user":
                    continue
                try:
                    params = json.loads(func.get("arguments", "{}"))
                except json.JSONDecodeError:
                    params = {}
                question = params.get("question", "").strip()
                if question:
                    ask_user_questions.append(question)

            plan.steps.extend(self._tool_calls_to_steps(response.tool_calls))
            plan.steps = self._reorder_website_steps(plan.steps)

            # If we had tool calls but they were all ask_user (filtered out)
            if not plan.steps:
                plan.is_conversational = True
                plan.response_text = response.content or (
                    ask_user_questions[0] if ask_user_questions else "How can I help you?"
                )
                return plan

            # Include any text content
            if response.content and response.content.strip():
                plan.response_text = response.content

        elif response.content:
            parsed_steps = self._parse_text_tool_calls(response.content)
            if parsed_steps:
                plan.steps.extend(self._reorder_website_steps(parsed_steps))
                plan.response_text = "Executing the requested actions."
            else:
                # Pure text response - conversational
                plan.is_conversational = True
                plan.response_text = response.content.strip()

        return plan

    def _maybe_build_direct_plan(self, user_message: str) -> TaskPlan | None:
        """Handle a few high-value desktop commands without relying on LLM tool calling."""
        raw = (user_message or "").strip()
        if not raw:
            return None

        lowered = raw.lower()
        plan = TaskPlan(original_request=user_message)

        if re.fullmatch(r"(please\s+)?open\s+spotify", lowered):
            plan.steps.append(
                TaskStep(
                    action="open_application",
                    params={"app_name": "spotify"},
                    description="Open spotify",
                )
            )
            plan.response_text = "Opening Spotify."
            return plan

        # Only trigger Spotify intent if "play" appears at the start (not "how to play")
        # or if "spotify" is explicitly mentioned
        spotify_intent = (
            "spotify" in lowered
            or (
                re.search(r"^(please\s+)?play\b", lowered)
                and not re.search(r"\b(how|explain|teach|learn|describe|what)\b", lowered)
            )
            or (
                re.search(r"\b(song|track|playlist|album|artist)\b", lowered)
                and re.search(r"\bplay\b", lowered)
            )
        )
        if spotify_intent:
            query = self._extract_spotify_query(raw)
            if query:
                plan.steps.extend(
                    [
                        TaskStep(
                            action="open_application",
                            params={"app_name": "spotify"},
                            description="Open spotify",
                        ),
                        TaskStep(
                            action="press_key",
                            params={"key": "ctrl+l", "window_title": "Spotify"},
                            description="Focus Spotify search",
                        ),
                        TaskStep(
                            action="type_text",
                            params={
                                "text": query,
                                "press_enter": True,
                                "window_title": "Spotify",
                            },
                            description=f"Search Spotify for {query}",
                        ),
                        TaskStep(
                            action="press_key",
                            params={"key": "enter", "window_title": "Spotify"},
                            description="Play the first Spotify result",
                        ),
                    ]
                )
                plan.response_text = f"Playing `{query}` in Spotify."
                return plan

        website_build_intent = re.search(
            r"\b(create|make|build|generate)\b.*\b(website|site)\b",
            lowered,
        )
        if website_build_intent:
            if self._is_custom_website_request(lowered):
                return None
            project_name = self._website_project_name(raw)
            project_dir = self._website_output_dir() / project_name
            plan.steps.extend(
                [
                    TaskStep(
                        action="create_project",
                        params={
                            "project_type": "html_website",
                            "project_name": project_name,
                            "requirements": raw,
                            "output_directory": str(self._website_output_dir()),
                        },
                        description=f"Create website project {project_name}",
                    ),
                    TaskStep(
                        action="start_server",
                        params={"directory_path": str(project_dir), "port": 8080},
                        description="Start local website server",
                    ),
                    TaskStep(
                        action="open_url",
                        params={"url": "__last_url__"},
                        description="Open website in browser",
                    ),
                ]
            )
            plan.response_text = "Building the website and opening it in your browser."
            return plan

        open_website_intent = re.search(
            r"\b(open|show|launch)\b.*\b(website|site)\b",
            lowered,
        )
        if open_website_intent:
            plan.steps.extend(
                [
                    TaskStep(
                        action="start_server",
                        params={"port": 8080},
                        description="Start local website server",
                    ),
                    TaskStep(
                        action="open_url",
                        params={"url": "__last_url__"},
                        description="Open website in browser",
                    ),
                ]
            )
            plan.response_text = "Opening the latest website."
            return plan

        return None

    def _is_custom_website_request(self, lowered_text: str) -> bool:
        """Use the LLM path for requests that ask for custom design/content work."""
        customization_signals = (
            "css",
            "html",
            "javascript",
            "js",
            "style",
            "styled",
            "design",
            "theme",
            "landing page",
            "hero section",
            "palette",
            "typography",
            "animation",
            "glassmorphism",
            "apple",
            "modern",
            "sleek",
            "responsive",
            "custom",
        )
        return any(signal in lowered_text for signal in customization_signals)

    def _website_output_dir(self) -> Path:
        desktop = Path.home() / "Desktop"
        if desktop.exists():
            return desktop
        return Config.WRITABLE_ROOT / "generated_projects"

    def _website_project_name(self, text: str) -> str:
        cleaned = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
        cleaned = re.sub(
            r"^(create|make|build|generate)(-a|-an|-the|-my)?-?",
            "",
            cleaned,
        )
        cleaned = cleaned[:48].strip("-")
        return cleaned or "nova-website"

    def _extract_spotify_query(self, text: str) -> str:
        """Pull a likely song/artist query out of natural language playback requests."""
        raw = (text or "").strip()
        if not raw:
            return ""

        lowered = raw.lower().strip()
        # Strip filler / instruction phrases
        lowered = re.sub(r"\b(on|in)\s+spotify\b", "", lowered).strip()
        lowered = re.sub(
            r"\b(if you can|and actually|actually|execute the task|"
            r"go ahead and|please|for me|right now|could you|can you|"
            r"i want you to|i need you to|and do it|do it)\b",
            "", lowered
        ).strip()
        # Collapse multiple spaces
        lowered = re.sub(r"\s{2,}", " ", lowered).strip()

        play_match = re.search(
            r"\bplay\b\s+(?P<query>.+)",
            lowered,
        )
        if play_match:
            query = play_match.group("query").strip(" .!?")
            if query:
                return query

        music_match = re.search(
            r"\b(?:paly|play)\b.*?\b(?:music|song|track|playlist|album)\b(?:\s+by)?\s*(?P<query>.+)?",
            lowered,
        )
        if music_match:
            query = (music_match.group("query") or "").strip(" .!?")
            return query or "music"

        if "spotify" in lowered:
            return "music"

        return ""

    def _tool_calls_to_steps(self, tool_calls: list[dict]) -> list[TaskStep]:
        """Convert function-call payloads into execution steps."""
        steps: list[TaskStep] = []
        from tools.tool_registry import get_tool_names

        valid_actions = set(get_tool_names())
        for tc in tool_calls:
            func = tc["function"]
            action_name = func["name"]

            try:
                params = json.loads(func.get("arguments", "{}"))
            except json.JSONDecodeError:
                params = {}

            params = self._normalize_action_params(action_name, params)

            if action_name == "ask_user":
                continue

            if action_name not in valid_actions:
                logger.warning(f"Planner rejected invalid action: {action_name}")
                continue

            # Sanitize Spotify text: if the LLM sent raw user input as the
            # type_text for Spotify, clean it so instructions don't get typed.
            if (
                action_name == "type_text"
                and "spotify" in (params.get("window_title") or "").lower()
            ):
                raw_text = params.get("text", "")
                cleaned = self._extract_spotify_query(raw_text)
                if cleaned:
                    params["text"] = cleaned

            confidence = float(params.pop("_confidence", 1.0))
            needs_conf = (action_name in DANGEROUS_ACTIONS) or (confidence < 0.6)

            steps.append(
                TaskStep(
                    action=action_name,
                    params=params,
                    description=self._describe_action(action_name, params),
                    requires_confirmation=needs_conf,
                    confidence=confidence,
                    tool_call_id=tc.get("id"),
                )
            )
        return steps

    def _reorder_website_steps(self, steps: list[TaskStep]) -> list[TaskStep]:
        """Keep custom website edits ahead of server launch and browser open."""
        if not steps:
            return steps

        has_html_project = any(
            step.action == "create_project"
            and step.params.get("project_type") == "html_website"
            for step in steps
        )
        if not has_html_project:
            return steps

        if not any(step.action == "write_file" for step in steps):
            return steps

        priorities = {
            "create_project": 0,
            "write_file": 1,
            "read_file": 1,
            "list_directory": 1,
            "start_server": 2,
            "open_url": 3,
        }

        indexed_steps = list(enumerate(steps))
        indexed_steps.sort(key=lambda item: (priorities.get(item[1].action, 4), item[0]))
        return [step for _, step in indexed_steps]

    def _parse_text_tool_calls(self, content: str) -> list[TaskStep]:
        """Fallback parser for models that print tool syntax instead of calling tools."""
        structured_calls = self._extract_structured_tool_calls(content)
        if structured_calls:
            return self._tool_calls_to_steps(structured_calls)

        # Only match tool-like patterns (action_name followed by JSON) in text
        # Must be a known tool name to avoid false positives on normal chat text
        from tools.tool_registry import get_tool_names
        known_tools = set(get_tool_names())
        pattern = re.compile(
            r"([a-z_][a-z0-9_]*)\s*(\{.*?\})(?=\s*[a-z_][a-z0-9_]*\s*\{|$)",
            re.IGNORECASE | re.DOTALL,
        )
        tool_calls: list[dict] = []
        for action_name, raw_args in pattern.findall(content or ""):
            # Filter out matches that aren't actual tool names
            if action_name not in known_tools:
                continue
            try:
                params = json.loads(raw_args)
            except json.JSONDecodeError:
                logger.warning("Could not parse fallback tool args for %s", action_name)
                continue
            tool_calls.append(
                {
                    "id": None,
                    "function": {"name": action_name, "arguments": json.dumps(params)},
                }
            )
        return self._tool_calls_to_steps(tool_calls)

    def _extract_structured_tool_calls(self, content: str) -> list[dict]:
        """Recover printed JSON tool payloads from weaker models."""
        decoder = json.JSONDecoder()
        recovered: list[dict] = []
        text = content or ""
        index = 0

        while index < len(text):
            if text[index] not in "{[":
                index += 1
                continue

            try:
                payload, end = decoder.raw_decode(text[index:])
            except json.JSONDecodeError:
                index += 1
                continue

            recovered.extend(self._tool_calls_from_payload(payload))
            index += end

        return recovered

    def _tool_calls_from_payload(self, payload) -> list[dict]:
        if isinstance(payload, list):
            tool_calls: list[dict] = []
            for item in payload:
                tool_calls.extend(self._tool_calls_from_payload(item))
            return tool_calls

        if not isinstance(payload, dict):
            return []

        tool_calls: list[dict] = []

        if payload.get("type") == "function":
            if isinstance(payload.get("name"), str):
                params = payload.get("parameters", {})
                if isinstance(params, dict):
                    tool_calls.append(
                        {
                            "id": payload.get("id"),
                            "function": {
                                "name": payload["name"],
                                "arguments": json.dumps(params),
                            },
                        }
                    )
            elif isinstance(payload.get("function"), dict):
                function = payload["function"]
                name = function.get("name")
                if isinstance(name, str):
                    arguments = function.get("arguments", {})
                    if not isinstance(arguments, str):
                        arguments = json.dumps(arguments)
                    tool_calls.append(
                        {
                            "id": payload.get("id"),
                            "function": {
                                "name": name,
                                "arguments": arguments,
                            },
                        }
                    )

        nested = payload.get("tool_calls")
        if isinstance(nested, list):
            tool_calls.extend(self._tool_calls_from_payload(nested))

        return tool_calls

    def _normalize_action_params(self, action_name: str, params: dict) -> dict:
        """Accept a few common alias keys produced by weaker tool-calling models."""
        normalized = dict(params or {})
        if action_name == "press_key" and "keys" in normalized and "key" not in normalized:
            normalized["key"] = normalized.pop("keys")
        if action_name == "type_text":
            if "enter" in normalized and "press_enter" not in normalized:
                normalized["press_enter"] = normalized.pop("enter")
        return normalized

    def _describe_action(self, action: str, params: dict) -> str:
        """Generate a human-readable description of an action."""
        descriptions = {
            "open_application": f"Open {params.get('app_name', 'application')}",
            "close_application": f"Close {params.get('app_name', 'application')}",
            "type_text": f"Type text",
            "press_key": f"Press {params.get('key', 'key')}",
            "click_position": f"Click at ({params.get('x', '?')}, {params.get('y', '?')})",
            "take_screenshot": "Take a screenshot",
            "read_file": f"Read file: {params.get('file_path', '')}",
            "write_file": f"Write to: {params.get('file_path', '')}",
            "delete_file": f"Delete: {params.get('file_path', '')}",
            "list_directory": f"List: {params.get('directory_path', '')}",
            "create_project": f"Create {params.get('project_type', '')} project",
            "start_server": f"Start server for {params.get('directory_path', 'website')}",
            "search_web": f"Search: {params.get('query', '')}",
            "open_url": f"Open: {params.get('url', '')}",
            "remember_preference": f"Remember: {params.get('key', '')}",
        }
        return descriptions.get(action, f"Execute: {action}")
