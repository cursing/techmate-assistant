import io, sys, zipfile, pytest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import actions, brain, intents, update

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
