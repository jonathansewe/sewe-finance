"""The chat's tools (SPEC 7.5, D-07): thin wrappers over services/reports.py.

The model picks a tool and its arguments; THIS code runs it for the signed-in
user (the model never sees or chooses a user id) and returns figures as
`{"amount_cents": int, "display": "$1,234.56"}`. The model quotes `display`;
services/grounding.py checks that it did. Merchant names pass through
`mask_people`, so a Zelle recipient never reaches the model (SPEC 6.4).
"""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import clock
from app.errors import ApiError
from app.models import Category, User
from app.services import reports
from app.services.masking import mask_people
from app.services.report_text import category_name, money

PERIODS = ["day", "week", "month", "year", "custom"]
_NULL_DATE = {"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}]}


def _tool(name: str, description: str, properties: dict[str, Any]) -> dict[str, Any]:
    """A strict tool: every property required (optional ones are nullable)."""
    return {
        "name": name,
        "description": description,
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": list(properties),
            "additionalProperties": False,
        },
    }


_PERIOD = {
    "period": {"type": "string", "enum": PERIODS, "description": "The length of the period"},
    "on": {**_NULL_DATE, "description": "Any day inside the period, YYYY-MM-DD; null = today"},
    "from": {**_NULL_DATE, "description": "Start day; only for period 'custom', else null"},
    "to": {**_NULL_DATE, "description": "End day; only for period 'custom', else null"},
}

TOOLS: list[dict[str, Any]] = [
    _tool(
        "get_period_summary",
        "Total spent, total income and net for one period.",
        _PERIOD,
    ),
    _tool(
        "get_spending_by_category",
        "Spending per category for one period, biggest first.",
        _PERIOD,
    ),
    _tool(
        "get_trend",
        "Spent and income for each of the last 6 or 12 periods (day, week, month or year).",
        {
            "period": {"type": "string", "enum": PERIODS[:4]},
            "on": {**_NULL_DATE, "description": "A day inside the newest period; null = today"},
            "count": {"type": "integer", "enum": [6, 12]},
        },
    ),
    _tool(
        "get_top_merchants",
        "The merchants with the most spending in one period.",
        {**_PERIOD, "limit": {"type": "integer", "enum": [3, 5, 10]}},
    ),
    _tool(
        "get_subscriptions",
        "Recurring charges detected in the last year (same merchant, similar amount, regular gap).",
        {},
    ),
    _tool(
        "get_category_list",
        "The names of the user's categories (built-in and their own).",
        {},
    ),
]


def _amount(cents: int, language: str) -> dict[str, Any]:
    return {"amount_cents": cents, "display": money(cents, language)}


def _period(args: dict[str, Any]) -> tuple[reports.Period, date, date, date]:
    period = args.get("period")
    if period not in PERIODS:
        raise ApiError(422, "period_invalid", "period must be day, week, month, year or custom")
    on = _date(args.get("on")) or clock.utcnow().date()
    start, end = reports.period_range(period, on, _date(args.get("from")), _date(args.get("to")))
    return period, on, start, end


def _date(value: object) -> date | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise ApiError(422, "period_invalid", f"Not a date: {value}") from None


def run_tool(
    db: Session, user: User, language: str, name: str, args: dict[str, Any]
) -> dict[str, Any]:
    """Run one tool for `user`. Raises ApiError for bad arguments."""
    if name == "get_category_list":
        return {"categories": sorted(_category_names(db, user, language).values())}
    if name == "get_subscriptions":
        found = reports.subscriptions(db, user.id)
        return {
            "subscriptions": [
                {
                    "merchant": mask_people(s.merchant),
                    "typical_amount": _amount(s.typical_amount_cents, language),
                    "every_days": s.cadence_days,
                    "last_seen_on": s.last_seen_on.isoformat(),
                    "next_expected_on": s.next_expected_on.isoformat(),
                }
                for s in found
            ]
        }
    if name == "get_trend":
        period = args.get("period")
        if period not in PERIODS[:4] or args.get("count") not in (6, 12):
            raise ApiError(422, "period_invalid", "period must be day..year and count 6 or 12")
        on = _date(args.get("on")) or clock.utcnow().date()
        points = reports.trend(db, user.id, period, on, int(args["count"]))
        return {
            "points": [
                {
                    "start": p.start.isoformat(),
                    "end": p.end.isoformat(),
                    "spent": _amount(p.spent_cents, language),
                    "income": _amount(p.income_cents, language),
                }
                for p in points
            ]
        }
    if name in ("get_period_summary", "get_spending_by_category", "get_top_merchants"):
        _, _, start, end = _period(args)
        rows = reports.load_rows(db, user.id, start, end)
        head = {"start": start.isoformat(), "end": end.isoformat()}
        if name == "get_period_summary":
            t = reports.totals(rows)
            return {
                **head,
                "spent": _amount(t.spent_cents, language),
                "income": _amount(t.income_cents, language),
                "net": _amount(t.net_cents, language),
                "transaction_count": t.transaction_count,
            }
        if name == "get_spending_by_category":
            names = _category_names(db, user, language)
            items = reports.by_category(rows)
            return {
                **head,
                "total_spent": _amount(sum(i.spent_cents for i in items), language),
                "categories": [
                    {
                        "category": names.get(i.category_id, names[None]),
                        "spent": _amount(i.spent_cents, language),
                        "transaction_count": i.count,
                    }
                    for i in items
                ],
            }
        limit = 5 if args.get("limit") not in (3, 5, 10) else int(args["limit"])
        return {
            **head,
            "merchants": [
                {
                    "merchant": mask_people(m.merchant),
                    "spent": _amount(m.spent_cents, language),
                    "transaction_count": m.count,
                }
                for m in reports.top_merchants(rows, limit)
            ],
        }
    raise ApiError(422, "unknown_tool", f"No such tool: {name}")


def _category_names(db: Session, user: User, language: str) -> dict[uuid.UUID | None, str]:
    names: dict[uuid.UUID | None, str] = {None: category_name(None, None, language)}
    for c in db.scalars(
        select(Category).where((Category.user_id.is_(None)) | (Category.user_id == user.id))
    ):
        names[c.id] = category_name(c.name_key, c.custom_name, language)
    return names
