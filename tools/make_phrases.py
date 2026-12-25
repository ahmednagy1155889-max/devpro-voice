"""Regenerate the bundled Arabic confirmation clips (needs internet + gTTS).

These clips are the offline fallback when Windows has no Arabic SAPI voice.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PHRASES = {
    "ok_startup": "ديف برو فويس جاهز، اضغط كنترول وسبيس واتكلم",
    "ok_open": "فتحت البرنامج",
    "ok_type": "كتبت الكلام",
    "ok_search": "فتحت البحث",
    "ok_screenshot": "خدت سكرين شوت",
    "ok_close": "قفلت النافذة",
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


def main() -> int:
    from gtts import gTTS

    out = Path(__file__).resolve().parent.parent / "assets" / "phrases"
    out.mkdir(parents=True, exist_ok=True)
    tmp = out / "_tmp.mp3"
    for key, text in PHRASES.items():
        gTTS(text=text, lang="ar").save(tmp)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp),
                        "-ar", "22050", "-ac", "1", "-sample_fmt", "s16",
                        str(out / f"{key}.wav")], check=True)
    tmp.unlink(missing_ok=True)
    print(f"wrote {len(PHRASES)} clips to {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
