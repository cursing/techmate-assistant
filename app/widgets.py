"""Buttons with icons, a glow on hover, a ripple on click and a click sound."""
import os, threading
from PySide6.QtCore import Qt, QSize, QByteArray, QEasingCurve, QPointF, QRectF, QVariantAnimation
from PySide6.QtGui import QIcon, QPixmap, QPainter, QPainterPath, QColor
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QPushButton, QGraphicsDropShadowEffect
from . import voice

YELLOW = "#FDD103"
ICONS = {
    "mic": "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3M5 11a7 7 0 0 0 14 0M12 18v3",
    "link": "M9 15l6-6M10 6l2-2a5 5 0 0 1 7 7l-2 2M14 18l-2 2a5 5 0 0 1-7-7l2-2",
    "game": "M7 8h10a5 5 0 0 1 4 9q-2 2-5-2H8q-3 4-5 2a5 5 0 0 1 4-9M8 10v4M6 12h4M16 12h.1",
    "paint": "M4 5h16v14H4zM4 16l5-5 4 4 3-3 4 4",
    "folder": "M3 6h6l2 2h10v11H3z",
    "save": "M4 12l5 5L20 6",
    "send": "M4 12h15M13 6l6 6-6 6",
    "chat": "M4 5h16v11H10l-5 4v-4H4z",
    "clear": "M6 6l12 12M18 6L6 18",
    "gear": "M12 9a3 3 0 1 0 0 6 3 3 0 1 0 0-6M12 2v3M12 19v3M2 12h3M19 12h3M5 5l2 2M17 17l2 2M19 5l-2 2M7 17l-2 2",
    "pause": "M9 5v14M15 5v14",
    "update": "M20 8a8 8 0 1 0 0 8M20 3v5h-5",
    "power": "M12 3v9M7 6a8 8 0 1 0 10 0",
}
STYLE = f"""
QPushButton {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #34363d, stop:1 #101012);
  border:1px solid #55575f; border-radius:14px; padding:10px 20px; font-weight:600; }}
QPushButton:hover {{ border:1px solid {YELLOW}; color:{YELLOW}; }}
QPushButton:pressed {{ background:#101012; padding:11px 20px 9px 20px; }}
QPushButton#primary {{ background:qlineargradient(x1:0,y1:0,x2:0,y2:1, stop:0 #ffe34d, stop:1 #e8b800);
  color:#000; border:1px solid {YELLOW}; }}
QPushButton#primary:hover {{ background:#ffe766; color:#000; border:1px solid #fff; }}
QPushButton#primary:pressed {{ background:#e8b800; }}
"""
CLICK_SOUND = {"on": True, "volume": 0.5}


def icon(name, color=YELLOW, size=40):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="{ICONS[name]}"/></svg>')
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    painter = QPainter(pix)
    QSvgRenderer(QByteArray(svg.encode())).render(painter)
    painter.end()
    return QIcon(pix)


def click_sound():
    if CLICK_SOUND["on"] and os.name == "nt":
        def play():
            import winsound
            winsound.PlaySound(voice.tone((1200,), CLICK_SOUND["volume"] * 0.5), winsound.SND_MEMORY)
        threading.Thread(target=play, daemon=True).start()


class Button(QPushButton):
    def __init__(self, text, name, slot, primary=False):
        super().__init__(text)
        if primary:
            self.setObjectName("primary")
        self.setIcon(icon(name, "#000" if primary else YELLOW))
        self.setIconSize(QSize(18, 18))
        self.setCursor(Qt.PointingHandCursor)
        self.glow = QGraphicsDropShadowEffect(self, offset=QPointF(0, 0), color=QColor(YELLOW), blurRadius=0)
        self.setGraphicsEffect(self.glow)
        self.light = QVariantAnimation(self, duration=220)
        self.light.valueChanged.connect(self.glow.setBlurRadius)
        self.press_at, self.ripple = None, 1.0
        self.wave = QVariantAnimation(self, duration=600, startValue=0.0, endValue=1.0)
        self.wave.setEasingCurve(QEasingCurve.OutCubic)
        self.wave.valueChanged.connect(self.set_ripple)
        self.clicked.connect(lambda _=False: (self.start_ripple(), click_sound(), slot()))

    def shine(self, radius):
        self.light.stop()
        self.light.setStartValue(float(self.glow.blurRadius()))
        self.light.setEndValue(float(radius))
        self.light.start()

    def enterEvent(self, event):
        self.shine(26)
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.shine(0)
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        self.press_at = event.position()
        super().mousePressEvent(event)

    def start_ripple(self):
        self.centre = self.press_at or QPointF(self.rect().center())  # keyboard: from the middle
        self.press_at = None
        self.wave.stop()
        self.wave.start()

    def set_ripple(self, value):
        self.ripple = value
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.ripple < 1:
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            shape = QPainterPath()
            shape.addRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 14, 14)
            p.setClipPath(shape)
            color = QColor("#fff" if self.objectName() == "primary" else YELLOW)
            color.setAlphaF(0.55 * (1 - self.ripple))
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            radius = self.width() * 1.1 * self.ripple
            p.drawEllipse(self.centre, radius, radius)
            p.end()
