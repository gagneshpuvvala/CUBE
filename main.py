"""
NOVA — Main Entry Point
Initializes all systems and launches the GUI.
Includes crash guard, error failsafes, memory injection, and thread safety.
"""

import multiprocessing
import shutil
import sys
import os
import uuid
import json
import logging
import time
import threading
from pathlib import Path
from datetime import datetime

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtCore import QThread, pyqtSignal, QObject, QTimer, QUrl, QMutex
from PyQt6.QtGui import QDesktopServices

from core.config import Config, LOGS_DIR, WRITABLE_ROOT, DATA_DIR
from core.llm import NovaLLM
from core.memory import MemorySystem
from core.planner import TaskPlanner, TaskPlan
from core.routing import needs_action_tools
from core.crash_guard import CrashGuard
from execution.executor import ExecutionEngine
from tools.tool_registry import get_all_tools
from gui.app import NovaMainWindow
from gui.components.orb_widget import OrbState

from core.logger import setup_logging

# Initialize advanced logging
logger = setup_logging(LOGS_DIR, Config.LOG_LEVEL)

# Worker timeout: max seconds to wait for LLM response
_WORKER_TIMEOUT_MS = 45000  # 45 seconds


class LLMWorker(QThread):
    """Background thread for LLM calls (prevents GUI freeze)."""

    # Signals
    response_chunk = pyqtSignal(str)       # Streaming text chunk
    response_complete = pyqtSignal(str)    # Full response text
    plan_ready = pyqtSignal(object)        # TaskPlan object
    error_occurred = pyqtSignal(str)       # Error message

    def __init__(self, llm: NovaLLM, planner: TaskPlanner, memory: MemorySystem):
        super().__init__()
        self._llm = llm
        self._planner = planner
        self._memory = memory
        self._message = ""
        self._session_id = ""
        self._mode = "chat"  # "chat" or "plan"

    def set_message(self, message: str, session_id: str, mode: str = "chat"):
        self._message = message
        self._session_id = session_id
        self._mode = mode

    def run(self):
        try:
            tools = get_all_tools()
            context = self._memory.get_recent_context(self._session_id, 10)

            # Get memory summary for context injection
            memory_context = ""
            try:
                memory_context = self._memory.get_memory_summary()
            except Exception as e:
                logger.warning(f"Could not get memory summary: {e}")

            mode = self._mode
            if mode == "auto":
                mode = "plan" if needs_action_tools(self._message) else "chat"

            if mode == "plan":
                # Tools enabled: build steps for desktop/web actions
                plan = self._planner.create_plan(
                    self._message, tools, context
                )
                self.plan_ready.emit(plan)
            else:
                # Conversation: no tools — model cannot emit fake plan/tool steps
                full_text = ""
                gen = self._llm.chat_stream(
                    self._message, tools=None, context_messages=context,
                    memory_context=memory_context,
                )
                try:
                    for chunk in gen:
                        full_text += chunk
                        self.response_chunk.emit(chunk)
                except StopIteration as e:
                    # Generator returned the LLMResponse
                    pass

                if not full_text:
                    # Fallback non-streaming
                    response = self._llm.chat(
                        self._message, tools=None, context_messages=context,
                        memory_context=memory_context,
                    )
                    full_text = response.content or ""

                    if response.has_tool_calls:
                        # Should not happen without tools; treat as plan anyway
                        plan = self._planner.create_plan(
                            self._message, tools, context
                        )
                        self.plan_ready.emit(plan)
                        return

                self.response_complete.emit(full_text)

        except Exception as e:
            logger.error(f"LLM Worker error: {e}", exc_info=True)
            self.error_occurred.emit(str(e))


