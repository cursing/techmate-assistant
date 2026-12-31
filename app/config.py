import json, os, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("APPDATA", Path.home())) / "TechMateAssistant"
FILE = DATA / "config.json"
DEFAULTS = {
    "wake_name": "TechMate",
    "wake_aliases": ["τεκμειτ", "τεκ μειτ", "tech mate", "τεχμειτ"],
    "wake_enabled": True,
    "mode": "auto",
    "hotkey": "f9",
    "language": "el",
    "speak": True,
    "sounds": True,
    "volume": 0.5,
    "pause_in_games": True,
    "game_processes": ["Wow.exe", "Diablo IV.exe", "Overwatch.exe", "cs2.exe", "cod.exe",
                       "FortniteClient-Win64-Shipping.exe", "Hearthstone.exe"],
    "background": "",
    "close_apps": [],
    "autostart": False,
    "updates": "auto",
    "builder": "auto",
    "projects_dir": "",
    "ollama_model": "gemma4:12b",
    "coder_model": "qwen3.5:9b",
    "gemini_model": "gemini-flash-latest",
    "groq_model": "openai/gpt-oss-120b",
    "openrouter_model": "openrouter/free",
    "project_dir": "",
    "active_claude": 1,
    "aliases": {"μπατλ νετ": "battle.net", "μπατλνετ": "battle.net", "στιμ": "steam",
                "χρομ": "google chrome", "chrome": "google chrome", "ντισκορντ": "discord"},
}


def load():
    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.loads(FILE.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return cfg


def save(cfg):
    DATA.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")


def secret(name, value=None):
    """API keys live in Windows Credential Manager, never in the repo or config."""
    import keyring
    if value is None:
        return keyring.get_password("TechMateAssistant", name) or ""
    keyring.set_password("TechMateAssistant", name, value)


STARTED = time.monotonic()


def mark(stage):
    """Writes how long each step of the start took, to find what is slow on a computer."""
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        with (DATA / "startup.log").open("w" if stage == "start" else "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {time.monotonic() - STARTED:6.1f}s {stage}\n")
    except OSError:
        pass
