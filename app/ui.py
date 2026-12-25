"""Dark Arabic UI: floating voice bar, settings, logs."""
from __future__ import annotations

import os
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox

from . import icons, nlp, vision
from .actions import ActionRunner, ItemsIndex
from .asr import VoskASR
from .audio import MicCapture, MicError
from .config import APP_NAME, asset_path
from .logger import LOG
from .platform_win import HotkeyWatcher, focus_window, foreground_window, set_dpi_aware
from .tts import Speaker

try:  # proper Arabic shaping for Tk
    import arabic_reshaper
    from bidi.algorithm import get_display

    def ar(text: str) -> str:
        try:
            return get_display(arabic_reshaper.reshape(str(text)))
        except Exception:
            return str(text)
except Exception:  # pragma: no cover
    def ar(text: str) -> str:
        return str(text)


C = {
    "bg": "#0B1220", "panel": "#0E1726", "panel2": "#132038", "line": "#1E2E4A",
    "text": "#E7EEF9", "muted": "#7E90AC", "teal": "#14B8A6", "teal2": "#2DD4BF",
    "amber": "#F59E0B", "red": "#EF4444", "green": "#22C55E",
}

# spoken + shown text per result key
SPEECH = {
    "ok_open": "فتحت {d}",
    "ok_type": "كتبت الكلام",
    "ok_search": "فتحت البحث",
    "ok_screenshot": "خدت سكرين شوت",
    "ok_close": "قفلت {d}",
    "ok_vol_up": "علّيت الصوت",
    "ok_vol_down": "وطّيت الصوت",
    "ok_mute": "كتمت الصوت",
    "ok_rec_start": "بدأت التسجيل، قول وقف التسجيل لما تخلص",
    "ok_rec_stop": "وقفت التسجيل وحفظت الفيديو",
    "ask_power": "متأكد إنك عايز تقفل الجهاز؟ قول نعم أو إلغاء",
    "ask_restart": "متأكد إنك عايز تعمل ريستارت؟ قول نعم أو إلغاء",
    "ok_power": "هقفل الجهاز بعد عشر ثواني، قول إلغاء لو مش عايز",
    "ok_restart_soon": "هعمل ريستارت بعد عشر ثواني، قول إلغاء لو مش عايز",
    "ok_cancel": "تمام، لغيت",
    "err_heard": "مش سامعك، جرب تاني",
    "err_unknown": "مش فاهم الأمر",
    "err_nomatch": "مش لاقي حاجة بالاسم ده",
    "err_failed": "حصلت مشكلة وأنا بنفذ الأمر",
    "ok_vision": "خلاص عملت الخطوة",
    "err_vision": "محاولة الذكاء الاصطناعي فشلت",
}

COMMAND_AR = {
    "open": "فتح", "type": "كتابة", "search": "بحث", "close_app": "قفل برنامج",
    "close_window": "قفل نافذة", "screenshot": "سكرين شوت",
    "record_start": "تسجيل شاشة", "record_stop": "وقف تسجيل", "vol_up": "علي الصوت",
    "vol_down": "وطي الصوت", "mute": "كتم", "power_off": "قفل الجهاز",
    "restart": "ريستارت", "cancel": "إلغاء", "yes": "نعم", "no": "لا", "none": "",
}

HOTKEYS = ["ctrl+space", "ctrl+alt+space", "ctrl+shift+space", "alt+space", "f9"]
MODELS = [
    ("models/vosk-model-small-ar-tn-0.1-linto", "سريع (مضمّن، 158 ميجا)"),
    ("models/vosk-model-ar-mgb2-0.4", "أدق (MGB2، 318 ميجا - لازم تحمّله)"),
]


def f(size: int = 10, weight: str = "normal"):
    return ("Segoe UI", size, weight)


