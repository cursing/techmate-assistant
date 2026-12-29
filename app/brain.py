"""Answers questions (cloud first, local fallback) and hands coding jobs to Claude Code / Codex.
The models only produce text: nothing they say is ever executed."""
import os, re, shutil, subprocess, tempfile
from pathlib import Path
import requests
from . import config
from .intents import norm

SYSTEM = "Απαντάς στα ελληνικά, σύντομα, σε 1-4 προτάσεις. Αν δεν ξέρεις κάτι, το λες."


def gemini(q, cfg):
    key = config.secret("gemini")
    if not key:
        return None
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{cfg['gemini_model']}:generateContent",
                      headers={"x-goog-api-key": key}, timeout=30,
                      json={"system_instruction": {"parts": [{"text": SYSTEM}]},
                            "contents": [{"parts": [{"text": q}]}]})
    r.raise_for_status()
    return r.json()["candidates"][0]["content"]["parts"][0]["text"]


def chat(q):
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": q}]


def groq(q, cfg):
    key = config.secret("groq")
    if not key:
        return None
    r = requests.post("https://api.groq.com/openai/v1/chat/completions", timeout=30,
                      headers={"Authorization": f"Bearer {key}"},
                      json={"model": cfg["groq_model"], "messages": chat(q)})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def ollama(q, cfg):
    r = requests.post("http://127.0.0.1:11434/api/chat", timeout=120,
                      json={"model": cfg["ollama_model"], "messages": chat(q), "stream": False, "keep_alive": "5m"})
    r.raise_for_status()
    return r.json()["message"]["content"]


def unload(cfg):
    try:
        requests.post("http://127.0.0.1:11434/api/generate", timeout=5,
                      json={"model": cfg["ollama_model"], "keep_alive": 0})
    except requests.RequestException:
        pass


def chatgpt(q, cfg):
    """Uses the ChatGPT subscription through Codex, read-only, in an empty folder."""
    exe = shutil.which("codex")
    if not exe or not (config.DATA / "codex1" / "auth.json").exists():
        return None
    with tempfile.TemporaryDirectory() as folder:
        out = Path(folder, "answer.txt")
        prompt = re.sub(r'[&|<>^%!"\r\n]', " ", f"{SYSTEM} Ερώτηση: {q}")
        subprocess.run([exe, "exec", "--skip-git-repo-check", "--sandbox", "read-only", "-o", str(out), prompt],
                       cwd=folder, env=account_env("codex", 1), timeout=120, check=True, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return out.read_text(encoding="utf-8")


PRIVATE = ("κωδικος προσβασης", "password", "συνθηματικ", "τραπεζ", "iban", "καρτα μου", "πελατη", "χρωστ")
HARD = ("εξηγησε", "αναλυσε", "συγκρινε", "γραψε", "σχεδιασε", "μεταφρασε", "υπολογισε", "κωδικα")


def route(q):
    """Which models to try, best first. Private things never leave the computer."""
    text = norm(q)
    if any(norm(w) in text for w in PRIVATE):
        return ["ollama"]
    if any(w in text for w in HARD) or len(text.split()) > 30:
        return ["chatgpt", "gemini", "groq", "ollama"]
    if len(text.split()) <= 4:
        return ["ollama", "groq", "gemini", "chatgpt"]
    return ["gemini", "groq", "ollama", "chatgpt"]


def ask(q, cfg):
    backends = {"gemini": gemini, "groq": groq, "ollama": ollama, "chatgpt": chatgpt}
    for name in route(q):
        try:
            answer = backends[name](q, cfg)
            if answer:
                return answer.strip()
        except Exception:
            continue
    if route(q) == ["ollama"]:
        return "Αυτό το κρατάω στον υπολογιστή, αλλά το Ollama δεν τρέχει."
    return "Δεν έχω διαθέσιμο μοντέλο. Βάλε κλειδί Gemini ή Groq στις ρυθμίσεις, ή άνοιξε το Ollama."


def account_env(tool, number):
    env = dict(os.environ)
    home = config.DATA / f"{tool}{number}"
    home.mkdir(parents=True, exist_ok=True)
    env["CLAUDE_CONFIG_DIR" if tool == "claude" else "CODEX_HOME"] = str(home)
    return env


def open_tool(tool, cfg, prompt="", login=False, number=None):
    """Opens the official CLI in its own window, so the user sees and approves every change."""
    exe = shutil.which(tool)
    if not exe:
        return f"Δεν βρήκα το {tool} στον υπολογιστή. Πρέπει να εγκατασταθεί πρώτα."
    args = [exe]
    if login and tool == "codex":
        args.append("login")
    elif prompt:
        # .cmd launchers go through cmd.exe: drop its special characters
        args.append(re.sub(r'[&|<>^%!"\r\n]', " ", prompt))
    number = number or (cfg["active_claude"] if tool == "claude" else 1)
    subprocess.Popen(args, env=account_env(tool, number), cwd=cfg["project_dir"] or None,
                     creationflags=subprocess.CREATE_NEW_CONSOLE)
    return f"Άνοιξα το {tool}"
