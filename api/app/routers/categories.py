"""Categories (built-in + the user's own) and the rules that assign them.

Built-ins are shared rows with no owner, so they can't be renamed or
deleted; a custom category belongs to one user. Creating a rule can move
existing rows right away (`apply_to_existing`), which is how "Apply to all
from this merchant?" works. Rows categorized by hand are never moved.
"""

import uuid

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import ApiError
from app.models import Category, CategoryRule, User
from app.schemas.categories import (
    CategoryIn,
    CategoryOut,
    CategoryPatch,
    RuleCreated,
    RuleIn,
    RuleOut,
)
from app.security.deps import require_totp
from app.services.categorizer import BUILTIN_NAMES, recategorize_with_rule
from app.services.rules import validate_pattern

router = APIRouter(tags=["categories"])


def visible_category(db: Session, user: User, category_id: uuid.UUID) -> Category:
    """A built-in or one of the user's own; anything else is a 404."""
    category = db.scalar(
        select(Category).where(
            Category.id == category_id,
            or_(Category.user_id.is_(None), Category.user_id == user.id),
        )
    )
    if category is None:
        raise ApiError(404, "category_not_found", "No such category")
    return category


def _out(c: Category) -> CategoryOut:
    return CategoryOut(
        id=c.id,
        builtin=c.user_id is None,
        key=c.name_key,
        name=c.custom_name,
        kind=c.kind,  # type: ignore[arg-type]
        color=c.color,
    )


def _check_name_free(
    db: Session, user: User, name: str, except_id: uuid.UUID | None = None
) -> None:
    taken = {n.casefold() for n in BUILTIN_NAMES.values()} | {k.casefold() for k in BUILTIN_NAMES}
    if name.casefold() in taken:
        raise ApiError(409, "category_exists", "A built-in category already has this name")
    query = select(Category.id).where(
        Category.user_id == user.id, func.lower(Category.custom_name) == name.casefold()
    )
    if except_id:
        query = query.where(Category.id != except_id)
    if db.scalar(query) is not None:
        raise ApiError(409, "category_exists", "You already have a category with this name")


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> list[CategoryOut]:
    rows = db.scalars(
        select(Category)
        .where(or_(Category.user_id.is_(None), Category.user_id == user.id))
        .order_by(Category.user_id.is_(None).desc(), Category.created_at)
    )
    return [_out(c) for c in rows]


@router.post("/categories", response_model=CategoryOut, status_code=201)
def create_category(
    body: CategoryIn,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> CategoryOut:
    name = " ".join(body.name.split())
    _check_name_free(db, user, name)
    category = Category(user_id=user.id, custom_name=name, kind=body.kind, color=body.color)
    db.add(category)
    db.commit()
    return _out(category)


def _own_custom(db: Session, user: User, category_id: uuid.UUID) -> Category:
    category = visible_category(db, user, category_id)
    if category.user_id is None:
        raise ApiError(403, "category_builtin", "Built-in categories can't be changed")
    return category


@router.patch("/categories/{category_id}", response_model=CategoryOut)
def patch_category(
    category_id: uuid.UUID,
    body: CategoryPatch,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> CategoryOut:
    category = _own_custom(db, user, category_id)
    if body.name is not None:
        name = " ".join(body.name.split())
        _check_name_free(db, user, name, except_id=category.id)
        category.custom_name = name
    if body.kind is not None:
        category.kind = body.kind
    if body.color is not None:
        category.color = body.color
    db.commit()
    return _out(category)


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(
    category_id: uuid.UUID,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> Response:
    # Its rules go with it (CASCADE); its rows become Uncategorized (SET NULL).
    db.delete(_own_custom(db, user, category_id))
    db.commit()
    return Response(status_code=204)


def _rule_out(r: CategoryRule) -> RuleOut:
    return RuleOut(
        id=r.id,
        match_type=r.match_type,  # type: ignore[arg-type]
        pattern=r.pattern,
        category_id=r.category_id,
        created_from=r.created_from,  # type: ignore[arg-type]
    )


@router.get("/category-rules", response_model=list[RuleOut])
def list_rules(
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> list[RuleOut]:
    rows = db.scalars(
        select(CategoryRule)
        .where(CategoryRule.user_id == user.id)
        .order_by(CategoryRule.created_at.desc())
    )
    return [_rule_out(r) for r in rows]


@router.post("/category-rules", response_model=RuleCreated, status_code=201)
def create_rule(
    body: RuleIn,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> RuleCreated:
    pattern = validate_pattern(body.match_type, body.pattern)
    visible_category(db, user, body.category_id)
    rule = CategoryRule(
        user_id=user.id,
        match_type=body.match_type,
        pattern=pattern,
        category_id=body.category_id,
        created_from="user",
    )
    db.add(rule)
    db.flush()
    moved = recategorize_with_rule(db, user, rule) if body.apply_to_existing else 0
    db.commit()
    return RuleCreated(rule=_rule_out(rule), recategorized=moved)


@router.delete("/category-rules/{rule_id}", status_code=204)
def delete_rule(
    rule_id: uuid.UUID,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> Response:
    rule = db.scalar(
        select(CategoryRule).where(CategoryRule.id == rule_id, CategoryRule.user_id == user.id)
    )
    if rule is None:
        raise ApiError(404, "rule_not_found", "No such rule")
    # Rows it already moved keep their category; deleting a rule isn't an undo.
    db.delete(rule)
    db.commit()
    return Response(status_code=204)
