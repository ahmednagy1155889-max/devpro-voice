"""DevPro Voice entry point."""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from pathlib import Path

from . import nlp
from .config import APP_NAME, Config, asset_path, data_dir, resource_root


def _import_check() -> dict:
    result = {}
    for module in ("vosk", "sounddevice", "PIL", "PIL.ImageGrab", "mss", "psutil",
                   "imageio_ffmpeg", "pystray", "pyttsx3", "requests",
                   "arabic_reshaper", "bidi", "tkinter"):
        try:
            __import__(module)
            result[module] = "ok"
        except Exception as exc:
            result[module] = f"missing: {exc}"
    return result


def selftest(cfg: Config) -> dict:
    from .actions import ItemsIndex
    from .asr import VoskASR, read_wav
    from .audio import MicCapture
    from .logger import LOG
    from .tts import Speaker

    report: dict = {
        "app": APP_NAME,
        "python": sys.version.split()[0],
        "frozen": bool(getattr(sys, "frozen", False)),
        "data_dir": str(data_dir()),
        "resource_root": str(resource_root()),
        "assets_dir": str(asset_path()),
        "model_dir": str(cfg.model_path()),
        "modules": _import_check(),
        "checks": {},
    }
    checks = report["checks"]

    # parser
    cases = {"افتح كروم": "open", "خد سكرين شوت": "screenshot",
             "اعلى الصوت": "vol_up", "اقفل الجهاز": "power_off",
             "الجو حر النهارده": "none"}
    parse_ok = all(nlp.parse(text).kind == kind for text, kind in cases.items())
    checks["parser"] = {"ok": parse_ok, "cases": len(cases)}

    # microphone devices
    devices = MicCapture.devices()
    checks["microphone"] = {"ok": bool(devices), "devices": devices[:5],
                            "required": False}

    # speech model
    try:
        asr = VoskASR(cfg.model_path())
        load_ms = asr.load()
        wav = asset_path("bench", "p1.wav")
        text = ""
        decode_ms = 0.0
        if wav.is_file():
            text, decode_ms = asr.recognize_wav(wav)
        checks["asr"] = {"ok": asr.ready, "load_ms": round(load_ms, 1),
                         "decode_ms": round(decode_ms, 1), "text": text,
                         "sample": wav.name}
    except Exception as exc:
        checks["asr"] = {"ok": False, "error": str(exc)}

    # file index
    try:
        index = ItemsIndex(cfg, LOG)
        count = index.refresh()
        item, score = index.find("كروم")
        checks["index"] = {"ok": count > 0, "items": count,
                           "scan_ms": round(index.scan_ms, 1),
                           "chrome": item.name if item else None,
                           "score": round(score, 2)}
    except Exception as exc:
        checks["index"] = {"ok": False, "error": str(exc)}

    # text to speech
    try:
        speaker = Speaker(phrases_dir=asset_path("phrases"))
        mode = speaker.prepare()
        phrases = len(list(asset_path("phrases").glob("*.wav")))
        checks["tts"] = {"ok": phrases > 0, "mode": mode,
                         "voice": speaker.voice_name, "clips": phrases}
    except Exception as exc:
        checks["tts"] = {"ok": False, "error": str(exc)}

    # screenshot capability
    try:
        from PIL import ImageGrab
        img = ImageGrab.grab()
        target = Path(tempfile.gettempdir()) / "devpro-selftest.png"
        img.save(target, "PNG")
        checks["screenshot"] = {"ok": target.stat().st_size > 1000,
                                "size": list(img.size),
                                "bytes": target.stat().st_size, "required": False}
    except Exception as exc:
        checks["screenshot"] = {"ok": False, "error": str(exc)}

    required = [k for k, v in checks.items() if v.get("required", True)]
    optional = [k for k, v in checks.items() if not v.get("required", True)]
    report["required_ok"] = all(bool(checks[k].get("ok")) for k in required)
    report["optional_ok"] = {k: bool(checks[k].get("ok")) for k in optional}
    report["ok"] = report["required_ok"]
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="DevProVoice", add_help=True)
    parser.add_argument("--selftest", action="store_true",
                        help="run non-GUI checks and print JSON")
    parser.add_argument("--screenshot", metavar="PATH", help="render UI to PNG and exit")
    parser.add_argument("--screenshot-settings", metavar="PATH",
                        help="render settings window to PNG and exit")
    parser.add_argument("--debug", action="store_true")
    args = parser.parse_args(argv)

    try:  # Arabic JSON on a cp1252 console must not crash the selftest
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

    cfg = Config()

    if args.selftest:
        report = selftest(cfg)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report.get("ok") else 1

    from .ui import DevVoiceApp
    headless = bool(args.screenshot or args.screenshot_settings)
    app = DevVoiceApp(cfg, headless=headless)
    if args.screenshot:
        app.after(700, lambda: app.capture_shot(args.screenshot))
    elif args.screenshot_settings:
        app.after(500, lambda: app.capture_settings_shot(args.screenshot_settings))
    app.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
