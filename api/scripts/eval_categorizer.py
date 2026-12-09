"""Measure categorization accuracy with the REAL model (M4's 85% target).

CI never calls a paid API, so this script is how the 85% figure is checked:
it runs the labeled fixture (40 invented rows) through the same pipeline as
an import (your-rules step skipped, built-in keywords, then Claude for the
rest, with names masked) and prints the accuracy, overall and for the AI
part alone.

Run it from api/ with a key (costs well under a cent with Haiku 5.5):
    ANTHROPIC_API_KEY=... uv run python -m scripts.eval_categorizer
Options: --ai-only sends every row to the model (no keyword rules), to
measure the model by itself.
"""

import argparse
import csv
import sys
from datetime import date
from pathlib import Path

from app.ai.anthropic_provider import AnthropicProvider
from app.ai.provider import AiItem
from app.config import get_settings
from app.services.builtin_categories import builtin_id
from app.services.categorizer import (
    AI_BATCH,
    BUILTIN_NAMES,
    UNCATEGORIZED,
    builtin_rule_specs,
    categorize,
)
from app.services.masking import mask_people
from app.services.money import parse_amount_cents

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "labeled_transactions.csv"
TARGET = 0.85


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--ai-only", action="store_true", help="skip the keyword rules")
    args = parser.parse_args()
    settings = get_settings()
    if not settings.anthropic_api_key:
        print("Set ANTHROPIC_API_KEY first (this script calls the real model).")
        return 2

    with FIXTURE.open() as f:
        rows = list(csv.DictReader(f))
    expected = {i: builtin_id(r["Expected"]) for i, r in enumerate(rows)}
    names = {BUILTIN_NAMES[k]: builtin_id(k) for k in BUILTIN_NAMES}
    rules = [] if args.ai_only else builtin_rule_specs()

    got: dict[int, object] = {}
    for i, r in enumerate(rows):
        got[i] = categorize(r["Description"], [], rules)
    for_ai = [i for i in got if got[i] is None]

    provider = AnthropicProvider(settings.anthropic_api_key, settings.ai_model_fast)
    choices = sorted(names) + [UNCATEGORIZED]
    for start in range(0, len(for_ai), AI_BATCH):
        batch = for_ai[start : start + AI_BATCH]
        items = [
            AiItem(
                id=f"t{n}",
                description=mask_people(rows[i]["Description"]),
                amount_cents=parse_amount_cents(rows[i]["Amount"]),
                posted_on=date.fromisoformat(rows[i]["Date"]),
            )
            for n, i in enumerate(batch)
        ]
        answers = provider.categorize(items, choices)
        for n, i in enumerate(batch):
            name = answers.get(f"t{n}")
            got[i] = names.get(name) if name else None

    right = sum(1 for i in got if got[i] == expected[i])
    ai_right = sum(1 for i in for_ai if got[i] == expected[i])
    print(f"Model: {settings.ai_model_fast}   rows: {len(rows)}   sent to the AI: {len(for_ai)}")
    if for_ai:
        print(f"AI accuracy on its rows: {ai_right}/{len(for_ai)} = {ai_right / len(for_ai):.0%}")
    print(f"Overall accuracy: {right}/{len(rows)} = {right / len(rows):.0%} (target {TARGET:.0%})")
    for i in got:
        if got[i] != expected[i]:
            print(f"  miss: {rows[i]['Description']!r}: expected {rows[i]['Expected']}")
    return 0 if right / len(rows) >= TARGET else 1


if __name__ == "__main__":
    sys.exit(main())
