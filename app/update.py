"""Updates from the public GitHub repo. Only app files are replaced; settings stay in APPDATA."""
import io, shutil, subprocess, sys, zipfile
import requests
from .config import ROOT

REPO = "cursing/techmate-assistant"


def version_tuple(v):
    return tuple(int(x) for x in v.strip().split("."))


def current():
    return (ROOT / "version.txt").read_text().strip()


def latest():
    r = requests.get(f"https://raw.githubusercontent.com/{REPO}/main/version.txt", timeout=10)
    r.raise_for_status()
    return r.text.strip()


def available():
    try:
        v = latest()
        return v if version_tuple(v) > version_tuple(current()) else None
    except (requests.RequestException, ValueError):
        return None


def apply(data, root=ROOT):
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        files = {}
        for n in z.namelist():
            rel = n.split("/", 1)[-1]
            if rel and not rel.endswith("/"):
                if ".." in rel.split("/") or rel.startswith("/") or ":" in rel:
                    raise ValueError("unsafe path in update")
                files[rel] = z.read(n)
    # version.txt last: an interrupted update is offered again
    for rel in sorted(files, key=lambda r: r == "version.txt"):
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(files[rel])


def install():
    r = requests.get(f"https://codeload.github.com/{REPO}/zip/refs/heads/main", timeout=60)
    r.raise_for_status()
    names = ["requirements.txt"] + (["requirements-gpu.txt"] if shutil.which("nvidia-smi") else [])
    read = lambda: {n: (ROOT / n).read_bytes() if (ROOT / n).exists() else b"" for n in names}
    before = read()
    apply(r.content)
    python = sys.executable.replace("pythonw.exe", "python.exe")
    for n, data in read().items():
        if data != before[n]:
            subprocess.run([python, "-m", "pip", "install", "-r", str(ROOT / n)], check=True,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
