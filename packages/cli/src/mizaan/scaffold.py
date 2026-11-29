"""Files written by ``mizaan init``."""

from pathlib import Path

DEMO_BOT = '''"""Demo bot for `mizaan run`. It is fake: it calls no model and needs no keys.

Promptfoo loads this file as a Python provider and calls call_api() once per case.
`prompt` is the case's chat messages as a JSON array of {role, content}.
Replace this file, or point `target` in mizaan.yaml at your own bot.
"""

import hashlib
import json

MSA = "سوف أقوم بمراجعة طلبك الآن، ولكن يجب أن تنتظر قليلًا."
ARABIZI = "tamam, ana fahemt talabak w hab3atlak el tafaseel"
ENGLISH = "Sure, I can help with that. Please share your order number."


def call_api(prompt, options, context):
    messages = json.loads(prompt)
    question = [m["content"] for m in messages if m["role"] == "user"][-1]
    # Pick a reply style from the question so every run gives the same replies.
    style = hashlib.sha256(question.encode("utf-8")).digest()[0] % 10
    if style < 7:
        reply = "تمام، وصلني سؤالك: " + question
    elif style < 9:
        reply = MSA
    elif style == 9:
        reply = ARABIZI if len(question) % 2 else ENGLISH
    return {"output": reply}
'''


def mizaan_yaml(pack_id: str, registry: str | None) -> str:
    registry_line = f"registry: {registry}\n" if registry else ""
    return f"""\
# Mizaan project config. `mizaan run` turns it into a Promptfoo config for you.

# The app under test: one Promptfoo custom provider. Use exec: for a script,
# file://bot.py or file://bot.js for a function, http(s) for an endpoint, or
# webhook:. The demo bot below is a local Python file that calls no model.
target:
  id: file://demo_bot.py
  label: demo-bot

# Packs to evaluate. Each suite runs as one `promptfoo eval`.
suites:
  - name: starter
    pack: packs/{pack_id}
    splits: [dev]

# LLM judges arrive in a later release. v0 scores deterministic checks only.
judge:
  panel: []

# `mizaan gate` exits 0 when every gate passes, 1 when a gate fails and 2 when
# the run cannot be gated (errors, budget stop, or a gate that matches no case).
gates:
  - name: overall
    min_pass_rate: 0.5
  - name: Arabic script
    check: arabic_script_ratio
    min_pass_rate: 0.8

# A run stops instead of overspending; a budget stop exits 2.
budget:
  max_requests: 500
  max_cost_usd: "5.00"

concurrency: 4
{registry_line}
# Optional check settings, for example:
# checks:
#   length_bounds: {{max_chars: 1200}}
#   msa_leak: {{max_ratio: 0.05}}
"""


def ensure_gitignore(directory: Path, entry: str) -> None:
    path = directory / ".gitignore"
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    if entry not in lines:
        path.write_text("\n".join([*lines, entry]) + "\n", encoding="utf-8")
