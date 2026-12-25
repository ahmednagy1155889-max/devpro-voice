"""Offline Arabic speech recognition with Vosk (grammar pass + open pass)."""
from __future__ import annotations

import json
import time
import wave
from pathlib import Path

from . import nlp

try:
    from vosk import KaldiRecognizer, Model, SetLogLevel
    SetLogLevel(-1)
    VOSK_AVAILABLE = True
except Exception:  # pragma: no cover
    Model = KaldiRecognizer = None
    VOSK_AVAILABLE = False

SAMPLE_RATE = 16000


class AsrError(RuntimeError):
    pass


class VoskASR:
    """One model, two recognisers: a constrained one for commands, an open one
    for free text and for arguments we could not constrain."""

    def __init__(self, model_dir: str | Path, use_grammar: bool = True):
        self.model_dir = Path(model_dir)
        self.use_grammar = use_grammar
        self.model = None
        self.load_ms = 0.0
        self._grammar = json.dumps(nlp.grammar_words() + ["[unk]"], ensure_ascii=False)
        self._gram = None
        self._open = None
        self._buffer = bytearray()

    # -- lifecycle -----------------------------------------------------
    def load(self) -> float:
        if self.model is not None:
            return self.load_ms
        if not VOSK_AVAILABLE:
            raise AsrError("vosk is not installed")
        if not self.model_dir.is_dir():
            raise AsrError(f"model folder not found: {self.model_dir}")
        t0 = time.perf_counter()
        self.model = Model(str(self.model_dir))
        self.load_ms = (time.perf_counter() - t0) * 1000
        return self.load_ms

    @property
    def ready(self) -> bool:
        return self.model is not None

    # -- utterance -----------------------------------------------------
    def begin(self) -> None:
        self.load()
        self._buffer = bytearray()
        self._gram = self.new_recognizer(True) if self.use_grammar else None
        self._open = self.new_recognizer(False)

    def feed(self, pcm: bytes) -> None:
        if not pcm:
            return
        self._buffer.extend(pcm)
        if self._gram is not None:
            try:
                self._gram.AcceptWaveform(pcm)
            except Exception:
                self._gram = None

    def finish(self) -> dict:
        """Return what was heard, the parsed command and timing per pass."""
        out = {"grammar_text": "", "open_text": "", "text": "", "path": "grammar",
               "ms_grammar": 0.0, "ms_open": 0.0, "cmd": nlp.Command(nlp.NONE)}
        pcm = bytes(self._buffer)
        if not pcm:
            return out

        # The open-vocabulary pass is the accurate one: a constrained grammar
        # happily "hears" a command inside ordinary speech ("اكتب مرحبا بيك"
        # came back as "كتم"), so it is only a fallback for when the open
        # transcript parses to nothing at all.
        t0 = time.perf_counter()
        try:
            rec = self.new_recognizer(False)
            for i in range(0, len(pcm), 8000):
                rec.AcceptWaveform(pcm[i:i + 8000])
            out["open_text"] = json.loads(rec.FinalResult()).get("text", "")
        except Exception:
            out["open_text"] = ""
        out["ms_open"] = (time.perf_counter() - t0) * 1000

        cmd = nlp.parse(out["open_text"])
        if cmd.ok:
            out.update(text=out["open_text"], cmd=cmd, path="open")
            return out

        if self._gram is not None:
            t0 = time.perf_counter()
            try:
                out["grammar_text"] = json.loads(self._gram.FinalResult()).get("text", "")
            except Exception:
                out["grammar_text"] = ""
            out["ms_grammar"] = (time.perf_counter() - t0) * 1000
            gcmd = nlp.parse(out["grammar_text"])
            clean = "[unk]" not in out["grammar_text"]
            if gcmd.ok and clean and (gcmd.kind not in nlp.NEEDS_ARG or gcmd.arg):
                out.update(text=out["grammar_text"], cmd=gcmd, path="grammar")
                return out

        out["cmd"] = cmd
        out["text"] = out["open_text"] or out["grammar_text"]
        out["path"] = "open"
        return out

    # -- helpers -------------------------------------------------------
    def new_recognizer(self, grammar: bool = False):
        """vosk only accepts a third argument when it is a real grammar string."""
        if grammar:
            return KaldiRecognizer(self.model, SAMPLE_RATE, self._grammar)
        return KaldiRecognizer(self.model, SAMPLE_RATE)

    def recognize_pcm(self, pcm: bytes, grammar: bool = False) -> tuple[str, float]:
        self.load()
        t0 = time.perf_counter()
        rec = self.new_recognizer(grammar)
        for i in range(0, len(pcm), 8000):
            rec.AcceptWaveform(pcm[i:i + 8000])
        text = json.loads(rec.FinalResult()).get("text", "")
        return text, (time.perf_counter() - t0) * 1000

    def recognize_wav(self, path: str | Path, grammar: bool = False) -> tuple[str, float]:
        with wave.open(str(path), "rb") as wf:
            if wf.getframerate() != SAMPLE_RATE or wf.getnchannels() != 1:
                raise AsrError("wav must be 16 kHz mono PCM")
            pcm = wf.readframes(wf.getnframes())
        return self.recognize_pcm(pcm, grammar=grammar)


def read_wav(path: str | Path) -> bytes:
    with wave.open(str(path), "rb") as wf:
        return wf.readframes(wf.getnframes())
