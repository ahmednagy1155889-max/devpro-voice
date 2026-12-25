"""Arabic spoken feedback: Windows SAPI when an Arabic voice exists,
otherwise short pre-recorded Arabic clips that ship with the app."""
from __future__ import annotations

import queue
import threading
from pathlib import Path

from .config import asset_path

try:
    import pyttsx3
except Exception:  # pragma: no cover
    pyttsx3 = None

try:
    import winsound
except Exception:  # pragma: no cover
    winsound = None


def _voice_is_arabic(voice) -> bool:
    blob = " ".join(str(getattr(voice, field, "") or "")
                    for field in ("id", "name"))
    langs = getattr(voice, "languages", None) or []
    for lang in langs:
        try:
            blob += " " + lang.decode("utf-8", "ignore") if isinstance(lang, bytes) \
                else " " + str(lang)
        except Exception:
            pass
    blob = blob.lower()
    return "ar-" in blob or "arabic" in blob or "عربي" in blob or "hoda" in blob


class Speaker:
    """Speaks confirmations without ever blocking the command path."""

    def __init__(self, enabled: bool = True, phrases_dir: Path | None = None):
        self.enabled = enabled
        self.phrases_dir = phrases_dir or asset_path("phrases")
        self.voice_name = ""
        self.engine = None
        self._queue: queue.Queue = queue.Queue(maxsize=8)
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    # -- setup ---------------------------------------------------------
    def prepare(self) -> str:
        """Detect an Arabic SAPI voice; returns a short description."""
        if pyttsx3 is not None:
            try:
                engine = pyttsx3.init()
                for voice in engine.getProperty("voices"):
                    if _voice_is_arabic(voice):
                        self.engine = engine
                        self.voice_name = str(getattr(voice, "name", "arabic"))
                        engine.setProperty("voice", voice.id)
                        engine.setProperty("rate", 185)
                        return f"sapi:{self.voice_name}"
                engine.stop()
            except Exception:
                pass
        self.engine = None
        self.voice_name = ""
        return "wav"

    @property
    def mode(self) -> str:
        return "sapi" if self.engine is not None else "wav"

    # -- speaking ------------------------------------------------------
    def say(self, text: str = "", key: str = "") -> None:
        if not self.enabled:
            return
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, daemon=True,
                                            name="tts")
            self._thread.start()
        try:
            self._queue.put_nowait((text, key))
        except queue.Full:
            pass

    def _run(self) -> None:
        while True:
            try:
                text, key = self._queue.get(timeout=30)
            except queue.Empty:
                return
            try:
                if self.engine is not None and text:
                    self.engine.say(text)
                    self.engine.runAndWait()
                elif key:
                    self._play(key)
            except Exception:
                try:
                    self._play(key)
                except Exception:
                    pass

    def _play(self, key: str) -> None:
        if not key or winsound is None:
            return
        path = self.phrases_dir / f"{key}.wav"
        if path.is_file():
            winsound.PlaySound(str(path),
                               winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)

    def stop(self) -> None:
        if self.engine is not None:
            try:
                self.engine.stop()
            except Exception:
                pass
