import asyncio, gc, io, math, os, queue, site, struct, tempfile, threading, wave
from pathlib import Path
import numpy as np

RATE = 16000


def add_cuda_paths():
    for base in site.getsitepackages():
        for d in Path(base, "nvidia").glob("*/bin"):
            os.add_dll_directory(str(d))
            os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]


class Ears:
    """Main model on the GPU for commands, small model on the CPU for the wake name."""

    def __init__(self):
        self.main = self.small = None
        self.lock = threading.Lock()

    def load(self, size, device):
        from faster_whisper import WhisperModel
        compute = "int8_float16" if device == "cuda" else "int8"
        model = WhisperModel(size, device=device, compute_type=compute)
        list(model.transcribe(np.zeros(RATE, dtype=np.float32), language="el")[0])
        return model

    def text(self, audio, lang, wake=False, hint=""):
        with self.lock:
            if wake:
                self.small = self.small or self.load("small", "cpu")
                model = self.small
            else:
                if not self.main:
                    try:
                        if os.name == "nt":
                            add_cuda_paths()
                        self.main = self.load("large-v3-turbo", "cuda")
                    except Exception:
                        self.main = self.load("small", "cpu")
                model = self.main
            parts, _ = model.transcribe(audio, language=lang, initial_prompt=hint or None, vad_filter=True)
            return " ".join(p.text for p in parts).strip()

    def unload(self):
        with self.lock:
            self.main = self.small = None
            gc.collect()


class Mic:
    def __init__(self):
        self.q = queue.Queue()
        self.stream = None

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
            loud = math.sqrt(float(np.mean(block ** 2))) > threshold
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


def speak(text, cfg):
    """Online Greek voice; without internet falls back to the Windows voice."""
    if not cfg["speak"]:
        return
    try:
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