class DevVoiceApp(tk.Tk):
    def __init__(self, cfg, headless: bool = False):
        super().__init__()
        self.headless = headless
        set_dpi_aware()
        self.cfg = cfg
        self.log = LOG
        self.state_name = "idle"
        self.last_hwnd = 0
        self._level = 0.0
        self._phase = 0.0
        self._vision_stop = False
        self._busy = False
        self._t_press = 0.0
        self._settings_window = None
        self._logs_window = None
        self._tray = None

        self.speaker = Speaker(enabled=bool(cfg.get("speak_confirmations")),
                              phrases_dir=asset_path("phrases"))
        self.index = ItemsIndex(cfg, self.log)
        self.runner = ActionRunner(cfg, self.log, self.speaker, self.index)
        self.asr = VoskASR(cfg.model_path(), use_grammar=bool(cfg.get("use_grammar")))
        self.mic = MicCapture()
        self.mic.on_chunk = self._on_chunk

        self._build_window()
        self._build_ui()
        self._bind_hotkey()
        self._start_services()
        self.after(120, self._tick)

    # ---------------------------------------------------------------- window
    def _build_window(self) -> None:
        self.W, self.H = 430, 286
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=C["bg"])
        sw = self.winfo_screenwidth()
        sh = self.winfo_screenheight()
        x = max(20, (sw - self.W) // 2)
        y = max(20, sh - self.H - 90)
        self.geometry(f"{self.W}x{self.H}+{x}+{y}")
        try:
            icon = icons.app_image(64)
            self._icon_image = icon
            self.iconphoto(False, tk.PhotoImage(data=_png_b64(icon)))
        except Exception:
            pass

    def _build_ui(self) -> None:
        self.canvas = tk.Canvas(self, width=self.W, height=self.H, bg=C["bg"],
                                highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        cv = self.canvas

        # frame + top accent line
        icons.rounded_rect(cv, 1, 1, self.W - 1, self.H - 1, 16,
                           fill=C["bg"], outline=C["line"], width=1)
        cv.create_line(18, 1, self.W - 18, 1, fill=C["teal"], width=2)

        # top bar
        self.dot = icons.dot(cv, 24, 21, 4, C["teal"])
        cv.create_text(40, 21, text="DevPro Voice", fill=C["text"], anchor="w",
                       font=f(10, "bold"))
        icons.rounded_rect(cv, 268, 11, 372, 31, 9, fill=C["panel2"],
                           outline=C["line"], width=1)
        self.hotkey_text = cv.create_text(320, 21, text=self.cfg.get("hotkey", "ctrl+space"),
                                          fill=C["muted"], font=f(8))
        marker = len(cv.find_all())
        icons.cross(cv, 400, 21, 12, C["muted"], 1.8)
        self._tag_new("btn_close", marker)
        cv.tag_bind("btn_close", "<Button-1>", lambda _e: self._hide_to_tray())

        # mic button
        self.mic_ring = cv.create_oval(26, 64, 106, 144, outline=C["line"], width=2)
        self.mic_body = cv.create_oval(36, 74, 96, 134, fill=C["panel2"],
                                       outline=C["panel2"])
        marker = len(cv.find_all())
        icons.mic(cv, 66, 100, 34, C["teal2"], 2.0)
        self._tag_new("btn_mic", marker)
        cv.tag_bind("btn_mic", "<Button-1>", lambda _e: self._click_mic())

        # heard / action / status: canvas text items that are recreated on every
        # change. A text item created empty and then reconfigured never repaints
        # on an opaque window, which left the bar looking blank.
        self.heard_id = self.action_id = self.status_id = None
        self._heard(" ")
        self._action(" ")
        self._status(" ")

        # waveform
        self.wave_ids = []
        for i in range(46):
            x = 26 + i * 8.2
            self.wave_ids.append(cv.create_line(x, 172, x, 172, fill=C["line"],
                                                width=3, capstyle="round"))

        # text command entry
        self.entry_var = tk.StringVar()
        self.entry = tk.Entry(self, textvariable=self.entry_var, bg=C["panel2"],
                              fg=C["text"], insertbackground=C["teal"], relief="flat",
                              font=f(10), highlightthickness=1,
                              highlightbackground=C["line"], highlightcolor=C["teal"])
        self.entry.place(x=26, y=196, width=378, height=30)
        self.entry.bind("<Return>", lambda _e: self._submit_text())
        self.entry.insert(0, ar("اكتب أمرك هنا واضغط Enter"))
        self.entry.configure(fg=C["muted"])
        self._placeholder = True
        self.entry.bind("<FocusIn>", self._clear_placeholder)
        self.entry.bind("<FocusOut>", self._restore_placeholder)

        # bottom bar
        self.model_label = None
        self._footer(" ")
        marker = len(cv.find_all())
        icons.gear(cv, 330, 252, 16, C["muted"], 1.8)
        self._tag_new("btn_settings", marker)
        marker = len(cv.find_all())
        icons.lines(cv, 364, 252, 15, C["muted"], 1.8)
        self._tag_new("btn_logs", marker)
        marker = len(cv.find_all())
        icons.spark(cv, 398, 252, 17, C["muted"], 1.6)
        self.spark_ids = cv.find_all()[marker:]
        self._tag_new("btn_vision", marker)
        cv.tag_bind("btn_settings", "<Button-1>", lambda _e: self.open_settings())
        cv.tag_bind("btn_logs", "<Button-1>", lambda _e: self.open_logs())
        cv.tag_bind("btn_vision", "<Button-1>", lambda _e: self.toggle_phase2())

        # drag / escape hatch when the tray is unavailable
        self.bind("<Escape>", lambda _e: self.shutdown())
        cv.bind("<Button-1>", self._drag_start)
        cv.bind("<B1-Motion>", self._drag_move)

    # --------------------------------------------------------------- services
    def _start_services(self) -> None:
        def prepare():
            try:
                ms = self.asr.load()
                self.log.info("model_loaded", ms=round(ms), path=str(self.asr.model_dir))
                self._ui(lambda: self._status(f"الموديل جاهز ({ms/1000:.1f} ثانية)"))
            except Exception as exc:
                self.log.error("model_failed", error=str(exc))
                self._ui(lambda: self._status("الموديل مش موجود - شوف الإعدادات"))
            mode = self.speaker.prepare()
            self.log.info("tts_ready", mode=mode, voice=self.speaker.voice_name)
            self._ui(self._refresh_model_label)
            self.index.refresh_async()
            self.speaker.say("DevPro Voice جاهز. اضغط كنترول و سبيس واتكلم", "ok_startup")

        threading.Thread(target=prepare, daemon=True, name="prepare").start()
        if not self.headless:
            self._start_tray()

    def _bind_hotkey(self) -> None:
        if getattr(self, "hotkey_watcher", None):
            self.hotkey_watcher.stop()
        try:
            self.hotkey_watcher = HotkeyWatcher(str(self.cfg.get("hotkey")),
                                                self._on_press, self._on_release)
            self.hotkey_watcher.start()
        except Exception as exc:
            self.log.error("hotkey_failed", error=str(exc))
            self.hotkey_watcher = None

    # ------------------------------------------------------------------ audio
    def _on_press(self) -> None:
        if self._busy:
            return
        self.last_hwnd = foreground_window()
        self._t_press = time.perf_counter()
        try:
            self.asr.begin()
        except Exception as exc:  # missing model, missing vosk, ...
            self.log.error("asr_failed", error=str(exc))
            self._ui(lambda: self._status("موديل الصوت مش جاهز - افتح الإعدادات"))
            self.speaker.say("", "err_failed")
            return
        try:
            self.mic.start()
        except MicError as exc:
            self.log.error("mic_failed", error=str(exc))
            self._ui(lambda: self._status("الميكروفون مش شغال"))
            self.speaker.say("", "err_heard")
            return
        self._ui(lambda: self._set_state("recording"))
        self._ui(lambda: self._status("بسمعك... سيب لما تخلص كلام"))

    def _on_chunk(self, data: bytes) -> None:
        try:
            self.asr.feed(data)
        except Exception:
            pass
        # rough level for the waveform
        if data:
            step = max(1, len(data) // 64)
            sample = data[::step]
            acc = sum(abs(b - 128) for b in sample[:48]) / 48 / 128
            self._level = min(1.0, self._level * 0.55 + acc * 2.2)

    def _on_release(self) -> None:
        if self._busy:
            return
        pcm = self.mic.stop()
        t_release = time.perf_counter()
        self._level = 0.0
        self._ui(lambda: self._set_state("thinking"))
        if len(pcm) < 8000:  # shorter than ~0.25 s
            self._ui(lambda: self._status("ماسمعتش حاجة، جرب تاني"))
            self._ui(lambda: self._set_state("idle"))
            return
        threading.Thread(target=self._process, args=(pcm, t_release),
                         daemon=True, name="process").start()

    def _process(self, pcm: bytes, t_release: float) -> None:
        self._busy = True
        try:
            res = self.asr.finish()
            t_action = time.perf_counter()
            latency = (t_action - t_release) * 1000
            self.log.info("heard", text=res["text"], grammar=res["grammar_text"],
                          open=res["open_text"], path=res["path"],
                          ms_grammar=round(res["ms_grammar"], 1),
                          ms_open=round(res["ms_open"], 1),
                          kind=res["cmd"].kind, arg=res["cmd"].arg,
                          score=res["cmd"].score, release_to_action=round(latency, 1))
            self._ui(lambda: self._show_heard(res, latency))
            self._dispatch(res, latency)
        except Exception as exc:
            self.log.error("process_failed", error=str(exc))
            self._ui(lambda: self._status(f"خطأ: {exc}"))
        finally:
            self._busy = False
            self._ui(lambda: self._set_state("idle"))

    def _show_heard(self, res: dict, latency: float) -> None:
        text = res["text"] or ""
        self._heard(text or "(مفيش كلام)")
        self._status(f"{latency:.0f} مللي ثانية · {COMMAND_AR.get(res['cmd'].kind, '')}")

    def _canvas_text(self, attr: str, x: int, y: int, text: str, **kw) -> None:
        text = ar(text) if (text or "").strip() else " "
        old = getattr(self, attr, None)
        if old is not None:
            try:
                self.canvas.delete(old)
            except Exception:
                pass
        setattr(self, attr, self.canvas.create_text(x, y, text=text or " ", **kw))

    def _heard(self, text: str) -> None:
        self._canvas_text("heard_id", 414, 60, text, anchor="ne", fill=C["text"],
                          font=f(13), width=300, justify="right")

    def _action(self, text: str, ok: bool = True) -> None:
        self._canvas_text("action_id", 414, 108, text, anchor="ne",
                          fill=C["teal2"] if ok else C["red"], font=f(9),
                          width=300, justify="right")

    def _status(self, text: str) -> None:
        self._canvas_text("status_id", 414, 132, text, anchor="ne", fill=C["muted"],
                          font=f(8), width=300, justify="right")

    def _footer(self, text: str) -> None:
        self._canvas_text("model_label", 26, 252, text, anchor="w", fill=C["muted"],
                          font=f(8))

    def _tag_new(self, tag: str, marker: int) -> None:
        for item in self.canvas.find_all()[marker:]:
            self.canvas.addtag_withtag(tag, item)

    def _set_state(self, state: str) -> None:
        self.state_name = state
        colors = {"idle": C["teal"], "recording": C["teal2"], "thinking": C["amber"],
                  "error": C["red"], "vision": C["teal2"]}
        color = colors.get(state, C["teal"])
        try:
            self.canvas.itemconfigure(self.dot, fill=color)
            self.canvas.itemconfigure(self.mic_ring,
                                      outline=color if state != "idle" else C["line"])
        except Exception:
            pass

    # --------------------------------------------------------------- dispatch
    def _dispatch(self, res: dict, latency: float = 0.0) -> None:
        cmd = res["cmd"]
        pending = self.runner.pending_power
        if pending and cmd.kind in (nlp.YES, nlp.NO, nlp.CANCEL):
            if cmd.kind == nlp.YES:
                self._finish(*self.runner.confirm_power())
            else:
                self._finish(*self.runner.abort_power())
            return

        kind = cmd.kind
        if kind == nlp.NONE:
            if self.cfg.get("phase2_enabled") and res.get("text"):
                self._run_vision(res["text"])
            else:
                self._finish(False, "err_unknown", res.get("text", ""))
            return
        if kind == nlp.OPEN:
            self._finish(*self.runner.open_target(cmd.arg))
        elif kind == nlp.TYPE:
            if self.last_hwnd:
                focus_window(self.last_hwnd)
            self._finish(*self.runner.type_text(cmd.arg))
        elif kind == nlp.SEARCH:
            self._finish(*self.runner.search_web(cmd.arg))
        elif kind == nlp.CLOSE_WINDOW:
            self._finish(*self.runner.close_foreground(self.last_hwnd))
        elif kind == nlp.CLOSE_APP:
            self._finish(*self.runner.close_app(cmd.arg))
        elif kind == nlp.SCREENSHOT:
            self._finish(*self.runner.screenshot())
        elif kind == nlp.RECORD_START:
            self._finish(*self.runner.record_start())
        elif kind == nlp.RECORD_STOP:
            self._finish(*self.runner.record_stop())
        elif kind == nlp.VOL_UP:
            self._finish(*self.runner.volume("up"))
        elif kind == nlp.VOL_DOWN:
            self._finish(*self.runner.volume("down"))
        elif kind == nlp.MUTE:
            self._finish(*self.runner.volume("mute"))
        elif kind == nlp.POWER_OFF:
            self._finish(*self.runner.ask_power("off"))
        elif kind == nlp.RESTART:
            self._finish(*self.runner.ask_power("restart"))
        elif kind == nlp.CANCEL:
            self._finish(True, "ok_cancel", "")
        else:
            self._finish(False, "err_unknown", "")

    def _finish(self, ok: bool, key: str, detail: str = "") -> None:
        template = SPEECH.get(key, "")
        text = template.format(d=detail or "") if "{d}" in template else template
        spoken = text
        if ok and key == "ok_open" and detail:
            spoken = f"فتحت {detail}"
        self._ui(lambda: self._action(spoken or detail or "", ok))
        if self.speaker.mode == "sapi" and spoken:
            self.speaker.say(spoken, key)  # SAPI needs logical order, not shaped text
        else:
            self.speaker.say("", key)
        if not ok:
            self._ui(lambda: self._set_state("error"))
            self._ui(lambda: self.after(900, lambda: self._set_state("idle")))

    # ------------------------------------------------------------------ input
    def _click_mic(self) -> None:
        if self.state_name == "recording":
            self._on_release()
        else:
            self._on_press()

    def _submit_text(self) -> None:
        text = self.entry_var.get().strip()
        if not text or text == ar("اكتب أمرك هنا واضغط Enter"):
            return
        cmd = nlp.parse(text)
        res = {"text": text, "grammar_text": text, "open_text": text,
               "path": "typed", "ms_grammar": 0.0, "ms_open": 0.0, "cmd": cmd}
        self._show_heard(res, 0.0)
        threading.Thread(target=self._dispatch, args=(res, 0.0), daemon=True).start()
        self.entry_var.set("")

    def _clear_placeholder(self, _event=None) -> None:
        if self._placeholder:
            self._placeholder = False
            self.entry.delete(0, "end")
            self.entry.configure(fg=C["text"])

    def _restore_placeholder(self, _event=None) -> None:
        if not self.entry_var.get().strip():
            self._placeholder = True
            self.entry.insert(0, ar("اكتب أمرك هنا واضغط Enter"))
            self.entry.configure(fg=C["muted"])

    # ------------------------------------------------------------------ vision
    def toggle_phase2(self) -> None:
        enabled = not bool(self.cfg.get("phase2_enabled"))
        self.cfg["phase2_enabled"] = enabled
        self.cfg.save()
        self._status("الذكاء الاصطناعي: شغال (أبطأ)" if enabled else "الذكاء الاصطناعي: مقفول")
        for item in self.spark_ids:
            self.canvas.itemconfigure(item,
                                      outline=C["teal2"] if enabled else C["muted"])

    def _run_vision(self, goal: str) -> None:
        key = str(self.cfg.get("groq_key") or "").strip()
        if not key:
            self._finish(False, "err_vision", "")
            self._status("حط مفتاح Groq في الإعدادات الأول")
            return
        self._vision_stop = False
        self._set_state("vision")
        self._status("بحاول أفهم الشاشة... (أبطأ من الأوامر العادية)")
        threading.Thread(target=self._vision_worker, args=(goal, key),
                         daemon=True).start()

    def _vision_worker(self, goal: str, key: str) -> None:
        try:
            png = vision.capture_png()
            result = vision.analyze(png, key, goal,
                                    str(self.cfg.get("groq_model") or vision.DEFAULT_MODEL))
            self.log.info("vision_result", goal=goal, action=result.get("action"),
                          reason=result.get("reason"), ms=result.get("ms"))
            action = (result.get("action") or "").lower()
            if action in ("click", "type", "key"):
                self._ui(lambda: self._show_cursor(result))
                if self._vision_stop:
                    self._ui(lambda: self._status("اتلغى"))
                    return
                desc = vision.perform(result)
                self.log.info("vision_performed", desc=desc)
                self._ui(lambda: self._status(desc))
                self._finish(True, "ok_vision", "")
            elif action == "done":
                self._ui(lambda: self._status("الهدف اتحقق خلاص"))
                self._finish(True, "ok_vision", "")
            else:
                self._ui(lambda: self._status(str(result.get("reason") or "مش قادر")))
                self._finish(False, "err_vision", "")
        except Exception as exc:
            self.log.error("vision_failed", error=str(exc))
            self._finish(False, "err_vision", "")
        finally:
            self._ui(lambda: self._set_state("idle"))

    def _show_cursor(self, result: dict) -> None:
        try:
            x, y = int(result.get("x", 0)), int(result.get("y", 0))
        except (TypeError, ValueError):
            return
        try:
            top = tk.Toplevel(self)
            top.overrideredirect(True)
            top.attributes("-topmost", True)
            top.geometry(f"56x56+{max(0, x - 28)}+{max(0, y - 28)}")
            top.configure(bg=C["bg"])
            cv = tk.Canvas(top, width=56, height=56, bg=C["bg"], highlightthickness=0)
            cv.pack()
            cv.create_oval(6, 6, 50, 50, outline=C["teal2"], width=3)
            cv.create_line(28, 14, 28, 42, fill=C["teal2"], width=2)
            cv.create_line(14, 28, 42, 28, fill=C["teal2"], width=2)
            top.after(1200, top.destroy)
        except Exception:
            pass

    # ------------------------------------------------------------------- misc
    def _tick(self) -> None:
        try:
            self._phase += 0.28
            import math
            recording = self.state_name == "recording"
            for i, item in enumerate(self.wave_ids):
                base = 3 if not recording else 4
                amp = 16 * (self._level ** 0.6 if recording else 0.12)
                h = base + abs(math.sin(self._phase + i * 0.42)) * amp
                x = 26 + i * 8.2
                self.canvas.coords(item, x, 172 - h / 2, x, 172 + h / 2)
                self.canvas.itemconfigure(item,
                                          fill=C["teal2"] if recording else C["line"])
        except Exception:
            pass
        self.after(60, self._tick)

    def _refresh_model_label(self) -> None:
        fast = "mgb2" not in self.asr.model_dir.name.lower()
        model = "موديل سريع" if fast else "موديل أدق"
        tts = "صوت عربي" if self.speaker.mode == "sapi" else "أصوات جاهزة"
        hotkey = str(self.cfg.get("hotkey")).replace("ctrl", "Ctrl").replace("space", "Space")
        self._footer(f"{model} · {tts} · {hotkey}")

    def _drag_start(self, event) -> None:
        self._drag = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _drag_move(self, event) -> None:
        if not hasattr(self, "_drag"):
            return
        dx, dy = self._drag
        self.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")

    def _ui(self, fn) -> None:
        try:
            self.after(0, fn)
        except Exception:
            pass

    def _hide_to_tray(self) -> None:
        self.withdraw()

    def show_window(self) -> None:
        self.deiconify()
        self.attributes("-topmost", True)

    def _start_tray(self) -> None:
        try:
            import pystray
        except Exception:
            return

        def run():
            menu = pystray.Menu(
                pystray.MenuItem(ar("افتح"), lambda *_: self._ui(self.show_window),
                                 default=True),
                pystray.MenuItem(ar("إعدادات"), lambda *_: self._ui(self.open_settings)),
                pystray.MenuItem(ar("خروج"), lambda *_: self._ui(self.shutdown)),
            )
            self._tray = pystray.Icon("DevProVoice", icons.app_image(64),
                                     "DevPro Voice", menu)
            try:
                self._tray.run()
            except Exception:
                pass

        threading.Thread(target=run, daemon=True, name="tray").start()

    def shutdown(self) -> None:
        try:
            self.cfg.save()
        except Exception:
            pass
        try:
            if getattr(self, "hotkey_watcher", None):
                self.hotkey_watcher.stop()
        except Exception:
            pass
        try:
            self.mic.stop()
        except Exception:
            pass
        try:
            if self._tray:
                self._tray.stop()
        except Exception:
            pass
        self.destroy()

    # --------------------------------------------------------------- windows
    def open_settings(self) -> None:
        if self._settings_window and self._settings_window.winfo_exists():
            self._settings_window.lift()
            return
        self._settings_window = SettingsWindow(self)

    def open_logs(self) -> None:
        if self._logs_window and self._logs_window.winfo_exists():
            self._logs_window.lift()
            return
        self._logs_window = LogsWindow(self)

    def _paint_demo_state(self) -> None:
        """Put the window into a representative state (used by the CI shots)."""
        self._set_state("recording")
        self._heard("افتح جوجل كروم")
        self._action("فتحت Chrome")
        self._status("61 مللي ثانية · فتح")
        self._level = 0.8
        self._refresh_model_label()

    def capture_shot(self, path: str) -> None:
        """Render the window for visual verification in CI."""
        import json
        import traceback

        def report(extra: dict) -> None:
            info = {"state": self.state_name,
                    "heard": self.canvas.itemcget(self.heard_id, "text"),
                    "heard_bbox": self.canvas.bbox(self.heard_id),
                    "action": self.canvas.itemcget(self.action_id, "text"),
                    "status": self.canvas.itemcget(self.status_id, "text"),
                    "footer": self.canvas.itemcget(self.model_label, "text"),
                    "items": len(self.canvas.find_all()),
                    "geometry": self.geometry()}
            info.update(extra)
            print("SHOT-DEBUG " + json.dumps(info, ensure_ascii=False), flush=True)

        try:
            self._paint_demo_state()
            self.entry.delete(0, "end")
            self.entry.insert(0, ar("اكتب أمرك هنا واضغط Enter"))
            self.entry.configure(fg=C["muted"])
            self.update_idletasks()
            self.update()
            report({"phase": "scheduled"})
        except Exception:
            print("SHOT-ERROR " + traceback.format_exc(), flush=True)

        def grab():
            try:
                import time as _time
                from PIL import ImageGrab
                self._paint_demo_state()  # re-apply in case a callback reset it
                self.update_idletasks()
                self.update()
                # let the compositor actually put those pixels on the screen
                _time.sleep(0.6)
                self.update()
                report({"phase": "grabbing"})
                x, y = self.winfo_rootx(), self.winfo_rooty()
                img = ImageGrab.grab(bbox=(x, y, x + self.W, y + self.H))
                img.save(path, "PNG")
                print(f"SHOT-SAVED {path} {img.size}", flush=True)
            except Exception:
                print("SHOT-ERROR " + traceback.format_exc(), flush=True)
            finally:
                try:
                    self.shutdown()
                finally:
                    os._exit(0)

        self.after(1200, grab)


def _png_b64(img) -> bytes:
    import base64
    import io
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue())


class _DarkWindow(tk.Toplevel):
    def __init__(self, master, title: str, size: str):
        super().__init__(master)
        self.title(title)
        self.geometry(size)
        self.configure(bg=C["bg"])
        self.attributes("-topmost", True)
        self.master_app = master

    def label(self, parent, text, size=9, color=None, weight="normal", **kw):
        return tk.Label(parent, text=ar(text), bg=C["bg"], fg=color or C["text"],
                        font=f(size, weight), anchor="e", justify="right", **kw)

    def button(self, parent, text, command, primary=False):
        btn = tk.Button(parent, text=ar(text), command=command, font=f(9),
                        bg=C["teal"] if primary else C["panel2"],
                        fg="#04121A" if primary else C["text"],
                        activebackground=C["teal2"], activeforeground="#04121A",
                        relief="flat", bd=0, padx=12, pady=5, cursor="hand2")
        return btn


class SettingsWindow(_DarkWindow):
    """Scrollable settings: the save button stays pinned at the bottom."""

    def __init__(self, app: DevVoiceApp):
        super().__init__(app, ar("إعدادات DevPro Voice"), "560x640+120+60")
        self.app = app
        self.cfg = app.cfg
        self.minsize(520, 420)

        bar = tk.Frame(self, bg=C["bg"])
        bar.pack(side="bottom", fill="x", padx=18, pady=10)
        self.button(bar, "حفظ", self._save, primary=True).pack(side="right", padx=4)
        self.button(bar, "إغلاق", self.destroy).pack(side="right", padx=4)
        self.button(bar, "السجل", lambda: app.open_logs()).pack(side="right", padx=4)
        tk.Frame(self, bg=C["line"], height=1).pack(side="bottom", fill="x")

        wrap = tk.Frame(self, bg=C["bg"])
        wrap.pack(fill="both", expand=True)
        self._scroll = tk.Canvas(wrap, bg=C["bg"], highlightthickness=0)
        vsb = tk.Scrollbar(wrap, orient="vertical", command=self._scroll.yview)
        self._scroll.configure(yscrollcommand=vsb.set)
        vsb.pack(side="left", fill="y")
        self._scroll.pack(side="left", fill="both", expand=True)
        body = tk.Frame(self._scroll, bg=C["bg"])
        self._window_id = self._scroll.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>",
                  lambda _e: self._scroll.configure(scrollregion=self._scroll.bbox("all")))
        self._scroll.bind("<Configure>",
                          lambda e: self._scroll.itemconfigure(self._window_id, width=e.width))
        for widget in (self._scroll, body):
            widget.bind("<MouseWheel>", self._wheel)

        outer = tk.Frame(body, bg=C["bg"])
        outer.pack(fill="both", expand=True, padx=18, pady=(12, 6))

        self._heading(outer, "الهوت كي (اضغط واتكلم)")
        row = tk.Frame(outer, bg=C["bg"])
        row.pack(fill="x", pady=(2, 10))
        self.hotkey_var = tk.StringVar(value=str(self.cfg.get("hotkey")))
        om = tk.OptionMenu(row, self.hotkey_var, *HOTKEYS)
        om.configure(bg=C["panel2"], fg=C["text"], font=f(9), relief="flat",
                     highlightthickness=0, activebackground=C["panel2"])
        om["menu"].configure(bg=C["panel2"], fg=C["text"], font=f(9))
        om.pack(side="left")
        self.label(row, "الهوت كي الحالي", 8, C["muted"]).pack(side="right", padx=8)

        self._heading(outer, "موديل الصوت العربي (السرعة والدقة)")
        self.model_var = tk.StringVar(value=str(self.cfg.get("model_dir")))
        for path, title in MODELS:
            tk.Radiobutton(outer, text=ar(title), value=path, variable=self.model_var,
                           bg=C["bg"], fg=C["text"], selectcolor=C["panel2"],
                           activebackground=C["bg"], activeforeground=C["teal2"],
                           font=f(9), anchor="e", justify="right").pack(fill="x")
        self.custom_model = tk.Entry(outer, bg=C["panel2"], fg=C["text"], relief="flat",
                                     font=f(8), insertbackground=C["teal"])
        self.custom_model.pack(fill="x", pady=4)
        self.custom_model.insert(0, str(self.cfg.get("model_dir")))
        self.label(outer, "الموديل الأدق لازم تنزّله مرة واحدة وتحطه في مجلد models.",
                   8, C["muted"]).pack(fill="x", pady=(0, 6))

        self._heading(outer, "أماكن البحث عن الملفات والبرامج")
        self.folders = tk.Listbox(outer, height=4, bg=C["panel2"], fg=C["text"],
                                  relief="flat", font=f(8), selectbackground=C["teal"],
                                  highlightthickness=0)
        self.folders.pack(fill="x")
        for folder in self.cfg.get("search_folders") or []:
            self.folders.insert("end", folder)
        row = tk.Frame(outer, bg=C["bg"])
        row.pack(fill="x", pady=(4, 6))
        self.button(row, "إضافة مجلد", self._add_folder).pack(side="right", padx=4)
        self.button(row, "حذف المحدد", self._remove_folder).pack(side="right")

        self._heading(outer, "جرّب أمر بالكتابة (من غير ميكروفون)")
        self.test_var = tk.StringVar()
        entry = tk.Entry(outer, textvariable=self.test_var, bg=C["panel2"],
                         fg=C["text"], relief="flat", font=f(10),
                         insertbackground=C["teal"])
        entry.pack(fill="x")
        entry.bind("<Return>", lambda _e: self._try_command())
        self.test_result = self.label(outer, "", 9, C["teal2"])
        self.test_result.pack(fill="x", pady=(2, 6))
        self.button(outer, "نفّذ الأمر", self._try_command, primary=True).pack(anchor="e")

        self._heading(outer, "الصوت")
        mode = ("صوت عربي من ويندوز" if app.speaker.mode == "sapi"
                else "أصوات جاهزة (مفيش صوت عربي على الويندوز)")
        self.label(outer, f"طريقة الكلام: {mode}", 9, C["text"]).pack(fill="x")
        self.button(outer, "اختبر الصوت", lambda: app.speaker.say(
            "أهلا يا أحمد، أنا ديف برو فويس", "ok_startup")).pack(anchor="e", pady=(2, 6))

        self._heading(outer, "الذكاء الاصطناعي (تجريبي - أبطأ وأقل دقة)")
        self.phase2_var = tk.BooleanVar(value=bool(self.cfg.get("phase2_enabled")))
        tk.Checkbutton(outer, text=ar("شغّل فهم الشاشة (محتاج مفتاح Groq)"),
                       variable=self.phase2_var, bg=C["bg"], fg=C["text"],
                       selectcolor=C["panel2"], activebackground=C["bg"],
                       activeforeground=C["teal2"], font=f(9), anchor="e",
                       justify="right").pack(fill="x")
        self.key_var = tk.StringVar(value=str(self.cfg.get("groq_key") or ""))
        tk.Entry(outer, textvariable=self.key_var, show="•", bg=C["panel2"],
                 fg=C["text"], relief="flat", font=f(9),
                 insertbackground=C["teal"]).pack(fill="x", pady=2)
        self.model_var2 = tk.StringVar(value=str(self.cfg.get("groq_model") or
                                                 vision.DEFAULT_MODEL))
        tk.Entry(outer, textvariable=self.model_var2, bg=C["panel2"], fg=C["text"],
                 relief="flat", font=f(8),
                 insertbackground=C["teal"]).pack(fill="x")
        self.label(outer, "المفتاح بيتخزن على جهازك في ملف الإعدادات، مش جوه البرنامج. "
                          "فهم الشاشة بياخد ثانية أو أكتر لكل خطوة، والأوامر العادية أسرع وأدق منه.",
                   8, C["muted"]).pack(fill="x", pady=(2, 12))

    def _wheel(self, event) -> None:
        try:
            self._scroll.yview_scroll(int(-event.delta / 120), "units")
        except Exception:
            pass

    def _heading(self, parent, text: str) -> None:
        tk.Label(parent, text=ar(text), bg=C["bg"], fg=C["teal2"], font=f(9, "bold"),
                 anchor="e", justify="right").pack(fill="x", pady=(10, 2))

    def _add_folder(self) -> None:
        path = filedialog.askdirectory(title=ar("اختار مجلد"))
        if path:
            self.folders.insert("end", path)

    def _remove_folder(self) -> None:
        for index in reversed(self.folders.curselection()):
            self.folders.delete(index)

    def _try_command(self) -> None:
        text = self.test_var.get().strip()
        if not text:
            return
        cmd = nlp.parse(text)
        label = COMMAND_AR.get(cmd.kind, "") or "مش فاهم"
        detail = f" · {cmd.arg}" if cmd.arg else ""
        self.test_result.configure(text=ar(f"{label}{detail}  ({cmd.score:.2f})"))

    def _save(self) -> None:
        self.cfg["hotkey"] = self.hotkey_var.get()
        self.cfg["model_dir"] = self.custom_model.get().strip() or self.model_var.get()
        self.cfg["search_folders"] = list(self.folders.get(0, "end"))
        self.cfg["phase2_enabled"] = bool(self.phase2_var.get())
        self.cfg["groq_key"] = self.key_var.get().strip()
        self.cfg["groq_model"] = self.model_var2.get().strip() or vision.DEFAULT_MODEL
        self.cfg.save()
        app = self.app
        app.speaker.enabled = bool(self.cfg.get("speak_confirmations"))
        app._bind_hotkey()
        app.asr = VoskASR(app.cfg.model_path(),
                          use_grammar=bool(app.cfg.get("use_grammar")))

        def warm():
            try:
                app.asr.load()
                app._ui(lambda: app._status("الموديل جاهز"))
            except Exception as exc:
                app.log.error("model_failed", error=str(exc))
                app._ui(lambda: app._status("الموديل مش موجود - راجع المسار"))

        threading.Thread(target=warm, daemon=True).start()
        app.index.refresh_async()
        app._refresh_model_label()
        app._status("اتحفظ")
        self.destroy()


class LogsWindow(_DarkWindow):
    def __init__(self, app: DevVoiceApp):
        super().__init__(app, ar("سجل DevPro Voice"), "660x440+160+120")
        self.app = app
        frame = tk.Frame(self, bg=C["bg"])
        frame.pack(fill="both", expand=True, padx=14, pady=12)
        self.text = tk.Text(frame, bg=C["panel2"], fg=C["text"], relief="flat",
                            font=("Consolas", 9), wrap="word", insertbackground=C["teal"])
        self.text.pack(fill="both", expand=True)
        row = tk.Frame(frame, bg=C["bg"])
        row.pack(fill="x", pady=(8, 0))
        self.button(row, "تصدير", self._export, primary=True).pack(side="right", padx=4)
        self.button(row, "تحديث", self._reload).pack(side="right", padx=4)
        self.button(row, "إغلاق", self.destroy).pack(side="right")
        self._reload()

    def _reload(self) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for entry in self.app.log.recent(300):
            stamp = entry.get("ts", "")
            event = entry.get("event", "")
            rest = {k: v for k, v in entry.items() if k not in ("ts", "event")}
            self.text.insert("end", f"{stamp}  {event}  {rest}\n")
        self.text.see("end")
        self.text.configure(state="disabled")

    def _export(self) -> None:
        path = filedialog.asksaveasfilename(
            title=ar("حفظ السجل"), defaultextension=".txt",
            initialfile=time.strftime("devpro-voice-log-%Y%m%d-%H%M.txt"))
        if path:
            self.app.log.export(__import__("pathlib").Path(path))
            messagebox.showinfo(ar("تم"), ar("اتحفظ السجل"))


def _capture_settings_shot(self, path: str) -> None:
    """Render the settings window for visual verification in CI."""
    self.open_settings()
    window = self._settings_window

    def grab():
        try:
            from PIL import ImageGrab
            window.update()
            x, y = window.winfo_rootx(), window.winfo_rooty()
            img = ImageGrab.grab(bbox=(x, y, x + window.winfo_width(),
                                       y + window.winfo_height()))
            img.save(path, "PNG")
            print(f"SHOT-SAVED {path} {img.size}", flush=True)
        except Exception:
            import traceback
            print("SHOT-ERROR " + traceback.format_exc(), flush=True)
        finally:
            try:
                self.shutdown()
            finally:
                os._exit(0)

    self.after(1600, grab)


DevVoiceApp.capture_settings_shot = _capture_settings_shot
