"""Everything the app can actually do on Windows."""
from __future__ import annotations

import os
import subprocess
import threading
import time
from pathlib import Path

from . import platform_win as pw
from . import search as search_mod

try:
    import psutil
except Exception:  # pragma: no cover
    psutil = None


def _home_dir(name: str, fallback: str) -> Path:
    candidate = Path.home() / name
    if candidate.is_dir():
        return candidate
    alt = Path.home() / fallback
    return alt if alt.is_dir() else Path.home()


def pictures_dir() -> Path:
    return _home_dir("Pictures", "صور")


def videos_dir() -> Path:
    return _home_dir("Videos", "فيديوهات")


class ItemsIndex:
    """Cached fuzzy-search index over Desktop, Documents, Downloads, Start Menu."""

    def __init__(self, cfg, log, max_age: float = 600.0):
        self.cfg = cfg
        self.log = log
        self.max_age = max_age
        self.items: list[search_mod.Item] = []
        self.scanned_at = 0.0
        self._lock = threading.Lock()
        self.scan_ms = 0.0

    def refresh(self) -> int:
        roots = search_mod.default_roots(self.cfg.get("search_folders") or [])
        t0 = time.perf_counter()
        items = search_mod.scan(roots, max_depth=int(self.cfg.get("search_depth", 3)),
                                limit=int(self.cfg.get("scan_limit", 8000)))
        self.scan_ms = (time.perf_counter() - t0) * 1000
        with self._lock:
            self.items = items
            self.scanned_at = time.time()
        self.log.info("index_refreshed", items=len(items), roots=len(roots),
                      ms=round(self.scan_ms, 1))
        return len(items)

    def refresh_async(self) -> None:
        threading.Thread(target=self.refresh, daemon=True, name="index").start()

    def get(self) -> list[search_mod.Item]:
        if not self.items or (time.time() - self.scanned_at) > self.max_age:
            self.refresh()
        with self._lock:
            return list(self.items)

    def find(self, query: str):
        return search_mod.best_match(query, self.get())


class ScreenRecorder(threading.Thread):
    def __init__(self, out_path: Path, fps: int = 12):
        super().__init__(daemon=True, name="recorder")
        self.out_path = out_path
        self.fps = fps
        self.stop_event = threading.Event()
        self.error = ""
        self.frames = 0

    def run(self) -> None:
        try:
            import mss
            import imageio_ffmpeg
        except Exception as exc:
            self.error = f"missing module: {exc}"
            return
        try:
            with mss.mss() as sct:
                monitor = sct.monitors[1]
                width = monitor["width"] // 2 * 2
                height = monitor["height"] // 2 * 2
                ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
                cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo",
                       "-pix_fmt", "rgb24", "-s", f"{width}x{height}",
                       "-r", str(self.fps), "-i", "-", "-an",
                       "-c:v", "libx264", "-preset", "veryfast",
                       "-pix_fmt", "yuv420p", str(self.out_path)]
                proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                        stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL)
                interval = 1.0 / self.fps
                while not self.stop_event.is_set():
                    t0 = time.perf_counter()
                    shot = sct.grab(monitor)
                    frame = shot.rgb[:width * height * 3]
                    try:
                        proc.stdin.write(frame)
                    except Exception:
                        break
                    self.frames += 1
                    delay = interval - (time.perf_counter() - t0)
                    if delay > 0:
                        time.sleep(delay)
                try:
                    proc.stdin.close()
                except Exception:
                    pass
                proc.wait(timeout=60)
        except Exception as exc:
            self.error = str(exc)


