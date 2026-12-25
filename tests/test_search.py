"""Fuzzy search tests against a throw-away folder tree."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import search  # noqa: E402


def build_tree(root: Path) -> None:
    files = {
        "Desktop/Chrome.lnk": b"",
        "Desktop/WhatsApp.lnk": b"",
        "Desktop/Visual Studio Code.lnk": b"",
        "Documents/تقرير ديسمبر.docx": b"x",
        "Documents/ميزانية 2026.xlsx": b"x",
        "Downloads/فيديو-المونتاج.mp4": b"x",
        "Downloads/DevPro-installer.zip": b"x",
        "Pictures/سكرين شوت 1.png": b"x",
        "Programs/Microsoft Word.lnk": b"",
        "Programs/Calculator.lnk": b"",
        "Programs/Notepad.lnk": b"",
    }
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    (root / "Downloads" / "sub").mkdir(parents=True, exist_ok=True)
    (root / "Downloads" / "sub" / "deep.txt").write_bytes(b"x")


class TestSearch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        build_tree(cls.root)
        t0 = time.perf_counter()
        cls.items = search.scan([cls.root], max_depth=3)
        cls.scan_ms = (time.perf_counter() - t0) * 1000

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def match(self, query):
        item, score = search.best_match(query, self.items)
        return (item.name if item else None), score

    def test_scan_finds_everything(self):
        names = {i.name for i in self.items}
        self.assertIn("Chrome.lnk", names)
        self.assertIn("تقرير ديسمبر.docx", names)
        self.assertIn("sub", names)
        self.assertLess(self.scan_ms, 2000)

    def test_arabic_app_alias(self):
        self.assertEqual(self.match("افتح كروم")[0], "Chrome.lnk")
        self.assertEqual(self.match("كروم")[0], "Chrome.lnk")
        self.assertEqual(self.match("واتس")[0], "WhatsApp.lnk")
        self.assertEqual(self.match("الوورد")[0], "Microsoft Word.lnk")
        self.assertEqual(self.match("الاله الحاسبه")[0], "Calculator.lnk")

    def test_english_and_fuzzy(self):
        self.assertEqual(self.match("whatsapp")[0], "WhatsApp.lnk")
        self.assertEqual(self.match("كود")[0], "Visual Studio Code.lnk")
        self.assertEqual(self.match("كروممم")[0], "Chrome.lnk")

    def test_arabic_documents(self):
        self.assertEqual(self.match("تقرير ديسمبر")[0], "تقرير ديسمبر.docx")
        self.assertEqual(self.match("ميزانية")[0], "ميزانية 2026.xlsx")
        self.assertEqual(self.match("فيديو المونتاج")[0], "فيديو-المونتاج.mp4")

    def test_folder_word_is_filler(self):
        # "مجلد" is filler: the query must still resolve the real folder name
        name, score = self.match("مجلد التنزيلات")
        self.assertIn(name, ("Downloads", "التنزيلات"))
        self.assertGreater(score, 0.8)

    def test_no_match(self):
        name, score = search.best_match("xyzzy qwerty", self.items)
        self.assertIsNone(name)
        self.assertEqual(score, 0.0)

    def test_rank_order_prefers_apps(self):
        ranked = search.rank("كروم", self.items, limit=3)
        self.assertTrue(ranked)
        self.assertEqual(ranked[0][1].name, "Chrome.lnk")

    def test_translate_query(self):
        self.assertEqual(search.translate_query("مجلد التنزيلات"), "downloads")
        self.assertEqual(search.translate_query("افتح كروم"), "افتح chrome")


if __name__ == "__main__":
    unittest.main(verbosity=2)
