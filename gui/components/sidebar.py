"""
NOVA Sidebar — Left panel with system monitor, activity log, and status.
"""

from datetime import datetime
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame,
    QScrollArea, QPushButton, QSizePolicy
)
from PyQt6.QtCore import Qt, pyqtSignal

from gui.components.system_monitor import SystemMonitor


class ActivityLogItem(QFrame):
    """Single activity log entry."""

    def __init__(self, action: str, success: bool, parent=None):
        super().__init__(parent)
        self.setObjectName("activityLogItem")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 4, 8, 4)
        layout.setSpacing(6)

        # Status icon
        icon = QLabel("✓" if success else "✗")
        icon.setObjectName("activityLogSuccess" if success else "activityLogError")
        icon.setFixedWidth(14)
        layout.addWidget(icon)

        # Action text
        text = QLabel(action)
        text.setObjectName("monitorLabel")
        text.setWordWrap(True)
        text.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        layout.addWidget(text, 1)

        # Time
        time_label = QLabel(datetime.now().strftime("%H:%M"))
        time_label.setObjectName("activityLogTime")
        time_label.setFixedWidth(36)
        layout.addWidget(time_label)


class Sidebar(QWidget):
    """Left sidebar with branding, system monitor, activity log, and status."""

    settings_clicked = pyqtSignal()
    mode_changed = pyqtSignal(str)  # "normal" or "mature"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(12)

        # ─── Logo / Branding ─────────────────────────────
        brand_frame = QFrame()
        brand_layout = QVBoxLayout(brand_frame)
        brand_layout.setContentsMargins(0, 0, 0, 0)
        brand_layout.setSpacing(2)

        logo = QLabel("◆ NOVA")
        logo.setStyleSheet("""
            color: #FF6A00;
            font-size: 22px;
            font-weight: bold;
            letter-spacing: 4px;
        """)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_layout.addWidget(logo)

        subtitle = QLabel("Neural Optimized Virtual Assistant")
        subtitle.setStyleSheet("color: #555555; font-size: 9px; letter-spacing: 1px;")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_layout.addWidget(subtitle)

        layout.addWidget(brand_frame)

        # ─── Connection Status ───────────────────────────
        self._status_frame = QFrame()
        self._status_frame.setObjectName("glassCard")
        status_layout = QHBoxLayout(self._status_frame)
        status_layout.setContentsMargins(10, 8, 10, 8)
        status_layout.setSpacing(8)

        self._status_dot = QLabel()
        self._status_dot.setObjectName("statusDot")
        status_layout.addWidget(self._status_dot)

        self._status_text = QLabel("LLM Connected")
        self._status_text.setObjectName("monitorLabel")
        status_layout.addWidget(self._status_text, 1)

        layout.addWidget(self._status_frame)

        # ─── Mode Toggle ────────────────────────────────
        from core.config import Config as _Cfg
        if _Cfg.ALLOW_MATURE_CHAT:
            self._mode_btn = QPushButton("🛡️  Normal Mode")
            self._mode_btn.setObjectName("modeToggleButton")
            self._mode_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self._mode_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 rgba(0, 230, 118, 0.15), stop:1 rgba(0, 230, 118, 0.05));
                    color: #00E676;
                    border: 1px solid rgba(0, 230, 118, 0.3);
                    border-radius: 8px;
                    padding: 8px 12px;
                    font-size: 12px;
                    font-weight: bold;
                    letter-spacing: 1px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 rgba(0, 230, 118, 0.25), stop:1 rgba(0, 230, 118, 0.10));
                    border: 1px solid rgba(0, 230, 118, 0.5);
                }
            """)
            self._mode_btn.clicked.connect(self._toggle_mode)
            layout.addWidget(self._mode_btn)
            self._is_mature = False
        else:
            self._mode_btn = None
            self._is_mature = False

        # ─── System Monitor ──────────────────────────────
        self._monitor = SystemMonitor()
        layout.addWidget(self._monitor)

        # ─── Activity Log ────────────────────────────────
        log_title = QLabel("ACTIVITY")
        log_title.setObjectName("sidebarTitle")
        log_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(log_title)

        self._log_scroll = QScrollArea()
        self._log_scroll.setObjectName("chatScroll")
        self._log_scroll.setWidgetResizable(True)
        self._log_scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        self._log_scroll.setMaximumHeight(200)

        self._log_widget = QWidget()
        self._log_layout = QVBoxLayout(self._log_widget)
        self._log_layout.setContentsMargins(0, 0, 0, 0)
        self._log_layout.setSpacing(2)
        self._log_layout.addStretch()

        self._log_scroll.setWidget(self._log_widget)
        layout.addWidget(self._log_scroll, 1)

        # ─── Settings Button ────────────────────────────
        settings_btn = QPushButton("⚙  Settings")
        settings_btn.setObjectName("settingsButton")
        settings_btn.clicked.connect(self.settings_clicked.emit)
        layout.addWidget(settings_btn)

    # ─── Public API ───────────────────────────────────────

    def add_activity(self, action: str, success: bool = True):
        """Add an entry to the activity log."""
        item = ActivityLogItem(action, success)
        count = self._log_layout.count()
        self._log_layout.insertWidget(count - 1, item)

        # Keep max 50 items
        while self._log_layout.count() > 51:
            old = self._log_layout.takeAt(0)
            if old.widget():
                old.widget().deleteLater()

        # Scroll to bottom
        scrollbar = self._log_scroll.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def set_connection_status(self, connected: bool, provider: str = ""):
        """Update the connection status indicator."""
        if connected:
            self._status_dot.setObjectName("statusDot")
            self._status_text.setText(f"Connected ({provider})" if provider else "Connected")
        else:
            self._status_dot.setObjectName("statusDotOffline")
            self._status_text.setText("Disconnected")
        self._status_dot.setStyle(self._status_dot.style())  # Force style refresh

    def _toggle_mode(self):
        """Toggle between normal and mature mode."""
        self._is_mature = not self._is_mature
        mode = "mature" if self._is_mature else "normal"
        if self._is_mature:
            self._mode_btn.setText("🔓  Mature Mode")
            self._mode_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 rgba(255, 106, 0, 0.20), stop:1 rgba(255, 82, 82, 0.10));
                    color: #FF8C33;
                    border: 1px solid rgba(255, 106, 0, 0.4);
                    border-radius: 8px;
                    padding: 8px 12px;
                    font-size: 12px;
                    font-weight: bold;
                    letter-spacing: 1px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 rgba(255, 106, 0, 0.30), stop:1 rgba(255, 82, 82, 0.15));
                    border: 1px solid rgba(255, 106, 0, 0.6);
                }
            """)
        else:
            self._mode_btn.setText("🛡️  Normal Mode")
            self._mode_btn.setStyleSheet("""
                QPushButton {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 rgba(0, 230, 118, 0.15), stop:1 rgba(0, 230, 118, 0.05));
                    color: #00E676;
                    border: 1px solid rgba(0, 230, 118, 0.3);
                    border-radius: 8px;
                    padding: 8px 12px;
                    font-size: 12px;
                    font-weight: bold;
                    letter-spacing: 1px;
                }
                QPushButton:hover {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                        stop:0 rgba(0, 230, 118, 0.25), stop:1 rgba(0, 230, 118, 0.10));
                    border: 1px solid rgba(0, 230, 118, 0.5);
                }
            """)
        self.mode_changed.emit(mode)
