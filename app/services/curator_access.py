"""A curator grant authorizes the mode. Only the owner can authorize a pair."""

import secrets
from datetime import datetime

from fastapi import HTTPException
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.db.models import CuratorUserAssignment as Link, User, UserFeatureOverride as Grant

KEY = "curator_enabled"


def active_grant():
    return (User.status == "active") & User.feature_overrides.any(
        (Grant.feature_key == KEY)
        & (Grant.value_type == "boolean")
        & Grant.value_bool.is_(True)
        & or_(Grant.expires_at.is_(None), Grant.expires_at > datetime.utcnow())
    )


def can_curate(db: Session, user_id: int) -> bool:
    return db.query(User.id).filter(User.id == user_id, active_grant()).first() is not None


def set_grant(db: Session, user: User, enabled: bool, actor_id: int):
    row = db.query(Grant).filter_by(user_id=user.id, feature_key=KEY).first()
    if row is None:
        row = Grant(user_id=user.id, feature_key=KEY, value_type="boolean")
        db.add(row)
    row.value_bool = enabled
    row.expires_at = None
    row.reason = f"manual-admin:{actor_id}"
    if enabled and not user.curator_code:
        # Admin writes serialize against the active admin rows. Unique index is the final guard.
        while True:
            code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(12))
            if not db.query(User.id).filter_by(curator_code=code).first():
                user.curator_code = code
                break


def confirmed():
    return Link.confirmed_at.isnot(None) & Link.revoked_at.is_(None) & (Link.user_id != Link.curator_id)


def clients(db: Session, curator: User):
    return (
        db.query(User)
        .join(Link, Link.user_id == User.id)
        .filter(
            Link.curator_id == curator.id,
            confirmed(),
            User.status == "active",
            Link.curator.has(active_grant()),
        )
    )


def require_client(db: Session, curator: User, user_id: int) -> User:
    target = clients(db, curator).filter(User.id == user_id).first()
    if not target:
        raise HTTPException(403, "Нет доступа к дневнику")
    return target
