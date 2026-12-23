from collections.abc import Callable
from hashlib import sha256
import json
from typing import Any
from uuid import UUID

from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import WebMealPhotoOperation


def photo_analysis_key(kind: str, body: BaseModel, draft_id: UUID | None) -> str:
    if draft_id is None:
        return kind
    data = body.model_dump(mode="json", exclude={"photo_draft_id"})
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    return f"{kind}:{sha256(encoded).hexdigest()}"


def run_photo_draft_operation(
    db: Session,
    user_id: int,
    draft_id: UUID | None,
    operation: str,
    perform: Callable[[], dict[str, Any]],
) -> dict[str, Any]:
    if draft_id is None:
        result = perform()
        if result.get("status") == "success":
            db.commit()
        return result

    key = (user_id, str(draft_id), operation)
    cached = db.get(WebMealPhotoOperation, key)
    if cached is not None:
        return cached.response

    entry = WebMealPhotoOperation(user_id=key[0], draft_id=key[1], operation=operation, response={})
    db.add(entry)
    try:
        # A concurrent retry waits for this key. An aborted transaction leaves
        # neither a reservation nor a charge, so the same key can be retried.
        db.flush()
    except IntegrityError:
        db.rollback()
        cached = db.get(WebMealPhotoOperation, key)
        if cached is None:
            raise
        return cached.response

    try:
        result = perform()
        if result.get("status") == "success":
            entry.response = jsonable_encoder(result)
            db.commit()
        else:
            db.rollback()
        return result
    except Exception:
        db.rollback()
        raise
