"""Main window: one conversation, written or spoken, and which AI is available on this computer."""
import json, os, threading, time
from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QVBoxLayout, QWidget
from . import brain, coder, config, glass, techmate, widgets

YELLOW = widgets.YELLOW
HISTORY = config.DATA / "history.jsonl"
KEEP = 1000


def read_history(limit=200):
    try:
        lines = HISTORY.read_text(encoding="utf-8").splitlines()[-limit:]
    except OSError:
        return []
    found = []
    for line in lines:
        try:
            item = json.loads(line)
            found.append((item["who"], item["engine"], item["text"]))
        except (ValueError, KeyError, TypeError):
            continue
    return found


def write_history(who, engine, text):
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    with HISTORY.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": int(time.time()), "who": who, "engine": engine, "text": text}, ensure_ascii=False) + "\n")
    if HISTORY.stat().st_size > 2_000_000:
        lines = HISTORY.read_text(encoding="utf-8").splitlines()[-KEEP:]
        HISTORY.write_text("\n".join(lines) + "\n", encoding="utf-8")


def engines(cfg, cloud):
    """Rows for the side list: (name, ready, note); a row with only a name is a heading."""
    def key(name):
        try:
            return bool(config.secret(name))
        except Exception:
            return False
    models = [] if cloud else coder.installed_models()
    chat = brain.local_model(cfg, models)
    local = coder.has(cfg["coder_model"], models)
    signed = (config.DATA / "codex1" / "auth.json").exists()
    rows = [("Απαντήσεις",)]
    rows.append(("Τοπικό AI", bool(chat), "χωρίς δυνατή κάρτα" if cloud else chat or "θέλει Ollama"))
    if techmate.linked():
        rows.append(("TechMate", True, "συνδεδεμένο"))
    for name, label in (("gemini", "Gemini"), ("groq", "Groq"), ("openrouter", "OpenRouter")):
        rows.append((label, key(name), "δωρεάν cloud" if key(name) else "θέλει κλειδί"))
    rows.append(("ChatGPT", signed, "με λογαριασμό" if signed else "θέλει σύνδεση"))
    rows.append(("Κώδικας",))
    for tool, label, note in (("opencode", "OpenCode", "τοπικά" if local else "δωρεάν cloud"),
                              ("agy", "Antigravity", "δωρεάν cloud"), ("codex", "Codex", "με λογαριασμό"),
                              ("claude", "Claude Code", "συνδρομή")):
        ready = bool(coder.find(tool))
        rows.append((label, ready, note if ready else "δεν είναι εγκατεστημένο"))
    return rows


class Loader(QObject):
    ready = Signal(object)


