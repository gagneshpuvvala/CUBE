"""
NOVA System Monitor — CPU/RAM usage display with circular indicators.
"""

import psutil
from PyQt6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QLabel, QFrame
from PyQt6.QtCore import Qt, QTimer, QRectF
from PyQt6.QtGui import QPainter, QColor, QPen, QConicalGradient, QFont


class CircularGauge(QWidget):
    """Circular progress gauge with gradient."""

    def __init__(self, label: str = "CPU", parent=None):
        super().__init__(parent)
        self.setFixedSize(80, 100)
        self._value = 0.0
        self._label = label
        self._color_start = QColor(255, 106, 0)
        self._color_end = QColor(255, 170, 0)

    def set_value(self, val: float):
        self._value = max(0.0, min(100.0, val))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        size = 64
        x = (w - size) / 2
        y = 4
        rect = QRectF(x, y, size, size)

        # Background arc
        bg_pen = QPen(QColor(255, 255, 255, 15), 5)
        bg_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(bg_pen)
        painter.drawArc(rect, 225 * 16, -270 * 16)

        # Value arc
        if self._value > 0:
            # Color based on value
            if self._value > 80:
                color = QColor(255, 82, 82)
            elif self._value > 60:
                color = QColor(255, 170, 0)
            else:
                color = QColor(255, 106, 0)

            val_pen = QPen(color, 5)
            val_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(val_pen)
            span = int(-270 * (self._value / 100.0))
            painter.drawArc(rect, 225 * 16, span * 16)

        # Value text
        painter.setPen(QColor(224, 224, 224))
        font = QFont("Segoe UI", 14, QFont.Weight.Bold)
        painter.setFont(font)
        text_rect = QRectF(x, y, size, size)
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignCenter, f"{int(self._value)}")

        # Unit
        painter.setPen(QColor(255, 106, 0))
        font2 = QFont("Segoe UI", 8, QFont.Weight.Bold)
        painter.setFont(font2)
        unit_rect = QRectF(x, y + 18, size, size)
        painter.drawText(unit_rect, Qt.AlignmentFlag.AlignCenter, "%")

        # Label
        painter.setPen(QColor(136, 136, 136))
        font3 = QFont("Segoe UI", 9)
        painter.setFont(font3)
        label_rect = QRectF(0, size + 10, w, 20)
        painter.drawText(label_rect, Qt.AlignmentFlag.AlignCenter, self._label)

        painter.end()


class SystemMonitor(QWidget):
    """System monitor widget showing CPU, RAM, and disk usage."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("glassCard")
        self._setup_ui()

        # Update timer
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._update_stats)
        self._timer.start(2000)
        self._update_stats()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        # Title
        title = QLabel("SYSTEM")
        title.setObjectName("sidebarTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(title)

        # Gauges row
        gauges_layout = QHBoxLayout()
        gauges_layout.setSpacing(4)

        self._cpu_gauge = CircularGauge("CPU")
        self._ram_gauge = CircularGauge("RAM")
        gauges_layout.addWidget(self._cpu_gauge)
        gauges_layout.addWidget(self._ram_gauge)

        layout.addLayout(gauges_layout)

        # Disk usage text
        self._disk_label = QLabel("Disk: --")
        self._disk_label.setObjectName("monitorLabel")
        self._disk_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self._disk_label)

    def _update_stats(self):
        """Fetch and display system stats."""
        try:
            cpu = psutil.cpu_percent(interval=0)
            ram = psutil.virtual_memory().percent
            disk = psutil.disk_usage("C:\\").percent

            self._cpu_gauge.set_value(cpu)
            self._ram_gauge.set_value(ram)
            self._disk_label.setText(f"Disk: {disk:.0f}% used")
        except Exception:
            pass