class NovaController(QObject):
    """
    Main controller — connects GUI, LLM, planner, and executor.
    Includes thread safety, error recovery, and memory injection.
    """

    def __init__(self, crash_guard: CrashGuard):
        super().__init__()
        self._session_id = str(uuid.uuid4())[:8]
        self._crash_guard = crash_guard
        self._worker_mutex = QMutex()  # Thread safety for worker management

        # Initialize systems
        logger.info("=" * 50)
        logger.info("NOVA -- Neural Optimized Virtual Assistant")
        if crash_guard.safe_mode:
            logger.info("⚠️  SAFE MODE — tools and voice disabled")
        logger.info("=" * 50)

        # Memory (graceful degradation)
        try:
            self._memory = MemorySystem()
            logger.info("[OK] Memory system initialized")
        except Exception as e:
            logger.error(f"Memory init failed (continuing without): {e}")
            self._memory = None

        # LLM (graceful degradation)
        try:
            self._llm = NovaLLM()
            if self._memory:
                self._memory.set_llm(self._llm)
            logger.info("[OK] LLM layer initialized")
        except Exception as e:
            logger.error(f"LLM init failed: {e}")
            self._llm = None

        # Planner
        self._planner = TaskPlanner(self._llm, self._memory)
        logger.info("[OK] Task planner initialized")

        # Executor
        self._executor = ExecutionEngine(self._memory)
        if self._llm:
            self._executor.set_vision_llm(self._llm)
        logger.info("[OK] Execution engine initialized")

        # GUI
        self._window = NovaMainWindow()

        self._streaming_started = False
        self._worker = None
        self._worker_active = False  # Track whether a worker is actually running

        # Voice (optional deps, graceful degradation)
        self._voice = None
        if not crash_guard.safe_mode:
            try:
                from core.voice_service import VoiceService
                self._voice = VoiceService(self._window)
                logger.info("[OK] Voice service initialized")
            except Exception as e:
                logger.warning(f"Voice service unavailable: {e}")

        # Connect signals
        self._connect_signals()

        # Check API configuration
        self._check_api_config()
        self._maybe_seed_env_template()

        # Clean up old conversations periodically
        if self._memory:
            try:
                self._memory.cleanup_old_conversations()
            except Exception:
                pass

        # Welcome message
        if crash_guard.safe_mode:
            self._window.add_chat_message(
                "⚠️ **NOVA is running in Safe Mode** due to repeated crashes.\n\n"
                "Tools and voice are disabled. You can still chat normally.\n"
                "Restart NOVA to try full mode again.",
                "system"
            )
        else:
            self._window.add_chat_message(
                "Hello! I'm **NOVA**, your AI desktop assistant. "
                "I can open apps, manage files, search the web, see your screen, and more.\n\n"
                "Try saying:\n"
                "• \"Open Spotify\"\n"
                "• \"What's on my screen?\"\n"
                "• \"Search for Python tutorials\"\n"
                "• \"Remember that my name is ...\"\n"
                "• \"What do you know about me?\"\n"
                "• Or just chat with me!\n\n"
                "Voice: **Voice reply** + **🎤** for push-to-talk. **Wake word** listens for **Hey Nova** "
                "(mic + Google; needs network). For fully local wake use `WAKE_ENGINE=openwakeword` in `.env`. "
                "**Continuous** keeps the mic open after each reply.",
                "assistant"
            )
        self._window.log_activity("NOVA initialized", True)

        self._voice_session_active = False
        self._voice_continuous = False
        self._voice_wake_enabled = False
        self._last_wake_at = 0.0

        # Mark healthy after 5 seconds of stable running
        QTimer.singleShot(5000, self._mark_healthy)

    def _mark_healthy(self):
        """Tell crash guard we've been running without issues."""
        self._crash_guard.mark_healthy()

    def _maybe_seed_env_template(self):
        """First-run: copy bundled .env.example next to user data for frozen installs."""
        if not getattr(sys, "frozen", False):
            return
        bundle = getattr(sys, "_MEIPASS", None)
        if not bundle:
            return
        src = Path(bundle) / ".env.example"
        dst = WRITABLE_ROOT / ".env.example"
        if src.is_file() and not dst.is_file():
            try:
                shutil.copy(src, dst)
                logger.info("Copied .env.example to %s", dst)
            except OSError as e:
                logger.warning("Could not copy .env.example: %s", e)

    def _connect_signals(self):
        """Wire up all signal connections."""
        # Chat input → LLM
        self._window.chat_panel.message_sent.connect(self._on_user_message)
        self._window.sidebar.settings_clicked.connect(self._open_settings)
        self._window.sidebar.mode_changed.connect(self._on_mode_changed)

        # Executor → GUI
        self._executor.step_started.connect(self._on_step_started)
        self._executor.step_completed.connect(self._on_step_completed)
        self._executor.plan_completed.connect(self._on_plan_completed)
        self._executor.confirmation_needed.connect(self._on_confirmation_needed)
        self._executor.action_logged.connect(
            lambda desc, ok: self._window.log_activity(desc, ok)
        )

        # Voice UI (only if voice is available)
        if self._voice:
            self._window.chat_panel.voice_listen_requested.connect(
                self._on_voice_listen_requested
            )
            self._window.chat_panel.voice_continuous_changed.connect(
                self._on_voice_continuous_changed
            )
            self._window.chat_panel.voice_wake_changed.connect(
                self._on_voice_wake_changed
            )
            self._voice.transcript_ready.connect(self._on_voice_transcript)
            self._voice.tts_finished.connect(self._on_tts_finished)
            self._voice.listen_no_result.connect(self._on_listen_no_speech)
            self._voice.wake_detected.connect(self._on_wake_word)
            self._voice.tts_error.connect(self._on_voice_error)

    def _on_voice_error(self, msg: str):
        self._window.log_activity(f"Voice: {msg[:80]}", False)
        self._window.set_orb_state(OrbState.IDLE)

    def _on_mode_changed(self, mode: str):
        """Handle mode toggle between normal and mature."""
        Config.set_mode(mode)
        if self._llm:
            self._llm.clear_history()
        label = "🔓 **Mature**" if mode == "mature" else "🛡️ **Normal**"
        self._window.add_chat_message(
            f"Switched to {label} mode.", "system"
        )
        self._window.log_activity(f"Mode → {mode}", True)
        logger.info(f"Mode switched to: {mode}")

    def _open_settings(self):
        """Open a simple settings/help dialog for config and logs."""
        env_path = WRITABLE_ROOT / ".env"
        env_example_path = WRITABLE_ROOT / ".env.example"
        env_display = env_path if env_path.exists() else env_example_path
        message = (
            "Settings and support\n\n"
            f"Config file: {env_display}\n"
            f"Logs folder: {LOGS_DIR}\n"
            f"Modules folder: {Config.MODULES_DIR}\n"
            f"Wake engine: {Config.effective_wake_engine()}\n\n"
            "Yes: open the config file or template\n"
            "No: open the logs folder\n"
            "Cancel: close"
        )
        reply = QMessageBox.question(
            self._window,
            "NOVA Settings",
            message,
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Yes,
        )
        if reply == QMessageBox.StandardButton.Yes:
            target = env_path if env_path.exists() else env_example_path
            if target.exists():
                QDesktopServices.openUrl(
                    QUrl.fromLocalFile(str(target.resolve()))
                )
                self._window.log_activity("Opened settings file", True)
            else:
                self._window.add_chat_message(
                    "No `.env` or `.env.example` file was found yet.", "system"
                )
                self._window.log_activity("Settings file missing", False)
        elif reply == QMessageBox.StandardButton.No:
            LOGS_DIR.mkdir(parents=True, exist_ok=True)
            QDesktopServices.openUrl(
                QUrl.fromLocalFile(str(LOGS_DIR.resolve()))
            )
            self._window.log_activity("Opened logs folder", True)

    def _check_api_config(self):
        """Check if API keys are configured."""
        if not Config.is_api_configured():
            env_hint = (
                f"`{WRITABLE_ROOT / '.env'}`"
                if getattr(sys, "frozen", False)
                else "the NOVA project folder (`.env`)"
            )
            self._window.add_chat_message(
                "⚠️ **No API keys configured!**\n\n"
                f"Create a `.env` file in {env_hint} with:\n"
                "`GROQ_API_KEY=your_key_here`\n"
                "`OPENROUTER_API_KEY=your_key_here`\n\n"
                "Portable install: put `.env` **next to** `NOVA.exe` instead.\n\n"
                "Get free keys at:\n"
                "• Groq: https://console.groq.com\n"
                "• OpenRouter: https://openrouter.ai",
                "system"
            )
            self._window.sidebar.set_connection_status(False)
        else:
            provider = "Groq" if Config.has_groq() else "OpenRouter"
            self._window.sidebar.set_connection_status(True, provider)

    # ─── Message Handling ─────────────────────────────────

    def _on_user_message(self, message: str, skip_user_memory: bool = False):
        """Handle user message from chat input."""
        logger.info(f"User: {message}")

        # Store in memory (voice path stores before calling this)
        if not skip_user_memory and self._memory:
            self._memory.store_conversation(self._session_id, "user", message)

        # Update GUI state
        self._window.set_orb_state(OrbState.THINKING)
        self._window.show_typing()
        self._window.chat_panel.set_input_enabled(False)

        # Worker timeout failsafe — only re-enable if worker is still running
        def _timeout_guard():
            if self._worker_active:
                logger.warning("Worker timeout — force re-enabling input")
                self._worker_active = False
                self._streaming_started = False
                self._window.hide_typing()
                self._window.finish_streaming()
                self._window.set_orb_state(OrbState.ERROR)
                self._window.chat_panel.set_input_enabled(True)
                self._window.add_chat_message(
                    "⚠️ Response timed out. Please try again.", "system"
                )

        QTimer.singleShot(_WORKER_TIMEOUT_MS, _timeout_guard)

        if self._voice:
            self._voice.stop_speaking()

        # Thread-safe worker management
        self._worker_mutex.lock()
        try:
            if self._worker and self._worker.isRunning():
                self._worker.quit()  # Graceful stop (not terminate)
                self._worker.wait(2000)
                if self._worker.isRunning():
                    self._worker.terminate()
                    self._worker.wait(1000)

            self._worker_active = True
            self._worker = LLMWorker(self._llm, self._planner, self._memory)
            self._worker.response_chunk.connect(self._on_response_chunk)
            self._worker.response_complete.connect(self._on_response_complete)
            self._worker.plan_ready.connect(self._on_plan_ready)
            self._worker.error_occurred.connect(self._on_error)
            self._worker.finished.connect(lambda: setattr(self, '_worker_active', False))

            # In safe mode, force chat-only
            mode = "chat" if self._crash_guard.safe_mode else "auto"
            self._worker.set_message(message, self._session_id, mode=mode)
            self._worker.start()
        finally:
            self._worker_mutex.unlock()

    def _on_response_chunk(self, chunk: str):
        """Handle streaming response chunk."""
        if not self._streaming_started:
            self._streaming_started = True
            self._window.hide_typing()
            self._window.start_streaming()

        self._window.append_streaming(chunk)

    def _on_response_complete(self, full_text: str):
        """Handle complete LLM response."""
        did_stream = self._streaming_started
        self._streaming_started = False
        self._worker_active = False
        self._window.hide_typing()
        self._window.finish_streaming()
        self._window.set_orb_state(OrbState.IDLE)
        self._window.chat_panel.set_input_enabled(True)

        # If we didn't stream, add the full message
        if full_text and not did_stream:
            self._window.add_chat_message(full_text, "assistant")

        # Store in memory
        if self._memory:
            self._memory.store_conversation(self._session_id, "assistant", full_text)
        self._window.log_activity("Response delivered", True)

        if self._voice and self._window.chat_panel.is_voice_output_enabled():
            self._voice.speak(full_text)

    def _on_plan_ready(self, plan: TaskPlan):
        """Handle a structured task plan from the planner."""
        self._window.hide_typing()
        self._streaming_started = False

        if plan.is_conversational:
            # Just a chat response, no actions
            self._worker_active = False
            self._window.add_chat_message(plan.response_text, "assistant")
            if self._memory:
                self._memory.store_conversation(
                    self._session_id, "assistant", plan.response_text)
            self._window.set_orb_state(OrbState.IDLE)
            self._window.chat_panel.set_input_enabled(True)
            self._window.log_activity("Chat response", True)
            if self._voice and self._window.chat_panel.is_voice_output_enabled():
                self._voice.speak(plan.response_text)
            return

        if plan.clarification_needed:
            # Need more info from user
            self._worker_active = False
            self._window.add_chat_message(plan.clarification_needed, "assistant")
            if self._memory:
                self._memory.store_conversation(
                    self._session_id, "assistant", plan.clarification_needed)
            self._window.set_orb_state(OrbState.LISTENING)
            self._window.chat_panel.set_input_enabled(True)
            if self._voice and self._window.chat_panel.is_voice_output_enabled():
                self._voice.speak(plan.clarification_needed)
            return

        # We have steps to execute — brief assistant line, details in activity log
        self._worker_active = False
        if plan.response_text:
            self._window.add_chat_message(plan.response_text, "assistant")
        brief = plan.summary()
        if brief:
            self._window.log_activity(f"Doing: {brief}", True)
        self._window.set_orb_state(OrbState.EXECUTING)

        # Execute the plan
        try:
            self._executor.execute_plan(plan)
            # Result handled in _on_plan_completed
        except Exception as e:
            self._window.add_chat_message(f"Execution error: {e}", "system")
            logger.error(f"Execution error: {e}", exc_info=True)
            self._window.set_orb_state(OrbState.IDLE)
            self._window.chat_panel.set_input_enabled(True)

    def _on_plan_completed(self, success: bool, summary: str):
        """Called when ExecutionEngine thread finishes."""
        result_msg = (
            "Done." if success else "Some steps failed — see the activity log."
        )
        self._window.add_chat_message(result_msg, "assistant")
        if self._memory:
            self._memory.store_conversation(self._session_id, "assistant", result_msg)
        
        if self._voice and self._window.chat_panel.is_voice_output_enabled():
            self._voice.speak(result_msg)

        self._window.set_orb_state(OrbState.IDLE)
        self._window.chat_panel.set_input_enabled(True)

    def _on_confirmation_needed(self, index: int, description: str):
        """Called when ExecutionEngine pauses for user confirmation."""
        reply = QMessageBox.question(
            self._window,
            "Confirm Action",
            description,
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
        )
        # Treat both No and dialog-close as rejection (deadlock fix)
        approved = reply == QMessageBox.StandardButton.Yes
        self._executor.set_confirmation(approved)

    def _on_step_started(self, index: int, description: str):
        """A plan step is starting."""
        self._window.log_activity(f"▶ {description}", True)

    def _on_step_completed(self, index: int, success: bool, message: str):
        """A plan step completed."""
        status = "✓" if success else "✗"
        self._window.log_activity(f"{status} {message}", success)

    def _on_error(self, error_msg: str):
        """Handle LLM error."""
        self._streaming_started = False
        self._worker_active = False
        self._window.hide_typing()
        self._window.finish_streaming()  # Ensure streaming state is cleaned up
        self._window.set_orb_state(OrbState.ERROR)
        self._window.add_chat_message(f"❌ Error: {error_msg}", "system")
        self._window.chat_panel.set_input_enabled(True)
        self._window.log_activity(f"Error: {error_msg[:50]}", False)

    # ─── Voice ────────────────────────────────────────────

    def _on_voice_listen_requested(self):
        if not Config.is_api_configured():
            self._window.log_activity("Add API keys in .env to use voice", False)
            return
        if not self._voice:
            self._window.log_activity("Voice service not available", False)
            return
        self._voice_session_active = True
        self._window.set_orb_state(OrbState.LISTENING)
        self._voice.listen_once()

    def _on_voice_transcript(self, text: str):
        self._window.add_chat_message(text, "user")
        if self._memory:
            self._memory.store_conversation(self._session_id, "user", text)
        self._window.set_orb_state(OrbState.THINKING)
        self._on_user_message(text, skip_user_memory=True)

    def _on_voice_continuous_changed(self, on: bool):
        self._voice_continuous = on
        if on and self._voice:
            self._voice.stop_wake()

    def _on_voice_wake_changed(self, on: bool):
        self._voice_wake_enabled = on
        if not self._voice:
            return
        if on:
            self._voice.start_wake()
        else:
            self._voice.stop_wake()

    def _on_wake_word(self):
        now = time.monotonic()
        if now - self._last_wake_at < max(1.0, Config.WAKE_PHRASE_COOLDOWN_SEC):
            return
        if not self._voice:
            return
        if self._voice.is_listening() or self._voice.is_speaking():
            return
        self._last_wake_at = now
        self._window.log_activity("Wake word — listening", True)
        self._voice_session_active = True
        self._window.set_orb_state(OrbState.LISTENING)
        self._voice.listen_once()

    def _on_tts_finished(self):
        if not self._voice:
            return
        if self._voice_continuous and self._voice_session_active:
            QTimer.singleShot(200, self._voice.listen_once)
            return
        self._voice_session_active = False
        if self._window.chat_panel.is_wake_word_enabled() and not self._voice_continuous:
            self._voice.start_wake()

    def _on_listen_no_speech(self):
        if not self._voice:
            return
        if self._voice_continuous and self._voice_session_active:
            QTimer.singleShot(400, self._voice.listen_once)
            return
        self._window.set_orb_state(OrbState.IDLE)
        if self._window.chat_panel.is_wake_word_enabled():
            self._voice.start_wake()

    # ─── Lifecycle ────────────────────────────────────────

    def show(self):
        """Show the main window."""
        self._window.show()

    def cleanup(self):
        """Clean up resources."""
        if self._voice:
            try:
                self._voice.cleanup()
            except Exception:
                pass
        if self._llm:
            try:
                self._llm.close()
            except Exception:
                pass
        if self._memory:
            try:
                self._memory.close()
            except Exception:
                pass
        logger.info("NOVA shutdown complete")


