import os, subprocess, sys, threading, time
from PySide6.QtCore import Qt, QTimer, QObject, Signal, QPropertyAnimation, QRectF
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QPen, QAction
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QSystemTrayIcon, QMenu, QWidget, QLabel, QVBoxLayout, QHBoxLayout,
                               QLineEdit, QCheckBox, QTabWidget, QFormLayout, QSlider,
                               QFileDialog, QMessageBox, QComboBox)
from . import actions, brain, config, intents, update, voice, widgets

YELLOW, DARK = "#FDD103", "#1E1F23"
ASSETS = config.ROOT / "app" / "assets"
STYLE = f"""
QWidget {{ background:{DARK}; color:#fff; font-size:14px; }}
QLineEdit, QComboBox {{ background:#000; border:1px solid #444; border-radius:8px; padding:7px; }}
QTabWidget::pane {{ border:0; }}
QTabBar::tab {{ background:#000; border:1px solid #333; padding:10px 16px; border-radius:10px; margin:3px; }}
QTabBar::tab:hover {{ border-color:{YELLOW}; }}
QTabBar::tab:selected {{ background:{YELLOW}; color:#000; }}
QMenu {{ background:{DARK}; }} QMenu::item:selected {{ background:{YELLOW}; color:#000; }}
QCheckBox::indicator {{ width:34px; height:18px; border-radius:9px; background:#000; border:1px solid #888; }}
QCheckBox::indicator:checked {{ background:{YELLOW}; border-color:{YELLOW}; }}
QSlider::groove:horizontal {{ height:6px; background:#000; border-radius:3px; }}
QSlider::handle:horizontal {{ width:16px; margin:-6px 0; background:{YELLOW}; border-radius:8px; }}
""" + widgets.STYLE


def render(name, size=64, ring=0.0, dim=False):
    pix = QPixmap(size, size)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setOpacity(0.45 if dim else 1)
    QSvgRenderer(str(ASSETS / name)).render(p, QRectF(0, 0, size, size))
    if ring:
        p.setOpacity(1)
        p.setPen(QPen(QColor(YELLOW), size * ring))
        p.drawRoundedRect(QRectF(2, 2, size - 4, size - 4), size / 4, size / 4)
    p.end()
    return pix


class Bus(QObject):
    show = Signal(str, str)
    state = Signal(str)
    confirm = Signal(str, object)
    update = Signal(str)
    quit = Signal()


