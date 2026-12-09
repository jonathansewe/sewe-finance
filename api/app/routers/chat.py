"""Chat endpoints (SPEC 8): ask a question, read or clear the history.

POST /chat answers as a server-sent-event stream. Each event is a line
`data: {json}` and a blank line. The stream reports progress ("tool" events
while the report tools run) and then the *verified* answer: the text is only
sent after the grounding check passed (services/chat.py), so there is
nothing to un-say if a number turns out to be invented.
"""

import json
from collections.abc import Iterator

from fastapi import APIRouter, Depends, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.ai.provider import AiProvider, get_ai_provider
from app.db import get_session
from app.models import User
from app.schemas.chat import ChatHistoryOut, ChatIn, ChatMessageOut
from app.security.deps import require_totp
from app.services import chat as svc

router = APIRouter(prefix="/chat", tags=["chat"])


def _sse(events: Iterator[dict[str, object]]) -> Iterator[str]:
    for event in events:
        yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post("", response_class=StreamingResponse)
def ask(
    body: ChatIn,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
    ai: AiProvider = Depends(get_ai_provider),  # noqa: B008
) -> StreamingResponse:
    svc.check_limit(db, user)  # a normal 429 JSON error, before any streaming starts
    return StreamingResponse(
        _sse(svc.run_turn(user.id, body.message.strip(), ai)),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@router.get("/history", response_model=ChatHistoryOut)
def get_history(
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> ChatHistoryOut:
    return ChatHistoryOut(
        items=[
            ChatMessageOut(
                id=m.id,
                role=m.role,  # type: ignore[arg-type]
                content=m.content,
                status=m.status,  # type: ignore[arg-type]
                created_at=m.created_at,
            )
            for m in svc.history(db, user.id)
        ]
    )


@router.delete("/history", status_code=204)
def delete_history(
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> Response:
    svc.clear_history(db, user)
    return Response(status_code=204)
