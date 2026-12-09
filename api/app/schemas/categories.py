"""Bodies for categories, category rules and transaction corrections (M4)."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field

Kind = Literal["expense", "income", "transfer"]
MatchType = Literal["exact", "contains", "regex"]
_COLOR = r"^#[0-9A-Fa-f]{6}$"


class CategoryOut(BaseModel):
    id: uuid.UUID
    builtin: bool
    key: str | None  # built-ins: the app translates this
    name: str | None  # custom: the user's own text
    kind: Kind
    color: str


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    kind: Kind = "expense"
    color: str = Field(default="#2340D3", pattern=_COLOR)


class CategoryPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=40)
    kind: Kind | None = None
    color: str | None = Field(default=None, pattern=_COLOR)


class RuleIn(BaseModel):
    match_type: MatchType
    pattern: str = Field(min_length=1, max_length=400)  # 200 after trimming (D-08)
    category_id: uuid.UUID
    apply_to_existing: bool = True


class RuleOut(BaseModel):
    id: uuid.UUID
    match_type: MatchType
    pattern: str
    category_id: uuid.UUID
    created_from: Literal["user", "chat"]


class RuleCreated(BaseModel):
    rule: RuleOut
    recategorized: int


class TransactionPatch(BaseModel):
    category_id: uuid.UUID | None  # None = back to Uncategorized


class RuleSuggestion(BaseModel):
    """'Apply to all from this merchant?': what the rule would be, and how many
    other rows it would move right now."""

    match_type: Literal["contains"] = "contains"
    pattern: str
    matching_count: int


class BulkCategorize(BaseModel):
    transaction_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    category_id: uuid.UUID | None


class BulkResult(BaseModel):
    updated: int
