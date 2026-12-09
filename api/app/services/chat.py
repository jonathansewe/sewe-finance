"""One chat turn (SPEC 7.5, D-07, D-21): ask → tools → verify → answer.

The model may call the report tools (`ai/chat_tools.py`) as often as it
likes, up to MAX_STEPS model calls. Then two safety checks run on its
answer, each allowing ONE retry with a correction message:
  1. Missing tool call: Sonnet 5.5 rejects forced `tool_choice` (D-21), so
     "use the tools" is a prompt instruction; if a money question got no
     tool call, we ask again.
  2. Grounding: every money figure must appear in this turn's tool results
     (`services/grounding.py`). If it still fails after the retry, nothing
     from the answer is shown ("I couldn't verify that number").
The turn is a generator of small events, which the router streams.
"""

import json
import logging
import re
import uuid
from collections.abc import Iterator
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, sessionmaker

from app import clock
from app.ai.chat_tools import TOOLS, run_tool
from app.ai.prompts import chat_v1
from app.ai.provider import AiProvider
from app.db import get_engine
from app.errors import ApiError
from app.models import ChatMessage, ChatUsage, User, UserSettings
from app.services.grounding import find_ungrounded_amounts

log = logging.getLogger("sewe.chat")

MAX_STEPS = 6  # model calls per question, tool rounds included
KEEP_MESSAGES = 50  # SPEC 5: the last 50 per user
CONTEXT_MESSAGES = 6  # how much history the model sees
DAILY_QUESTIONS = 50  # SPEC 11.3: a per-user daily limit

# A heuristic, not a classifier: words that mean "this is about my money".
# It only decides whether to nag the model once when it skipped the tools;
# the grounding check is the real guard against invented numbers.
_MONEY_QUESTION = re.compile(
    r"spen[dt]|spending|how much|total|income|earn|salary|paid|pay\b|cost|budget|"
    r"subscri|recurring|categor|merchant|store|trend|compare|average|biggest|most|"
    r"d[eé]pens|combien|revenu|pay[eé]|abonnement|cat[eé]gorie|marchand|tendance|"
    r"gast|cu[aá]nto|ingres|pag[uó]|suscripci|categor[ií]a|comercio|tendencia|"
    r"\$",
    re.IGNORECASE,
)


def needs_tools(question: str) -> bool:
    return bool(_MONEY_QUESTION.search(question))


def check_limit(db: Session, user: User) -> None:
    """Count this question against today's allowance, or raise 429.

    One atomic upsert, so two tabs can't both slip under the limit. The count
    lives in `chat_usage`, not in the history, which is capped and clearable."""
    upsert = (
        insert(ChatUsage)
        .values(user_id=user.id, day=clock.utcnow().date(), questions=1)
        .on_conflict_do_update(
            index_elements=[ChatUsage.user_id, ChatUsage.day],
            set_={"questions": ChatUsage.questions + 1},
        )
        .returning(ChatUsage.questions)
    )
    asked = db.execute(upsert).scalar_one()
    db.commit()
    if asked > DAILY_QUESTIONS:
        raise ApiError(429, "chat_limit", f"Up to {DAILY_QUESTIONS} questions per day")


def history(db: Session, user_id: uuid.UUID, limit: int = KEEP_MESSAGES) -> list[ChatMessage]:
    """The last `limit` messages, oldest first."""
    rows = db.scalars(
        select(ChatMessage)
        .where(ChatMessage.user_id == user_id)
        .order_by(ChatMessage.seq.desc())
        .limit(limit)
    )
    return list(reversed(list(rows)))


def clear_history(db: Session, user: User) -> None:
    db.execute(delete(ChatMessage).where(ChatMessage.user_id == user.id))
    db.commit()


