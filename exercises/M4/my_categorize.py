"""Your version of categorize. See README.md for what it must do."""

import uuid
from collections.abc import Sequence

from app.services.categorizer import RuleSpec  # the rule shape; write the logic yourself


def categorize(
    description: str,
    user_rules: Sequence[RuleSpec],
    builtin_rules: Sequence[tuple[str, uuid.UUID]],
) -> uuid.UUID | None:
    raise NotImplementedError("Write me! See exercises/M4/README.md")
