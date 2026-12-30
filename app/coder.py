"""OpenCode: a coding agent that uses the local model on a strong card, otherwise its free cloud models.
Every file change and every command waits for the user's approval inside its own window."""
import json, os, re, shutil, subprocess
from pathlib import Path
import requests

OLLAMA = "http://127.0.0.1:11434"
LOCAL = "techmate-coder"  # the coding model with a context long enough for an agent
CONTEXT = 32768
ASK = [{"action": a, "resource": "*", "effect": "ask"}
       for a in ("edit", "shell", "execute", "websearch", "external_directory")]


def find(tool):
    """Path of a command line tool, also when it was installed after the assistant started."""
    # the Claude desktop app has its own claude.exe alias in WindowsApps, which is not Claude Code
    path = os.pathsep.join(p for p in os.environ.get("PATH", "").split(os.pathsep)
                           if tool != "claude" or "windowsapps" not in p.lower())
    found = shutil.which(tool, path=path)
    if found:
        return found
    local, roaming = Path(os.environ.get("LOCALAPPDATA", "")), Path(os.environ.get("APPDATA", ""))
    for place in (Path.home() / ".local" / "bin" / f"{tool}.exe",
                  local / "Microsoft" / "WinGet" / "Links" / f"{tool}.exe",
                  roaming / "npm" / f"{tool}.cmd", local / "Programs" / "Ollama" / f"{tool}.exe"):
        if place.exists():
            return str(place)
    return None


def installed_models():
    try:
        r = requests.get(OLLAMA + "/api/tags", timeout=2)
        r.raise_for_status()
        return [m["name"] for m in r.json()["models"]]
    except (requests.RequestException, ValueError, KeyError):
        return []


def has(model, models):
    return model in models or model + ":latest" in models


def runs_locally(cfg, cloud):
    return not cloud and has(cfg["coder_model"], installed_models())


def settings(local):
    """Runtime configuration. It outranks the project's own file, so a project cannot approve itself."""
    data = {"permissions": ASK}
    if local:
        data["model"] = "local/" + LOCAL
        data["providers"] = {"local": {
            "name": "Τοπικό AI", "package": "aisdk:@ai-sdk/openai-compatible",
            "settings": {"baseURL": OLLAMA + "/v1", "apiKey": "local"},
            "models": {LOCAL: {"name": LOCAL}}}}
    return json.dumps(data, ensure_ascii=False)


def version(exe):
    out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=30,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    m = re.search(r"(\d+)\.\d+", out)
    return int(m.group(1)) if m else 0


def open_window(cfg, prompt="", local=False, cwd=None):
    exe = find("opencode")
    if not exe:
        return "Δεν βρήκα το OpenCode. Πάτα «Εγκατάσταση» στις Συνδέσεις."
    if version(exe) < 2:  # older versions do not know these approval rules
        return "Το OpenCode είναι παλιό και δεν θα ζητούσε έγκριση. Πάτα «Εγκατάσταση» στις Συνδέσεις."
    if local:
        requests.post(OLLAMA + "/api/generate", timeout=10, json={"model": cfg["ollama_model"], "keep_alive": 0})
        requests.post(OLLAMA + "/api/create", timeout=60, json={
            "model": LOCAL, "from": cfg["coder_model"], "stream": False,
            "parameters": {"num_ctx": CONTEXT}}).raise_for_status()
    args = [exe, "--standalone"]
    if prompt:
        args += ["--prompt", re.sub(r'[&|<>^%!"\r\n]', " ", prompt)]
    subprocess.Popen(args, env=dict(os.environ, OPENCODE_CONFIG_CONTENT=settings(local)),
                     cwd=cwd or cfg["project_dir"] or None, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    return "Άνοιξα το OpenCode με " + ("το τοπικό μοντέλο" if local else "δωρεάν cloud") + ". Κάθε αλλαγή την εγκρίνεις εσύ."
