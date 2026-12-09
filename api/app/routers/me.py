"""GET /me: who is signed in, and how their account is protected.

The app calls this after every sign-in and page reload to decide where to
go next: TOTP setup if two-factor is off, the "add a passkey" offer if the
account has none. It returns no secrets.

DELETE /me erases the account (SPEC 6.3): first every receipt photo in
storage, then the user row, whose foreign keys cascade to every other table
(there is a test that walks all of them). It asks for the password again,
so a stolen access token alone can't wipe someone's data.
"""

import logging

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import ApiError
from app.models import Passkey, User
from app.security import passwords
from app.security.cookies import clear_refresh_cookie
from app.security.deps import get_current_user
from app.security.rate_limit import limit_attempts
from app.services.storage import ObjectStore, get_store, user_prefix

log = logging.getLogger("sewe.me")

router = APIRouter(tags=["me"])


class MeOut(BaseModel):
    email: str
    display_name: str | None
    totp_enabled: bool
    passkey_count: int


@router.get("/me", response_model=MeOut)
def me(
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> MeOut:
    passkeys = db.scalar(select(func.count()).where(Passkey.user_id == user.id)) or 0
    return MeOut(
        email=user.email,
        display_name=user.display_name,
        totp_enabled=user.totp_enabled_at is not None,
        passkey_count=passkeys,
    )


class DeleteAccountIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)


@router.delete("/me", status_code=204)
def delete_account(
    body: DeleteAccountIn,
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
    store: ObjectStore = Depends(get_store),  # noqa: B008
) -> Response:
    limit_attempts(request, "delete_account", str(user.id))
    if not passwords.verify_password(user.password_hash, body.password):
        raise ApiError(401, "invalid_credentials", "That password is wrong")
    # Photos first: if storage fails the account is untouched and the user can
    # retry. The other order could leave photos nobody can delete.
    try:
        store.delete_prefix(user_prefix(user.id))
    except Exception:
        log.exception("delete_account_storage_failed")
        raise ApiError(
            502, "storage_unavailable", "Could not delete your files. Try again."
        ) from None
    db.delete(user)
    db.commit()
    log.info("account.deleted")
    out = Response(status_code=204)
    clear_refresh_cookie(out)
    return out
