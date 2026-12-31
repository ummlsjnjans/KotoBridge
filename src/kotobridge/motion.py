"""A thin progress line with a soft moving highlight while work is running."""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QProgressBar


class KineticProgress(QProgressBar):
    def __init__(self):
        super().__init__()
        self.running, self._phase = False, 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def set_running(self, running: bool):
        self.running = running
        self._timer.start(33) if running else self._timer.stop()
        self.update()

    def _tick(self):
        self._phase = (self._phase + 0.012) % 1.4
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        w, h = float(self.width()), float(self.height())
        p.setBrush(QColor("#22232a"))
        p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
        share = max(0.0, min(1.0, self.value() / max(self.maximum(), 1)))
        if share:
            p.setBrush(QColor("#e0536a"))
            p.drawRoundedRect(QRectF(0, 0, max(h, w * share), h), h / 2, h / 2)
        if self.running:
            x = (self._phase - 0.2) * w
            glow = QLinearGradient(x, 0, x + w * 0.2, 0)
            glow.setColorAt(0, QColor(255, 255, 255, 0))
            glow.setColorAt(0.5, QColor(255, 255, 255, 60))
            glow.setColorAt(1, QColor(255, 255, 255, 0))
            p.setBrush(glow)
            p.drawRoundedRect(QRectF(0, 0, w, h), h / 2, h / 2)
