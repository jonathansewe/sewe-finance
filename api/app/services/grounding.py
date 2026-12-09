"""The grounding check (SPEC 7.5, D-07): every money figure in the AI's
answer must come from a tool result of the same turn.

The model is told to quote the `display` strings it was given and never to
add, subtract or round. This is the safety net for when it does anyway: any
amount in the answer whose cents don't appear in the tool results is
"ungrounded", and the answer is not shown. `find_ungrounded_amounts` is
the M7 exercise.
"""

import re
from collections.abc import Iterable, Sequence

# A number with optional thousands separators (comma, dot, space, narrow
# no-break space) and optional 1-2 decimals: 12  1,234.56  1.234,56  12,34
_NUMBER = r"\d{1,3}(?:[,.\s  ]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
_BEFORE = r"(?:US\$|USD|\$)\s?"
_AFTER = r"\s?(?:US\$|USD|\$\s?US|\$|dollars?|d[oó]lares?)(?![A-Za-z])"
_MONEY = re.compile(rf"{_BEFORE}(?P<a>{_NUMBER})|(?P<b>{_NUMBER}){_AFTER}", re.IGNORECASE)


def _to_cents(number: str) -> int:
    """'1,234.56' / '1.234,56' / '12,34' / '1 234' → integer cents."""
    digits = re.sub(r"[\s  ]", "", number)
    match = re.search(r"[.,](\d{1,2})$", digits)
    if match:  # 1-2 digits after the last separator: a decimal part
        whole = re.sub(r"[.,]", "", digits[: match.start()])
        return int(whole or "0") * 100 + int(match.group(1).ljust(2, "0"))
    return int(re.sub(r"[.,]", "", digits)) * 100  # every separator was a thousands mark


def money_figures(text: str) -> list[tuple[str, int]]:
    """Each money figure in `text`: (as written, cents), in order."""
    found: list[tuple[str, int]] = []
    for m in _MONEY.finditer(text):
        found.append((m.group(0).strip(), _to_cents(m.group("a") or m.group("b"))))
    return found


def _tool_cents(node: object) -> Iterable[int]:
    """Every amount a tool result carries: `*_cents` integers and `display` strings."""
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(value, int) and not isinstance(value, bool) and key.endswith("_cents"):
                yield abs(value)
            elif key == "display" and isinstance(value, str):
                yield from (cents for _, cents in money_figures(value))
            else:
                yield from _tool_cents(value)
    elif isinstance(node, list):
        for item in node:
            yield from _tool_cents(item)


def find_ungrounded_amounts(answer_text: str, tool_results: Sequence[object]) -> list[str]:
    """Money figures in the answer that no tool result contains (sign ignored)."""
    allowed = {cents for result in tool_results for cents in _tool_cents(result)}
    bad: list[str] = []
    for written, cents in money_figures(answer_text):
        if cents not in allowed and written not in bad:
            bad.append(written)
    return bad
