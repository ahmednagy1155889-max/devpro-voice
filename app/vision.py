"""Phase 2: screenshot + free vision model proposes the next click/type.

Off by default. Slower and less reliable than the offline command path; the UI
says so. The API key is stored in the user's own settings file, never bundled.
"""
from __future__ import annotations

import base64
import io
import json
import re
import time

import requests

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
DEFAULT_MODEL = "meta-llama/llama-4-scout-17b-16e-instruct"

PROMPT = (
    "You control a Windows desktop. Look at the screenshot and decide the single "
    "next action to reach this goal: {goal}\n"
    "Answer with JSON only, no markdown:\n"
    '{{"action":"click"|"type"|"key"|"done"|"unknown","x":0,"y":0,'
    '"text":"","keys":"","reason":"short arabic sentence"}}\n'
    "x and y are pixel coordinates in the screenshot (origin top-left). "
    "Use action=type with text to write into the focused field, action=key with "
    "keys like 'enter' or 'ctrl+s' to press keys, action=done when the goal is met."
)


def capture_png(max_width: int = 1400) -> bytes:
    from PIL import ImageGrab
    img = ImageGrab.grab(all_screens=True)
    if img.width > max_width:
        ratio = max_width / img.width
        img = img.resize((max_width, int(img.height * ratio)))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _extract_json(text: str) -> dict:
    text = (text or "").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    try:
        return json.loads(text)
    except ValueError:
        match = re.search(r"\{.*\}", text, re.S)
        if match:
            try:
                return json.loads(match.group(0))
            except ValueError:
                pass
    return {}


def analyze(png_bytes: bytes, api_key: str, goal: str,
            model: str = DEFAULT_MODEL, timeout: float = 25.0) -> dict:
    if not api_key:
        return {"action": "unknown", "reason": "مفتاح Groq مش متسجل في الإعدادات"}
    b64 = base64.b64encode(png_bytes).decode("ascii")
    payload = {
        "model": model or DEFAULT_MODEL,
        "temperature": 0.1,
        "max_tokens": 300,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text",
                 "text": PROMPT.format(goal=goal or "نفذ اللي أنا طالبه")},
                {"type": "image_url",
                 "image_url": {"url": f"data:image/png;base64,{b64}"}},
            ],
        }],
    }
    t0 = time.perf_counter()
    resp = requests.post(GROQ_URL, json=payload, timeout=timeout, headers={
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    })
    elapsed = (time.perf_counter() - t0) * 1000
    if resp.status_code >= 400:
        return {"action": "unknown",
                "reason": f"Groq {resp.status_code}: {resp.text[:300]}",
                "ms": round(elapsed)}
    try:
        content = resp.json()["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError, ValueError):
        content = ""
    result = _extract_json(content)
    result.setdefault("action", "unknown")
    result["ms"] = round(elapsed)
    result["raw"] = content[:500]
    return result


def perform(result: dict) -> str:
    """Carry out one vision action. Returns a short description."""
    import ctypes
    from . import platform_win as pw
    action = (result.get("action") or "").lower()
    if action == "click":
        try:
            x, y = int(result.get("x", 0)), int(result.get("y", 0))
            ctypes.windll.user32.SetCursorPos(x, y)
            ctypes.windll.user32.mouse_event(0x0002, 0, 0, 0, 0)
            ctypes.windll.user32.mouse_event(0x0004, 0, 0, 0, 0)
            return f"click {x},{y}"
        except Exception as exc:
            return f"click failed: {exc}"
    if action == "type":
        pw.type_text(str(result.get("text") or ""))
        return "type"
    if action == "key":
        return _press_keys(str(result.get("keys") or ""))
    return action or "unknown"


def _press_keys(spec: str) -> str:
    import ctypes
    from . import platform_win as pw
    parts = [p.strip().lower() for p in spec.replace("+", " ").split() if p.strip()]
    codes = []
    for part in parts:
        if part in pw.VK:
            codes.append(pw.VK[part])
        elif len(part) == 1:
            codes.append(ord(part.upper()))
    if not codes:
        return "key unknown"
    for code in codes:
        ctypes.windll.user32.keybd_event(code, 0, 0, 0)
    for code in reversed(codes):
        ctypes.windll.user32.keybd_event(code, 0, pw.KEYEVENTF_KEYUP, 0)
    return "key " + "+".join(parts)
