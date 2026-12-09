"""Give each transaction a category: your rules, then built-in keywords, then AI.

`categorize` is the pure decision for one description (the M4 rewrite
exercise): the user's exact rules, then contains, then regex, then the
built-in keywords; the first match wins. Everything else in this module is
database plumbing around it. Rows a person categorized by hand
(`category_source = 'user'`) are never changed automatically.
"""

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.ai.provider import AiItem, AiProvider
from app.models import Category, CategoryRule, Transaction, User
from app.services.builtin_categories import BUILTIN_RULES, builtin_id
from app.services.masking import mask_people
from app.services.rules import keyword_matches, rule_matches

log = logging.getLogger("sewe.categorizer")

AI_BATCH = 50  # SPEC 7.2
_ORDER = {"exact": 0, "contains": 1, "regex": 2}

# English names the AI chooses from; the app shows translated names.
BUILTIN_NAMES = {
    "housing": "Housing",
    "groceries": "Groceries",
    "food": "Food & dining",
    "transport": "Transport",
    "shopping": "Shopping",
    "entertainment": "Entertainment",
    "subscriptions": "Subscriptions",
    "utilities": "Utilities & phone",
    "health": "Health",
    "travel": "Travel",
    "education": "Education",
    "fees": "Bank fees",
    "income": "Income",
    "transfer": "Transfers",
}
UNCATEGORIZED = "Uncategorized"


@dataclass(frozen=True)
class RuleSpec:
    match_type: str  # "exact" | "contains" | "regex"
    pattern: str
    category_id: uuid.UUID


def categorize(
    description: str,
    user_rules: Sequence[RuleSpec],
    builtin_rules: Sequence[tuple[str, uuid.UUID]],
) -> uuid.UUID | None:
    """The category for one description, or None to leave it for the AI."""
    for rule in sorted(user_rules, key=lambda r: _ORDER[r.match_type]):  # stable sort
        if rule_matches(rule.match_type, rule.pattern, description):
            return rule.category_id
    for keyword, category_id in builtin_rules:
        if keyword_matches(keyword, description):
            return category_id
    return None


def builtin_rule_specs() -> list[tuple[str, uuid.UUID]]:
    return [(keyword, builtin_id(key)) for keyword, key in BUILTIN_RULES]


def user_rule_specs(db: Session, user: User) -> list[RuleSpec]:
    rows = db.scalars(
        select(CategoryRule)
        .where(CategoryRule.user_id == user.id)
        .order_by(CategoryRule.created_at.desc())  # newest wins within a type
    )
    return [RuleSpec(r.match_type, r.pattern, r.category_id) for r in rows]


def apply_rules(db: Session, user: User, transactions: Sequence[Transaction]) -> int:
    """Rules only (fast, local). Returns how many rows got a category."""
    user_rules, builtins = user_rule_specs(db, user), builtin_rule_specs()
    changed = 0
    for tx in transactions:
        if tx.category_source == "user":
            continue
        category = categorize(tx.description_raw, user_rules, builtins)
        if category is not None and (tx.category_id != category or tx.category_source != "rule"):
            tx.category_id, tx.category_source = category, "rule"
            changed += 1
    return changed


def recategorize_with_rule(db: Session, user: User, rule: CategoryRule) -> int:
    """After a new rule: move every matching row not categorized by hand."""
    candidates = db.scalars(
        select(Transaction).where(
            Transaction.user_id == user.id,
            or_(Transaction.category_source.is_(None), Transaction.category_source != "user"),
        )
    )
    changed = 0
    for tx in candidates:
        if rule_matches(rule.match_type, rule.pattern, tx.description_raw) and (
            tx.category_id != rule.category_id or tx.category_source != "rule"
        ):
            tx.category_id, tx.category_source = rule.category_id, "rule"
            changed += 1
    return changed


def category_names(db: Session, user: User) -> dict[str, uuid.UUID]:
    """Name the AI sees → category id, for built-ins and the user's own."""
    names = {BUILTIN_NAMES[key]: builtin_id(key) for key in BUILTIN_NAMES}
    for category in db.scalars(select(Category).where(Category.user_id == user.id)):
        if category.custom_name:
            names[category.custom_name] = category.id
    return names


def categorize_with_ai(
    db: Session, user: User, transaction_ids: Sequence[uuid.UUID], ai: AiProvider
) -> int:
    """Ask the AI about rows no rule matched, 50 at a time. Never raises."""
    rows = list(
        db.scalars(
            select(Transaction).where(
                Transaction.user_id == user.id,
                Transaction.id.in_(transaction_ids),
                Transaction.category_id.is_(None),
                Transaction.category_source.is_(None),
            )
        )
    )
    if not rows:
        return 0
    names = category_names(db, user)
    choices = sorted(names) + [UNCATEGORIZED]
    changed = 0
    for start in range(0, len(rows), AI_BATCH):
        batch = rows[start : start + AI_BATCH]
        # Opaque per-batch ids: the AI never sees database ids.
        items = [
            AiItem(
                id=f"t{i}",
                description=mask_people(tx.description_raw),  # D-09: names never leave
                amount_cents=tx.amount_cents,
                posted_on=tx.posted_on,
            )
            for i, tx in enumerate(batch)
        ]
        try:
            answers = ai.categorize(items, choices)
        except Exception:  # an AI outage must never break an import
            log.exception("ai_categorize_failed")
            continue
        for i, tx in enumerate(batch):
            name = answers.get(f"t{i}")
            if name and name in names:
                tx.category_id, tx.category_source = names[name], "ai"
                changed += 1
    return changed


def run_ai_job(user_id: uuid.UUID, transaction_ids: list[uuid.UUID], ai: AiProvider) -> None:
    """Background task after an import: its own database session, because the
    request's session is already closed when background tasks run."""
    from sqlalchemy.orm import sessionmaker

    from app.db import get_engine

    with sessionmaker(bind=get_engine())() as db:
        user = db.get(User, user_id)
        if user is None:  # account deleted meanwhile
            return
        changed = categorize_with_ai(db, user, transaction_ids, ai)
        db.commit()
        log.info("ai_categorized", extra={"rows": len(transaction_ids), "changed": changed})
