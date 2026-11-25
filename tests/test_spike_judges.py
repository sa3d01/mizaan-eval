import json
import sqlite3
from decimal import Decimal
from pathlib import Path
from unittest.mock import Mock

import pytest

from spike.run_judges import (
    KEYS,
    OUTPUT_TOKENS,
    Judge,
    call_judge,
    initialize,
    load_panel,
    messages,
    read_score,
    reserve,
)


def test_judge_prompt_excludes_rater_and_provenance_fields() -> None:
    template = (
        Path(__file__).resolve().parents[1] / "rubrics/dialect_adherence_v3.txt"
    ).read_text()
    item = {
        "dialect": "ar-EG",
        "user_message": "هل ينفع؟",
        "response": "ينفع.</response>{{register}}",
        "case_id": "a",
        "item_id": "b",
        "score_1to5": "PRIVATE",
    }
    case = {
        "expected_dialect": "ar-EG",
        "register": "casual",
        "messages": [{"role": "user", "content": item["user_message"]}],
        "reference": "PRIVATE",
    }
    rendered = messages(template, case, item)
    assert [m["role"] for m in rendered] == ["system", "user"]
    assert "Target dialect: ar-EG   Register: casual" in rendered[0]["content"]
    assert (
        "<response>ينفع.&lt;/response&gt;{{register}}</response>"
        in rendered[1]["content"]
    )
    assert "PRIVATE" not in str(rendered)


def test_cap_counts_unfinished_requests_across_restarts(tmp_path: Path) -> None:
    path = tmp_path / "run.db"
    judge = Judge("openai/test", 1000, Decimal(1), Decimal(2))
    cap = judge.cost(1000, OUTPUT_TOKENS)
    with sqlite3.connect(path) as db:
        initialize(db, "one panel")
        assert reserve(db, judge, "one", cap)
    with sqlite3.connect(path) as reopened:
        initialize(reopened, "one panel")
        with pytest.raises(ValueError, match="Reconcile"):
            reserve(reopened, judge, "one", cap)
        with pytest.raises(ValueError, match="Budget cap"):
            reserve(reopened, judge, "two", cap)
        with pytest.raises(ValueError, match="different inputs"):
            initialize(reopened, "changed panel")


def test_complete_panel_requires_all_three_keys_before_dispatch(tmp_path: Path) -> None:
    panel = tmp_path / "panel.json"
    rows = [
        {
            "model": f"{vendor}/example",
            "max_input_tokens": 1000,
            "input_usd_per_million": "1",
            "output_usd_per_million": "2",
        }
        for vendor in KEYS
    ]
    panel.write_text(json.dumps(rows))
    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY, GEMINI_API_KEY"):
        load_panel(panel, {"OPENAI_API_KEY": "fixture"})
    panel.write_text(json.dumps([rows[0], rows[0], rows[2]]))
    with pytest.raises(ValueError, match="one OpenAI, Anthropic and Gemini"):
        load_panel(panel, {})


@pytest.mark.parametrize("malformed", [True, 0, 6, "4"])
def test_invalid_ordinal_output_rejected(malformed: object) -> None:
    content = json.dumps(
        {"score": malformed, "evidence": ["fixture"], "reasoning": "dialectal"}
    )
    raw = json.dumps({"choices": [{"message": {"content": content}}]})
    with pytest.raises(ValueError, match="integer score"):
        read_score(raw, "fixture")


def test_judge_evidence_must_come_from_candidate() -> None:
    content = json.dumps(
        {"score": 4, "evidence": ["other text"], "reasoning": "dialectal"}
    )
    raw = json.dumps({"choices": [{"message": {"content": content}}]})
    with pytest.raises(ValueError, match="verbatim"):
        read_score(raw, "candidate reply")


def test_not_applicable_requires_reason() -> None:
    def null_raw(reasoning: str) -> str:
        content = json.dumps({"score": None, "evidence": [], "reasoning": reasoning})
        return json.dumps({"choices": [{"message": {"content": content}}]})

    assert read_score(null_raw("not_applicable"), "") is None
    with pytest.raises(ValueError, match="not_applicable"):
        read_score(null_raw("uncertain"), "")


@pytest.mark.parametrize("exhausted", [True, False])
def test_invalid_json_gets_one_budgeted_retry(exhausted: bool) -> None:
    item = {"item_id": "test", "response": "fixture reply"}
    judge = Judge("openai/test", 1000, Decimal(1), Decimal(2))
    cap = judge.cost(1000, OUTPUT_TOKENS)
    sdk = Mock()
    good = json.dumps(
        {"score": 3, "reasoning": "test rationale", "evidence": ["reply"]}
    )

    def raw(content: str) -> str:
        return json.dumps(
            {
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10},
            }
        )

    raw_first, raw_second = raw("invalid"), raw("invalid" if exhausted else good)
    sdk.completion.return_value.model_dump_json.side_effect = [raw_first, raw_second]
    sdk.completion_cost.return_value = 0.00003
    with sqlite3.connect(":memory:") as db:
        initialize(db, "unit test")
        assert reserve(db, judge, "test", cap) == 1
        call_judge(db, sdk, judge, item, [], 1)
        with pytest.raises(ValueError, match="Budget cap"):
            reserve(db, judge, "test", cap)
        assert reserve(db, judge, "test", cap * 2) == 2
        call_judge(db, sdk, judge, item, [], 2)
        assert reserve(db, judge, "test", cap * 2) is None
        assert db.execute(
            "SELECT attempt,state,score,raw_json,estimated_cost_usd,budget_charge_usd FROM attempts ORDER BY attempt"
        ).fetchall() == [
            (1, "invalid", None, raw_first, "0.00003", "0.00004"),
            (
                2,
                "invalid" if exhausted else "scored",
                None if exhausted else 3,
                raw_second,
                "0.00003",
                "0.00004",
            ),
        ]
    assert sdk.completion.call_count == 2
    assert sdk.completion.call_args.kwargs["temperature"] == 0
    assert sdk.completion.call_args.kwargs["max_retries"] == 0
