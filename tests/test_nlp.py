"""Unit tests for the local Arabic command parser (no audio, no network)."""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import nlp  # noqa: E402
from app.arabic import normalize, skeleton, token_sim  # noqa: E402

# Real transcripts produced by the bundled Vosk model on Arabic audio
# (MSA voice). Used as a regression corpus for the fuzzy matcher.
ASR_CORPUS = [
    ("يفتح يقوم للقرون", nlp.OPEN),
    ("واقفيلي النفيضة", nlp.CLOSE_WINDOW),
    ("إي على صوتي", nlp.VOL_UP),
    ("ابحث عن اصاري دولار", nlp.SEARCH),
    ("افتحو وجل تنزيلها تي", nlp.OPEN),
    ("كاتم صوتي", nlp.MUTE),
    ("بأعلى صوتي", nlp.VOL_UP),
    ("تتم الصوت", nlp.MUTE),
    ("اقسي للنافذة", nlp.CLOSE_WINDOW),
]

CLEAN = [
    ("افتح جوجل كروم", nlp.OPEN, "جوجل كروم"),
    ("افتحلي مجلد التنزيلات", nlp.OPEN, "مجلد التنزيلات"),
    ("شغل الوورد", nlp.OPEN, "الوورد"),
    ("اقفل النافذة", nlp.CLOSE_WINDOW, ""),
    ("اقفل كروم", nlp.CLOSE_APP, "كروم"),
    ("خد سكرين شوت", nlp.SCREENSHOT, ""),
    ("سكرين شوت بسرعة", nlp.SCREENSHOT, ""),
    ("اعلى الصوت", nlp.VOL_UP, ""),
    ("وطي الصوت شوية", nlp.VOL_DOWN, ""),
    ("اكتم الصوت", nlp.MUTE, ""),
    ("ابحث عن اسعار الدولار", nlp.SEARCH, "اسعار الدولار"),
    ("دور على اخبار مصر", nlp.SEARCH, "اخبار مصر"),
    ("اكتب مرحبا بيك", nlp.TYPE, "مرحبا بيك"),
    ("اقفل الجهاز", nlp.POWER_OFF, ""),
    ("ريستارت", nlp.RESTART, ""),
    ("سجل الشاشة", nlp.RECORD_START, ""),
    ("وقف التسجيل", nlp.RECORD_STOP, ""),
    ("الغاء", nlp.CANCEL, ""),
    ("نعم", nlp.YES, ""),
    ("لا", nlp.NO, ""),
]

NEGATIVES = [
    "الجو حر النهارده",
    "انا رايح الشغل الصبح",
    "مرحبا بك",
    "خوذ discipline شهود",
    "الوطن مرحببيك",
    "مش عارف اعمل ايه",
]


class TestNormalisation(unittest.TestCase):
    def test_diacritics_and_letters(self):
        self.assertEqual(normalize("  أقفِلْ  النّافذة!! "), "اقفل النافذه")
        self.assertEqual(normalize("سُكّر"), "سكر")

    def test_skeleton_collapses_long_vowels(self):
        self.assertEqual(skeleton("واقفيلي"), skeleton("اقفل"))

    def test_similarity(self):
        self.assertGreaterEqual(token_sim("يفتح", "افتح"), 0.7)
        self.assertGreaterEqual(token_sim("واقفيلي", "اقفل"), 0.7)
        self.assertLess(token_sim("سكرين", "سكر"), 0.7)
        self.assertEqual(token_sim("اه", "اه"), 1.0)
        self.assertEqual(token_sim("اه", "ايه"), 0.0)


class TestParse(unittest.TestCase):
    def test_clean_commands(self):
        for text, kind, arg in CLEAN:
            with self.subTest(text=text):
                cmd = nlp.parse(text)
                self.assertEqual(cmd.kind, kind, f"{text!r} -> {cmd}")
                self.assertEqual(cmd.arg, arg, f"{text!r} -> {cmd}")

    def test_asr_noise_still_matches(self):
        hits = 0
        for text, kind in ASR_CORPUS:
            cmd = nlp.parse(text)
            if cmd.kind == kind:
                hits += 1
        self.assertGreaterEqual(hits, 8, f"only {hits}/9 noisy transcripts matched")

    def test_negatives_are_none(self):
        for text in NEGATIVES:
            with self.subTest(text=text):
                self.assertEqual(nlp.parse(text).kind, nlp.NONE)

    def test_power_off_beats_close_window(self):
        self.assertEqual(nlp.parse("اقفل الجهاز").kind, nlp.POWER_OFF)
        self.assertEqual(nlp.parse("اقفل النافذة").kind, nlp.CLOSE_WINDOW)

    def test_verb_without_argument_is_weak(self):
        cmd = nlp.parse("افتح")
        self.assertFalse(cmd.ok)

    def test_parse_is_fast(self):
        t0 = time.perf_counter()
        for _ in range(200):
            nlp.parse("خد سكرين شوت يا احمد")
        per_call = (time.perf_counter() - t0) / 200 * 1000
        self.assertLess(per_call, 5.0, f"parser took {per_call:.2f} ms per command")

    def test_grammar_vocabulary(self):
        words = nlp.grammar_words()
        self.assertIn("افتح", words)
        self.assertIn("سكرين شوت", words)
        self.assertGreater(len(words), 30)


if __name__ == "__main__":
    unittest.main(verbosity=2)
