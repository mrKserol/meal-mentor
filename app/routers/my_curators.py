"""Owner-only access management. A lookup never grants access."""

import secrets
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth.dependencies import require_bound_session
from app.db.models import CuratorLookup, CuratorUserAssignment as Link, User
from app.db.session import get_db
from app.services.curator_access import can_curate, confirmed

router = APIRouter(prefix="/users/me/curators", tags=["my-curators"])


class Lookup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(max_length=80)


class Confirmation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confirmation: str = Field(min_length=32, max_length=64, pattern="^[a-zA-Z0-9_-]+$")
    consent: Literal[True]


def _name(user: User):
    return (user.first_name or "").strip() or "Куратор без указанного имени"


def _item(db, link):
    return {"id": link.id, "name": _name(link.curator), "active": can_curate(db, link.curator_id)}


def _lock_owner(db, owner):
    # Serialize lookup, confirmation and revocation, including concurrent first requests.
    db.query(User.id).filter_by(id=owner.id).with_for_update().one()


def _specialist(db, owner, code):
    user = db.query(User).filter(User.curator_code == code).first()
    if not user:
        raise HTTPException(404, "Куратор не найден")
    if user.id == owner.id:
        raise HTTPException(403, "Нельзя добавить себя")
    if not can_curate(db, user.id):
        raise HTTPException(403, "Статус куратора не подтверждён")
    return user


@router.get("")
def mine(owner: User = Depends(require_bound_session), db: Session = Depends(get_db)):
    return [_item(db, row) for row in db.query(Link).filter(Link.user_id == owner.id, confirmed()).all()]


@router.post("/lookup")
def lookup(body: Lookup, owner: User = Depends(require_bound_session), db: Session = Depends(get_db)):
    _lock_owner(db, owner)
    now = datetime.utcnow()
    row = db.get(CuratorLookup, owner.id)
    if row is None:
        row = CuratorLookup(user_id=owner.id, attempts=0, window_start=now)
        db.add(row)
    if row.window_start + timedelta(minutes=1) <= now:
        row.window_start, row.attempts = now, 0
    if row.attempts >= 10:
        raise HTTPException(429, "Слишком много попыток. Повторите через минуту.")
    row.attempts += 1
    code = "".join(body.code.split()).upper()
    try:
        specialist = _specialist(db, owner, code)
    except HTTPException:
        db.commit()  # Count unsuccessful guesses too.
        raise
    row.confirmation = secrets.token_urlsafe(32)
    row.curator_code = code
    row.expires_at = now + timedelta(minutes=5)
    result = {"name": _name(specialist), "confirmation": row.confirmation}
    db.commit()
    return result


@router.post("")
def confirm(body: Confirmation, owner: User = Depends(require_bound_session), db: Session = Depends(get_db)):
    _lock_owner(db, owner)
    row = db.get(CuratorLookup, owner.id)
    if (
        not row
        or not row.confirmation
        or row.expires_at <= datetime.utcnow()
        or not secrets.compare_digest(row.confirmation, body.confirmation)
    ):
        raise HTTPException(403, "Проверьте код заново")
    specialist = _specialist(db, owner, row.curator_code)
    link = db.query(Link).filter_by(user_id=owner.id, curator_id=specialist.id).first()
    if link is None:
        link = Link(user_id=owner.id, curator_id=specialist.id)
        db.add(link)
    if not link.confirmed_at or link.revoked_at:
        link.confirmed_at, link.revoked_at = datetime.utcnow(), None
    db.commit()
    return _item(db, link)


@router.delete("/{link_id}", status_code=204)
def revoke(link_id: int, owner: User = Depends(require_bound_session), db: Session = Depends(get_db)):
    _lock_owner(db, owner)
    link = db.query(Link).filter(Link.id == link_id, Link.user_id == owner.id, confirmed()).first()
    if not link:
        raise HTTPException(404, "Связь не найдена")
    link.revoked_at = datetime.utcnow()
    row = db.get(CuratorLookup, owner.id)
    if row and row.curator_code == link.curator.curator_code:
        row.confirmation = None
    db.commit()