class ActionRunner:
    def __init__(self, cfg, log, speaker, index: ItemsIndex):
        self.cfg = cfg
        self.log = log
        self.speaker = speaker
        self.index = index
        self.recorder: ScreenRecorder | None = None
        self.pending_power: dict | None = None

    # -- opening -------------------------------------------------------
    def open_target(self, query: str):
        item, score = self.index.find(query)
        if item is None:
            self.log.warn("open_no_match", query=query)
            return False, "err_nomatch", query
        try:
            os.startfile(item.path)  # noqa: S606 - intentional shell open
            self.log.info("opened", name=item.name, path=item.path,
                          score=round(score, 2))
            return True, "ok_open", item.name
        except Exception as exc:
            self.log.error("open_failed", name=item.name, error=str(exc))
            return False, "err_failed", item.name

    # -- typing / searching -------------------------------------------
    def type_text(self, text: str):
        if not text:
            return False, "err_unknown", ""
        pw.type_text(text)
        self.log.info("typed", chars=len(text))
        return True, "ok_type", text

    def search_web(self, query: str):
        if not query:
            return False, "err_unknown", ""
        from urllib.parse import quote_plus
        try:
            os.startfile("https://www.google.com/search?q=" + quote_plus(query))  # noqa: S606
            self.log.info("web_search", query=query)
            return True, "ok_search", query
        except Exception as exc:
            self.log.error("web_search_failed", error=str(exc))
            return False, "err_failed", query

    # -- closing -------------------------------------------------------
    def close_foreground(self, hwnd: int | None = None):
        target = hwnd or pw.foreground_window()
        ok = pw.close_window(target)
        self.log.info("close_window", hwnd=target, ok=ok)
        return (True, "ok_close", "") if ok else (False, "err_failed", "")

    def close_app(self, query: str):
        if psutil is None:
            return self.close_foreground()
        wanted = (query or "").strip().lower()
        if not wanted:
            return self.close_foreground()
        from .arabic import token_sim
        hits = []
        for proc in psutil.process_iter(["name", "pid"]):
            name = (proc.info.get("name") or "").lower()
            if not name:
                continue
            stem = Path(name).stem
            if wanted == stem or wanted in stem or token_sim(wanted, stem) >= 0.8:
                hits.append(proc)
        if not hits:
            item, _score = self.index.find(query)
            if item is not None:
                return self.close_app(Path(item.name).stem)
            self.log.warn("close_no_match", query=query)
            return False, "err_nomatch", query
        closed = 0
        for proc in hits:
            try:
                proc.terminate()
                closed += 1
            except Exception:
                try:
                    proc.kill()
                    closed += 1
                except Exception:
                    pass
        self.log.info("closed_app", query=query, closed=closed)
        return (True, "ok_close", query) if closed else (False, "err_failed", query)

    # -- screenshots / recording --------------------------------------
    def screenshot(self):
        try:
            from PIL import ImageGrab
        except Exception as exc:
            return False, "err_failed", str(exc)
        try:
            folder = pictures_dir() / "DevProVoice"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / time.strftime("shot_%Y%m%d_%H%M%S.png")
            img = ImageGrab.grab(all_screens=True)
            img.save(path, "PNG")
            self.log.info("screenshot", path=str(path), size=list(img.size))
            return True, "ok_screenshot", str(path)
        except Exception as exc:
            self.log.error("screenshot_failed", error=str(exc))
            return False, "err_failed", str(exc)

    def record_start(self):
        if self.recorder is not None and self.recorder.is_alive():
            return True, "ok_rec_start", "already"
        folder = videos_dir() / "DevProVoice"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / time.strftime("rec_%Y%m%d_%H%M%S.mp4")
        self.recorder = ScreenRecorder(path)
        self.recorder.start()
        self.log.info("record_start", path=str(path))
        return True, "ok_rec_start", str(path)

    def record_stop(self):
        if self.recorder is None or not self.recorder.is_alive():
            self.recorder = None
            return False, "err_failed", "not recording"
        self.recorder.stop_event.set()
        self.recorder.join(timeout=20)
        path = str(self.recorder.out_path)
        frames = self.recorder.frames
        error = self.recorder.error
        self.recorder = None
        self.log.info("record_stop", path=path, frames=frames, error=error)
        return (True, "ok_rec_stop", path) if not error else (False, "err_failed", error)

    # -- volume --------------------------------------------------------
    def volume(self, direction: str):
        if direction == "up":
            pw.press_media_key(pw.VK_VOLUME_UP, 8)
            key = "ok_vol_up"
        elif direction == "down":
            pw.press_media_key(pw.VK_VOLUME_DOWN, 8)
            key = "ok_vol_down"
        else:
            pw.press_media_key(pw.VK_VOLUME_MUTE, 1)
            key = "ok_mute"
        self.log.info("volume", direction=direction)
        return True, key, ""

    # -- power ---------------------------------------------------------
    def ask_power(self, kind: str):
        self.pending_power = {"kind": kind, "at": time.time()}
        self.log.info("power_pending", kind=kind)
        return True, "ask_power" if kind == "off" else "ask_restart", ""

    def confirm_power(self):
        pending = self.pending_power
        self.pending_power = None
        if not pending:
            return False, "err_unknown", ""
        kind = pending["kind"]
        flag = "/s" if kind == "off" else "/r"
        try:
            subprocess.Popen(["shutdown", flag, "/t", "10",
                              "/c", "DevPro Voice"], shell=False)
            self.log.info("power_scheduled", kind=kind)
            return True, "ok_power" if kind == "off" else "ok_restart_soon", ""
        except Exception as exc:
            self.log.error("power_failed", error=str(exc))
            return False, "err_failed", str(exc)

    def abort_power(self):
        self.pending_power = None
        try:
            subprocess.Popen(["shutdown", "/a"], shell=False)
        except Exception:
            pass
        self.log.info("power_cancelled")
        return True, "ok_cancel", ""
