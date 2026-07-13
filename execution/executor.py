"""
NOVA Execution Engine — Executes TaskPlans step by step.
Dispatches actions to appropriate agents, handles retries, timeouts, and logging.
"""

import json
import logging
import time
from pathlib import Path
from typing import Optional, Callable
from urllib.parse import urlparse

from PyQt6.QtCore import QObject, pyqtSignal, QThread

from core.config import Config
from core.planner import TaskPlan, TaskStep, StepStatus
from agents.system_control import SystemControlAgent
from agents.file_agent import FileAgent
from agents.web_agent import WebAgent

logger = logging.getLogger("nova.executor")

# Per-step execution timeout in seconds
_STEP_TIMEOUT = 30
# Max consecutive failures before aborting
_MAX_CONSECUTIVE_FAILURES = 3
# Max total plan execution time
_PLAN_TIMEOUT = 120


class ExecutionEngine(QThread):
    """
    Executes task plans step by step asynchronously.
    Emits Qt signals for GUI updates.
    Includes per-step timeout, circuit breaker, and anti-loop protection.
    """

    # Signals for GUI updates
    step_started = pyqtSignal(int, str)      # step_index, description
    step_completed = pyqtSignal(int, bool, str)  # step_index, success, message
    plan_completed = pyqtSignal(bool, str)    # success, summary
    confirmation_needed = pyqtSignal(int, str)  # step_index, description
    action_logged = pyqtSignal(str, bool)     # action_desc, success

    def __init__(self, memory=None):
        super().__init__()
        self._system = SystemControlAgent()
        self._files = FileAgent()
        self._web = WebAgent()
        self._vision = None  # Lazy init to avoid import errors
        self._memory = memory
        self._runtime_state: dict[str, str] = {}
        self._cancelled = False
        self._confirmation_response: Optional[bool] = None
        self._plan: Optional[TaskPlan] = None
        self._current_step_index = 0
        self._paused = False
        self._consecutive_failures = 0

    def _get_vision(self):
        """Lazy-init the vision agent."""
        if self._vision is None:
            try:
                from agents.vision import ScreenVision
                self._vision = ScreenVision()
            except Exception as e:
                logger.warning(f"Vision agent unavailable: {e}")
        return self._vision

    def set_vision_llm(self, llm):
        """Provide LLM to the vision agent."""
        vision = self._get_vision()
        if vision:
            vision.set_llm(llm)

    def cancel(self):
        """Cancel current execution."""
        self._cancelled = True

    def set_confirmation(self, approved: bool):
        """Set the user's confirmation response and resume."""
        self._confirmation_response = approved
        if self._paused and not self.isRunning():
            self._paused = False
            self.start()

    def execute_plan(self, plan: TaskPlan):
        """Start executing a TaskPlan in the background."""
        self._plan = plan
        self._current_step_index = 0
        self._cancelled = False
        self._paused = False
        self._confirmation_response = None
        self._runtime_state = {}  # Clear between plans (bug fix)
        self._consecutive_failures = 0
        logger.info(f"Executing plan: {plan.original_request} ({len(plan.steps)} steps)")
        self.start()

    def _resolve_project_relative_path(self, raw_path: str, expect_directory: bool = False) -> str:
        """Map relative follow-up paths onto the most recently created project."""
        raw = (raw_path or "").strip()
        if not raw:
            return raw_path

        candidate = Path(raw)
        if candidate.is_absolute():
            return str(candidate)

        project_path = self._runtime_state.get("last_project_path")
        if not project_path:
            return raw

        base = Path(project_path)
        if raw in {".", "./"}:
            return str(base)

        parts = candidate.parts
        if parts and parts[0].lower() == base.name.lower():
            return str((base.parent / candidate).resolve(strict=False))

        if expect_directory:
            return str((base / candidate).resolve(strict=False))

        return str((base / candidate).resolve(strict=False))

    def _resolve_local_url(self, raw_url: str) -> str:
        """Prefer the actual started localhost URL over the model's guess."""
        url = (raw_url or "").strip()
        last_url = self._runtime_state.get("last_url") or self._files.get_last_server_url() or ""
        if not url or url == "__last_url__":
            return last_url

        try:
            parsed = urlparse(url)
        except ValueError:
            return url

        if parsed.hostname in {"localhost", "127.0.0.1"} and last_url:
            return last_url

        return url

    def run(self):
        """Main execution loop running in background thread."""
        if not self._plan:
            return

        plan = self._plan
        plan_start = time.monotonic()

        while self._current_step_index < len(plan.steps):
            i = self._current_step_index
            step = plan.steps[i]

            # Plan timeout check
            elapsed = time.monotonic() - plan_start
            if elapsed > _PLAN_TIMEOUT:
                logger.warning(f"Plan execution timed out after {elapsed:.0f}s")
                step.status = StepStatus.FAILED
                step.error = f"Plan execution timed out ({_PLAN_TIMEOUT}s limit)."
                self.step_completed.emit(i, False, step.error)
                self._current_step_index += 1
                # Skip remaining steps
                for j in range(self._current_step_index, len(plan.steps)):
                    plan.steps[j].status = StepStatus.SKIPPED
                break

            if self._cancelled:
                step.status = StepStatus.SKIPPED
                logger.info(f"Execution cancelled at step {i+1}")
                self._current_step_index += 1
                continue

            # Circuit breaker: too many consecutive failures
            if self._consecutive_failures >= _MAX_CONSECUTIVE_FAILURES:
                logger.warning(f"Circuit breaker: {_MAX_CONSECUTIVE_FAILURES} consecutive failures, aborting plan.")
                step.status = StepStatus.SKIPPED
                step.error = "Aborted: too many consecutive failures."
                self.step_completed.emit(i, False, step.error)
                self._current_step_index += 1
                # Skip remaining steps
                for j in range(self._current_step_index, len(plan.steps)):
                    plan.steps[j].status = StepStatus.SKIPPED
                break

            # Handle confirmation logic
            if step.requires_confirmation and step.status == StepStatus.PENDING:
                step.status = StepStatus.WAITING_CONFIRMATION
                self.confirmation_needed.emit(i, step.description)
                logger.info(f"Step {i+1} requires confirmation: {step.description}")
                self._paused = True
                return  # Exit thread! We will be resumed when set_confirmation is called

            if step.status == StepStatus.WAITING_CONFIRMATION:
                if self._confirmation_response is False:
                    self._cancelled = True
                    step.status = StepStatus.SKIPPED
                    self._current_step_index += 1
                    continue
                elif self._confirmation_response is None:
                    # Dialog was dismissed without clicking — treat as cancel (bug fix)
                    self._cancelled = True
                    step.status = StepStatus.SKIPPED
                    self._current_step_index += 1
                    continue
                else:
                    step.status = StepStatus.PENDING  # Approved, proceed

            # Execute the step
            step.status = StepStatus.RUNNING
            self.step_started.emit(i, step.description)

            result = self._execute_step_with_timeout(step)

            if result.get("success") and result.get("url"):
                self._runtime_state["last_url"] = result["url"]
            if result.get("success") and result.get("project_path"):
                self._runtime_state["last_project_path"] = result["project_path"]
            
            if result["success"]:
                step.status = StepStatus.SUCCESS
                step.result = result.get("message", "Done")
                self._consecutive_failures = 0  # Reset on success
            else:
                retried = False
                for retry in range(Config.MAX_RETRIES):
                    logger.info(f"Retrying step {i+1} (attempt {retry+2})")
                    result = self._execute_step_with_timeout(step)
                    if result["success"]:
                        if result.get("url"):
                            self._runtime_state["last_url"] = result["url"]
                        if result.get("project_path"):
                            self._runtime_state["last_project_path"] = result["project_path"]
                        step.status = StepStatus.SUCCESS
                        step.result = result.get("message", "Done")
                        self._consecutive_failures = 0
                        retried = True
                        break

                if not retried:
                    step.status = StepStatus.FAILED
                    step.error = result.get("message", "Unknown error")
                    self._consecutive_failures += 1

            self.step_completed.emit(i, step.status == StepStatus.SUCCESS, 
                                     step.result or step.error or "")

            if self._memory:
                self._memory.log_action(
                    action=step.action,
                    params=step.params,
                    result=step.result,
                    success=step.status == StepStatus.SUCCESS,
                    error_message=step.error,
                )

            self.action_logged.emit(
                step.description, step.status == StepStatus.SUCCESS
            )
            
            self._current_step_index += 1

        # Finished all steps
        success = plan.is_complete and not plan.has_failed
        self.plan_completed.emit(success, plan.summary())

        if success and self._memory and len(plan.steps) > 1:
            self._memory.store_workflow(
                plan.original_request,
                [s.to_dict() for s in plan.steps]
            )

    def _execute_step_with_timeout(self, step: TaskStep) -> dict:
        """Execute a step with a timeout wrapper."""
        import threading
        
        logger.debug(f"Executing step: {step.action} | Params: {json.dumps(step.params)}")

        result = {"success": False, "message": "Step timed out."}
        exception_holder = [None]

        def _run():
            nonlocal result
            try:
                result = self._execute_step(step)
            except Exception as e:
                exception_holder[0] = e
                result = {"success": False, "message": f"Step error: {e}"}

        thread = threading.Thread(target=_run, daemon=True)
        thread.start()
        thread.join(timeout=_STEP_TIMEOUT)

        if thread.is_alive():
            logger.warning(f"Step '{step.action}' timed out after {_STEP_TIMEOUT}s")
            return {"success": False, "message": f"Step timed out after {_STEP_TIMEOUT} seconds."}

        logger.debug(f"Step '{step.action}' result: {json.dumps(result)}")
        return result

    def _execute_step(self, step: TaskStep) -> dict:
        """Dispatch a step to the appropriate agent."""
        action = step.action
        params = step.params

        try:
            # ─── System control ────────────────────────────
            if action == "open_application":
                return self._system.open_application(params.get("app_name", ""))
            elif action == "close_application":
                return self._system.close_application(params.get("app_name", ""))
            elif action == "type_text":
                return self._system.type_text(
                    params.get("text", ""),
                    params.get("press_enter", False),
                    params.get("window_title"),
                )
            elif action == "press_key":
                return self._system.press_key(
                    params.get("key", ""),
                    params.get("window_title"),
                )
            elif action == "click_position":
                return self._system.click(
                    params.get("x", 0),
                    params.get("y", 0),
                    params.get("button", "left"),
                    params.get("window_title"),
                )
            elif action == "scroll":
                return self._system.scroll(
                    params.get("direction", "down"),
                    params.get("clicks", 3),
                )
            elif action == "take_screenshot":
                return self._system.take_screenshot()

            # ─── Screen Vision ─────────────────────────────
            elif action == "describe_screen":
                vision = self._get_vision()
                if not vision:
                    return {"success": False, "message": "Vision agent not available."}
                return vision.describe_screen(params.get("question"))
            elif action == "find_on_screen":
                vision = self._get_vision()
                if not vision:
                    return {"success": False, "message": "Vision agent not available."}
                return vision.find_element(params.get("description", ""))
            elif action == "read_screen_text":
                vision = self._get_vision()
                if not vision:
                    return {"success": False, "message": "Vision agent not available."}
                return vision.read_screen_text()

            # ─── System Control (extended) ──────────────────
            elif action == "set_volume":
                return self._system.set_volume(params.get("level", 50))
            elif action == "get_system_info":
                return self._system.get_system_info()
            elif action == "get_running_processes":
                return self._system.get_running_processes(params.get("limit", 20))
            elif action == "get_clipboard":
                return self._system.get_clipboard()
            elif action == "set_clipboard":
                return self._system.set_clipboard(params.get("text", ""))
            elif action == "run_shell_command":
                return self._system.run_shell_command(
                    params.get("command", ""),
                    params.get("timeout", 30),
                )
            elif action == "get_window_list":
                return self._system.get_window_list()
            elif action == "minimize_all_windows":
                return self._system.minimize_all_windows()
            elif action == "lock_screen":
                return self._system.lock_screen()

            # ─── File actions ──────────────────────────────
            elif action == "read_file":
                return self._files.read_file(
                    self._resolve_project_relative_path(params.get("file_path", ""))
                )
            elif action == "write_file":
                return self._files.write_file(
                    self._resolve_project_relative_path(params.get("file_path", "")),
                    params.get("content", ""),
                )
            elif action == "delete_file":
                return self._files.delete_file(
                    self._resolve_project_relative_path(params.get("file_path", ""))
                )
            elif action == "list_directory":
                return self._files.list_directory(
                    self._resolve_project_relative_path(
                        params.get("directory_path", ""),
                        expect_directory=True,
                    )
                )
            elif action == "create_project":
                return self._files.create_project(
                    params.get("project_type", ""), params.get("project_name", ""),
                    params.get("requirements", ""), params.get("output_directory"))
            elif action == "run_python_code":
                return self._files.run_python_code(params.get("script_path", ""))
            elif action == "start_server":
                return self._files.start_server(
                    self._resolve_project_relative_path(
                        params.get("directory_path", ""),
                        expect_directory=True,
                    ),
                    int(params.get("port", 8080)),
                )

            # ─── Web actions ───────────────────────────────
            elif action == "search_web":
                return self._web.search_web(params.get("query", ""))
            elif action == "open_url":
                url = self._resolve_local_url(params.get("url", ""))
                if not url:
                    return {"success": False, "message": "No website URL is available yet."}
                return self._web.open_url(url)
            elif action == "read_webpage":
                return self._web.read_webpage(params.get("url", ""))
            elif action == "browse_website":
                return self._web.browse_website(
                    params.get("url", ""),
                    params.get("actions"),
                )

            # ─── Memory actions ────────────────────────────
            elif action == "remember_preference":
                if self._memory:
                    self._memory.store_preference(
                        params.get("key", ""), params.get("value", ""))
                    return {"success": True, "message": "Preference saved."}
                return {"success": False, "message": "Memory not available."}
            elif action == "remember_fact":
                if self._memory:
                    self._memory.store_fact(
                        params.get("category", "general"),
                        params.get("key", ""),
                        params.get("value", ""),
                    )
                    return {"success": True, "message": f"Remembered: {params.get('key', '')} = {params.get('value', '')}"}
                return {"success": False, "message": "Memory not available."}
            elif action == "recall_memory":
                if self._memory:
                    results = self._memory.search_memory(params.get("query", ""))
                    if results:
                        lines = []
                        for r in results:
                            if r["type"] == "fact":
                                lines.append(f"• [{r['category']}] {r['content']}")
                            else:
                                lines.append(f"• ({r['role']}) {r['content']}")
                        return {"success": True, "message": "Memory results:\n" + "\n".join(lines)}
                    return {"success": True, "message": "No matching memories found."}
                return {"success": False, "message": "Memory not available."}
            elif action == "forget_fact":
                if self._memory:
                    self._memory.delete_fact(params.get("key", ""))
                    return {"success": True, "message": f"Forgot: {params.get('key', '')}"}
                return {"success": False, "message": "Memory not available."}

            # ─── User interaction ──────────────────────────
            elif action == "ask_user":
                return {"success": True, "message": params.get("question", ""),
                        "requires_input": True}

            else:
                return {"success": False, "message": f"Unknown action: {action}"}

        except Exception as e:
            logger.error(f"Step execution error: {e}", exc_info=True)
            return {"success": False, "message": str(e)}
