"""Receipt endpoints: scan a photo, review it, confirm it, see the image.

The photo upload is read by hand, like statement imports (D-61): size
checked from Content-Length before parsing, and kept in memory. The image
itself is only ever reachable through a 5-minute signed URL.
"""

import uuid

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.ai.provider import AiProvider, get_ai_provider
from app.db import get_session
from app.errors import ApiError
from app.models import Receipt, User
from app.routers.categories import visible_category
from app.routers.transactions import transaction_out
from app.schemas.receipts import ConfirmResult, ReceiptConfirm, ReceiptOut, ReceiptPatch
from app.security.deps import require_totp
from app.services import receipts as svc
from app.services.storage import ObjectStore, get_store

router = APIRouter(prefix="/receipts", tags=["receipts"])
MAX_PHOTO_BYTES = 10 * 1024 * 1024
_UPLOAD_DOC = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["image"],
                    "properties": {"image": {"type": "string", "format": "binary"}},
                }
            }
        },
    }
}


def receipt_out(db: Session, user: User, r: Receipt) -> ReceiptOut:
    return ReceiptOut(
        id=r.id,
        status=r.status,  # type: ignore[arg-type]
        merchant=r.merchant,
        total_cents=r.total_cents,
        purchased_on=r.purchased_on,
        payment_method=r.payment_method,  # type: ignore[arg-type]
        line_items=r.line_items or [],
        read_by_ai=r.raw_ai_json is not None,
        candidates=[transaction_out(t) for t in svc.candidates(db, user, r)]
        if r.status == "draft"
        else [],
    )


@router.post("/scan", response_model=ReceiptOut, status_code=201, openapi_extra=_UPLOAD_DOC)
async def scan(
    request: Request,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
    store: ObjectStore = Depends(get_store),  # noqa: B008
    ai: AiProvider = Depends(get_ai_provider),  # noqa: B008
) -> ReceiptOut:
    length = request.headers.get("content-length")
    if length is None or not length.isdigit():
        raise ApiError(411, "length_required", "Send the photo with a Content-Length")
    if int(length) > MAX_PHOTO_BYTES + 64 * 1024:
        raise ApiError(413, "file_too_large", "Photos are limited to 10 MB")
    form = await request.form(max_files=1, max_fields=1)
    upload = form.get("image")
    if not isinstance(upload, UploadFile):
        raise ApiError(422, "validation_error", "Invalid fields: image")
    data = await upload.read(MAX_PHOTO_BYTES + 1)
    await form.close()
    if len(data) > MAX_PHOTO_BYTES:
        raise ApiError(413, "file_too_large", "Photos are limited to 10 MB")

    def work() -> ReceiptOut:
        return receipt_out(db, user, svc.scan(db, user, data, store, ai))

    # Image work and the AI call block: keep them off the event loop.
    return await run_in_threadpool(work)


@router.get("/{receipt_id}", response_model=ReceiptOut)
def get_receipt(
    receipt_id: uuid.UUID,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> ReceiptOut:
    return receipt_out(db, user, svc.get_receipt(db, user, receipt_id))


@router.patch("/{receipt_id}", response_model=ReceiptOut)
def patch_receipt(
    receipt_id: uuid.UUID,
    body: ReceiptPatch,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> ReceiptOut:
    receipt = svc.get_receipt(db, user, receipt_id)
    if receipt.status != "draft":
        raise ApiError(409, "receipt_already_confirmed", "This receipt was already saved")
    for field in body.model_fields_set:
        setattr(receipt, field, getattr(body, field))
    db.commit()
    return receipt_out(db, user, receipt)


@router.post("/{receipt_id}/confirm", response_model=ConfirmResult)
def confirm_receipt(
    receipt_id: uuid.UUID,
    body: ReceiptConfirm,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> ConfirmResult:
    receipt = svc.get_receipt(db, user, receipt_id)
    if body.category_id is not None:
        visible_category(db, user, body.category_id)
    tx = svc.confirm(db, user, receipt, body.mode, body.transaction_id, body.category_id)
    db.refresh(receipt)
    return ConfirmResult(
        receipt=receipt_out(db, user, receipt),
        transaction=transaction_out(tx) if tx else None,
    )


@router.get("/{receipt_id}/image-url")
def image_url(
    receipt_id: uuid.UUID,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
    store: ObjectStore = Depends(get_store),  # noqa: B008
) -> dict[str, str | int]:
    receipt = svc.get_receipt(db, user, receipt_id)
    return {"url": store.signed_url(receipt.object_key), "expires_in": 300}
