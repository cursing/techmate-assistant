"""Decides whether this computer can run the models itself or should use the cloud."""
import functools, os, shutil, subprocess

ENOUGH_MB = 9_800  # a 10 GB card; the local language model needs about 9


@functools.lru_cache(maxsize=1)
def gpu():
    """(name, memory in MB) of the largest NVIDIA card, or ("", 0)."""
    exe = shutil.which("nvidia-smi")
    if not exe:
        return "", 0
    try:
        out = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=15, check=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return parse(out)
    except (OSError, ValueError, subprocess.SubprocessError):
        return "", 0


def parse(out):
    cards = [line.rsplit(",", 1) for line in out.strip().splitlines() if "," in line]
    return max(((name.strip(), int(mb)) for name, mb in cards), key=lambda c: c[1], default=("", 0))


def cloud_only(cfg):
    if cfg["mode"] == "auto":
        return gpu()[1] < ENOUGH_MB
    return cfg["mode"] == "cloud"


def describe(mode):
    name, mb = gpu()
    card = f"{name}, {round(mb / 1024)} GB" if mb else "Χωρίς κάρτα NVIDIA"
    return f"{card}: δουλεύει " + ("μόνο με cloud" if cloud_only({"mode": mode}) else "τοπικά και με cloud")
