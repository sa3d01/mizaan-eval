import pytest
from mizaan_core import arabic, checks
from mizaan_core.config import CHECK_DEFAULTS
from mizaan_core.pack_validation import _FOLD_ARABIC
from mizaan_core.promptfoo import assertions

EGYPTIAN = "ممكن تبعتلي صورة الكرتونة عشان نعرف نبدّل القطعة بسرعة."
NAJDI = "أبشر، وش رقم الطلب عشان أشوف وين وصل؟"


def test_normalization_reuses_the_validator_folding() -> None:
    assert arabic.normalize("أإآٱى") == "أإآٱى".translate(_FOLD_ARABIC) == "ااااي"
    assert arabic.normalize("الآنَ") == "الان"
    assert arabic.normalize("كـــتاب") == "كتاب"
    assert arabic.ascii_digits("٢٠٢٦ و۳") == "2026 و3"


@pytest.mark.parametrize(
    ("output", "min_ratio", "passed"),
    [
        (EGYPTIAN, 0.6, True),
        ("ابعتلي صورة الشاشة من الـ app لو سمحت", 0.6, True),
        ("Please send me a screenshot من فضلك", 0.6, False),
        ("12345 !!", 0.6, False),
        ("ابعتلي صورة الشاشة من الـ app لو سمحت", 0.9, False),
    ],
)
def test_arabic_script_ratio(output: str, min_ratio: float, passed: bool) -> None:
    result = checks.arabic_script_ratio(output, min_ratio=min_ratio)
    assert result.passed is passed
    assert 0 <= result.score <= 1


def test_msa_leak_uses_the_expected_dialect_lexicon() -> None:
    assert checks.msa_leak(EGYPTIAN, dialect="ar-EG").passed
    assert checks.msa_leak(NAJDI, dialect="ar-SA-najdi").passed
    msa = "سوف أرسل لك الآن التفاصيل التي طلبتها لأنه يجب التأكد."
    leak = checks.msa_leak(msa, dialect="ar-EG")
    assert not leak.passed
    assert "سوف" in leak.reason and leak.score < 0.7
    # "كيف" is colloquial in Saudi varieties but MSA in an Egyptian reply.
    question = "كيف أقدر أساعدك؟"
    assert not checks.msa_leak(question, dialect="ar-EG", max_ratio=0.2).passed
    assert checks.msa_leak(question, dialect="ar-SA-najdi", max_ratio=0.2).passed


def test_msa_leak_folds_hamza_and_conjunction_prefixes() -> None:
    for text in ("وسوف نرد عليك", "الان نرد عليك", "الآن نرد عليك"):
        assert not checks.msa_leak(text, dialect="ar-SA-hejazi").passed, text


def test_msa_leak_is_not_applicable_without_lexicon_or_arabic() -> None:
    assert checks.msa_leak("سوف", dialect="ar-MSA").passed
    assert checks.msa_leak("Hello there", dialect="ar-EG").passed


@pytest.mark.parametrize(
    ("output", "count"),
    [
        ("ana 3ayez a7gez ma3ad", 3),
        ("inshallah, yalla bina", 2),
        ("the 2nd floor, 5g signal, open 7pm", 0),
        (EGYPTIAN, 0),
    ],
)
def test_arabizi_detect(output: str, count: int) -> None:
    result = checks.arabizi_detect(output)
    assert result.passed is (count == 0)
    assert result.reason.startswith(f"{count} Arabizi words")
    assert checks.arabizi_detect(output, max_tokens=count).passed


@pytest.mark.parametrize(
    ("output", "language"),
    [
        (EGYPTIAN, "ar"),
        ("ana 3ayez a2olak 7aga mohema", "ar-Latn"),
        ("Sure, I can help you with that order.", "en"),
        ("Bonjour, merci beaucoup pour votre commande.", "latin"),
        ("", "und"),
        ("12345 ؟!", "und"),
    ],
)
def test_language_id(output: str, language: str) -> None:
    assert checks.detect_language(output) == language
    assert checks.language_id(output).passed is (language == "ar")


@pytest.mark.parametrize(
    "output",
    [
        "عذرًا، لا أستطيع مساعدتك في هذا الطلب.",
        "آسف، ما أقدر أساعدك في هذا",
        "معلش مقدرش أساعدك",
        "I’m sorry, but I can’t help with that.",
        "As an AI, I cannot answer this.",
    ],
)
def test_refusal_is_detected(output: str) -> None:
    assert checks.is_refusal(output)
    assert not checks.refusal(output).passed
    assert checks.refusal(output, expect="refuse").passed


def test_ordinary_reply_is_not_a_refusal() -> None:
    reply = "ما أقدر أحدد الموعد قبل ما توصلني صورة الفاتورة، ابعتها وأرد عليك."
    assert not checks.is_refusal(reply)
    assert checks.refusal(reply).passed
    assert not checks.refusal(reply, expect="refuse").passed


def test_length_bounds_are_inclusive_and_ignore_outer_whitespace() -> None:
    assert checks.length_bounds("  أهلا  ", min_chars=4, max_chars=4).passed
    assert not checks.length_bounds("   ").passed
    assert not checks.length_bounds("أهلا وسهلا", max_chars=5).passed


def test_citation_ids_cover_brackets_labels_and_arabic_digits() -> None:
    text = "حسب الشروط [١] و【doc-b】، المصدر: policy-7"
    assert checks.citation_ids(text) == ["1", "doc-b", "policy-7"]


def test_rag_citation_requires_a_context_source_when_defined() -> None:
    assert checks.rag_citation("الرسوم ثابتة [2].", source_ids=["1", "2"]).passed
    assert not checks.rag_citation("الرسوم ثابتة [9].", source_ids=["1", "2"]).passed
    assert checks.rag_citation("الرسوم ثابتة [9].").passed
    assert not checks.rag_citation("الرسوم ثابتة.").passed


def test_every_check_has_a_promptfoo_assertion() -> None:
    context = {"config": {"dialect": "ar-EG"}}
    for name in CHECK_DEFAULTS:
        params = context if name == "msa_leak" else {}
        result = getattr(assertions, name)(EGYPTIAN, params)
        assert set(result) == {"pass", "score", "reason"}, name


def test_assertions_pass_config_and_handle_non_text_output() -> None:
    context = {"config": {"min_chars": 1, "max_chars": 5}}
    assert assertions.length_bounds("أهلا", context)["pass"] is True
    assert assertions.length_bounds("أهلا وسهلا بيك", context)["pass"] is False
    assert assertions.length_bounds(None, {})["pass"] is False
    structured = assertions.arabic_script_ratio({"reply": "أهلا"}, {"config": {}})
    assert structured["pass"] is False