class Overlay(QWidget):
    """Centre-screen card with what was understood; fades away and never takes focus."""

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput)
        self.setStyleSheet(f"QWidget {{ background:{DARK}; border:2px solid {YELLOW}; }} QLabel {{ border:0; }}")
        box = QVBoxLayout(self)
        box.setContentsMargins(28, 18, 28, 18)
        self.title, self.body = QLabel(), QLabel()
        self.title.setStyleSheet(f"color:{YELLOW};")
        self.body.setStyleSheet("font-size:21px; font-weight:600;")
        for label in (self.title, self.body):
            label.setAlignment(Qt.AlignCenter)
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            box.addWidget(label)
        self.setFixedWidth(520)
        self.fade = QPropertyAnimation(self, b"windowOpacity")
        self.fade.setDuration(600)
        self.fade.setStartValue(1.0)
        self.fade.setEndValue(0.0)
        self.fade.finished.connect(lambda: self.windowOpacity() == 0 and self.hide())
        self.timer = QTimer(singleShot=True)
        self.timer.timeout.connect(self.fade.start)

    def display(self, title, body):
        self.fade.stop()
        self.title.setText(title)
        self.body.setText(body)
        self.setWindowOpacity(1)
        self.adjustSize()
        screen = QApplication.primaryScreen().availableGeometry()
        self.move(screen.center().x() - self.width() // 2, screen.center().y() - self.height() // 2)
        self.show()
        self.timer.start(min(12000, 2500 + 50 * len(body)))


class Assistant:
    def __init__(self, bus):
        self.bus, self.cfg = bus, config.load()
        self.ears, self.mic = voice.Ears(), voice.Mic()
        self.paused_game = self.paused_user = False
        self.push = threading.Event()
        self.alive = True

    def wake_names(self):
        return [self.cfg["wake_name"], *(self.cfg["wake_aliases"] if self.cfg["wake_name"] == "TechMate" else [])]

    def handle(self, text):
        action, arg = intents.parse(text)
        self.bus.show.emit("Κατάλαβα", f"«{text}»")
        if action in ("shutdown", "restart", "claude", "codex"):
            question = {"shutdown": "Να κλείσω τον υπολογιστή;", "restart": "Να κάνω επανεκκίνηση;"}.get(
                action, f"Να στείλω στο {action}: «{arg}»;")
            answer = {"ok": False, "done": threading.Event()}
            self.bus.confirm.emit(question, answer)
            answer["done"].wait(60)
            if not answer["ok"]:
                return "Εντάξει, το ακύρωσα"
        if action in ("shutdown", "restart"):
            actions.power(action == "restart")
            return "Σε 15 δευτερόλεπτα"
        if action in ("claude", "codex"):
            return brain.open_tool(action, self.cfg, arg)
        if action == "open":
            return actions.open_app(arg, self.cfg)
        if action == "play":
            return actions.play(arg, self.cfg)
        if action == "tabs":
            return actions.open_tabs(arg)
        if action == "search":
            return actions.search(arg)
        if action == "product":
            return actions.product(arg)
        if action == "file":
            self.bus.show.emit("Ψάχνω το αρχείο", arg)
            hits = actions.find_files(arg)
            if not hits:
                return f"Δεν βρήκα αρχείο {arg}"
            actions.reveal(hits[0])
            return f"Βρήκα {len(hits)}. Σου δείχνω το πρώτο: {os.path.basename(hits[0])}"
        if action.startswith("volume") or action == "mute":
            actions.media_key({"volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD}[action],
                              1 if action == "mute" else 5)
            return "Έγινε"
        return brain.ask(arg, self.cfg)

    def respond(self, text):
        try:
            self.bus.state.emit("think")
            reply = self.handle(text)
            self.bus.show.emit("TechMate", reply)
            voice.beep("done", self.cfg)
            voice.speak(reply, self.cfg)
            self.mic.q.queue.clear()  # do not hear our own voice
        except Exception as e:
            voice.beep("error", self.cfg)
            self.bus.show.emit("Κάτι πήγε στραβά", str(e)[:200])

    def listen_command(self):
        voice.beep("wake", self.cfg)
        self.bus.state.emit("listen")
        self.bus.show.emit("Σε ακούω", "…")
        self.mic.q.queue.clear()
        audio = self.mic.utterance(lambda: self.alive and not self.paused_game, held=self.key_held)
        if audio is not None:
            hint = "Battle.net, Steam, Chrome, Discord, Overwatch, Skroutz, Claude Code."
            text = self.ears.text(audio, self.cfg["language"], hint=hint)
            if text:
                self.respond(text)

    def key_held(self):
        try:
            import keyboard
            return keyboard.is_pressed(self.cfg["hotkey"])
        except Exception:
            return False

    def loop(self):
        while self.alive:
            try:
                wake = self.cfg["wake_enabled"] and not self.paused_user
                if self.paused_game or not (wake or self.push.is_set()):
                    self.mic.stop()
                    self.bus.state.emit("off")
                    time.sleep(0.2)
                    continue
                self.mic.start()
                if self.push.is_set():
                    self.push.clear()
                    self.listen_command()
                    continue
                self.bus.state.emit("idle")
                audio = self.mic.utterance(lambda: self.alive and not self.push.is_set() and not self.paused_game, 6)
                if audio is None or self.push.is_set():
                    continue
                heard = self.ears.text(audio, self.cfg["language"], wake=True, hint=self.cfg["wake_name"])
                command = intents.strip_wake(heard, self.wake_names())
                if command is None:
                    continue
                if command:
                    self.respond(command)
                else:
                    self.listen_command()
            except Exception as e:
                self.bus.show.emit("Πρόβλημα με το μικρόφωνο ή το μοντέλο", str(e)[:200])
                time.sleep(10)

    def watch_games(self):
        before = None
        while self.alive:
            try:
                if os.name == "nt":
                    now = actions.running()
                    if before is not None and actions.opened(before, now, self.cfg["close_apps"]):
                        self.bus.quit.emit()
                        return
                    before = now
                    playing = self.cfg["pause_in_games"] and (
                        actions.fullscreen() or any(p.lower() in now for p in self.cfg["game_processes"]))
                    if playing and not self.paused_game:
                        self.paused_game = True
                        self.ears.unload()
                        brain.unload(self.cfg)
                    elif not playing:
                        self.paused_game = False
            except Exception:
                pass
            time.sleep(3)


class Settings(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        cfg = app.cfg
        self.setWindowTitle("TechMate AI — Ρυθμίσεις")
        self.setWindowIcon(QIcon(render("big.svg")))
        self.setMinimumWidth(640)
        outer = QVBoxLayout(self)
        head = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(render("big.svg", 72))
        title = QLabel("TechMate AI")
        title.setStyleSheet(f"font-size:24px; font-weight:700; color:{YELLOW};")
        head.addWidget(logo); head.addWidget(title); head.addStretch()
        outer.addLayout(head)
        tabs = QTabWidget()
        outer.addWidget(tabs)
        symbols = []

        def page(name, symbol):
            w = QWidget()
            w.setObjectName("page")
            tabs.addTab(w, widgets.icon(symbol), name)
            symbols.append(symbol)
            return QFormLayout(w)

        def check(form, label, key):
            box = QCheckBox()
            box.setChecked(cfg[key])
            form.addRow(label, box)
            return box

        f = page("Εφαρμογή", "gear")
        self.name = QLineEdit(cfg["wake_name"]); f.addRow("Όνομα αφύπνισης", self.name)
        self.wake = check(f, "Ξυπνάει με το όνομα", "wake_enabled")
        self.lang = QComboBox(); self.lang.addItem("Ελληνικά", "el"); self.lang.addItem("English", "en")
        self.lang.setCurrentIndex(self.lang.findData(cfg["language"])); f.addRow("Γλώσσα", self.lang)
        self.hotkey = QLineEdit(cfg["hotkey"]); f.addRow("Πλήκτρο", self.hotkey)
        self.speak = check(f, "Απαντάει με φωνή", "speak")
        self.autostart = check(f, "Ξεκινάει με τα Windows", "autostart")
        f.addRow("Έκδοση", QLabel(update.current()))

        f = page("Παιχνίδια", "game")
        self.games = check(f, "Πάγωμα στα παιχνίδια", "pause_in_games")
        self.processes = QLineEdit(", ".join(cfg["game_processes"])); f.addRow("Παιχνίδια (.exe)", self.processes)

        self.close_apps = QLineEdit(", ".join(cfg["close_apps"]))
        self.close_apps.setPlaceholderText("π.χ. cs2.exe, premiere.exe")
        f.addRow("Κλείνει τον βοηθό", self.close_apps)
        f.addRow("", widgets.Button("Πρόσθεσε εφαρμογή", "folder", self.add_close_app))

        f = page("Συνδέσεις", "link")
        self.keys = {}
        for key, label in (("gemini", "Κλειδί Gemini"), ("groq", "Κλειδί Groq")):
            edit = QLineEdit(); edit.setEchoMode(QLineEdit.Password)
            edit.setPlaceholderText("αποθηκευμένο" if safe_secret(key) else "επικόλλησε εδώ")
            self.keys[key] = edit; f.addRow(label, edit)
        for label, tool, n in (("Claude Code 1", "claude", 1), ("Claude Code 2", "claude", 2), ("ChatGPT (Codex)", "codex", 1)):
            f.addRow(label, widgets.Button("Σύνδεση", "link", lambda t=tool, n=n: self.notice(
                brain.open_tool(t, app.cfg, login=True, number=n))))
        self.account = QComboBox(); self.account.addItems(["Claude Code 1", "Claude Code 2"])
        self.account.setCurrentIndex(cfg["active_claude"] - 1); f.addRow("Χρησιμοποιώ", self.account)
        self.project = QLineEdit(cfg["project_dir"]); f.addRow("Φάκελος έργου", self.project)
        f.addRow("", widgets.Button("Διάλεξε φάκελο", "folder", lambda: self.project.setText(
            QFileDialog.getExistingDirectory(self) or self.project.text())))
        self.model = QLineEdit(cfg["ollama_model"]); f.addRow("Τοπικό μοντέλο", self.model)

        f = page("Εμφάνιση", "paint")
        self.background = cfg["background"]
        f.addRow("Φόντο", widgets.Button("Δική μου εικόνα", "paint", self.pick_background))
        f.addRow("", widgets.Button("Χωρίς εικόνα", "clear", lambda: self.set_background("")))
        self.sounds = check(f, "Ήχοι", "sounds")
        self.volume = QSlider(Qt.Horizontal); self.volume.setValue(int(cfg["volume"] * 100)); f.addRow("Ένταση ήχων", self.volume)

        def paint_tabs(current):
            for i, symbol in enumerate(symbols):
                tabs.setTabIcon(i, widgets.icon(symbol, "#000" if i == current else YELLOW))

        tabs.currentChanged.connect(paint_tabs)
        paint_tabs(0)
        save = widgets.Button("Αποθήκευση", "save", self.save, primary=True)
        outer.addWidget(save, alignment=Qt.AlignRight)
        self.set_background(self.background)

    def notice(self, text):
        QMessageBox.information(self, "TechMate AI", text)

    def add_close_app(self):
        path, _ = QFileDialog.getOpenFileName(self, "Εφαρμογή", "C:/", "Εφαρμογές (*.exe)")
        if path:
            names = [p.strip() for p in self.close_apps.text().split(",") if p.strip()]
            self.close_apps.setText(", ".join(names + [os.path.basename(path)]))

    def pick_background(self):
        path, _ = QFileDialog.getOpenFileName(self, "Φόντο", "", "Εικόνες (*.png *.jpg *.jpeg)")
        if path:
            self.set_background(path)

    def set_background(self, path):
        self.background = path
        self.setAttribute(Qt.WA_StyledBackground)
        self.setObjectName("settings")
        url = path.replace("\\", "/").replace('"', "")
        self.setStyleSheet(f'#settings {{ border-image:url("{url}"); }} QLabel, QCheckBox, #page {{ background:transparent; }}'
                           if url else "")

    def save(self):
        cfg = self.app.cfg
        cfg.update(wake_name=self.name.text().strip() or "TechMate", wake_enabled=self.wake.isChecked(),
                   language=self.lang.currentData(), hotkey=self.hotkey.text().strip().lower() or "f9",
                   speak=self.speak.isChecked(), sounds=self.sounds.isChecked(), volume=self.volume.value() / 100,
                   active_claude=self.account.currentIndex() + 1, project_dir=self.project.text(),
                   ollama_model=self.model.text().strip(), pause_in_games=self.games.isChecked(),
                   game_processes=[p.strip() for p in self.processes.text().split(",") if p.strip()],
                   background=self.background, autostart=self.autostart.isChecked(),
                   close_apps=[p.strip() for p in self.close_apps.text().split(",") if p.strip()])
        if os.name == "nt":
            actions.set_autostart(cfg["autostart"])
        config.save(cfg)
        widgets.CLICK_SOUND.update(on=cfg["sounds"], volume=cfg["volume"])
        for name, edit in self.keys.items():
            if edit.text().strip():
                config.secret(name, edit.text().strip())
                edit.clear(); edit.setPlaceholderText("αποθηκευμένο")
        bind_hotkey(self.app)
        self.notice("Αποθηκεύτηκαν")


def safe_secret(name):
    try:
        return config.secret(name)
    except Exception:
        return ""


def bind_hotkey(app):
    try:
        import keyboard
        keyboard.unhook_all()
        keyboard.add_hotkey(app.cfg["hotkey"], app.push.set)
    except Exception as e:
        app.bus.show.emit("Το πλήκτρο δεν ενεργοποιήθηκε", str(e)[:150])


def main():
    qt = QApplication(sys.argv)
    qt.setQuitOnLastWindowClosed(False)
    qt.setStyleSheet(STYLE)
    lock = None
    if os.name == "nt":
        import ctypes
        lock = ctypes.windll.kernel32.CreateMutexW(None, False, "TechMateAssistant")
        if ctypes.windll.kernel32.GetLastError() == 183:
            return
    bus = Bus()
    app = Assistant(bus)
    overlay = Overlay()
    settings = Settings(app)
    widgets.CLICK_SOUND.update(on=app.cfg["sounds"], volume=app.cfg["volume"])
    tray = QSystemTrayIcon(QIcon(render("tray.svg")))
    state, tick = ["idle"], [0]

    def animate():
        tick[0] += 1
        on = tick[0] % 2
        ring = 0.09 if state[0] in ("listen", "think") and on else 0.0
        tray.setIcon(QIcon(render("tray.svg", ring=ring, dim=state[0] == "off")))

    blink = QTimer(); blink.timeout.connect(animate); blink.start(450)

    def confirm(question, answer):
        box = QMessageBox(QMessageBox.Question, "TechMate AI", question, QMessageBox.Yes | QMessageBox.No)
        box.setTextFormat(Qt.PlainText)
        box.setDefaultButton(QMessageBox.No)
        box.setWindowFlag(Qt.WindowStaysOnTopHint)
        answer["ok"] = box.exec() == QMessageBox.Yes
        answer["done"].set()

    def restart():
        app.alive = False
        brain.unload(app.cfg)
        tray.hide()
        if lock:
            ctypes.windll.kernel32.CloseHandle(lock)
        subprocess.Popen([sys.executable, str(config.ROOT / "start.pyw")], cwd=config.ROOT)
        qt.quit()

    def offer_update(v):
        if QMessageBox.question(None, "TechMate AI", f"Υπάρχει νέα έκδοση {v}. Να την εγκαταστήσω;") != QMessageBox.Yes:
            return
        try:
            update.install()
            restart()
        except Exception as e:
            QMessageBox.warning(None, "TechMate AI", f"Η ενημέρωση απέτυχε: {e}")

    bus.show.connect(overlay.display)
    bus.state.connect(lambda s: state.__setitem__(0, s))
    bus.confirm.connect(confirm)
    bus.update.connect(offer_update)
    bus.quit.connect(lambda: close())

    menu = QMenu()

    def item(text, symbol, slot):
        a = QAction(widgets.icon(symbol), text, menu)
        a.triggered.connect(lambda _=False: (widgets.click_sound(), slot()))
        menu.addAction(a)
        return a

    def show_settings():
        settings.show(); settings.raise_(); settings.activateWindow()

    def toggle_pause():
        app.paused_user = not app.paused_user
        pause.setText("Συνέχιση μικροφώνου" if app.paused_user else "Παύση μικροφώνου")

    def close():
        app.alive = False
        brain.unload(app.cfg)
        tray.hide()
        qt.quit()

    item("Μίλα τώρα", "mic", app.push.set)
    item("Ρυθμίσεις", "gear", show_settings)
    pause = item("Παύση μικροφώνου", "pause", toggle_pause)
    item("Έλεγχος ενημέρωσης", "update", lambda: (lambda v: offer_update(v) if v else
                                       bus.show.emit("TechMate AI", "Έχεις την τελευταία έκδοση"))(update.available()))
    item("Κλείσιμο", "power", close)
    tray.setContextMenu(menu)
    tray.setToolTip("TechMate AI")
    tray.activated.connect(lambda reason: reason == QSystemTrayIcon.Trigger and app.push.set())
    tray.show()
    bind_hotkey(app)
    threading.Thread(target=app.loop, daemon=True).start()
    threading.Thread(target=app.watch_games, daemon=True).start()
    threading.Thread(target=lambda: (lambda v: v and bus.update.emit(v))(update.available()), daemon=True).start()
    code = qt.exec()
    os._exit(code)  # ends the process for sure, so the graphics card is released


if __name__ == "__main__":
    main()
