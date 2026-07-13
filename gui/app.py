"""
NOVA Main Application Window — Assembles all GUI components.
Three-column layout: Sidebar | Orb | Chat
"""

import os
import sys
from pathlib import Path


def _resource_root() -> Path:
    """Directory containing bundled gui/ assets (PyInstaller or source)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent

from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QFrame, QApplication, QSizePolicy
)
from PyQt6.QtCore import Qt, QPoint, QSize
from PyQt6.QtGui import QFont, QIcon

from gui.components.orb_widget import OrbWidget, OrbState
from gui.components.chat_panel import ChatPanel
from gui.components.sidebar import Sidebar
from core.config import Config


class TitleBar(QFrame):
    """Custom frameless title bar."""

    def __init__(self, parent: QMainWindow):
        super().__init__(parent)
        self.setObjectName("titleBar")
        self._parent = parent
        self._drag_pos = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 4, 0)
        layout.setSpacing(0)

        # Title
        title = QLabel("◆ NOVA")
        title.setObjectName("titleLabel")
        layout.addWidget(title)

        layout.addStretch()

        # Window controls
        for text, obj_name, slot in [
            ("─", "titleBarButton", parent.showMinimized),
            ("□", "titleBarButton", self._toggle_maximize),
            ("✕", "closeButton", parent.close),
        ]:
            btn = QPushButton(text)
            btn.setObjectName(obj_name)
            btn.setFixedSize(40, 34)
            btn.clicked.connect(slot)
            layout.addWidget(btn)

    def _toggle_maximize(self):
        if self._parent.isMaximized():
            self._parent.showNormal()
        else:
            self._parent.showMaximized()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self._parent.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event):
        if self._drag_pos and event.buttons() & Qt.MouseButton.LeftButton:
            self._parent.move(event.globalPosition().toPoint() - self._drag_pos)
            event.accept()

    def mouseReleaseEvent(self, event):
        self._drag_pos = None

    def mouseDoubleClickEvent(self, event):
        self._toggle_maximize()


class NovaMainWindow(QMainWindow):
    """Main NOVA application window."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(Config.WINDOW_TITLE)
        self.setMinimumSize(Config.WINDOW_MIN_WIDTH, Config.WINDOW_MIN_HEIGHT)
        self.resize(1300, 800)

        # Frameless window
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, False)

        # Load stylesheet
        self._load_styles()

        # Build UI
        self._build_ui()

    def _load_styles(self):
        """Load the QSS stylesheet."""
        qss_path = _resource_root() / "gui" / "styles.qss"
        if not qss_path.exists():
            qss_path = Path(__file__).resolve().parent / "styles.qss"
        if qss_path.exists():
            with open(qss_path, "r", encoding="utf-8") as f:
                self.setStyleSheet(f.read())

    def _build_ui(self):
        """Construct the main UI layout."""
        central = QWidget()
        central.setStyleSheet(f"background-color: {Config.COLOR_BG_DARK};")
        self.setCentralWidget(central)

        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # ─── Title Bar ───────────────────────────────────
        self._title_bar = TitleBar(self)
        root_layout.addWidget(self._title_bar)

        # ─── Main Content (3 columns) ────────────────────
        content = QWidget()
        content_layout = QHBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        # Left: Sidebar
        self.sidebar = Sidebar()
        content_layout.addWidget(self.sidebar)

        # Center: Orb area
        center = QWidget()
        center.setObjectName("centerPanel")
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(20, 20, 20, 20)
        center_layout.setSpacing(12)

        center_layout.addStretch(2)

        # Orb
        self.orb = OrbWidget()
        self.orb.setFixedSize(250, 250)
        orb_container = QHBoxLayout()
        orb_container.addStretch()
        orb_container.addWidget(self.orb)
        orb_container.addStretch()
        center_layout.addLayout(orb_container)

        # State label
        self._state_label = QLabel("READY")
        self._state_label.setObjectName("orbStateLabel")
        self._state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center_layout.addWidget(self._state_label)

        center_layout.addStretch(3)

        # Quick info
        info = QLabel("Move mouse to any corner to emergency-stop automation")
        info.setStyleSheet("color: #333; font-size: 10px;")
        info.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center_layout.addWidget(info)

        content_layout.addWidget(center, 1)

        # Right: Chat Panel
        self.chat_panel = ChatPanel()
        content_layout.addWidget(self.chat_panel)

        root_layout.addWidget(content, 1)

    # ─── Public API (called by main.py controller) ────────

    def set_orb_state(self, state: str):
        """Update the orb visual state."""
        self.orb.set_state(state)
        self._state_label.setText(self.orb.state_label)

    def add_chat_message(self, text: str, role: str = "assistant"):
        """Add a message to the chat panel."""
        return self.chat_panel.add_message(text, role)

    def show_typing(self):
        self.chat_panel.show_typing()

    def hide_typing(self):
        self.chat_panel.hide_typing()

    def start_streaming(self):
        return self.chat_panel.start_streaming()

    def append_streaming(self, text: str):
        self.chat_panel.append_streaming(text)

    def finish_streaming(self):
        self.chat_panel.finish_streaming()

    def log_activity(self, action: str, success: bool = True):
        """Add activity to sidebar log."""
        self.sidebar.add_activity(action, success)
