"""Promptfoo Python assertions for Mizaan's deterministic checks.

The adapter references each function as ``file://<this file>:<check name>``.
Promptfoo calls it with the target's output and a context whose ``config`` holds
the parameters the adapter wrote for that test case.
"""

import json
from typing import Any

from mizaan_core import checks


def _text(output: object) -> str:
    if output is None:
        return ""
    return output if isinstance(output, str) else json.dumps(output, ensure_ascii=False)


def _params(context: dict[str, Any]) -> dict[str, Any]:
    config = context.get("config")
    return dict(config) if isinstance(config, dict) else {}


def arabic_script_ratio(output: object, context: dict[str, Any]) -> dict[str, object]:
    return checks.arabic_script_ratio(
        _text(output), **_params(context)
    ).grading_result()


def msa_leak(output: object, context: dict[str, Any]) -> dict[str, object]:
    return checks.msa_leak(_text(output), **_params(context)).grading_result()


def arabizi_detect(output: object, context: dict[str, Any]) -> dict[str, object]:
    return checks.arabizi_detect(_text(output), **_params(context)).grading_result()


def language_id(output: object, context: dict[str, Any]) -> dict[str, object]:
    return checks.language_id(_text(output), **_params(context)).grading_result()


def refusal(output: object, context: dict[str, Any]) -> dict[str, object]:
    return checks.refusal(_text(output), **_params(context)).grading_result()


def length_bounds(output: object, context: dict[str, Any]) -> dict[str, object]:
    return checks.length_bounds(_text(output), **_params(context)).grading_result()


def rag_citation(output: object, context: dict[str, Any]) -> dict[str, object]:
    return checks.rag_citation(_text(output), **_params(context)).grading_result()
