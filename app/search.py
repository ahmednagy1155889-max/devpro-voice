"""Fuzzy search over files, folders and app shortcuts (pure stdlib, testable)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .arabic import collapse_runs, normalize, token_set_sim

# Arabic words Ahmed uses -> the English names Windows actually stores
TRANSLATE = {
    "التنزيلات": "downloads", "تنزيلات": "downloads", "المستندات": "documents",
    "مستندات": "documents", "سطح المكتب": "desktop", "الصور": "pictures",
    "صور": "pictures", "الموسيقي": "music", "الموسيقى": "music",
    "الفيديوهات": "videos", "فيديوهات": "videos", "الكروم": "chrome",
    "كروم": "chrome", "جوجل كروم": "chrome", "وورد": "word", "الوورد": "word",
    "اكسل": "excel", "الاكسل": "excel", "بوربوينت": "powerpoint",
    "الرسام": "paint", "الحاسبه": "calculator", "الاله الحاسبه": "calculator",
    "نوت باد": "notepad", "المفكره": "notepad", "الاعدادات": "settings",
    "الكاميرا": "camera", "سبوتيفاي": "spotify", "تليجرام": "telegram",
    "واتساب": "whatsapp", "واتس": "whatsapp", "كود": "code",
    "تيرمنال": "terminal", "الالعاب": "games", "الالعاب": "games",
    "اكسبلورر": "explorer", "الملفات": "explorer", "الاله": "calculator",
}
FILLER = {"مجلد", "فولدر", "فولدر", "برنامج", "تطبيق", "ملف", "صفحه", "بتاع",
          "تاع", "ال", "علي", "على", "يا"}

APP_EXT = {".lnk", ".url", ".exe", ".appref-ms"}


@dataclass
class Item:
    name: str
    path: str
    kind: str          # app | file | folder
    depth: int = 0
    mtime: float = 0.0

    @property
    def stem(self) -> str:
        return Path(self.name).stem


def default_roots(extra: list[str] | None = None) -> list[Path]:
    home = Path.home()
    roots: list[Path] = []
    for name in ("Desktop", "Documents", "Downloads", "Pictures", "Videos",
                 "OneDrive/Desktop", "OneDrive/Documents", "OneDrive/Downloads"):
        p = home / name
        if p.is_dir():
            roots.append(p)
    for env in ("PROGRAMDATA", "APPDATA"):
        base = os.environ.get(env)
        if base:
            for sub in ("Microsoft/Windows/Start Menu/Programs",
                        "Microsoft/Windows/Start Menu"):
                p = Path(base) / sub
                if p.is_dir():
                    roots.append(p)
    for raw in extra or []:
        p = Path(os.path.expandvars(os.path.expanduser(raw)))
        if p.is_dir():
            roots.append(p)
    return roots


def scan(roots: list[Path], max_depth: int = 3, limit: int = 8000,
         skip_hidden: bool = True) -> list[Item]:
    """Walk the search roots and collect candidate items."""
    items: list[Item] = []
    for root in roots:
        root_depth = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root):
            depth = len(Path(dirpath).parts) - root_depth
            if skip_hidden:
                dirnames[:] = [d for d in dirnames if not d.startswith((".", "$"))]
            if depth >= max_depth:
                dirnames[:] = []
            for d in dirnames:
                items.append(Item(d, os.path.join(dirpath, d), "folder", depth + 1))
            for f in filenames:
                if skip_hidden and f.startswith("."):
                    continue
                ext = Path(f).suffix.lower()
                kind = "app" if ext in APP_EXT else "file"
                items.append(Item(f, os.path.join(dirpath, f), kind, depth + 1))
            if len(items) >= limit:
                return items
    return items


def translate_query(query: str) -> str:
    """Turn Egyptian-Arabic folder/app words into the English names on disk."""
    words = normalize(query).split()
    out: list[str] = []
    i = 0
    while i < len(words):
        two = " ".join(words[i:i + 2])
        if two in TRANSLATE:
            out.append(TRANSLATE[two])
            i += 2
            continue
        w = words[i]
        w_collapsed = collapse_runs(w)
        if w in TRANSLATE:
            out.append(TRANSLATE[w])
        elif w_collapsed in TRANSLATE:
            out.append(TRANSLATE[w_collapsed])
        elif w not in FILLER:
            out.append(w)
        i += 1
    return " ".join(out)


def score(query: str, item: Item) -> float:
    q = normalize(query)
    q_en = translate_query(query)
    name = normalize(item.stem)
    full = normalize(item.name)
    best = 0.0
    for candidate in {q, q_en}:
        if not candidate:
            continue
        if candidate == name or candidate == full:
            best = max(best, 1.0)
            continue
        if name.startswith(candidate) or full.startswith(candidate):
            best = max(best, 0.94)
            continue
        if candidate in name or candidate in full:
            best = max(best, 0.86)
            continue
        s, _ = token_set_sim(candidate, name)
        best = max(best, s)
    if best <= 0.0:
        return 0.0
    if item.kind == "app":
        best += 0.06
    best += max(0.0, 0.04 * (3 - min(item.depth, 3)))
    return min(best, 1.0)


def rank(query: str, items: list[Item], limit: int = 8) -> list[tuple[float, Item]]:
    scored = [(score(query, it), it) for it in items]
    scored = [x for x in scored if x[0] > 0.3]
    scored.sort(key=lambda x: (-x[0], len(x[1].path)))
    return scored[:limit]


def best_match(query: str, items: list[Item], threshold: float = 0.55):
    ranked = rank(query, items, limit=1)
    if ranked and ranked[0][0] >= threshold:
        return ranked[0][1], ranked[0][0]
    return None, 0.0
