import io, sys, zipfile, pytest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import actions, brain, intents, techmate, update

@pytest.mark.parametrize("text,want", [
    ("Άνοιξε το Battle.net.", ("open", "battle.net")),
    ("Άνοιξέ μου το Steam", ("open", "steam")),
    ("Πάτα play στο Overwatch", ("play", "overwatch")),
    ("Άνοιξε 50 σελίδες στο Chrome", ("tabs", "50")),
    ("Βρες μου το αρχείο τιμολόγιο", ("file", "τιμολογιο")),
    ("Βρες μου μια κάμερα Dahua 4MP", ("product", "κάμερα dahua 4mp")),
    ("Βρες μου αυτό στο Chrome", ("search", "αυτο")),
    ("Κλείσε τον υπολογιστή", ("shutdown", "")),
    ("Χαμήλωσε την ένταση", ("volume_down", "")),
    ("Πες στο Claude να αλλάξει το χρώμα", ("claude", "αλλαξει το χρωμα")),
])
def test_parse(text, want):
    assert intents.parse(text) == want

def test_question_goes_to_model():
    assert intents.parse("Πότε έγινε η άλωση;")[0] == "ask"

def test_wake():
    assert intents.strip_wake("TechMate, άνοιξε το Steam", ["TechMate"]) == "ανοιξε το steam"
    assert intents.strip_wake("άνοιξε το Steam", ["TechMate"]) is None

def test_match_and_files(tmp_path):
    assert actions.match("battle", ["battle.net", "steam"]) == "battle.net"
    (tmp_path / "Τιμολόγιο 12.pdf").write_text("x")
    assert actions.find_files("τιμολογιο", [tmp_path])[0].endswith("12.pdf")

def test_close_apps():
    assert actions.opened({"a.exe"}, {"a.exe", "cs2.exe"}, ["CS2.exe"]) == {"cs2.exe"}
    assert actions.opened({"cs2.exe"}, {"cs2.exe"}, ["cs2.exe"]) == set()

def test_route():
    assert brain.route("ποιος είναι ο κωδικός του πελάτη Νίκου") == ["ollama"]
    assert brain.route("εξήγησε μου την άλωση της Πόλης")[0] == "chatgpt"
    assert brain.route("τι ώρα")[0] == "ollama"
    assert brain.route("πότε έγινε η μάχη του Μαραθώνα")[0] == "gemini"

def zipped(name):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(name, "x")
    return b.getvalue()

def test_update(tmp_path):
    update.apply(zipped("repo-main/app/a.py"), tmp_path)
    assert (tmp_path / "app/a.py").read_text() == "x"
    with pytest.raises(ValueError):
        update.apply(zipped("repo-main/../evil"), tmp_path)

@pytest.mark.parametrize("text,want", [
    ("Κατέβασε το repo techmate updates", ("gh_clone", "techmate updates")),
    ("Φτιάξε μου νέο repo δοκιμή", ("gh_new", "δοκιμη")),
    ("Ανέβασε τις αλλαγές", ("gh_push", "")),
    ("Τι άλλαξε στο project netswitch;", ("gh_changes", "netswitch")),
    ("Φτιάξε μου μια απλή σελίδα", ("make", "μια απλη σελιδα")),
    ("Ανέβασε την ένταση", ("volume_up", "")),
    ("Πες στο Antigravity να διορθώσει το κουμπί", ("agy", "διορθωσει το κουμπι")),
])
def test_parse_github(text, want):
    assert intents.parse(text) == want

def test_push_holds_secrets(tmp_path):
    from app import github
    repo, remote = tmp_path / "r", tmp_path / "remote.git"
    github.run(["git", "init", "--bare", str(remote)])
    github.run(["git", "init", "-b", "main", str(repo)])
    github.run(["git", "config", "user.email", "t@t"], repo)
    github.run(["git", "config", "user.name", "t"], repo)
    github.run(["git", "remote", "add", "origin", str(remote)], repo)
    for name in ("a b.py", ".env", "api_token.txt"):
        (repo / name).write_text("x")
    files, held = github.pending(repo)
    assert files == ["a b.py"] and sorted(held) == [".env", "api_token.txt"]
    github.run(["git", "add", ".env"], repo)  # already staged secret must still stay local
    github.push(repo, files)
    assert github.run(["git", "ls-tree", "--name-only", "main"], remote) == "a b.py"
    assert github.slug("Δοκιμή 2") == "dokimi-2"

def test_machine(monkeypatch):
    from app import machine
    assert machine.parse("NVIDIA GeForce RTX 4070 SUPER, 12282\n") == ("NVIDIA GeForce RTX 4070 SUPER", 12282)
    assert machine.parse("") == ("", 0)
    for mb, cloud in ((12282, False), (10240, False), (6144, True), (0, True)):
        monkeypatch.setattr(machine, "gpu", lambda mb=mb: ("x", mb))
        assert machine.cloud_only({"mode": "auto"}) is cloud
        assert machine.cloud_only({"mode": "cloud"}) is True
        assert machine.cloud_only({"mode": "local"}) is False

def test_cloud_route():
    for q in ("τι ώρα", "εξήγησε μου την άλωση", "τι χρωστάει ο πελάτης Νίκος"):
        assert "ollama" not in brain.route(q, cloud=True) and brain.route(q, cloud=True)
    assert brain.route("τι χρωστάει ο πελάτης Νίκος") == ["ollama"]

