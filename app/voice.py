import asyncio, gc, io, math, os, queue, site, struct, tempfile, threading, wave
from pathlib import Path
import numpy as np
import requests
from . import config

RATE = 16000


def add_cuda_paths():
    for base in site.getsitepackages():
        for d in Path(base, "nvidia").glob("*/bin"):
            os.add_dll_directory(str(d))
            os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]


def cloud_text(audio, lang, hint=""):
    """Speech to text at Groq. Raises RequestException without internet, ValueError without a key."""
    key = config.secret("groq")
    if not key:
        raise ValueError("Λείπει το κλειδί Groq. Βάλ' το στις Ρυθμίσεις, στις Συνδέσεις.")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    r = requests.post("https://api.groq.com/openai/v1/audio/transcriptions", timeout=(4, 30),
                      headers={"Authorization": f"Bearer {key}"},
                      files={"file": ("voice.wav", buf.getvalue(), "audio/wav")},
                      data={"model": "whisper-large-v3-turbo", "language": lang, "prompt": hint, "temperature": "0"})
    r.raise_for_status()
    return r.json()["text"].strip()


def cloud_problem(error):
    """What to tell the user when the cloud could not hear the sentence."""
    if isinstance(error, ValueError) and not isinstance(error, requests.RequestException):
        return str(error)
    status = getattr(getattr(error, "response", None), "status_code", None)
    if status in (401, 403):
        return "Η Groq δεν δέχεται το κλειδί. Έλεγξέ το στις Συνδέσεις."
    if status == 429:
        return "Τελείωσε προσωρινά το δωρεάν όριο της Groq. Κάνω μόνο βασικές εντολές."
    if status:
        return f"Η Groq έχει πρόβλημα ({status}). Κάνω μόνο βασικές εντολές."
    return "Δεν υπάρχει internet. Κάνω μόνο βασικές εντολές."


def model_path(size):
    """Folder of a downloaded model. Asks the internet only when the model is missing or incomplete."""
    from faster_whisper import download_model
    try:
        path = download_model(size, local_files_only=True)
        if all(Path(path, name).exists() for name in ("model.bin", "config.json", "tokenizer.json")):
            return path
    except Exception:
        pass  # not downloaded yet
    return download_model(size)


class Ears:
    """Main model on the GPU for commands, small model on the CPU for the wake name."""

    def __init__(self):
        self.main = self.small = None
        self.locks = {True: threading.Lock(), False: threading.Lock()}  # wake model, main model

    def load(self, size, device):
        from faster_whisper import WhisperModel
        compute = "int8_float16" if device == "cuda" else "int8"
        model = WhisperModel(model_path(size), device=device, compute_type=compute)
        list(model.transcribe(np.zeros(RATE, dtype=np.float32), language="el")[0])
        return model

    def model(self, wake):
        if wake:
            self.small = self.small or self.load("small", "cpu")
            return self.small
        if not self.main:
            try:
                if os.name == "nt":
                    add_cuda_paths()
                self.main = self.load("large-v3-turbo", "cuda")
            except Exception:
                self.main = self.load("small", "cpu")
        return self.main

    def download_small(self):
        """Keeps the small model on disk for when there is no internet, without loading it."""
        model_path("small")

    def preload(self, wake):
        with self.locks[wake]:
            self.model(wake)

    def text(self, audio, lang, wake=False, hint=""):
        with self.locks[wake]:
            model = self.model(wake)
            parts, _ = model.transcribe(audio, language=lang, initial_prompt=hint or None, vad_filter=True)
            return " ".join(p.text for p in parts).strip()

    def unload(self):
        with self.locks[True], self.locks[False]:
            self.main = self.small = None
            gc.collect()


class Mic:
    def __init__(self):
        self.q = queue.Queue()
        self.stream = None
        self.level = 0.0  # loudness now, for the wave

    def start(self):
        import sounddevice as sd
        if not self.stream:
            self.stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=1600,
                                         callback=lambda data, *a: self.q.put(data[:, 0].copy()))
            self.stream.start()

    def stop(self):
        if self.stream:
            self.stream.close()
            self.stream = None
        self.q = queue.Queue()

    def utterance(self, keep_going, max_seconds=12, silence=0.9, threshold=0.012, held=lambda: False):
        """One sentence: starts on sound, ends on silence. None when nothing was said."""
        blocks, quiet, started, waited = [], 0, False, 0
        while keep_going() and len(blocks) < max_seconds * 10:
            try:
                block = self.q.get(timeout=0.2)
            except queue.Empty:
                continue
            self.level = math.sqrt(float(np.mean(block ** 2)))
            loud = self.level > threshold
            started = started or loud
            blocks.append(block)
            if not started:
                blocks, waited = blocks[-3:], waited + 1
                if waited > 60:
                    return None
                continue
            quiet = 0 if loud else quiet + 1
            if quiet >= silence * 10 and not held():
                break
        self.level = 0.0
        return np.concatenate(blocks) if started else None


def tone(freqs, volume):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(22050)
        for f in freqs:
            w.writeframes(b"".join(struct.pack("<h", int(12000 * volume * math.sin(2 * math.pi * f * i / 22050)
                                   * min(1, (2200 - i) / 600))) for i in range(2200)))
    return buf.getvalue()


SOUNDS = {"wake": (660, 990), "done": (990, 1320), "error": (330, 220)}


def beep(kind, cfg):
    if cfg["sounds"] and os.name == "nt":
        import winsound
        winsound.PlaySound(tone(SOUNDS[kind], cfg["volume"]), winsound.SND_MEMORY)


def speak(text, cfg, offline=False):
    """Online Greek voice; without internet falls back to the Windows voice."""
    if not cfg["speak"]:
        return
    try:
        if offline:
            raise RuntimeError("private answer: only the Windows voice")
        import edge_tts, miniaudio, sounddevice as sd
        voice = "el-GR-NestorasNeural" if cfg["language"] == "el" else "en-US-GuyNeural"
        path = Path(tempfile.gettempdir()) / "tm_say.mp3"
        asyncio.run(edge_tts.Communicate(text[:600], voice).save(str(path)))
        sound = miniaudio.decode_file(str(path), output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1)
        sd.play(np.frombuffer(sound.samples, dtype=np.int16), sound.sample_rate, blocking=True)
    except Exception:
        try:
            import pyttsx3
            engine = pyttsx3.init()
            engine.say(text[:600])
            engine.runAndWait()
        except Exception:
            pass
