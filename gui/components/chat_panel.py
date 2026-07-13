"""
NOVA Chat Panel — Right-side chat interface with message bubbles,
streaming text display, and input area.
"""

from datetime import datetime
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QScrollArea, QFrame, QSizePolicy, QCheckBox,
)
from PyQt6.QtCore import Qt, pyqtSignal, QTimer, QPropertyAnimation, QEasingCurve
from PyQt6.QtGui import QFont, QKeyEvent

from core.config import Config


class ChatMessage(QFrame):
    """A single chat message bubble."""

    def __init__(self, text: str, role: str = "assistant", parent=None):
        super().__init__(parent)
        self._role = role

        if role == "user":
            self.setObjectName("userMessage")
        elif role == "system":
            self.setObjectName("systemMessage")
        else:
            self.setObjectName("assistantMessage")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        # Message text
        self._text_label = QLabel(text)
        self._text_label.setWordWrap(True)
        self._text_label.setTextFormat(Qt.TextFormat.RichText)
        self._text_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        layout.addWidget(self._text_label)

        # Timestamp
        time_str = datetime.now().strftime("%H:%M")
        time_label = QLabel(time_str)
        time_label.setStyleSheet("color: #555555; font-size: 10px;")
        time_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        layout.addWidget(time_label)

        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)

    def append_text(self, text: str):
        """Append text to the message (for streaming)."""
        current = self._text_label.text()
        self._text_label.setText(current + text)

    def set_text(self, text: str):
        """Set the full message text."""
        self._text_label.setText(text)


