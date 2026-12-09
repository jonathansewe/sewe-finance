"""Bodies for /chat (M7, SPEC 8)."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=500)


class ChatMessageOut(BaseModel):
    id: uuid.UUID
    role: Literal["user", "assistant"]
    content: str  # empty for an "unverified" assistant turn
    status: Literal["ok", "unverified"]
    created_at: datetime


class ChatHistoryOut(BaseModel):
    items: list[ChatMessageOut]
