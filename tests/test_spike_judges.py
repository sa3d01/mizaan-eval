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
    blind = {
        "dialect": "ar-EG",
        "user_message": "هل ينفع؟",
        "response": "ينفع.",
    }
    item = {**blind, "case_id": "a", "item_id": "b", "score_1to5": "PRIVATE"}
    rendered = messages("use rubric", item)
    assert rendered[0] == {"role": "system", "content": "use rubric"}
    assert json.loads(rendered[1]["content"]) == blind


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
    content = json.dumps({"score": malformed, "evidence": "fixture"})
    raw = json.dumps({"choices": [{"message": {"content": content}}]})
    with pytest.raises(ValueError, match="integer score"):
        read_score(raw, "fixture")


def test_judge_evidence_must_come_from_candidate() -> None:
    content = json.dumps({"score": 4, "evidence": "other text"})
    raw = json.dumps({"choices": [{"message": {"content": content}}]})
    with pytest.raises(ValueError, match="verbatim"):
        read_score(raw, "candidate reply")


def test_offline_response_is_recorded_once() -> None:
    candidate = "fixture reply"
    item = {
        "item_id": "test",
        "case_id": "example",
        "dialect": "fixture",
        "user_message": "test question",
        "response": candidate,
    }
    judge = Judge("openai/test", 1000, Decimal(1), Decimal(2))
    cap = judge.cost(1000, OUTPUT_TOKENS)
    sdk = Mock()
    raw = json.dumps(
        {
            "choices": [
                {"message": {"content": json.dumps({"score": 3, "evidence": "reply"})}}
            ],
            "usage": {"prompt_tokens": 20, "completion_tokens": 10},
        }
    )
    sdk.completion.return_value.model_dump_json.return_value = raw
    sdk.completion_cost.return_value = 0.00003
    with sqlite3.connect(":memory:") as db:
        initialize(db, "unit test")
        assert reserve(db, judge, item["item_id"], cap)
        call_judge(db, sdk, judge, item, "fixture rubric")
        assert not reserve(db, judge, item["item_id"], cap)
        assert db.execute(
            "SELECT state, score, raw_json, estimated_cost_usd, budget_charge_usd FROM judgments"
        ).fetchone() == ("scored", 3, raw, "0.00003", "0.00004")
    assert sdk.completion.call_args.kwargs["temperature"] == 0
    assert sdk.completion.call_args.kwargs["max_retries"] == 0