def test_cloud_hearing(monkeypatch):
    import numpy as np, requests, threading, wave
    from app import main, machine, voice, config
    from app.main import Assistant, Bus
    seen = {}
    class R:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"text": " Άνοιξε το Steam. "}
    monkeypatch.setattr(config, "secret", lambda *a: "k")
    monkeypatch.setattr(voice.requests, "post", lambda url, **k: seen.update(k, url=url) or R())
    assert voice.cloud_text(np.zeros(1600, dtype=np.float32), "el") == "Άνοιξε το Steam."
    with wave.open(io.BytesIO(seen["files"]["file"][1])) as w:
        assert (w.getframerate(), w.getnframes()) == (16000, 1600)
    monkeypatch.setattr(machine, "gpu", lambda: ("", 0))
    monkeypatch.setattr(config, "FILE", Path("/nonexistent/config.json"))
    a, shown = Assistant(Bus()), []
    assert a.cloud and not a.cfg["wake_enabled"]
    a.bus.show.connect(lambda t, b: shown.append(b))
    a.ears.text = lambda *x, **k: "local"
    def offline(*x, **k): raise requests.ConnectionError()
    monkeypatch.setattr(voice, "cloud_text", offline)
    assert a.hear(None, "") == "local" and "internet" in shown[-1]
    monkeypatch.setattr(techmate, "linked", lambda: False)
    # private question: nothing is sent unless the user says yes
    sent = []
    monkeypatch.setattr(brain, "ask", lambda q, c, cloud: sent.append(q) or "ok")
    a.ask_user = lambda q: False
    a.handle("τι χρωστάει ο πελάτης Νίκος"); assert not sent
    a.ask_user = lambda q: True
    a.handle("τι χρωστάει ο πελάτης Νίκος"); assert len(sent) == 1
    # linked to TechMate: one AI answers, saves only after yes, customer data is read offline, passwords stay here
    monkeypatch.setattr(techmate, "linked", lambda: True)
    saved = []
    offer = {"k": "task", "v": {}, "say": "Ραντεβού: Νίκος"}
    monkeypatch.setattr(techmate, "ask", lambda q: {"text": "?", "offer": offer, "own": True})
    monkeypatch.setattr(techmate, "save", lambda o: saved.append(o) or "Αποθηκεύτηκε.")
    a.ask_user = lambda q: False
    a.handle("φτιάξε ραντεβού με τον Νίκο"); assert not saved and a.own_data
    a.ask_user = lambda q: "Ραντεβού: Νίκος" in q
    assert a.handle("φτιάξε ραντεβού με τον Νίκο") == "Αποθηκεύτηκε." and saved == [offer]
    monkeypatch.setattr(techmate, "ask", lambda q: pytest.fail("a password question left the computer"))
    a.ask_user = lambda q: False
    a.handle("ποιο είναι το IBAN μου")

def test_private_answer_uses_offline_voice(monkeypatch):
    from app import machine, voice
    from app.main import Assistant, Bus
    monkeypatch.setattr(machine, "gpu", lambda: ("x", 12282))
    monkeypatch.setattr(voice, "beep", lambda *a: None)
    used = []
    monkeypatch.setattr(voice, "speak", lambda t, c, offline=False: used.append(offline))
    a = Assistant(Bus())
    a.handle = lambda text: "50 ευρώ"
    a.respond("τι χρωστάει ο πελάτης Νίκος")
    a.respond("πόσο κάνει")
    assert used == [True, False]


@pytest.mark.parametrize("text,want", [
    ("Φτιάξε ραντεβού αύριο στις 10 με τον Νίκο", "ask"),
    ("Βάλε μου υπενθύμιση για το βράδυ", "ask"),
    ("Βρες τον πελάτη Παπαδόπουλο", "ask"),
    ("Τι ραντεβού έχω αύριο", "ask"),
    ("Κλείσε τον υπολογιστή", "shutdown"),
    ("Άνοιξε το Steam", "open"),
    ("Φτιάξε μου μια απλή σελίδα", "make"),
])
def test_techmate_words(text, want):
    assert intents.parse(text)[0] == want


class Reply:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


def test_techmate(monkeypatch):
    sent, keys = [], {}
    techmate.talk.update(at=0.0, msgs=[], own=False)
    answers = [{"t": "a" * 64}, {"text": "Έχεις ένα.", "own": 1}, {"text": "Να το αποθηκεύσω;", "offer": {"k": "task", "v": {"title": "x"}, "say": "x"}}]

    def post(url, json, timeout):
        sent.append(json)
        if json.get("save") and len([s for s in sent if s.get("save")]) == 1:
            raise techmate.requests.ConnectionError()
        return Reply({"ok": 1, "text": "Αποθηκεύτηκε."} if json.get("save") else answers.pop(0))

    monkeypatch.setattr(techmate.requests, "post", post)
    monkeypatch.setattr(techmate.config, "secret", lambda n, v=None: keys.get(n, "") if v is None else keys.__setitem__(n, v))
    assert not techmate.linked()
    techmate.pair("abcd-2345")
    assert techmate.linked()
    assert techmate.ask("τι έχω αύριο")["own"]
    offer = techmate.ask("βάλε κι άλλο")["offer"]
    assert [m["r"] for m in sent[2]["msgs"]] == ["u", "a", "u"]
    assert not any(s.get("save") for s in sent)
    assert techmate.save(offer) == "Αποθηκεύτηκε."
    assert sent[3]["id"] == sent[4]["id"]  # lost connection: same id, saved once
    answers.append({"text": "Τον Νίκο."})
    assert techmate.ask("ποιον είπες;")["own"]  # a follow-up can repeat customer data
    answers.append({"error": "pair"})
    with pytest.raises(techmate.Problem):
        techmate.ask("τι έχω")
    assert techmate.secret_words("ποιο είναι το IBAN μου") and not techmate.secret_words("βρες τον πελάτη Νίκο")