class TypingIndicator(QFrame):
    """Animated typing indicator (three dots)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("assistantMessage")
        self.setFixedHeight(40)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setAlignment(Qt.AlignmentFlag.AlignLeft)

        self._dots = []
        for i in range(3):
            dot = QLabel("●")
            dot.setStyleSheet(f"color: #FF6A00; font-size: 14px;")
            dot.setFixedWidth(16)
            dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(dot)
            self._dots.append(dot)

        layout.addStretch()

        self._phase = 0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._animate)
        self._timer.start(300)

    def _animate(self):
        self._phase = (self._phase + 1) % 3
        for i, dot in enumerate(self._dots):
            if i == self._phase:
                dot.setStyleSheet("color: #FF6A00; font-size: 16px;")
            else:
                dot.setStyleSheet("color: rgba(255, 106, 0, 0.3); font-size: 14px;")


class ChatInput(QLineEdit):
    """Custom chat input with Enter-to-send."""

    submitted = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("chatInput")
        self.setPlaceholderText("Type a message...")
        self.setMinimumHeight(40)

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            text = self.text().strip()
            if text:
                self.submitted.emit(text)
                self.clear()
        else:
            super().keyPressEvent(event)


class ChatPanel(QWidget):
    """Complete chat panel with message history, input, and send button."""

    message_sent = pyqtSignal(str)  # Emitted when user sends a message
    voice_listen_requested = pyqtSignal()
    voice_continuous_changed = pyqtSignal(bool)
    voice_wake_changed = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("chatPanel")
        self._setup_ui()
        self._typing_indicator = None
        self._current_streaming_msg = None

    def _on_continuous_state(self, _state: int):
        on = self._cb_continuous.isChecked()
        self.voice_continuous_changed.emit(on)
        if on and self._cb_wake.isChecked():
            self._cb_wake.blockSignals(True)
            self._cb_wake.setChecked(False)
            self._cb_wake.blockSignals(False)

    def _on_wake_state(self, _state: int):
        on = self._cb_wake.isChecked()
        self.voice_wake_changed.emit(on)
        if on and self._cb_continuous.isChecked():
            self._cb_continuous.blockSignals(True)
            self._cb_continuous.setChecked(False)
            self._cb_continuous.blockSignals(False)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # ─── Header ──────────────────────────────────────
        header = QFrame()
        header.setObjectName("chatHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 8, 16, 8)

        title = QLabel("💬 CHAT")
        title.setObjectName("chatHeaderTitle")
        header_layout.addWidget(title)
        header_layout.addStretch()

        clear_btn = QPushButton("🗑")
        clear_btn.setObjectName("titleBarButton")
        clear_btn.setToolTip("Clear chat")
        clear_btn.clicked.connect(self.clear_messages)
        header_layout.addWidget(clear_btn)

        layout.addWidget(header)

        # ─── Messages Scroll Area ────────────────────────
        self._scroll = QScrollArea()
        self._scroll.setObjectName("chatScroll")
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )

        self._messages_widget = QWidget()
        self._messages_layout = QVBoxLayout(self._messages_widget)
        self._messages_layout.setContentsMargins(4, 8, 4, 8)
        self._messages_layout.setSpacing(6)
        self._messages_layout.addStretch()

        self._scroll.setWidget(self._messages_widget)
        layout.addWidget(self._scroll, 1)

        # ─── Voice row ───────────────────────────────────
        voice_row = QFrame()
        voice_row.setObjectName("voiceRow")
        vr = QHBoxLayout(voice_row)
        vr.setContentsMargins(10, 4, 10, 4)
        vr.setSpacing(10)

        self._cb_voice_out = QCheckBox("Voice reply")
        self._cb_voice_out.setChecked(True)
        self._cb_voice_out.setToolTip("Speak assistant replies with fast neural TTS")
        vr.addWidget(self._cb_voice_out)

        self._cb_continuous = QCheckBox("Continuous")
        self._cb_continuous.setToolTip(
            "After each reply, listen again (conversation mode). "
            "Turn off Wake word while using this."
        )
        self._cb_continuous.stateChanged.connect(self._on_continuous_state)
        vr.addWidget(self._cb_continuous)

        self._cb_wake = QCheckBox("Wake word")
        self._cb_wake.setToolTip(
            "Hands-free: say **Hey Nova** (or Hi Nova / start with “Nova”), then your command.\n"
            "Default uses the mic + Google speech (network). Tune WAKE_PHRASE_RMS_MIN if it misses or false-triggers.\n"
            "WAKE_ENGINE=openwakeword uses local OpenWakeWord instead; Picovoice if PORCUPINE_ACCESS_KEY is set."
        )
        self._cb_wake.setEnabled(Config.effective_wake_engine() != "off")
        self._cb_wake.stateChanged.connect(self._on_wake_state)
        vr.addWidget(self._cb_wake)

        vr.addStretch()

        self._mic_btn = QPushButton("🎤")
        self._mic_btn.setObjectName("micButton")
        self._mic_btn.setFixedSize(40, 36)
        self._mic_btn.setToolTip("Speak (microphone)")
        self._mic_btn.clicked.connect(self.voice_listen_requested.emit)
        vr.addWidget(self._mic_btn)

        layout.addWidget(voice_row)

        # ─── Input Area ──────────────────────────────────
        input_frame = QFrame()
        input_frame.setObjectName("chatInputArea")
        input_layout = QHBoxLayout(input_frame)
        input_layout.setContentsMargins(10, 8, 10, 8)
        input_layout.setSpacing(8)

        self._input = ChatInput()
        self._input.submitted.connect(self._on_send)
        input_layout.addWidget(self._input, 1)

        self._send_btn = QPushButton("➤")
        self._send_btn.setObjectName("sendButton")
        self._send_btn.clicked.connect(
            lambda: self._on_send(self._input.text().strip())
        )
        input_layout.addWidget(self._send_btn)

        layout.addWidget(input_frame)

    def _on_send(self, text: str):
        if not text:
            return
        self._input.clear()
        self.add_message(text, "user")
        self.message_sent.emit(text)

    # ─── Public API ───────────────────────────────────────

    def add_message(self, text: str, role: str = "assistant") -> ChatMessage:
        """Add a message bubble to the chat."""
        # Format text for display
        display_text = self._format_text(text)
        msg = ChatMessage(display_text, role)

        # Insert before the stretch at the end
        count = self._messages_layout.count()
        self._messages_layout.insertWidget(count - 1, msg)

        # Auto-scroll to bottom
        QTimer.singleShot(50, self._scroll_to_bottom)
        return msg

    def add_system_message(self, text: str):
        """Add a system notification message."""
        return self.add_message(text, "system")

    def show_typing(self):
        """Show the typing indicator."""
        if self._typing_indicator is None:
            self._typing_indicator = TypingIndicator()
            count = self._messages_layout.count()
            self._messages_layout.insertWidget(count - 1, self._typing_indicator)
            QTimer.singleShot(50, self._scroll_to_bottom)

    def hide_typing(self):
        """Hide the typing indicator."""
        if self._typing_indicator:
            self._messages_layout.removeWidget(self._typing_indicator)
            self._typing_indicator.deleteLater()
            self._typing_indicator = None

    def start_streaming(self) -> ChatMessage:
        """Start a streaming assistant message."""
        self.hide_typing()
        self._current_streaming_msg = self.add_message("", "assistant")
        return self._current_streaming_msg

    def append_streaming(self, text: str):
        """Append text to the current streaming message."""
        if self._current_streaming_msg:
            self._current_streaming_msg.append_text(text)
            QTimer.singleShot(10, self._scroll_to_bottom)

    def finish_streaming(self):
        """Finish the streaming message."""
        self._current_streaming_msg = None

    def clear_messages(self):
        """Clear all messages from the chat."""
        while self._messages_layout.count() > 1:  # Keep the stretch
            item = self._messages_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def set_input_enabled(self, enabled: bool):
        """Enable or disable the input area."""
        self._input.setEnabled(enabled)
        self._send_btn.setEnabled(enabled)
        self._mic_btn.setEnabled(enabled)

    def is_voice_output_enabled(self) -> bool:
        return self._cb_voice_out.isChecked()

    def is_continuous_voice_enabled(self) -> bool:
        return self._cb_continuous.isChecked()

    def is_wake_word_enabled(self) -> bool:
        return self._cb_wake.isChecked()

    def _scroll_to_bottom(self):
        """Scroll the chat to the bottom."""
        scrollbar = self._scroll.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _format_text(self, text: str) -> str:
        """Basic text formatting (markdown-lite)."""
        # Convert **bold** to <b>
        import re
        text = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', text)
        # Convert `code` to styled span
        text = re.sub(r'`(.+?)`', r'<span style="background: rgba(255,106,0,0.15); padding: 1px 4px; border-radius: 3px; font-family: Consolas;">\1</span>', text)
        # Convert newlines
        text = text.replace("\n", "<br>")
        return text
