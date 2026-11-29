"""Arabic text helpers shared by the deterministic checks.

Normalization reuses the pack validator's folding table, so checks and duplicate
detection treat alif variants, alif maqsura and tatweel the same way.
"""

import re
import unicodedata

from mizaan_core.pack_validation import _FOLD_ARABIC

_WORD = re.compile(r"[^\W_]+")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")


def normalize(text: str) -> str:
    """Apply NFKC and case folding, fold Arabic letter variants, drop marks."""
    folded = unicodedata.normalize("NFKC", text).casefold().translate(_FOLD_ARABIC)
    return "".join(
        char for char in folded if not unicodedata.category(char).startswith("M")
    )


def ascii_digits(text: str) -> str:
    """Map Arabic-Indic and Extended Arabic-Indic digits to ASCII digits."""
    return text.translate(_DIGITS)


def is_arabic_letter(char: str) -> bool:
    return unicodedata.name(char, "").startswith("ARABIC LETTER ")


def is_latin_letter(char: str) -> bool:
    return char.isalpha() and unicodedata.name(char, "").startswith("LATIN ")


def words(text: str) -> list[str]:
    """Split normalized text into runs of letters and digits."""
    return _WORD.findall(normalize(text))


def script_counts(text: str) -> tuple[int, int]:
    """Count Arabic and Latin letters after normalization."""
    arabic = latin = 0
    for char in normalize(text):
        if is_arabic_letter(char):
            arabic += 1
        elif is_latin_letter(char):
            latin += 1
    return arabic, latin
