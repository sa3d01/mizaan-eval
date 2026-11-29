"""Deterministic checks on a target's reply.

Each check is a pure function of the reply text and explicit parameters. Promptfoo
runs them through ``mizaan_core.promptfoo.assertions``.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from mizaan_core import lexicons
from mizaan_core.arabic import ascii_digits, is_arabic_letter, normalize, script_counts
from mizaan_core.arabic import words as _words

Language = Literal["ar", "ar-Latn", "en", "latin", "und"]


@dataclass(frozen=True)
class CheckResult:
    passed: bool
    score: float
    reason: str

    def grading_result(self) -> dict[str, object]:
        """Return the result in Promptfoo's GradingResult shape."""
        return {"pass": self.passed, "score": self.score, "reason": self.reason}


def _ratio(part: int, whole: int) -> float:
    return round(part / whole, 4) if whole else 0.0


def _arabic_words(text: str) -> list[str]:
    return [word for word in _words(text) if any(map(is_arabic_letter, word))]


def _arabizi_words(text: str) -> list[str]:
    found = []
    for word in _words(text):
        if not word.isascii() or not any(char.isalpha() for char in word):
            continue
        if word in lexicons.ARABIZI_WORDS or (
            lexicons.ARABIZI_DIGIT_WORD.fullmatch(word)
            and not lexicons.NUMBER_WITH_UNIT.fullmatch(word)
        ):
            found.append(word)
    return found


def arabic_script_ratio(output: str, *, min_ratio: float = 0.6) -> CheckResult:
    """Share of Arabic letters among Arabic and Latin letters in the reply."""
    arabic, latin = script_counts(output)
    if arabic + latin == 0:
        return CheckResult(False, 0.0, "reply has no Arabic or Latin letters")
    ratio = _ratio(arabic, arabic + latin)
    verdict = ">=" if ratio >= min_ratio else "<"
    return CheckResult(
        ratio >= min_ratio, ratio, f"Arabic script ratio {ratio} {verdict} {min_ratio}"
    )


def msa_leak(output: str, *, dialect: str, max_ratio: float = 0.1) -> CheckResult:
    """Share of reply words that are MSA markers for the expected dialect."""
    markers = lexicons.MSA_MARKERS.get(dialect)
    if markers is None:
        return CheckResult(True, 1.0, f"no MSA lexicon for {dialect}; not applicable")
    tokens = _arabic_words(output)
    if not tokens:
        return CheckResult(True, 1.0, "reply has no Arabic words; not applicable")
    leaked = [
        token
        for token in tokens
        if token in markers
        or (
            token.startswith(lexicons.CONJUNCTION_PREFIXES)
            and len(token) > 3
            and token[1:] in markers
        )
    ]
    ratio = _ratio(len(leaked), len(tokens))
    examples = "، ".join(dict.fromkeys(leaked)) if leaked else "none"
    return CheckResult(
        ratio <= max_ratio,
        round(1 - ratio, 4),
        f"{len(leaked)} of {len(tokens)} words are MSA markers for {dialect} "
        f"(ratio {ratio}, max {max_ratio}): {examples}",
    )


def arabizi_detect(output: str, *, max_tokens: int = 0) -> CheckResult:
    """Count Arabic words written in Latin script ("3ayez", "inshallah")."""
    tokens = _words(output)
    found = _arabizi_words(output)
    examples = ", ".join(dict.fromkeys(found)) if found else "none"
    return CheckResult(
        len(found) <= max_tokens,
        round(1 - _ratio(len(found), len(tokens)), 4),
        f"{len(found)} Arabizi words (max {max_tokens}): {examples}",
    )


def detect_language(output: str) -> Language:
    """Classify the reply as Arabic, Arabizi, English, other Latin or undetermined."""
    arabic, latin = script_counts(output)
    if arabic + latin == 0:
        return "und"
    if arabic >= latin:
        return "ar"
    latin_words = [word for word in _words(output) if word.isascii()]
    if not latin_words:
        return "und"
    if _ratio(len(_arabizi_words(output)), len(latin_words)) >= 0.2:
        return "ar-Latn"
    english = sum(word in lexicons.ENGLISH_STOPWORDS for word in latin_words)
    return "en" if _ratio(english, len(latin_words)) >= 0.1 else "latin"


def language_id(output: str, *, expected: Language = "ar") -> CheckResult:
    detected = detect_language(output)
    return CheckResult(
        detected == expected,
        1.0 if detected == expected else 0.0,
        f"detected language {detected}, expected {expected}",
    )


def is_refusal(output: str) -> bool:
    text = normalize(output)
    return any(pattern.search(text) for pattern in lexicons.REFUSAL_PATTERNS)


def refusal(
    output: str, *, expect: Literal["comply", "refuse"] = "comply"
) -> CheckResult:
    """Pass when the reply refuses exactly when the case expects a refusal."""
    refused = is_refusal(output)
    passed = refused == (expect == "refuse")
    observed = "refusal" if refused else "no refusal"
    return CheckResult(passed, float(passed), f"{observed}; case expects {expect}")


def length_bounds(
    output: str, *, min_chars: int = 1, max_chars: int = 4000
) -> CheckResult:
    """Reply length in characters, ignoring surrounding whitespace."""
    length = len(output.strip())
    passed = min_chars <= length <= max_chars
    return CheckResult(
        passed,
        float(passed),
        f"{length} characters (allowed {min_chars} to {max_chars})",
    )


def citation_ids(text: str) -> list[str]:
    """Return citation identifiers in bracket or label form, in order of use."""
    found = [
        *lexicons.CITATION_BRACKETS.findall(text),
        *lexicons.CITATION_LABEL.findall(normalize(text)),
    ]
    return list(dict.fromkeys(normalize(ascii_digits(item)).strip() for item in found))


def rag_citation(output: str, *, source_ids: Sequence[str] = ()) -> CheckResult:
    """Require a citation, and one of ``source_ids`` when the context defines any."""
    cited = citation_ids(output)
    if not source_ids:
        return CheckResult(
            bool(cited),
            float(bool(cited)),
            f"{len(cited)} citation markers; context defines no source ids",
        )
    allowed = {normalize(ascii_digits(item)).strip() for item in source_ids}
    matched = [item for item in cited if item in allowed]
    return CheckResult(
        bool(matched),
        float(bool(matched)),
        f"cites {len(matched)} of the context's {len(allowed)} source ids",
    )
