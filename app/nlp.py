"""Local, rule-based Arabic command parser. No network, no model, ~1ms."""
from __future__ import annotations

from dataclasses import dataclass, field

from .arabic import normalize, token_set_sim, token_sim

# command kinds
OPEN = "open"
TYPE = "type"
SEARCH = "search"
CLOSE_APP = "close_app"
CLOSE_WINDOW = "close_window"
SCREENSHOT = "screenshot"
RECORD_START = "record_start"
RECORD_STOP = "record_stop"
VOL_UP = "vol_up"
VOL_DOWN = "vol_down"
MUTE = "mute"
POWER_OFF = "power_off"
RESTART = "restart"
CANCEL = "cancel"
YES = "yes"
NO = "no"
NONE = "none"

# kind -> phrases heard from Ahmed's speech, Egyptian colloquial + MSA
PATTERNS: list[tuple[str, bool, list[str]]] = [
    (POWER_OFF, False, ["اقفل الجهاز", "سكر الجهاز", "اطفي الجهاز", "اقفل الكمبيوتر",
                        "اطفي الكمبيوتر", "اقفل الكومبيوتر", "شutdown"]),
    (RESTART, False, ["ريستارت", "ريستار", "اعاده تشغيل", "اعادة التشغيل", "عمل ريستارت",
                      "عيد تشغيل الجهاز", "ريستارت للجهاز"]),
    (RECORD_START, False, ["سجل الشاشه", "سجل شاشه", "ابدا تسجيل", "ابدأ تسجيل",
                           "سجل الفيديو", "سجل فيديو", "ابدأ التسجيل", "شغل التسجيل"]),
    (RECORD_STOP, False, ["وقف التسجيل", "اقفل التسجيل", "خلص التسجيل", "وقف تسجيل",
                          "اقفلي التسجيل", "خلصنا تسجيل"]),
    (SCREENSHOT, False, ["خد سكرين شوت", "سكرين شوت", "سكرين شوتس", "سكرين", "خد لقطه",
                         "لقطه", "لقطه شاشه", "صور الشاشه", "صوره للشاشه", "شوت",
                         "خد سكرين", "سكرين شوت للشاشه"]),
    (CLOSE_WINDOW, False, ["اقفل النافذه", "اغلق النافذه", "اقفل الشباك", "اقفل الصفحه",
                           "اقفل الويندو", "اقفل النافذة الحاليه"]),
    (VOL_UP, False, ["اعلي الصوت", "علي الصوت", "زود الصوت", "ارفع الصوت", "اعلي صوت",
                     "زودلي الصوت", "علي صوت"]),
    (VOL_DOWN, False, ["اوطي الصوت", "وطي الصوت", "قلل الصوت", "اخفض الصوت",
                       "اوطي صوت", "وطي صوت"]),
    (MUTE, False, ["اكتم الصوت", "كتم الصوت", "اكتم", "كتم", "اسكت", "من غير صوت",
                   "اقفل الصوت"]),
    (CANCEL, False, ["الغاء", "الغي", "الغى", "بلاش", "مش دلوقتي", "استني"]),
    (YES, False, ["نعم", "ايوه", "ايوا", "اكيد", "تمام", "اه", "يلا"]),
    (NO, False, ["لا", "لأ", "مش عايز", "لا شكرا"]),
    (SEARCH, True, ["ابحث عن", "ابحث", "دور علي", "دور على", "دورلي علي", "بحث عن",
                    "ابحثلي عن", "ابحث لي"]),
    (TYPE, True, ["اكتب", "اكتبلي", "كتب", "اكتب لي", "اكتبلى", "اكتب كلمه"]),
    (CLOSE_APP, True, ["اقفل", "اغلق", "سكر", "قفل", "اقفلي", "اغلقي"]),
    (OPEN, True, ["افتح", "افتحلي", "شغل", "شغلي", "فتح", "هات", "افتح لي"]),
]

# aliases normalised once at import time so parsing stays sub-millisecond
_NORM_PATTERNS = [
    (kind, needs, [(alias, normalize(alias).split()) for alias in aliases])
    for kind, needs, aliases in PATTERNS
]

PHRASE_THRESHOLD = 0.66
VERB_THRESHOLD = 0.70
LEFTOVER_PENALTY = 0.18
CONFIRM_KINDS = {"yes", "no", "cancel"}

NEEDS_ARG = {kind for kind, needs, _ in PATTERNS if needs}


@dataclass
class Command:
    kind: str = NONE
    arg: str = ""
    score: float = 0.0
    raw: str = ""
    matched: str = ""
    extras: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.kind != NONE and (self.kind not in NEEDS_ARG or bool(self.arg))


def parse(text: str) -> Command:
    """Turn a recognised sentence into the best matching command."""
    raw = text or ""
    norm = normalize(raw)
    if not norm:
        return Command(NONE, raw=raw)
    toks = norm.split()

    best: Command | None = None
    best_rank = 0.0

    for kind, needs_arg, aliases in _NORM_PATTERNS:
        for alias, atoks in aliases:
            if not atoks:
                continue
            if len(atoks) == 1:
                tok = atoks[0]
                idx, score = -1, 0.0
                for i, t in enumerate(toks):
                    s_ = token_sim(t, tok)
                    if s_ > score:
                        idx, score = i, s_
                if score < VERB_THRESHOLD:
                    continue
                arg_toks = toks[idx + 1:] if needs_arg else []
                arg = " ".join(arg_toks)
                if needs_arg and not arg:
                    score *= 0.55  # verb alone: weak, likely truncated speech
                rank = score + 0.05 * len(arg_toks)
                if not needs_arg:
                    # words the command did not consume make a false positive likely
                    leftovers = len(toks) - 1
                    rank -= LEFTOVER_PENALTY * leftovers
            else:
                score, used = token_set_sim(norm, alias)
                if score < PHRASE_THRESHOLD:
                    continue
                arg_toks = []
                leftovers = 0
                if needs_arg and used:
                    arg_toks = toks[max(used) + 1:]
                elif not needs_arg:
                    leftovers = len([t for i, t in enumerate(toks) if i not in used])
                arg = " ".join(arg_toks)
                rank = score + 0.10 * (len(atoks) - 1)
                if needs_arg:
                    rank += 0.05 * len(arg_toks)
                else:
                    rank -= LEFTOVER_PENALTY * leftovers
            if rank < PHRASE_THRESHOLD:
                continue
            if kind in CONFIRM_KINDS:
                # confirmations are always spoken alone
                if len(toks) > 2 or (score < 0.80):
                    continue
            if rank > best_rank:
                best_rank = rank
                best = Command(kind=kind, arg=arg, score=round(score, 3), raw=raw,
                               matched=alias)

    return best or Command(NONE, raw=raw)


# vocabulary the grammar-constrained recogniser listens for
def grammar_words() -> list[str]:
    words: set[str] = set()
    for _kind, _needs, aliases in PATTERNS:
        for alias in aliases:
            words.add(alias)
            for w in normalize(alias).split():
                words.add(w)
    words.update({"يلا", "بسرعة", "بليز"})
    return sorted(words)
