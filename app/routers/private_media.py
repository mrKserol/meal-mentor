"""Never mount user uploads as static content."""

import re

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.auth.dependencies import require_bound_session
from app.db.models import User
from app.db.session import get_db
from app.infrastructure.storage import additive_photo_storage, meal_photo_storage
from app.services.curator_access import require_client

router = APIRouter(prefix="/media")
ROOTS = {"meal_photos": meal_photo_storage, "additives": additive_photo_storage}


@router.get("/{kind}/{owner_id}/{folder}/{filename}")
def photo(
    kind: str,
    owner_id: int,
    folder: str,
    filename: str,
    viewer: User = Depends(require_bound_session),
    db: Session = Depends(get_db),
):
    if (
        kind not in ROOTS
        or not 0 < owner_id <= 2147483647
        or not re.fullmatch(r"(original/[a-f0-9]{32}|thumbs/[a-f0-9]{32}_thumb)\.jpg", f"{folder}/{filename}")
    ):
        raise HTTPException(404)
    if viewer.id != owner_id:
        require_client(db, viewer, owner_id)
    root = ROOTS[kind].get_upload_root().resolve()
    path = root / str(owner_id) / folder / filename
    try:
        if path.resolve(strict=True) != path or not path.is_file():
            raise HTTPException(404)
    except (OSError, RuntimeError):
        raise HTTPException(404)
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={
            "Cache-Control": "private, no-store",
            "Vary": "Authorization",
            "X-Content-Type-Options": "nosniff",
        },
    )
