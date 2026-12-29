import ctypes, difflib, os, re, subprocess, time, webbrowser
from pathlib import Path
from urllib.parse import quote_plus
from .intents import norm

GAMES = {"wow": "WoW", "world of warcraft": "WoW", "overwatch": "Pro", "diablo 4": "Fen",
         "diablo iv": "Fen", "diablo 3": "D3", "hearthstone": "WTCG"}
SKIP = {"windows", "$recycle.bin", "system volume information", "programdata", "appdata", "node_modules"}


def shortcuts():
    found = {}
    for base in (os.environ.get("PROGRAMDATA"), os.environ.get("APPDATA")):
        if base:
            for f in Path(base, "Microsoft/Windows/Start Menu").rglob("*"):
                if f.suffix.lower() in (".lnk", ".url"):
                    found[norm(f.stem)] = f
    for desk in (Path.home() / "Desktop", Path("C:/Users/Public/Desktop")):
        for f in desk.glob("*"):
            if f.suffix.lower() in (".lnk", ".url"):
                found[norm(f.stem)] = f
    return found


def match(name, names):
    if name in names:
        return name
    starts = sorted((n for n in names if n.startswith(name)), key=len)
    if starts:
        return starts[0]
    close = difflib.get_close_matches(name, names, 1, 0.7)
    return close[0] if close else None


def open_app(name, cfg):
    name = cfg["aliases"].get(name, name)
    apps = shortcuts()
    hit = match(norm(name), list(apps))
    if hit:
        os.startfile(apps[hit])
        return f"Ανοίγω {apps[hit].stem}"
    if re.fullmatch(r"[\w-]+(\.[\w-]+)+(/\S*)?", name):
        webbrowser.open("https://" + name)
        return f"Ανοίγω τη σελίδα {name}"
    return f"Δεν βρήκα πρόγραμμα με όνομα {name}"


def play(game, cfg):
    code = GAMES.get(cfg["aliases"].get(game, game))
    exe = next((p for p in (Path("C:/Program Files (x86)/Battle.net/Battle.net.exe"),
                            Path("C:/Program Files/Battle.net/Battle.net.exe")) if p.exists()), None)
    if code and exe:
        subprocess.Popen([str(exe), f"--exec=launch {code}"])
        return f"Ξεκινάω το {game}"
    if game and not code:
        return open_app(game, cfg)
    return "Πες μου ποιο παιχνίδι, για παράδειγμα: πάτα play στο Overwatch"


def open_tabs(count):
    count = max(1, min(int(count), 50))
    for i in range(count):
        webbrowser.open_new_tab("https://www.google.com")
        time.sleep(0.15)
    return f"Άνοιξα {count} σελίδες"


def search(query):
    webbrowser.open("https://www.google.com/search?q=" + quote_plus(query))
    return f"Ψάχνω: {query}"


def product(query):
    q = quote_plus(query)
    webbrowser.open("https://www.google.com/search?q=" + q)
    webbrowser.open_new_tab("https://www.skroutz.gr/search?keyphrase=" + q)
    for site in ("hellasdigital.gr", "xpatit.gr"):
        webbrowser.open_new_tab(f"https://www.google.com/search?q={q}+site%3A{site}")
    return f"Άνοιξα την αναζήτηση για {query} σε Google, Skroutz, Hellas Digital και Xpatit"


def search_roots():
    home = Path.home()
    roots = [home / d for d in ("Desktop", "Downloads", "Documents", "Pictures")]
    roots += [Path(f"{c}:/") for c in "CDEFGHIJ" if Path(f"{c}:/").exists()]
    return roots


def find_files(query, roots=None, limit=10, seconds=30):
    words, hits, seen, end = norm(query).split(), [], set(), time.time() + seconds
    for root in roots or search_roots():
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d.lower() not in SKIP and os.path.join(folder, d) not in seen]
            seen.add(folder)
            for f in files + dirs:
                if all(w in norm(f) for w in words):
                    path = os.path.join(folder, f)
                    if path not in hits:
                        hits.append(path)
                        if len(hits) >= limit:
                            return hits
            if time.time() > end:
                return hits
    return hits


def reveal(path):
    """Shows the file in Explorer; never runs it."""
    subprocess.Popen(f'explorer /select,"{os.path.normpath(path)}"')


def media_key(code, times=1):
    for _ in range(times):
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
        ctypes.windll.user32.keybd_event(code, 0, 2, 0)


def power(restart=False):
    subprocess.Popen(["shutdown", "/r" if restart else "/s", "/t", "15"])


def running():
    out = subprocess.run(["tasklist", "/fo", "csv", "/nh"], capture_output=True, text=True,
                         errors="ignore", creationflags=subprocess.CREATE_NO_WINDOW).stdout.lower()
    return {line.split('","')[0].strip('"') for line in out.splitlines()}


def opened(before, now, watched):
    """Watched programs that started since the last check (already running ones do not count)."""
    return {w.lower() for w in watched} & (now - before)


def fullscreen():
    state = ctypes.c_int()
    ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state))
    return state.value == 3


def set_autostart(on):
    import winreg
    from .config import ROOT
    exe = ROOT / "TechMateAI.exe"
    command = f'"{exe}"' if exe.exists() else f'"{ROOT / ".venv" / "Scripts" / "pythonw.exe"}" "{ROOT / "start.pyw"}"'
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                        0, winreg.KEY_SET_VALUE) as key:
        if on:
            winreg.SetValueEx(key, "TechMateAI", 0, winreg.REG_SZ, command)
        else:
            try:
                winreg.DeleteValue(key, "TechMateAI")
            except FileNotFoundError:
                pass