def main():
    """Application entry point with full crash protection."""

    # Global crash guard
    crash_guard = CrashGuard(DATA_DIR)

    def _excepthook(exc_type, exc, tb):
        try:
            crash_guard.record_crash(exc_info=(exc_type, exc, tb))
            logging.critical("Unhandled exception", exc_info=(exc_type, exc, tb))
        except Exception:
            try:
                print(f"FATAL: {exc_type.__name__}: {exc}", file=sys.stderr)
            except Exception:
                pass

    sys.excepthook = _excepthook

    try:
        app = QApplication(sys.argv)
        app.setApplicationName("NOVA")

        # High DPI support
        app.setStyle("Fusion")

        controller = NovaController(crash_guard)
        controller.show()

        exit_code = app.exec()
        controller.cleanup()
        sys.exit(exit_code)

    except Exception as e:
        # Last-resort crash handler
        crash_guard.record_crash(exc_info=sys.exc_info())
        logger.critical(f"NOVA crashed during startup: {e}", exc_info=True)

        # Try to show an error dialog
        try:
            try:
                _app = QApplication.instance() or QApplication(sys.argv)
            except RuntimeError:
                _app = None
            if _app:
                QMessageBox.critical(
                    None,
                    "NOVA — Fatal Error",
                    f"NOVA encountered a fatal error:\n\n{e}\n\n"
                    "Check the logs folder for details.\n"
                    f"Logs: {LOGS_DIR}",
                )
        except Exception:
            pass

        sys.exit(1)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
