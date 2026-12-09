"""Statement import endpoints: preview (multipart upload), confirm, list.

The upload is read here, by hand, instead of through FastAPI's File()
parameter, for one reason: the size check must happen BEFORE the body is
parsed. FastAPI parses form bodies before any dependency runs, so a 1 GB
upload would already be in memory. We also raise Starlette's spool limit
so a statement never spills to a temp file on disk (SPEC 6.3, D-61).
"""

import json
import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartParser

from app.ai.provider import AiProvider, get_ai_provider
from app.db import get_session
from app.errors import ApiError
from app.models import Import, User
from app.routers.accounts import account_out
from app.schemas.banking import ConfirmOut, ImportOut, MappingRequiredOut, PreviewOut
from app.security.deps import require_totp
from app.services import imports as service
from app.services.categorizer import run_ai_job

router = APIRouter(prefix="/imports", tags=["imports"])

# Keep whole uploads in memory: never write a statement to disk.
MultiPartParser.spool_max_size = service.MAX_UPLOAD_BYTES + 1024 * 1024
_FORM_OVERHEAD = 64 * 1024  # multipart boundaries and the small text fields

_UPLOAD_DOC: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file", "account_id"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "account_id": {"type": "string", "format": "uuid"},
                        "mapping": {
                            "type": "string",
                            "description": "JSON CSV column mapping, after mapping_required",
                        },
                    },
                }
            }
        },
    }
}


@router.post(
    "/preview",
    response_model=PreviewOut | MappingRequiredOut,
    openapi_extra=_UPLOAD_DOC,
)
async def preview_import(
    request: Request,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> PreviewOut | MappingRequiredOut:
    length = request.headers.get("content-length")
    if length is None or not length.isdigit():
        raise ApiError(411, "length_required", "Send the file with a Content-Length")
    if int(length) > service.MAX_UPLOAD_BYTES + _FORM_OVERHEAD:
        raise ApiError(413, "file_too_large", "Statements are limited to 5 MB")
    form = await request.form(max_files=1, max_fields=3)
    upload, account_field, mapping_field = (
        form.get("file"),
        form.get("account_id"),
        form.get("mapping"),
    )
    if not isinstance(upload, UploadFile) or not isinstance(account_field, str):
        raise ApiError(422, "validation_error", "Invalid fields: file, account_id")
    data = await upload.read(service.MAX_UPLOAD_BYTES + 1)
    await form.close()
    if len(data) > service.MAX_UPLOAD_BYTES:
        raise ApiError(413, "file_too_large", "Statements are limited to 5 MB")
    if not data.strip():
        raise ApiError(422, "csv_empty", "The file is empty")
    try:
        account_id = uuid.UUID(account_field)
        mapping = json.loads(mapping_field) if isinstance(mapping_field, str) else None
    except (ValueError, json.JSONDecodeError):
        raise ApiError(422, "validation_error", "Invalid fields: account_id, mapping") from None
    if mapping is not None and not isinstance(mapping, dict):
        raise ApiError(422, "validation_error", "Invalid fields: mapping")

    def work() -> PreviewOut | MappingRequiredOut:
        account = service.get_account(db, user, account_id)
        return service.preview(db, user, account, upload.filename or "statement", data, mapping)

    # Parsing and the database calls are blocking: keep them off the event loop.
    return await run_in_threadpool(work)


@router.post("/{import_id}/confirm", response_model=ConfirmOut)
def confirm_import(
    import_id: uuid.UUID,
    background: BackgroundTasks,
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
    ai: AiProvider = Depends(get_ai_provider),  # noqa: B008
) -> ConfirmOut:
    record, account, for_ai = service.confirm(db, user, import_id)
    if for_ai:
        # After the response: the user sees the report at once, and rows the
        # AI categorizes show up on the next refresh (D-63).
        background.add_task(run_ai_job, user.id, for_ai, ai)
    return ConfirmOut(
        import_id=record.id,
        imported=record.imported_count,
        skipped_duplicates=record.skipped_duplicate_count,
        account=account_out(db, account),
    )


@router.get("", response_model=list[ImportOut])
def list_imports(
    user: User = Depends(require_totp),  # noqa: B008
    db: Session = Depends(get_session),  # noqa: B008
) -> list[Import]:
    return list(
        db.scalars(
            select(Import)
            .where(Import.user_id == user.id)
            .order_by(Import.created_at.desc())
            .limit(50)
        )
    )