def _context(db: Session, user_id: uuid.UUID) -> list[dict[str, Any]]:
    """Recent turns as plain text. Old figures are NOT trusted: the prompt says to
    call the tools again, and the grounding check only accepts this turn's results."""
    rows = [m for m in history(db, user_id, CONTEXT_MESSAGES) if m.status == "ok"]
    while rows and rows[0].role != "user":
        rows.pop(0)
    return [{"role": m.role, "content": m.content} for m in rows]


def _save(db: Session, user_id: uuid.UUID, question: str, answer: str, status: str) -> None:
    db.add(ChatMessage(user_id=user_id, role="user", content=question))
    db.flush()
    db.add(ChatMessage(user_id=user_id, role="assistant", content=answer, status=status))
    db.flush()
    keep = select(ChatMessage.id).where(ChatMessage.user_id == user_id)
    keep = keep.order_by(ChatMessage.seq.desc()).limit(KEEP_MESSAGES)
    db.execute(
        delete(ChatMessage).where(ChatMessage.user_id == user_id, ChatMessage.id.not_in(keep))
    )
    db.commit()


def run_turn(user_id: uuid.UUID, question: str, ai: AiProvider) -> Iterator[dict[str, Any]]:
    """Events: {"type": "tool", "name"}, then one of {"type": "answer", "text"},
    {"type": "unverified"} or {"type": "error", "code"}, then {"type": "done"}.

    Opens its own database session: the request's session is closed by the time
    a streamed response is produced."""
    with sessionmaker(bind=get_engine())() as db:
        user = db.get(User, user_id)
        if user is None:
            yield {"type": "error", "code": "not_authenticated"}
            yield {"type": "done"}
            return
        language = (
            db.scalar(select(UserSettings.language).where(UserSettings.user_id == user_id)) or "en"
        )
        system = chat_v1.system(language, clock.utcnow().date().isoformat())
        messages = [*_context(db, user_id), {"role": "user", "content": question}]
        results: list[dict[str, Any]] = []
        asked_for_tools = asked_for_numbers = called_tools = False

        for _ in range(MAX_STEPS):
            step = ai.chat_step(system, messages, TOOLS)
            if step is None or (not step.tool_calls and not step.text.strip()):
                yield {"type": "error", "code": "ai_unavailable"}
                break
            if step.tool_calls:
                called_tools = True
                blocks: list[dict[str, Any]] = []
                for call in step.tool_calls:
                    yield {"type": "tool", "name": call.name}
                    block: dict[str, Any] = {"type": "tool_result", "tool_use_id": call.id}
                    try:
                        result = run_tool(db, user, language, call.name, call.input)
                        results.append(result)
                        block["content"] = json.dumps(result, ensure_ascii=False)
                    except ApiError as exc:  # bad arguments: tell the model, don't crash
                        block["content"] = exc.message
                        block["is_error"] = True
                    blocks.append(block)
                messages += [
                    {"role": "assistant", "content": step.content},
                    {"role": "user", "content": blocks},
                ]
                continue

            text = step.text.strip()
            if not called_tools and not asked_for_tools and needs_tools(question):
                asked_for_tools = True
                messages += [
                    {"role": "assistant", "content": step.content},
                    {"role": "user", "content": chat_v1.CORRECTION_TOOLS},
                ]
                continue
            bad = find_ungrounded_amounts(text, results)
            if bad and not asked_for_numbers:
                asked_for_numbers = True
                messages += [
                    {"role": "assistant", "content": step.content},
                    {
                        "role": "user",
                        "content": chat_v1.CORRECTION_NUMBERS.format(figures=", ".join(bad)),
                    },
                ]
                continue
            if bad:
                log.warning("chat_unverified", extra={"figures": len(bad)})
                _save(db, user_id, question, "", "unverified")
                yield {"type": "unverified"}
            else:
                _save(db, user_id, question, text, "ok")
                yield {"type": "answer", "text": text}
            break
        else:
            yield {"type": "error", "code": "ai_unavailable"}
        yield {"type": "done"}
