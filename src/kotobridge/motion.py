"""Animated header in the style of Japanese motion graphics: slanted blocks, moving stripes, big numbers."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPolygonF
from PySide6.QtWidgets import QProgressBar

INK, PAPER, RED, CYAN, DIM = "#0d0d12", "#f4efe2", "#ff2e55", "#27e0d0", "#23232e"


class KineticProgress(QProgressBar):
    """A progress bar that moves while work is running."""

    def __init__(self):
        super().__init__()
        self.running, self._phase = False, 0
        self.setMinimumHeight(54)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def set_running(self, running: bool):
        self.running = running
        self._timer.start(33) if running else self._timer.stop()
        self.update()

    def _tick(self):
        self._phase += 2
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.fillRect(self.rect(), QColor(INK))

        def slab(x0, x1, color, slant=16.0):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(color))
            p.drawPolygon(QPolygonF([QPointF(x0 + slant, 8), QPointF(x1 + slant, 8), QPointF(x1, h - 8), QPointF(x0, h - 8)]))

        left, right = 170.0, w - 150.0
        share = max(0.0, min(1.0, self.value() / max(self.maximum(), 1)))
        slab(0, 140, RED)
        slab(148, 156, CYAN)
        slab(left, right, DIM)
        if share:
            slab(left, left + (right - left) * share, PAPER)
        if self.running:  # stripes run over the empty part
            p.save()
            p.setClipRect(QRectF(left + (right - left) * share + 16, 8, (right - left) * (1 - share) - 16, h - 16))
            for x in range(int(left) - 40 + self._phase % 34, int(right) + 40, 34):
                slab(x, x + 9, "#3a2130")
            p.restore()
        font = QFont(self.font())
        font.setBold(True)
        font.setPointSize(15)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 5)
        p.setFont(font)
        p.setPen(QColor(PAPER))
        p.drawText(QRectF(8, 0, 140, h), Qt.AlignmentFlag.AlignCenter,
                   "翻訳中" if self.running else "完了" if share >= 1 else "待機")
        font.setPointSize(19)
        font.setItalic(True)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0)
        p.setFont(font)
        p.drawText(QRectF(right + 16, 0, 134, h), Qt.AlignmentFlag.AlignCenter, f"{share * 100:.1f}%")
