"""Never mount user uploads as static content."""

import re

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.auth.dependencies import require_bound_session
from app.db.models import Additive, Meal, User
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
    url = f"/media/{kind}/{owner_id}/{folder}/{filename}"
    if kind == "meal_photos":
        column = Meal.meal_photo_large if folder == "original" else Meal.meal_photo_thumb
        linked = db.query(Meal.id).filter(Meal.user_id == owner_id, column == url)
    else:
        column = Additive.photo_large if folder == "original" else Additive.photo_thumb
        linked = db.query(Additive.id).filter(
            Additive.user_id == owner_id, Additive.deleted_at.is_(None), column == url
        )
    if not linked.first():
        raise HTTPException(404)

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
