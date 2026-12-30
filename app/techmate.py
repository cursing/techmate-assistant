"""The one TechMate AI: the same server that answers in the website, the Android app and the voice widget.
The server decides what this computer may see. Nothing is saved before the user presses «Ναι»."""
import platform, secrets, time
import requests
from . import config
from .intents import norm

URL = "https://europe-west1-cursing-offers.cloudfunctions.net/aiPc"
KEEP = 600  # seconds a conversation is remembered
talk = {"at": 0.0, "msgs": [], "own": False}  # own: customer data was mentioned, so follow-ups stay with the Windows voice
SECRET = ("κωδικος προσβασης", "password", "συνθηματικ", "τραπεζ", "iban", "καρτα μου")


class Problem(Exception):
    pass


def token():
    try:
        return config.secret("techmate")
    except Exception:
        return ""


def linked():
    return bool(token())


def secret_words(q):
    """Passwords and bank details never leave the computer, linked or not."""
    return any(norm(w) in norm(q) for w in SECRET)


def post(body, timeout=55):
    try:
        r = requests.post(URL, json=body, timeout=timeout)
        data = r.json()
    except (requests.RequestException, ValueError):
        raise Problem("Δεν μπόρεσα να μιλήσω με το TechMate. Έλεγξε το internet.")
    error = data.get("error")
    if error == "pair":
        raise Problem("Ο υπολογιστής δεν είναι συνδεδεμένος με το TechMate. Βάλε νέο κωδικό στις Ρυθμίσεις, στις Συνδέσεις.")
    if error == "code":
        raise Problem("Ο κωδικός δεν είναι σωστός ή έληξε. Βγάλε νέο από το TechMate.")
    if error == "limit":
        raise Problem("Πολλές ερωτήσεις αυτή τη στιγμή. Δοκίμασε σε λίγο.")
    if error:
        raise Problem("Το TechMate AI δεν απάντησε. Δοκίμασε ξανά σε λίγο.")
    return data


def pair(code):
    key = post({"pair": code, "name": platform.node()}, 20).get("t", "")
    if not key:
        raise Problem("Η σύνδεση δεν έγινε. Δοκίμασε ξανά.")
    config.secret("techmate", key)


def forget():
    config.secret("techmate", "")
    talk.update(at=0.0, msgs=[], own=False)


def ask(q):
    """Returns {"text": ..., "offer": ... or None, "own": True when the answer has TechMate data}."""
    if time.time() - talk["at"] > KEEP:
        talk.update(msgs=[], own=False)
    msgs = (talk["msgs"] + [{"r": "u", "t": q}])[-11:]
    data = post({"t": token(), "msgs": msgs})
    offer = data.get("offer")
    said = data.get("text", "") + (f" [πρόταση: {offer['say']}]" if offer else "")
    own = bool(talk["own"] or data.get("own") or offer)
    talk.update(at=time.time(), own=own, msgs=msgs + [{"r": "a", "t": said}])
    return {"text": data.get("text", ""), "offer": offer, "own": own}


def save(offer):
    body = {"t": token(), "id": secrets.token_hex(8), "save": {"k": offer["k"], "v": offer["v"]}}
    try:
        text = post(body, 25).get("text", "Αποθηκεύτηκε.")
    except Problem:
        text = post(body, 25).get("text", "Αποθηκεύτηκε.")  # same id: it can never be saved twice
    talk["msgs"].append({"r": "a", "t": "[Ο χρήστης πάτησε Ναι: αποθηκεύτηκε]"})
    return text


def cancel():
    talk["msgs"].append({"r": "a", "t": "[Ο χρήστης πάτησε Όχι: δεν αποθηκεύτηκε]"})
