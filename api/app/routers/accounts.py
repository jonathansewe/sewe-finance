"""Bank accounts: list, create, rename, delete (SPEC 8).

Every route needs two-factor on (SPEC 6.2) and only ever sees the caller's
own rows: another user's account id answers 404, exactly like a made-up
one, so ids can't be probed. Deleting an account deletes its imports and
transactions with it (ON DELETE CASCADE).
"""

import uuid
from typing import cast

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import ApiError
from app.models import Account, Transaction, User
from app.schemas.banking import AccountIn, AccountOut, AccountPatch, AccountType
from app.security.deps import require_totp
from app.services.currency import Currency
from app.services.imports import get_account

router = APIRouter(prefix="/accounts", tags=["accounts"])


def account_out(db: Session, account: Account) -> AccountOut:
    count = db.scalar(select(func.count()).where(Transaction.account_id == account.id)) or 0
    anchored = account.statement_balance_on is not None
    return AccountOut(
        id=account.id,
        nickname=account.nickname,
        institution_name=account.institution_name,
        type=cast(AccountType, account.type),
        last4=account.last4,
        import_format=account.import_format,  # type: ignore[arg-type]
        currency=cast(Currency, account.currency),
        current_balance_cents=account.current_balance_cents,
        balance_source="statement" if anchored else "transactions",
        balance_as_of=account.statement_balance_on,
        transaction_count=count,
    )


@router.get("", response_model=list[AccountOut])
def list_accounts(
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> list[AccountOut]:
    rows = db.scalars(
        select(Account).where(Account.user_id == user.id).order_by(Account.created_at)
    )
    return [account_out(db, a) for a in rows]


@router.post("", response_model=AccountOut, status_code=201)
def create_account(
    body: AccountIn,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> AccountOut:
    account = Account(
        user_id=user.id,
        nickname=body.nickname.strip(),
        institution_name=(body.institution_name or "").strip() or None,
        type=body.type,
        last4=body.last4,
        currency=body.currency,
        current_balance_cents=0,
    )
    db.add(account)
    db.commit()
    return account_out(db, account)


@router.patch("/{account_id}", response_model=AccountOut)
def patch_account(
    account_id: uuid.UUID,
    body: AccountPatch,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> AccountOut:
    account = get_account(db, user, account_id)
    if body.nickname is not None:
        account.nickname = body.nickname.strip()
    if "institution_name" in body.model_fields_set:
        account.institution_name = (body.institution_name or "").strip() or None
    if body.type is not None:
        account.type = body.type
    if "last4" in body.model_fields_set:
        account.last4 = body.last4
    if body.currency is not None and body.currency != account.currency:
        has_rows = db.scalar(
            select(Transaction.id).where(Transaction.account_id == account.id).limit(1)
        )
        if has_rows is not None:
            # 1500 cents is $15; 1500 francs is 1,500 F CFA. Relabeling the
            # rows would change what they mean, so the currency is fixed (D-88).
            raise ApiError(
                409,
                "account_currency_locked",
                "An account's currency can't change once it has transactions",
            )
        account.currency = body.currency
    db.commit()
    return account_out(db, account)


@router.delete("/{account_id}", status_code=204)
def delete_account(
    account_id: uuid.UUID,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> Response:
    db.delete(get_account(db, user, account_id))
    db.commit()
    return Response(status_code=204)
