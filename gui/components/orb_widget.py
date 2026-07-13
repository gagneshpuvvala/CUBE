"""
NOVA Orb Widget — Animated state indicator orb.
Custom-painted with QPainter, animated via QPropertyAnimation/QTimer.
States: Idle, Listening, Thinking, Executing, Error
"""

import math
from PyQt6.QtWidgets import QWidget
from PyQt6.QtCore import Qt, QTimer, QPropertyAnimation, pyqtProperty, QEasingCurve
from PyQt6.QtGui import QPainter, QRadialGradient, QColor, QPen, QBrush


class OrbState:
    IDLE = "idle"
    LISTENING = "listening"
    THINKING = "thinking"
    EXECUTING = "executing"
    ERROR = "error"


class OrbWidget(QWidget):
    """Animated orb that reflects the assistant's current state."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(200, 200)
        self._state = OrbState.IDLE
        self._phase = 0.0          # animation phase (0-360)
        self._pulse = 0.0          # pulse value (0-1)
        self._glow_intensity = 0.5
        self._ring_offset = 0.0

        # Colors per state
        self._state_colors = {
            OrbState.IDLE:      (QColor(255, 106, 0), QColor(204, 85, 0)),
            OrbState.LISTENING: (QColor(0, 200, 255), QColor(0, 150, 200)),
            OrbState.THINKING:  (QColor(255, 170, 0), QColor(255, 106, 0)),
            OrbState.EXECUTING: (QColor(0, 230, 118), QColor(0, 180, 90)),
            OrbState.ERROR:     (QColor(255, 82, 82), QColor(200, 40, 40)),
        }

        # Animation timer
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._animate)
        self._timer.start(16)  # ~60fps

        # Pulse animation
        self._pulse_anim = QPropertyAnimation(self, b"pulse")
        self._pulse_anim.setDuration(2000)
        self._pulse_anim.setStartValue(0.0)
        self._pulse_anim.setEndValue(1.0)
        self._pulse_anim.setEasingCurve(QEasingCurve.Type.InOutSine)
        self._pulse_anim.setLoopCount(-1)  # Infinite
        self._pulse_anim.start()

    # ─── Properties ───────────────────────────────────────

    def get_pulse(self):
        return self._pulse

    def set_pulse(self, val):
        self._pulse = val
        self.update()

    pulse = pyqtProperty(float, get_pulse, set_pulse)

    # ─── State Management ─────────────────────────────────

    @property
    def state(self):
        return self._state

    def set_state(self, state: str):
        """Change the orb state with transition."""
        self._state = state
        # Adjust animation speed based on state
        speeds = {
            OrbState.IDLE: 2000,
            OrbState.LISTENING: 1200,
            OrbState.THINKING: 600,
            OrbState.EXECUTING: 800,
            OrbState.ERROR: 400,
        }
        self._pulse_anim.setDuration(speeds.get(state, 2000))
        self.update()

    @property
    def state_label(self) -> str:
        labels = {
            OrbState.IDLE: "READY",
            OrbState.LISTENING: "LISTENING",
            OrbState.THINKING: "THINKING",
            OrbState.EXECUTING: "EXECUTING",
            OrbState.ERROR: "ERROR",
        }
        return labels.get(self._state, "READY")

    # ─── Animation ────────────────────────────────────────

    def _animate(self):
        """Called every frame to update animation state."""
        self._phase = (self._phase + 1.5) % 360.0
        self._ring_offset = (self._ring_offset + 0.8) % 360.0
        self.update()

    # ─── Painting ─────────────────────────────────────────

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        w = self.width()
        h = self.height()
        cx = w / 2
        cy = h / 2
        base_radius = min(w, h) * 0.28

        primary, secondary = self._state_colors.get(
            self._state, self._state_colors[OrbState.IDLE])

        # ─── Outer Glow ──────────────────────────────────
        glow_radius = base_radius * (1.4 + self._pulse * 0.3)
        glow_grad = QRadialGradient(cx, cy, glow_radius)
        glow_color = QColor(primary)
        glow_color.setAlphaF(0.12 + self._pulse * 0.08)
        glow_grad.setColorAt(0.0, glow_color)
        glow_color2 = QColor(primary)
        glow_color2.setAlphaF(0.0)
        glow_grad.setColorAt(1.0, glow_color2)
        painter.setBrush(QBrush(glow_grad))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(int(cx - glow_radius), int(cy - glow_radius),
                           int(glow_radius * 2), int(glow_radius * 2))

        # ─── Orbiting Rings ──────────────────────────────
        if self._state in (OrbState.THINKING, OrbState.EXECUTING):
            num_rings = 3
            for i in range(num_rings):
                angle = math.radians(self._ring_offset + i * 120)
                ring_radius = base_radius * (1.15 + i * 0.1)
                ring_color = QColor(primary)
                ring_color.setAlphaF(0.2 - i * 0.05)
                pen = QPen(ring_color, 1.5)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)

                # Rotate ring slightly based on state
                painter.save()
                painter.translate(cx, cy)
                painter.rotate(self._ring_offset * (1 + i * 0.5))
                painter.drawEllipse(int(-ring_radius), int(-ring_radius * 0.3),
                                   int(ring_radius * 2), int(ring_radius * 0.6))
                painter.restore()

        # ─── Pulse Rings (Listening) ─────────────────────
        if self._state == OrbState.LISTENING:
            for i in range(3):
                phase = (self._pulse + i * 0.33) % 1.0
                ring_r = base_radius * (1.0 + phase * 0.6)
                ring_alpha = 0.25 * (1.0 - phase)
                ring_color = QColor(primary)
                ring_color.setAlphaF(ring_alpha)
                pen = QPen(ring_color, 2.0)
                painter.setPen(pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(int(cx - ring_r), int(cy - ring_r),
                                   int(ring_r * 2), int(ring_r * 2))

        # ─── Main Orb Body ───────────────────────────────
        orb_radius = base_radius * (1.0 + self._pulse * 0.05)
        orb_grad = QRadialGradient(cx - orb_radius * 0.3,
                                    cy - orb_radius * 0.3,
                                    orb_radius * 1.5)
        orb_grad.setColorAt(0.0, QColor(255, 255, 255, 30))
        orb_grad.setColorAt(0.3, primary)
        orb_grad.setColorAt(0.7, secondary)
        dark = QColor(secondary)
        dark.setAlphaF(0.8)
        orb_grad.setColorAt(1.0, dark)

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(orb_grad))
        painter.drawEllipse(int(cx - orb_radius), int(cy - orb_radius),
                           int(orb_radius * 2), int(orb_radius * 2))

        # ─── Inner Highlight ─────────────────────────────
        highlight_radius = orb_radius * 0.6
        hx = cx - orb_radius * 0.2
        hy = cy - orb_radius * 0.25
        highlight_grad = QRadialGradient(hx, hy, highlight_radius)
        highlight_grad.setColorAt(0.0, QColor(255, 255, 255, 50))
        highlight_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setBrush(QBrush(highlight_grad))
        painter.drawEllipse(int(hx - highlight_radius), int(hy - highlight_radius),
                           int(highlight_radius * 2), int(highlight_radius * 2))

        # ─── Floating Particles (Thinking) ───────────────
        if self._state == OrbState.THINKING:
            num_particles = 8
            for i in range(num_particles):
                angle = math.radians(self._phase * 2 + i * (360 / num_particles))
                dist = base_radius * (1.3 + math.sin(self._phase * 0.05 + i) * 0.2)
                px = cx + math.cos(angle) * dist
                py = cy + math.sin(angle) * dist
                p_size = 3 + math.sin(self._phase * 0.1 + i * 0.5) * 2
                p_color = QColor(primary)
                p_color.setAlphaF(0.5 + math.sin(self._phase * 0.08 + i) * 0.3)
                painter.setBrush(QBrush(p_color))
                painter.drawEllipse(int(px - p_size/2), int(py - p_size/2),
                                   int(p_size), int(p_size))

        # ─── Error Flash ─────────────────────────────────
        if self._state == OrbState.ERROR and self._pulse > 0.5:
            flash_color = QColor(255, 82, 82, int(40 * (self._pulse - 0.5) * 2))
            painter.setBrush(QBrush(flash_color))
            flash_r = base_radius * 1.5
            painter.drawEllipse(int(cx - flash_r), int(cy - flash_r),
                               int(flash_r * 2), int(flash_r * 2))

        painter.end()