class Window(QWidget):
    def __init__(self, app, icon, logo, open_settings):
        super().__init__()
        self.app = app
        self.setWindowTitle("TechMate AI")
        self.setWindowIcon(icon)
        self.resize(860, 600)
        self.setMinimumSize(560, 420)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 14, 16, 16)
        head = QHBoxLayout()
        picture = QLabel(); picture.setPixmap(logo)
        title = QLabel("TechMate AI")
        title.setStyleSheet(f"font-size:21px; font-weight:700; color:{YELLOW};")
        head.addWidget(picture); head.addWidget(title); head.addStretch()
        head.addWidget(widgets.Button("Διαγραφή ιστορικού", "clear", self.clear))
        head.addWidget(widgets.Button("Ρυθμίσεις", "gear", open_settings))
        outer.addLayout(head)
        middle = QHBoxLayout()
        middle.setSpacing(14)
        outer.addLayout(middle, 1)

        self.scroll = QScrollArea(widgetResizable=True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inside = QWidget()
        self.talk = QVBoxLayout(inside)
        self.talk.setSpacing(8)
        self.talk.addStretch()
        self.scroll.setWidget(inside)
        self.scroll.verticalScrollBar().rangeChanged.connect(lambda _, end: self.scroll.verticalScrollBar().setValue(end))
        middle.addWidget(self.scroll, 1)

        side = QWidget(objectName="side")
        side.setFixedWidth(250)
        side.setStyleSheet("#side { background:#141519; border-radius:18px; } #side QLabel { background:transparent; }")
        self.side = QVBoxLayout(side)
        self.side.setContentsMargins(14, 12, 14, 12)
        middle.addWidget(side)

        row = QHBoxLayout()
        self.input = QLineEdit(placeholderText=f"Γράψε ή πάτα {app.cfg['hotkey'].upper()} και μίλα")
        self.input.setStyleSheet("QLineEdit { border-radius:16px; padding:11px 14px; }")
        self.input.returnPressed.connect(self.send)
        row.addWidget(self.input, 1)
        row.addWidget(widgets.Button("Μίλα", "mic", app.push.set))
        row.addWidget(widgets.Button("Στείλε", "send", self.send, primary=True))
        outer.addLayout(row)

        self.loader = Loader()
        self.loader.ready.connect(self.show_engines)
        for item in read_history():
            self.bubble(*item)

    def showEvent(self, event):
        super().showEvent(event)
        self.input.setPlaceholderText(f"Γράψε ή πάτα {self.app.cfg['hotkey'].upper()} και μίλα")
        self.input.setFocus()
        self.refresh()

    def refresh(self):
        threading.Thread(target=lambda: self.loader.ready.emit(engines(self.app.cfg, self.app.cloud)), daemon=True).start()

    def show_engines(self, rows):
        while self.side.count():
            old = self.side.takeAt(0).widget()
            if old:
                old.deleteLater()
        for item in rows:
            if len(item) == 1:
                label = QLabel(item[0])
                label.setStyleSheet(f"color:{YELLOW}; font-size:13px; padding-top:6px;")
                self.side.addWidget(label)
                continue
            name, ready, note = item
            line = QWidget()
            line.setStyleSheet("background:transparent;")
            box = QHBoxLayout(line)
            box.setContentsMargins(0, 2, 0, 2)
            dot = QLabel()
            dot.setFixedSize(9, 9)
            dot.setStyleSheet(f"background:{YELLOW if ready else '#4a4c54'}; border-radius:4px;")
            words = QLabel(name)
            words.setStyleSheet(f"color:{'#fff' if ready else '#9a9ca4'};")
            small = QLabel(note)
            small.setWordWrap(True)
            small.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            small.setStyleSheet("color:#b4b6bd; font-size:12px;")
            box.addWidget(dot); box.addWidget(words); box.addWidget(small, 1)
            self.side.addWidget(line)
        self.side.addStretch()

    def bubble(self, who, engine, text):
        mine = who == "user"
        card = QLabel(text)
        card.setTextFormat(Qt.PlainText)
        card.setWordWrap(True)
        card.setTextInteractionFlags(Qt.TextSelectableByMouse)
        card.setStyleSheet(f"background:{YELLOW if mine else '#2b2d33'}; color:{'#1E1F23' if mine else '#fff'};"
                           "border-radius:15px; padding:9px 13px;")
        card.ensurePolished()  # measure with the real font
        # short messages stay on one line, long ones wrap; 26 and 18 are the padding
        size = card.fontMetrics().boundingRect(0, 0, 400, 1_000_000, int(Qt.TextWordWrap), text)
        card.setFixedSize(min(400, size.width() + 4) + 28, size.height() + 22)
        holder = QWidget()
        box = QVBoxLayout(holder)
        box.setContentsMargins(0, 0, 6, 0)
        box.setSpacing(3)
        side = Qt.AlignRight if mine else Qt.AlignLeft
        if engine and not mine:
            label = QLabel(engine)
            label.setStyleSheet(f"color:{YELLOW}; font-size:12px; padding-left:4px;")
            box.addWidget(label, alignment=side)
        box.addWidget(card, alignment=side)
        self.talk.addWidget(holder)
        while self.talk.count() > 201:
            self.talk.takeAt(1).widget().deleteLater()

    def add(self, who, engine, text, keep):
        self.bubble(who, engine, text)
        if keep:
            try:
                write_history(who, engine, text)
            except OSError:
                pass  # a full or locked disk must not stop the conversation

    def send(self):
        text = self.input.text().strip()
        if text:
            self.input.clear()
            threading.Thread(target=self.app.respond, args=(text, True), daemon=True).start()

    def clear(self):
        if not glass.ask("Να διαγράψω όλο το ιστορικό συνομιλίας; Δεν επανέρχεται.", self):
            return
        try:
            HISTORY.unlink(missing_ok=True)
        except OSError as e:
            glass.tell(f"Δεν διαγράφηκε: {e}", self)
            return
        techmate.talk.update(at=0.0, msgs=[], own=False)
        while self.talk.count() > 1:
            self.talk.takeAt(1).widget().deleteLater()
