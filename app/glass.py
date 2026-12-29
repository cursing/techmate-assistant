"""Glass capsule in the centre of the screen, and rounded question windows in the same style."""
import math, time
from PySide6.QtCore import QEasingCurve, QPointF, QPropertyAnimation, QRect, QRectF, QSizeF, Qt, QTimer, QVariantAnimation
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget
from . import widgets

YELLOW = widgets.YELLOW
SMALL, WIDE, MARGIN = QSizeF(270, 76), 440, 44
WAVES = ((YELLOW, 1, 1, 2.6), (YELLOW, .55, 1.35, 1.6), ("#ffffff", .5, .8, 1.4), (YELLOW, .28, 1.8, 1.2))
WRAP = int(Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap)


def paint_glass(p, rect, radius, alpha=205):
    p.setPen(Qt.NoPen)
    for i in range(14, 0, -1):
        p.setBrush(QColor(0, 0, 0, 7))
        p.drawRoundedRect(rect.adjusted(-i, -i + 6, i, i + 6), radius + i, radius + i)
    p.setCompositionMode(QPainter.CompositionMode_Source)
    p.setBrush(QColor(20, 21, 25, alpha))
    p.setPen(QPen(QColor(255, 255, 255, 70), 1))
    p.drawRoundedRect(rect, radius, radius)
    p.setCompositionMode(QPainter.CompositionMode_SourceOver)


def font(size, weight=QFont.Normal):
    f = QFont(QApplication.font())
    f.setPixelSize(size)
    f.setWeight(weight)
    return f


