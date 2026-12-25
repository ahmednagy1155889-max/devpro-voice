"""Microphone capture with sounddevice (PortAudio bundled in the wheel)."""
from __future__ import annotations

import threading

try:
    import sounddevice as sd
except Exception:  # pragma: no cover - import guard for tests
    sd = None

SAMPLE_RATE = 16000
BLOCK = 480  # 30 ms at 16 kHz


class MicError(RuntimeError):
    pass


class MicCapture:
    def __init__(self, samplerate: int = SAMPLE_RATE, blocksize: int = BLOCK):
        self.samplerate = samplerate
        self.blocksize = blocksize
        self._stream = None
        self._chunks: list[bytes] = []
        self._lock = threading.Lock()
        self.on_chunk = None  # optional callback(bytes) for live streaming

    @property
    def recording(self) -> bool:
        return self._stream is not None

    def _callback(self, indata, frames, time_info, status):  # noqa: ARG002
        data = bytes(indata)
        with self._lock:
            self._chunks.append(data)
        if self.on_chunk:
            try:
                self.on_chunk(data)
            except Exception:
                pass

    def start(self) -> None:
        if sd is None:
            raise MicError("sounddevice is not installed")
        with self._lock:
            self._chunks = []
        try:
            self._stream = sd.RawInputStream(
                samplerate=self.samplerate, blocksize=self.blocksize,
                dtype="int16", channels=1, callback=self._callback)
            self._stream.start()
        except Exception as exc:  # no mic, exclusive access, ...
            self._stream = None
            raise MicError(str(exc)) from exc

    def stop(self) -> bytes:
        stream, self._stream = self._stream, None
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception:
                pass
        with self._lock:
            data = b"".join(self._chunks)
            self._chunks = []
        return data

    @staticmethod
    def devices() -> list[str]:
        if sd is None:
            return []
        try:
            return [d["name"] for d in sd.query_devices() if d.get("max_input_channels")]
        except Exception:
            return []
