"""Small JSON-lines logger with an in-memory ring for the UI panel."""
from __future__ import annotations

import json
import threading
import time
from collections import deque
from pathlib import Path

from .config import data_dir


class Log:
    def __init__(self, name: str = "devpro-voice", keep: int = 400):
        self.entries: deque[dict] = deque(maxlen=keep)
        self.lock = threading.Lock()
        self.path = data_dir() / "logs" / f"{name}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def add(self, level: str, event: str, **fields) -> dict:
        entry = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "level": level,
                 "event": event, **fields}
        with self.lock:
            self.entries.append(entry)
            try:
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            except OSError:
                pass
        return entry

    def info(self, event: str, **fields) -> dict:
        return self.add("info", event, **fields)

    def warn(self, event: str, **fields) -> dict:
        return self.add("warn", event, **fields)

    def error(self, event: str, **fields) -> dict:
        return self.add("error", event, **fields)

    def recent(self, limit: int = 200) -> list[dict]:
        with self.lock:
            return list(self.entries)[-limit:]

    def export(self, target: Path) -> Path:
        lines = []
        for entry in self.recent(400):
            stamp = entry.get("ts", "")
            rest = {k: v for k, v in entry.items() if k != "ts"}
            lines.append(f"{stamp}  " + json.dumps(rest, ensure_ascii=False))
        target.write_text("\n".join(lines), encoding="utf-8")
        return target


LOG = Log()