class Overlay(QWidget):
    """Small with a live wave while listening, grows to show text; never takes focus."""

    def __init__(self, icon, level=lambda: 0.0):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setStyleSheet("background:transparent;")
        self.icon, self.level = icon, level
        self.title = self.body = ""
        self.body_font = font(18, QFont.DemiBold)
        self.listening, self.amp, self.shown_at = False, 0.1, 0.0
        self.box = QSizeF(SMALL)
        self.grow = QVariantAnimation(self, duration=480)
        curve = QEasingCurve(QEasingCurve.OutBack)
        curve.setOvershoot(1.1)
        self.grow.setEasingCurve(curve)
        self.grow.valueChanged.connect(self.set_box)
        self.frames = QTimer(self, interval=25)  # runs only while visible
        self.frames.timeout.connect(self.update)
        self.fade = QPropertyAnimation(self, b"windowOpacity", self)
        self.fade.setDuration(500)
        self.fade.setStartValue(1.0)
        self.fade.setEndValue(0.0)
        self.fade.finished.connect(self.hide)
        self.timer = QTimer(self, singleShot=True)
        self.timer.timeout.connect(self.fade.start)

    def set_box(self, size):
        self.box = size

    def open(self, target):
        self.fade.stop()
        self.timer.stop()
        self.setWindowOpacity(1)
        if not self.isVisible():
            self.box = QSizeF(SMALL.width() * 0.6, SMALL.height() * 0.6)
        self.grow.stop()
        biggest = self.box.expandedTo(target)
        screen = QApplication.primaryScreen().availableGeometry()
        w, h = int(biggest.width()) + 2 * MARGIN, int(biggest.height()) + 2 * MARGIN
        self.setGeometry(screen.center().x() - w // 2, screen.center().y() - h // 2, w, h)
        self.grow.setStartValue(QSizeF(self.box))
        self.grow.setEndValue(QSizeF(target))
        self.grow.start()
        self.shown_at = time.monotonic()
        self.show()
        self.frames.start()

    def listen(self):
        self.listening, self.title, self.body = True, "", ""
        self.open(SMALL)

    def state(self, name):
        if name == "listen":
            self.listen()
        elif name in ("idle", "off") and self.listening:  # nothing was said
            self.listening = False
            self.fade.start()

    def display(self, title, body, hold=False):
        self.listening, self.title = False, title
        self.body_font = font(18 if len(body) < 160 else 15, QFont.DemiBold)
        limit = int(QApplication.primaryScreen().availableGeometry().height() * 0.7)
        metrics = QFontMetrics(self.body_font)

        def height(text):
            return metrics.boundingRect(QRect(0, 0, WIDE - 48, 100000), WRAP, text).height()

        while height(body) > limit:
            body = body[:int(len(body) * 0.9)].rstrip(" …") + "…"
        self.body = body
        self.open(QSizeF(WIDE, max(150, 72 + 22 + height(body) + 24)))
        if not hold:
            self.timer.start(min(12000, 2500 + 50 * len(body)))

    def hideEvent(self, event):
        self.frames.stop()
        self.grow.stop()

    def paintEvent(self, event):
        now = time.monotonic()
        goal = min(1.0, 0.12 + self.level() * 9) if self.listening else 0.12
        self.amp += (goal - self.amp) * 0.25
        w, h = self.box.width(), self.box.height()
        rect = QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        paint_glass(p, rect, min(38, h / 2))
        clip = QPainterPath()
        clip.addRoundedRect(rect, min(38, h / 2), min(38, h / 2))
        p.setClipPath(clip)
        p.drawPixmap(QRectF(rect.x() + 14, rect.y() + 14, 48, 48), self.icon, QRectF(self.icon.rect()))
        self.paint_wave(p, QRectF(rect.x() + 74, rect.y() + 10, max(10, w - 98), 56), now)
        if self.body or self.title:
            age = now - self.shown_at
            p.setOpacity(max(0.0, min(1.0, (age - 0.15) / 0.25)))
            area = QRectF(rect.x() + 24, rect.y() + 72, w - 48, 22)
            p.setPen(QColor(YELLOW))
            p.setFont(font(13))
            p.drawText(area, int(Qt.AlignCenter), self.title)
            p.setPen(QColor("#fff"))
            p.setFont(self.body_font)
            speed = max(28, len(self.body))  # long answers are complete within a second
            shown = self.body[:max(0, int((age - 0.2) * speed))]
            p.drawText(QRectF(self.width() / 2 - (WIDE - 48) / 2, rect.y() + 96, WIDE - 48, 100000), WRAP, shown)
        p.end()

    def paint_wave(self, p, area, now):
        for i, (color, alpha, freq, width) in enumerate(WAVES):
            path = QPainterPath()
            steps = int(area.width() / 3)
            for n in range(steps + 1):
                u = n / steps
                y = (math.sin(math.pi * u) ** 2 * self.amp * (area.height() / 2 - 3) * (1 - i * .14)
                     * math.sin(u * 8 * freq + now * (2.4 + i * .7) + i))
                point = QPointF(area.x() + u * area.width(), area.center().y() + y)
                path.lineTo(point) if n else path.moveTo(point)
            c = QColor(color)
            c.setAlphaF(alpha)
            p.setPen(QPen(c, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)


class Dialog(QDialog):
    """Rounded question or notice. Escape, closing and waiting all mean «Όχι»."""

    def __init__(self, text, question=True, parent=None, seconds=0):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.setWindowTitle("TechMate AI")
        self.setAttribute(Qt.WA_TranslucentBackground)
        box = QVBoxLayout(self)
        box.setContentsMargins(MARGIN + 8, MARGIN, MARGIN + 8, MARGIN)
        box.setSpacing(16)
        title = QLabel("TechMate AI")
        title.setAlignment(Qt.AlignCenter)
        title.setStyleSheet(f"color:{YELLOW}; font-size:13px; background:transparent;")
        label = QLabel(text)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignCenter)
        label.setFixedWidth(400)
        label.setStyleSheet("font-size:16px; font-weight:600; background:transparent;")
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addStretch()
        if question:
            no = widgets.Button("Όχι", "clear", self.reject)
            row.addWidget(no)
        yes = widgets.Button("Ναι" if question else "Εντάξει", "save", self.accept, primary=True)
        row.addWidget(yes)
        row.addStretch()
        first = no if question else yes
        first.setDefault(True)
        first.setFocus()
        box.addWidget(title)
        box.addWidget(label)
        box.addLayout(row)
        if seconds:
            QTimer.singleShot(seconds * 1000, self, self.reject)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        paint_glass(p, QRectF(self.rect()).adjusted(20, 20, -20, -20), 32, alpha=240)
        p.end()


def ask(text, parent=None, seconds=0):
    return Dialog(text, True, parent, seconds).exec() == QDialog.Accepted


def tell(text, parent=None):
    Dialog(text, False, parent).exec()
