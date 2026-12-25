"""Arabic text normalisation and fuzzy similarity helpers (pure stdlib)."""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

_DIACRITICS = "\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640"
_DIAC_RE = re.compile("[" + _DIACRITICS + "]")
_NON_WORD = re.compile(r"[^\w\u0600-\u06ff]+", re.UNICODE)

# letter unification applied before comparison
_LETTER_MAP = {
    "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ء": "ء", "ؤ": "و", "ئ": "ي",
    "ى": "ي", "ة": "ه", "ۀ": "ه", "ک": "ك", "ی": "ي", "گ": "ك", "ڤ": "ف",
}
_AR_DIGITS = {ord(c): str(i) for i, c in enumerate("٠١٢٣٤٥٦٧٨٩")}

# phonetic skeleton: letters that Arabic ASR engines routinely confuse
_PHONETIC_MAP = {
    "ث": "س", "ص": "س", "ذ": "ز", "ظ": "ز", "ض": "ز", "ط": "ت",
    "ق": "ك", "ح": "ه", "خ": "ه", "غ": "ه",
}
_DROP_IN_SKELETON = set("اويىه")


@lru_cache(maxsize=8192)
def normalize(text: str) -> str:
    """Lowercase, strip diacritics/tatweel/punctuation, unify Arabic letters."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    t = t.translate(_AR_DIGITS)
    t = _DIAC_RE.sub("", t)
    t = "".join(_LETTER_MAP.get(ch, ch) for ch in t)
    t = t.lower()
    t = _NON_WORD.sub(" ", t)
    return " ".join(t.split())


@lru_cache(maxsize=8192)
def skeleton(text: str) -> str:
    """Consonant skeleton used for tolerant matching (drops long vowels)."""
    t = normalize(text)
    out = []
    for ch in t:
        if ch == " ":
            out.append(ch)
            continue
        ch = _PHONETIC_MAP.get(ch, ch)
        if ch in _DROP_IN_SKELETON:
            continue
        out.append(ch)
    return " ".join("".join(out).split())


_RUNS = re.compile(r"(.)\1{2,}")


def collapse_runs(text: str) -> str:
    """'كروممم' -> 'كروم': ASR sometimes drags the last letter."""
    return _RUNS.sub(r"\1", text)


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def ratio(a: str, b: str) -> float:
    """Similarity of two raw strings, 0..1."""
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    d = levenshtein(a, b)
    return max(0.0, 1.0 - d / max(len(a), len(b)))


@lru_cache(maxsize=8192)
def token_sim(a: str, b: str) -> float:
    """Similarity of two single tokens using both plain and skeleton forms."""
    na, nb = normalize(a), normalize(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    # very short words must match exactly, otherwise fuzzy noise wins
    if min(len(na), len(nb)) <= 2:
        return 0.0
    best = ratio(na, nb)
    sa, sb = skeleton(a), skeleton(b)
    if len(sa) >= 2 and len(sb) >= 2:
        # skeleton agreement is strong evidence but never sufficient alone
        best = max(best, 0.9 * ratio(sa, sb))
    # one token containing the other is a strong signal ("افتح" in "افتحلي")
    if len(na) >= 4 and len(nb) >= 4 and (na in nb or nb in na):
        best = max(best, 0.92)
    return best


def token_set_sim(query: str, phrase: str) -> tuple[float, list[int]]:
    """Match every token of `phrase` against `query`; return (mean score, indices)."""
    q = normalize(query).split()
    p = normalize(phrase).split()
    if not p or not q:
        return 0.0, []
    used: list[int] = []
    scores: list[float] = []
    for ptok in p:
        best_i, best_s = -1, 0.0
        for i, qtok in enumerate(q):
            if i in used:
                continue
            s = token_sim(qtok, ptok)
            if s > best_s:
                best_i, best_s = i, s
        if best_i < 0:
            return 0.0, []
        used.append(best_i)
        scores.append(best_s)
    return sum(scores) / len(scores), sorted(used)
