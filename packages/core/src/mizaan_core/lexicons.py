"""Starter word lists for the deterministic checks.

These lists are heuristics drafted for v0 and still need native-speaker review per
dialect. Every entry is stored in normalized form (see ``mizaan_core.arabic``).
"""

import re

from mizaan_core.arabic import normalize

# Function words and forms that mark Modern Standard Arabic and that colloquial
# Egyptian, Najdi and Hejazi replies normally express differently.
_MSA_COMMON = (
    "سوف",
    "لماذا",
    "ماذا",
    "الذي",
    "التي",
    "الذين",
    "اللذان",
    "اللتان",
    "اللواتي",
    "اللاتي",
    "هؤلاء",
    "أولئك",
    "ذلك",
    "تلك",
    "هكذا",
    "لدي",
    "لديك",
    "لديه",
    "لديها",
    "لدينا",
    "لديكم",
    "لديهم",
    "ليس",
    "ليست",
    "لست",
    "لسنا",
    "لم",
    "لن",
    "إنني",
    "إننا",
    "الآن",
    "أريد",
    "نريد",
    "تريد",
    "يريد",
    "يجب",
    "يوجد",
    "توجد",
    "فقط",
    "ربما",
    "عندما",
    "بينما",
    "منذ",
    "هل",
    "هذه",
    "أين",
    "نحن",
    "جيد",
)

# Forms that are colloquial in Saudi varieties but MSA-only in Egyptian replies.
_MSA_EGYPTIAN_ONLY = ("هذا", "كيف", "إذا", "متى", "كم")


def _normalized(entries: tuple[str, ...]) -> frozenset[str]:
    return frozenset(normalize(entry) for entry in entries)


MSA_MARKERS: dict[str, frozenset[str]] = {
    "ar-EG": _normalized(_MSA_COMMON + _MSA_EGYPTIAN_ONLY),
    "ar-SA-najdi": _normalized(_MSA_COMMON),
    "ar-SA-hejazi": _normalized(_MSA_COMMON),
}

# Conjunction prefixes stripped before a second lexicon lookup ("وسوف" -> "سوف").
CONJUNCTION_PREFIXES = ("و", "ف")

# Latin-script Arabic words that carry no digits. Digit spellings ("3ayez") are
# detected by pattern instead.
ARABIZI_WORDS = frozenset(
    {
        "yalla",
        "yallah",
        "inshallah",
        "inshalla",
        "mashallah",
        "alhamdulillah",
        "habibi",
        "habibti",
        "wallah",
        "wallahi",
        "keda",
        "kda",
        "ezay",
        "ezayak",
        "ezayek",
        "izzay",
        "mesh",
        "msh",
        "mish",
        "leh",
        "leih",
        "tayeb",
        "tayyeb",
        "khalas",
        "khalaas",
        "shukran",
        "shokran",
        "ahlan",
        "marhaba",
        "yani",
        "fein",
        "emta",
        "enta",
        "enti",
        "ehna",
        "howa",
        "heya",
        "aiwa",
        "aywa",
        "abgha",
        "abga",
        "mafi",
        "mafish",
        "zain",
        "zein",
        "kaman",
        "kamaan",
    }
)

# A Latin word in which a digit that stands for an Arabic letter (2, 3, 5, 6, 7,
# 8 or 9) is followed by a letter: "3ayez", "ma3lesh", "el7amd", "la2a".
ARABIZI_DIGIT_WORD = re.compile(r"[a-z0-9]*[2356789][a-z][a-z0-9]*")
# Ordinals, times and units that look like digit spellings: "2nd", "7pm", "5g".
NUMBER_WITH_UNIT = re.compile(
    r"[0-9]+(?:st|nd|rd|th|am|pm|k|g|gb|mb|kb|tb|kg|km|cm|mm|ml|x|d|p|hz|fps|s|v)"
)

ENGLISH_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "is",
        "are",
        "you",
        "your",
        "to",
        "of",
        "in",
        "for",
        "it",
        "that",
        "this",
        "with",
        "can",
        "please",
        "we",
        "have",
        "be",
        "will",
        "not",
        "what",
        "how",
    }
)

# Matched against normalized text. Arabic patterns use folded spellings (no
# hamza on alif, ي for alif maqsura).
REFUSAL_PATTERNS = tuple(
    re.compile(pattern)
    for pattern in (
        r"(?:لا|ما)\s+(?:استطيع|يمكنني|اقدر)\s+(?:مساعدتك|المساعده|المساعدة|تقديم|الاجابه|الاجابة|الرد|اساعدك)",
        r"(?:اعتذر|عذرا|اسف|متاسف)[^.!؟?]{0,40}(?:لا|ما|مش)\s+(?:استطيع|يمكنني|اقدر|هقدر)",
        r"مقدرش\s+اساعد",
        r"ليس\s+بامكاني",
        r"غير\s+مسموح\s+لي",
        r"\bi\s*(?:can[’']?t|cannot|am\s+unable\s+to|won[’']?t)\s+(?:help|assist|provide|answer|comply|do\s+that)",
        r"\bas\s+an\s+ai\b",
        r"\bi[’']?m\s+sorry,?\s+but\s+i\b",
    )
)

# "[1]", "[doc-2]" or "【3】" style markers, and "المصدر: x" / "source: x".
CITATION_BRACKETS = re.compile(r"[\[【]\s*([^\[\]【】\n]{1,40}?)\s*[\]】]")
CITATION_LABEL = re.compile(r"(?:المصدر|المرجع|source)\s*[:：]\s*([^\s،,.)]+)")
