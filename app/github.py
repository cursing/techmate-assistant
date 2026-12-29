"""GitHub through the official git and gh tools. Nothing is uploaded without a confirmed plan."""
import json, os, re, shutil, subprocess
from fnmatch import fnmatch
from pathlib import Path
from . import actions
from .intents import norm

SECRETS = (".env", ".env.*", "*.pem", "*.key", "*.pfx", "*.p12", "id_rsa*", "id_ed25519*",
           "*credentials*", "*secret*", "*token*", "*.keystore", "*.jks", "auth.json")
GREEK = dict(zip("αβγδεζηθικλμνξοπρσςτυφχψω",
                 ["a", "v", "g", "d", "e", "z", "i", "th", "i", "k", "l", "m", "n", "x", "o", "p",
                  "r", "s", "s", "t", "y", "f", "ch", "ps", "o"]))


class Problem(Exception):
    pass


def projects_dir(cfg):
    path = Path(cfg.get("projects_dir") or Path.home() / "Documents" / "TechMate Projects")
    path.mkdir(parents=True, exist_ok=True)
    return path


def slug(name):
    text = "".join(GREEK.get(c, c) for c in norm(name))
    return re.sub(r"[^a-z0-9_.]+", "-", text).strip("-.")[:60]


def run(args, cwd=None, strip=True):
    exe = shutil.which(args[0])
    if not exe:
        raise Problem("Λείπει το git ή το gh. Πάτα «Εγκατάσταση» στις Συνδέσεις και άνοιξε ξανά τον βοηθό.")
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0", GH_PROMPT_DISABLED="1")
    r = subprocess.run([exe, *args[1:]], cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=180, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise Problem((r.stderr or r.stdout).strip()[-200:] or f"Το {args[0]} απέτυχε")
    return r.stdout.strip() if strip else r.stdout


def local(name, cfg):
    """Folder of a project by spoken name; without a name, the current project."""
    if not name:
        folder = Path(cfg["project_dir"]) if cfg["project_dir"] else None
    else:
        found = {norm(p.name).replace("-", " "): p for p in projects_dir(cfg).iterdir() if (p / ".git").exists()}
        hit = actions.match(norm(name).replace("-", " "), list(found))
        folder = found.get(hit)
    if not folder or not (folder / ".git").exists():
        raise Problem("Δεν βρήκα το project. Πες «κατέβασε το repo» και το όνομά του.")
    return folder


def clone(name, cfg):
    repos = json.loads(run(["gh", "repo", "list", "--limit", "200", "--json", "name,nameWithOwner"]))
    names = {norm(r["name"]).replace("-", " "): r for r in repos}
    hit = actions.match(norm(name).replace("-", " "), list(names))
    if not hit:
        raise Problem(f"Δεν βρήκα repo με όνομα {name} στον λογαριασμό σου")
    repo = names[hit]
    target = projects_dir(cfg) / repo["name"]
    if not target.exists():
        run(["gh", "repo", "clone", repo["nameWithOwner"], str(target)])
    return target


def pending(folder):
    """Changed files that may be uploaded, and the ones held back because they look like secrets."""
    out = run(["git", "status", "--porcelain", "-z", "--no-renames", "--untracked-files=all"],
              folder, strip=False)
    files = [item[3:] for item in out.split("\0") if item]
    held = [f for f in files if any(fnmatch(Path(f).name.lower(), p) for p in SECRETS)]
    return [f for f in files if f not in held], held


def changes(folder):
    files, held = pending(folder)
    last = run(["git", "log", "-1", "--format=%s (%cr)"], folder)
    if not files and not held:
        return f"{folder.name}: καμία νέα αλλαγή. Τελευταία: {last}"
    names = ", ".join((files + held)[:6])
    return f"{folder.name}: {len(files) + len(held)} αλλαγμένα αρχεία: {names}. Τελευταία: {last}"


def push_question(folder):
    files, held = pending(folder)
    info = json.loads(run(["gh", "repo", "view", "--json", "nameWithOwner,visibility"], folder))
    branch = run(["git", "branch", "--show-current"], folder)
    if not files and not run(["git", "log", "--oneline", "@{u}..HEAD"], folder):
        raise Problem("Δεν υπάρχει κάτι καινούργιο να ανέβει")
    public = "ΔΗΜΟΣΙΟ" if info["visibility"] == "PUBLIC" else "ιδιωτικό"
    text = f"Να ανεβάσω στο {info['nameWithOwner']} ({public}), κλάδος {branch};\n\n"
    text += "\n".join(files[:25]) or "(αλλαγές που είναι ήδη αποθηκευμένες τοπικά)"
    if len(files) > 25:
        text += f"\n… και άλλα {len(files) - 25}"
    if held:
        text += "\n\nΔεν θα ανέβουν (μοιάζουν με κωδικούς): " + ", ".join(held[:10])
    return text, files


def identity(folder):
    try:
        run(["git", "config", "user.email"], folder)
    except Problem:
        user = json.loads(run(["gh", "api", "user"]))
        run(["git", "config", "user.name", user["login"]], folder)
        run(["git", "config", "user.email", f"{user['id']}+{user['login']}@users.noreply.github.com"], folder)


def push(folder, files):
    """Uploads exactly the files that were shown in the question."""
    if files:
        identity(folder)
        paths = [f":(literal){f}" for f in files]
        run(["git", "add", "-A", "--", *paths], folder)
        run(["git", "commit", "-m", "Αλλαγές από TechMate AI", "--", *paths], folder)
    run(["git", "push", "-u", "origin", "HEAD"], folder)
    return f"Ανέβηκαν οι αλλαγές του {folder.name}"


def create(name, cfg):
    name = slug(name)
    target = projects_dir(cfg) / name
    if not name or target.exists():
        raise Problem("Θέλω άλλο όνομα για το νέο repo")
    target.mkdir()
    (target / "README.md").write_text(f"# {name}\n", encoding="utf-8")
    run(["git", "init", "-b", "main"], target)
    identity(target)
    run(["git", "add", "README.md"], target)
    run(["git", "commit", "-m", "Αρχικό"], target)
    run(["gh", "repo", "create", name, "--private", "--source", ".", "--push"], target)
    return target
