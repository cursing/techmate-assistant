import os, re, shutil, subprocess, sys, threading, time, webbrowser
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QObject, Signal, QRectF
from PySide6.QtGui import QIcon, QPixmap, QPainter, QColor, QPen, QAction
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (QApplication, QSystemTrayIcon, QMenu, QWidget, QLabel, QVBoxLayout, QHBoxLayout,
                               QLineEdit, QCheckBox, QTabWidget, QFormLayout, QSlider,
                               QFileDialog, QComboBox, QScrollArea, QFrame)
from . import actions, brain, chat, coder, config, github, glass, intents, machine, techmate, update, voice, widgets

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
QScrollBar:vertical {{ background:transparent; width:9px; }}
QScrollBar::handle:vertical {{ background:#4a4c54; border-radius:4px; min-height:30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height:0; }}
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


TOOLS = {"opencode": "OpenCode", "agy": "Antigravity", "claude": "Claude Code", "codex": "Codex"}


class Bus(QObject):
    show = Signal(str, str)
    chat = Signal(str, str, str, bool)
    sticky = Signal(str, str)
    goodbye = Signal(str)
    state = Signal(str)
    confirm = Signal(str, object)
    update = Signal(str)
    updated = Signal()
    manual = Signal(str)


class Assistant:
    def __init__(self, bus):
        self.bus, self.cfg = bus, config.load()
        if not config.FILE.exists() and self.cloud:
            self.cfg["wake_enabled"] = False  # laptops: key or button, to save battery
        self.ears, self.mic = voice.Ears(), voice.Mic()
        self.paused_game = self.paused_user = False
        self.push = threading.Event()
        self.alive = True
        self.busy = threading.RLock()  # one question at a time, spoken or written
        self.typed = self.listening = False
        self.engine = "TechMate AI"
        self.own_data = False  # the last answer has customer data: only the Windows voice reads it

    @property
    def cloud(self):
        return machine.cloud_only(self.cfg)

    def wake_names(self):
        return [self.cfg["wake_name"], *(self.cfg["wake_aliases"] if self.cfg["wake_name"] == "TechMate" else [])]

    def ask_user(self, question):
        answer = {"ok": False, "done": threading.Event()}
        self.bus.confirm.emit(question, answer)
        answer["done"].wait(60)
        return answer["ok"]

    def use_project(self, folder):
        self.cfg["project_dir"] = str(folder)
        config.save(self.cfg)

    def builder(self):
        order = [self.cfg["builder"], "opencode", "agy", "claude", "codex"]
        return next((t for t in order if coder.find(t)), "opencode")

    def card(self, title, body):
        if not self.typed:  # a written question is answered in the window
            self.bus.show.emit(title, body)

    def run_coder(self, tool, prompt, folder=None):
        """Asks first and says where the code goes."""
        local = tool == "opencode" and coder.runs_locally(self.cfg, self.cloud)
        text = f"Να στείλω στο {TOOLS[tool]}: «{prompt}»;"
        if local:
            text += "\n\nΤοπικό μοντέλο: ο κώδικας μένει στον υπολογιστή."
        elif tool in ("opencode", "agy"):
            text += "\n\nΔωρεάν cloud: ο κώδικας στέλνεται σε εξωτερική εταιρεία, που μπορεί να τον κρατήσει."
            if not folder and "techmate" in os.path.basename(self.cfg["project_dir"]).lower():
                text += " Το project είναι του TechMate: για στοιχεία πελατών προτίμησε το Claude Code."
        if not self.ask_user(text):
            return "Εντάξει, το ακύρωσα"
        if folder:
            folder.mkdir()
            self.use_project(folder)
        if tool == "opencode":
            if local:
                self.ears.unload()  # room for the coding model on the card
            return coder.open_window(self.cfg, prompt, local, folder)
        return brain.open_tool(tool, self.cfg, prompt, cwd=folder)

    def github(self, action, arg):
        if action == "gh_clone":
            folder = github.clone(arg, self.cfg)
            self.use_project(folder)
            return f"Το {folder.name} είναι στον υπολογιστή και είναι το τρέχον project"
        if action == "gh_new":
            if not self.ask_user(f"Να φτιάξω νέο ιδιωτικό repo «{github.slug(arg)}»;"):
                return "Εντάξει, το ακύρωσα"
            folder = github.create(arg, self.cfg)
            self.use_project(folder)
            return f"Έφτιαξα το {folder.name}"
        folder = github.local(arg, self.cfg)
        if action == "gh_changes":
            return github.changes(folder)
        question, files = github.push_question(folder)
        if not self.ask_user(question):
            return "Εντάξει, δεν ανέβασα τίποτα"
        return github.push(folder, files)

    def handle(self, text):
        action, arg = intents.parse(text)
        self.card("Κατάλαβα", f"«{text}»")
        if action.startswith("gh_"):
            try:
                return self.github(action, arg)
            except (github.Problem, subprocess.TimeoutExpired) as e:
                return str(e)[:200]
        if action == "make":
            folder = github.projects_dir(self.cfg) / f"{github.slug(arg)[:30] or 'neo'}-{int(time.time())}"
            return self.run_coder(self.builder(), "Φτιάξε " + arg, folder)
        if action in TOOLS:
            return self.run_coder(action, arg)
        if action in ("shutdown", "restart"):
            if not self.ask_user({"shutdown": "Να κλείσω τον υπολογιστή;", "restart": "Να κάνω επανεκκίνηση;"}[action]):
                return "Εντάξει, το ακύρωσα"
            actions.power(action == "restart")
            return "Σε 15 δευτερόλεπτα"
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
            self.card("Ψάχνω το αρχείο", arg)
            hits = actions.find_files(arg)
            if not hits:
                return f"Δεν βρήκα αρχείο {arg}"
            actions.reveal(hits[0])
            return f"Βρήκα {len(hits)}. Σου δείχνω το πρώτο: {os.path.basename(hits[0])}"
        if action.startswith("volume") or action == "mute":
            actions.media_key({"volume_up": 0xAF, "volume_down": 0xAE, "mute": 0xAD}[action],
                              1 if action == "mute" else 5)
            return "Έγινε"
        if techmate.linked() and not techmate.secret_words(arg):
            return self.techmate(arg)
        cloud = self.cloud
        if cloud and brain.private(arg) and not self.ask_user(
                f"Η ερώτηση μοιάζει να έχει προσωπικά στοιχεία. Να τη στείλω στο cloud για απάντηση;\n\n«{arg}»"):
            return "Εντάξει, δεν τη στέλνω"
        reply, self.engine = brain.ask(arg, self.cfg, cloud)
        return reply

    def techmate(self, question):
        try:
            answer = techmate.ask(question)
            self.own_data = answer["own"]
            offer = answer["offer"]
            if not offer:
                return answer["text"]
            if not self.ask_user(f"Να το αποθηκεύσω;\n\n{offer['say']}"):
                techmate.cancel()
                return "Εντάξει, δεν το αποθήκευσα"
            return techmate.save(offer)
        except techmate.Problem as e:
            return str(e)

    def respond(self, text, typed=False):
        with self.busy:
            self.typed, self.own_data, self.engine = typed, False, "TechMate AI"
            keep = not techmate.secret_words(text)  # passwords and bank details are not written to the history
            self.bus.chat.emit("user", "", text, keep)
            try:
                self.bus.state.emit("think")
                reply = self.handle(text)
                self.bus.chat.emit("ai", self.engine, reply, keep and not techmate.secret_words(reply))
                self.card(self.engine, reply)
                if not typed:
                    voice.beep("done", self.cfg)
                    # the online voice would send a private answer to Microsoft
                    voice.speak(reply, self.cfg, offline=self.own_data or (
                        not self.cloud and brain.private(text + " " + reply)))
                    self.mic.q.queue.clear()  # do not hear our own voice
            except Exception as e:
                voice.beep("error", self.cfg)
                self.bus.chat.emit("ai", "Κάτι πήγε στραβά", str(e)[:200], False)
                self.card("Κάτι πήγε στραβά", str(e)[:200])
            finally:
                self.typed = False
                self.bus.state.emit("idle")

    def listen_command(self):
        voice.beep("wake", self.cfg)
        self.bus.state.emit("listen")
        self.mic.q.queue.clear()
        audio = self.mic.utterance(lambda: self.alive and not self.paused_game, held=self.key_held)
        if audio is not None:
            hint = "Battle.net, Steam, Chrome, Discord, Overwatch, Skroutz, Claude Code."
            text = self.hear(audio, hint)
            if text:
                self.respond(text)

    def hear(self, audio, hint):
        if not self.cloud:
            return self.ears.text(audio, self.cfg["language"], hint=hint)
        try:
            return voice.cloud_text(audio, self.cfg["language"], hint)
        except (voice.requests.RequestException, ValueError) as e:
            self.bus.show.emit("TechMate AI", voice.cloud_problem(e))
            return self.ears.text(audio, self.cfg["language"], wake=True, hint=hint)

    def cloud_startup(self):
        if not safe_secret("groq"):
            self.bus.show.emit("TechMate AI", "Δουλεύω με cloud. Βάλε κλειδί Groq στις Ρυθμίσεις, στις Συνδέσεις.")
        else:
            try:
                voice.requests.head("https://api.groq.com", timeout=4)
                key = self.cfg["hotkey"].upper()
                self.bus.show.emit("TechMate AI", f"Έτοιμος με cloud. Πάτα {key} για να μιλήσεις.")
            except voice.requests.RequestException as e:
                self.bus.show.emit("TechMate AI", voice.cloud_problem(e))
        voice.beep("done", self.cfg)

        def download():
            try:
                self.ears.download_small()
            except Exception:
                pass  # tried again at the next start
        threading.Thread(target=download, daemon=True).start()

    def key_held(self):
        try:
            import keyboard
            return keyboard.is_pressed(self.cfg["hotkey"])
        except Exception:
            return False

    def game_running(self):
        if os.name != "nt" or not self.cfg["pause_in_games"]:
            return False
        now = actions.running()
        return actions.fullscreen() or any(p.lower() in now for p in self.cfg["game_processes"])

    def startup(self):
        try:
            if self.game_running():
                self.bus.show.emit("TechMate AI", "Ενεργοποιήθηκε. Περιμένει να κλείσει το παιχνίδι.")
                return
            if self.cloud:
                self.cloud_startup()
                return
            self.bus.sticky.emit("TechMate AI", f"Το σύστημα φορτώνει… Το {self.cfg['hotkey'].upper()} δουλεύει ήδη.")
            wake = threading.Thread(target=self.preload_wake, daemon=True)
            wake.start()
            self.ears.preload(False)
            config.mark("main voice model")
            wake.join()
            if self.alive and not self.listening and self.busy.acquire(blocking=False):  # never cover an answer
                self.busy.release()
                voice.beep("done", self.cfg)
                self.bus.show.emit("TechMate AI", "Το σύστημα ενεργοποιήθηκε. Είμαι έτοιμος.")
        except Exception as e:
            self.bus.show.emit("Δεν φόρτωσε το μοντέλο φωνής", str(e)[:200])

    def preload_wake(self):
        if self.cfg["wake_enabled"]:
            try:
                self.ears.preload(True)
                config.mark("wake model")
            except Exception:
                pass  # tried again, with a message, when the microphone hears something

    def loop(self):
        threading.Thread(target=self.startup, daemon=True).start()  # the key works while the models load
        while self.alive:
            try:
                wake = self.cfg["wake_enabled"] and not self.paused_user
                if self.paused_game or not (wake or self.push.is_set()):
                    self.mic.stop()
                    self.bus.state.emit("off" if self.paused_game or self.paused_user else "idle")
                    time.sleep(0.2)
                    continue
                self.mic.start()
                if self.push.is_set():
                    self.push.clear()
                    self.listening = True
                    try:
                        self.listen_command()
                    finally:
                        self.listening = False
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
                        started = actions.opened(before, now, self.cfg["close_apps"])
                        self.bus.goodbye.emit(", ".join(sorted(started)))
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
        self.setMinimumWidth(680)
        self.resize(700, 660)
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
            area = QScrollArea(widgetResizable=True, objectName="page")
            area.setFrameShape(QFrame.NoFrame)
            area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            area.setWidget(w)
            tabs.addTab(area, widgets.icon(symbol), name)
            symbols.append(symbol)
            return QFormLayout(w)

        def check(form, label, key):
            box = QCheckBox()
            box.setChecked(cfg[key])
            form.addRow(label, box)
            return box

        f = page("Εφαρμογή", "gear")
        self.mode = QComboBox()
        for label, key in (("Αυτόματα", "auto"), ("Μόνο cloud", "cloud"), ("Τοπικά και cloud", "local")):
            self.mode.addItem(label, key)
        self.mode.setCurrentIndex(self.mode.findData(cfg["mode"])); f.addRow("Λειτουργία", self.mode)
        info = QLabel(machine.describe(cfg["mode"]))
        info.setStyleSheet(f"color:{YELLOW}; background:transparent;")
        self.mode.currentIndexChanged.connect(lambda _: info.setText(machine.describe(self.mode.currentData())))
        f.addRow("", info)
        self.name = QLineEdit(cfg["wake_name"]); f.addRow("Όνομα αφύπνισης", self.name)
        self.wake = check(f, "Ξυπνάει με το όνομα", "wake_enabled")
        self.lang = QComboBox(); self.lang.addItem("Ελληνικά", "el"); self.lang.addItem("English", "en")
        self.lang.setCurrentIndex(self.lang.findData(cfg["language"])); f.addRow("Γλώσσα", self.lang)
        self.hotkey = QLineEdit(cfg["hotkey"]); f.addRow("Πλήκτρο", self.hotkey)
        self.speak = check(f, "Απαντάει με φωνή", "speak")
        self.autostart = check(f, "Ξεκινάει με τα Windows", "autostart")
        self.updates = QComboBox()
        for label, key in (("Αυτόματα", "auto"), ("Να με ρωτάει", "ask"), ("Ποτέ", "off")):
            self.updates.addItem(label, key)
        self.updates.setCurrentIndex(self.updates.findData(cfg["updates"])); f.addRow("Ενημερώσεις", self.updates)
        f.addRow("Έκδοση", QLabel(update.current()))
        f.addRow("", widgets.Button("Έλεγχος τώρα", "update", lambda: self.check_update()))

        f = page("Παιχνίδια", "game")
        self.games = check(f, "Πάγωμα στα παιχνίδια", "pause_in_games")
        self.processes = QLineEdit(", ".join(cfg["game_processes"])); f.addRow("Παιχνίδια (.exe)", self.processes)

        self.close_apps = QLineEdit(", ".join(cfg["close_apps"]))
        self.close_apps.setPlaceholderText("π.χ. cs2.exe, premiere.exe")
        f.addRow("Κλείνει τον βοηθό", self.close_apps)
        f.addRow("", widgets.Button("Πρόσθεσε εφαρμογή", "folder", self.add_close_app))

        f = page("Συνδέσεις", "link")
        self.pair_code = QLineEdit(); self.pair_code.setMaxLength(12)
        self.pair_button = widgets.Button("Σύνδεση", "link", self.pair)
        row = QHBoxLayout(); row.addWidget(self.pair_code); row.addWidget(self.pair_button)
        f.addRow("TechMate", row)
        self.pair_info = QLabel(); self.pair_info.setWordWrap(True)
        self.pair_info.setStyleSheet(f"color:{YELLOW}; background:transparent;")
        f.addRow("", self.pair_info)
        self.show_pair()
        self.keys = {}
        for key, label in (("gemini", "Κλειδί Gemini"), ("groq", "Κλειδί Groq"),
                           ("openrouter", "Κλειδί OpenRouter")):
            edit = QLineEdit(); edit.setEchoMode(QLineEdit.Password)
            edit.setPlaceholderText("αποθηκευμένο" if safe_secret(key) else "επικόλλησε εδώ")
            self.keys[key] = edit; f.addRow(label, edit)
        for label, tool, n in (("Claude Code 1", "claude", 1), ("Claude Code 2", "claude", 2), ("ChatGPT (Codex)", "codex", 1)):
            row = QHBoxLayout()
            if n == 1:
                row.addWidget(widgets.Button("Εγκατάσταση", "update", lambda t=tool: self.install_tool(t)))
            row.addWidget(widgets.Button("Σύνδεση", "link", lambda t=tool, n=n: self.notice(
                brain.open_tool(t, app.cfg, login=True, number=n))))
            f.addRow(label, row)
        self.account = QComboBox(); self.account.addItems(["Claude Code 1", "Claude Code 2"])
        self.account.setCurrentIndex(cfg["active_claude"] - 1); f.addRow("Χρησιμοποιώ", self.account)
        self.project = QLineEdit(cfg["project_dir"]); f.addRow("Φάκελος έργου", self.project)
        f.addRow("", widgets.Button("Διάλεξε φάκελο", "folder", lambda: self.project.setText(
            QFileDialog.getExistingDirectory(self) or self.project.text())))
        self.model = QLineEdit(cfg["ollama_model"]); f.addRow("Μοντέλο απαντήσεων", self.model)
        self.coder_model = QLineEdit(cfg["coder_model"]); f.addRow("Μοντέλο κώδικα", self.coder_model)
        row = QHBoxLayout()
        row.addWidget(widgets.Button("Εγκατάσταση Ollama", "update", self.install_ollama))
        row.addWidget(widgets.Button("Κατέβασμα μοντέλων", "folder", self.pull_models))
        f.addRow("Τοπικό AI", row)
        row = QHBoxLayout()
        row.addWidget(widgets.Button("Εγκατάσταση", "update", self.install_opencode))
        row.addWidget(widgets.Button("Άνοιγμα", "link", self.start_opencode))
        f.addRow("OpenCode (δωρεάν)", row)
        row = QHBoxLayout()
        row.addWidget(widgets.Button("Σύνδεση", "link", lambda: self.notice(brain.open_tool("agy", app.cfg, login=True))))
        row.addWidget(widgets.Button("Οδηγίες εγκατάστασης", "folder",
                                     lambda: webbrowser.open("https://antigravity.google/docs/cli")))
        f.addRow("Antigravity (δωρεάν)", row)
        row = QHBoxLayout()
        row.addWidget(widgets.Button("Εγκατάσταση", "update", self.install_github))
        row.addWidget(widgets.Button("Σύνδεση", "link", self.login_github))
        f.addRow("GitHub", row)
        self.builder = QComboBox()
        for label, key in (("Αυτόματα", "auto"), ("OpenCode", "opencode"), ("Antigravity", "agy"), ("Claude Code", "claude"), ("ChatGPT (Codex)", "codex")):
            self.builder.addItem(label, key)
        self.builder.setCurrentIndex(self.builder.findData(cfg["builder"])); f.addRow("Φτιάχνει με", self.builder)
        self.projects = QLineEdit(cfg["projects_dir"])
        self.projects.setPlaceholderText(str(Path.home() / "Documents" / "TechMate Projects"))
        f.addRow("Τα projects μου", self.projects)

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

    def show_pair(self):
        on = techmate.linked()
        self.pair_code.setPlaceholderText("συνδεδεμένο" if on else "κωδικός, π.χ. ABCD-2345")
        self.pair_info.setText("Συνδεδεμένο. Βλέπει ραντεβού, πελάτες, κατάλογο και σημειώσεις." if on else
                               "Κωδικό βγάζεις στο TechMate: Ρυθμίσεις, Ειδοποιήσεις και βοηθός, Βοηθός στον υπολογιστή.")

    def pair(self):
        if not self.pair_code.text().strip():
            self.notice("Γράψε πρώτα τον κωδικό")
            return
        try:
            techmate.pair(self.pair_code.text())
            self.pair_code.clear()
            self.notice("Συνδέθηκε με το TechMate")
        except Exception as e:
            self.notice(str(e)[:200])
        self.show_pair()

    def notice(self, text):
        glass.tell(text, self)

    def check_update(self):
        v = update.available()
        if v:
            self.app.bus.manual.emit(v)
        else:
            self.notice("Έχεις την τελευταία έκδοση")

    def console(self, command):
        if os.name == "nt":
            subprocess.Popen(f'cmd /k "{command}"', creationflags=subprocess.CREATE_NEW_CONSOLE)

    def install_tool(self, tool):
        if coder.find(tool):
            self.notice("Είναι ήδη εγκατεστημένο. Πάτα «Σύνδεση».")
        elif tool == "claude":
            if glass.ask("Να εγκαταστήσω το Claude Code με το winget;", self):
                self.console("winget install -e --id Anthropic.ClaudeCode")
        elif glass.ask("Να εγκαταστήσω το Node.js με το winget και μετά το Codex;", self):
            self.console('winget install -e --id OpenJS.NodeJS.LTS & set "PATH=%PATH%;%ProgramFiles%\\nodejs" '
                         '&& npm install -g @openai/codex && echo Etoimo')

    def install_opencode(self):
        if glass.ask("Να εγκαταστήσω το Node.js με το winget και μετά το OpenCode;", self):
            self.console('winget install -e --id OpenJS.NodeJS.LTS & set "PATH=%PATH%;%ProgramFiles%\\nodejs" '
                         '&& npm install -g @opencode/cli@2 && echo Etoimo')

    def start_opencode(self):
        local = coder.runs_locally(self.app.cfg, self.app.cloud)
        if not local and not glass.ask("Θα ανοίξει με δωρεάν cloud: ο κώδικας του φακέλου έργου στέλνεται σε εξωτερική "
                                       "εταιρεία, που μπορεί να τον κρατήσει. Να ανοίξει;", self):
            return
        try:
            self.notice(coder.open_window(self.app.cfg, local=local))
        except Exception as e:
            self.notice(str(e)[:200])

    def install_ollama(self):
        if machine.cloud_only(self.app.cfg):
            self.notice("Αυτός ο υπολογιστής δουλεύει μόνο με cloud, δεν χρειάζεται")
        elif glass.ask("Να εγκαταστήσω το Ollama με το winget;", self):
            self.console("winget install -e --id Ollama.Ollama")

    def pull_models(self):
        exe, names = coder.find("ollama"), [self.model.text().strip(), self.coder_model.text().strip()]
        if not exe:
            self.notice("Πρώτα πάτα «Εγκατάσταση Ollama»")
        elif not all(re.fullmatch(r"[\w.:/-]+", n) for n in names):
            self.notice("Το όνομα μοντέλου δεν είναι σωστό")
        elif glass.ask(f"Να κατεβάσω τα {names[0]} και {names[1]}; Είναι περίπου 15 GB.", self):
            self.console(f'"{exe}" pull {names[0]} && "{exe}" pull {names[1]}')

    def install_github(self):
        if glass.ask("Να εγκαταστήσω το Git και το GitHub CLI με το winget;", self):
            self.console("winget install -e --id Git.Git && winget install -e --id GitHub.cli "
                         "&& echo Kleise kai anoixe xana to TechMate AI")

    def login_github(self):
        if shutil.which("gh"):
            self.console("gh auth login --web --git-protocol https && gh auth setup-git")
        else:
            self.notice("Πρώτα πάτα «Εγκατάσταση» και άνοιξε ξανά τον βοηθό")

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
        self.setStyleSheet(f'#settings {{ border-image:url("{url}"); }} QLabel, QCheckBox, #page, #page > QWidget {{ background:transparent; }}'
                           if url else "")

    def save(self):
        cfg = self.app.cfg
        was_cloud = self.app.cloud
        cfg.update(mode=self.mode.currentData(), wake_name=self.name.text().strip() or "TechMate", wake_enabled=self.wake.isChecked(),
                   language=self.lang.currentData(), hotkey=self.hotkey.text().strip().lower() or "f9",
                   speak=self.speak.isChecked(), sounds=self.sounds.isChecked(), volume=self.volume.value() / 100,
                   updates=self.updates.currentData(), builder=self.builder.currentData(),
                   projects_dir=self.projects.text().strip(), active_claude=self.account.currentIndex() + 1, project_dir=self.project.text(),
                   ollama_model=self.model.text().strip(), coder_model=self.coder_model.text().strip(), pause_in_games=self.games.isChecked(),
                   game_processes=[p.strip() for p in self.processes.text().split(",") if p.strip()],
                   background=self.background, autostart=self.autostart.isChecked(),
                   close_apps=[p.strip() for p in self.close_apps.text().split(",") if p.strip()])
        if os.name == "nt":
            actions.set_autostart(cfg["autostart"])
        config.save(cfg)
        if self.app.cloud and not was_cloud:  # free the graphics card without blocking the window
            threading.Thread(target=lambda: (self.app.ears.unload(), brain.unload(cfg)), daemon=True).start()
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
    config.mark("start")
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
    overlay = glass.Overlay(render("big.svg", 144), lambda: app.mic.level)
    pages = []  # the settings window is built when it is first opened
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
        answer["ok"] = glass.ask(question, seconds=58)  # the assistant stops waiting at 60
        answer["done"].set()

    def restart():
        app.alive = False
        brain.unload(app.cfg)
        tray.hide()
        if lock:
            ctypes.windll.kernel32.CloseHandle(lock)
        subprocess.Popen([sys.executable, str(config.ROOT / "start.pyw")], cwd=config.ROOT)
        qt.quit()

    updating = threading.Event()

    def install_update():
        try:
            update.install()
            bus.updated.emit()
        except Exception as e:
            updating.clear()
            bus.show.emit("Η ενημέρωση απέτυχε", str(e)[:200])

    def offer_update(v, manual=False):
        mode = app.cfg["updates"]
        if updating.is_set() or (mode == "off" and not manual):
            return
        if mode != "auto":
            if not glass.ask(f"Υπάρχει νέα έκδοση {v}. Να την εγκαταστήσω;"):
                return
        updating.set()
        bus.show.emit("TechMate AI", f"Εγκαθιστώ την έκδοση {v}. Θα ξανανοίξω μόνος μου.")
        threading.Thread(target=install_update, daemon=True).start()

    def check_updates():
        time.sleep(30)  # leave the network and the disk to the start
        while app.alive:
            if app.cfg["updates"] != "off" and not app.paused_game:
                v = update.available()
                if v:
                    bus.update.emit(v)
            time.sleep(6 * 3600)

    def show_settings():
        if not pages:
            pages.append(Settings(app))
        settings = pages[0]
        settings.show(); settings.raise_(); settings.activateWindow()

    window = chat.Window(app, QIcon(render("big.svg")), render("big.svg", 52), show_settings)

    def show_window():
        window.show(); window.raise_(); window.activateWindow()

    bus.chat.connect(window.add)
    bus.show.connect(lambda title, body: app.alive and overlay.display(title, body))
    bus.state.connect(lambda s: state.__setitem__(0, s))
    bus.state.connect(lambda s: app.alive and overlay.state(s))
    bus.confirm.connect(confirm)
    bus.update.connect(offer_update)
    bus.updated.connect(restart)
    bus.manual.connect(lambda v: offer_update(v, manual=True))
    bus.sticky.connect(lambda title, body: overlay.display(title, body, hold=True))
    bus.goodbye.connect(lambda name: goodbye(name))

    menu = QMenu()

    def item(text, symbol, slot):
        a = QAction(widgets.icon(symbol), text, menu)
        a.triggered.connect(lambda _=False: (widgets.click_sound(), slot()))
        menu.addAction(a)
        return a

    def toggle_pause():
        app.paused_user = not app.paused_user
        pause.setText("Συνέχιση μικροφώνου" if app.paused_user else "Παύση μικροφώνου")

    def close():
        app.alive = False
        brain.unload(app.cfg)
        tray.hide()
        qt.quit()

    def goodbye(name):
        app.alive = False  # microphone and replies stop at once
        overlay.display("Το σύστημα απενεργοποιήθηκε", f"Άνοιξε το {name}. Το TechMate AI τερματίζεται.", hold=True)
        voice.beep("done", app.cfg)
        QTimer.singleShot(5000, close)

    item("Άνοιγμα", "chat", show_window)
    item("Μίλα τώρα", "mic", app.push.set)
    item("Ρυθμίσεις", "gear", show_settings)
    pause = item("Παύση μικροφώνου", "pause", toggle_pause)
    item("Έλεγχος ενημέρωσης", "update", lambda: (lambda v: offer_update(v, manual=True) if v else
                                       bus.show.emit("TechMate AI", "Έχεις την τελευταία έκδοση"))(update.available()))
    item("Κλείσιμο", "power", close)
    tray.setContextMenu(menu)
    tray.setToolTip("TechMate AI")
    tray.activated.connect(lambda reason: reason == QSystemTrayIcon.Trigger and show_window())
    tray.show()
    config.mark("icon")
    bind_hotkey(app)
    threading.Thread(target=app.loop, daemon=True).start()
    threading.Thread(target=app.watch_games, daemon=True).start()
    threading.Thread(target=check_updates, daemon=True).start()
    code = qt.exec()
    os._exit(code)  # ends the process for sure, so the graphics card is released


if __name__ == "__main__":
    main()
