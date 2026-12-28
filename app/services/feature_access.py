"""Resolve plan features and overrides for a user."""

from typing import Any

from sqlalchemy.orm import Session, joinedload

from app.db.models import Plan, PlanFeature, User, UserFeatureOverride
from datetime import datetime
from sqlalchemy import exists
from app.db.models import Addon, AddonGrant
from app.db.repository import get_active_subscription


def _feature_value(row: PlanFeature | UserFeatureOverride) -> bool | int | str | None:
    if row.value_type == "boolean":
        return bool(row.value_bool)
    if row.value_type == "limit":
        return row.value_int
    if row.value_type == "text":
        return row.value_text
    return row.value_text if row.value_text is not None else row.value_int


def _resolve_plan(db: Session, user_id: int) -> Plan | None:
    active_subscription = get_active_subscription(db, user_id)
    plan: Plan | None = None

    if active_subscription and active_subscription.plan_id:
        plan = (
            db.query(Plan)
            .options(joinedload(Plan.features))
            .filter(Plan.id == active_subscription.plan_id)
            .first()
        )

    if active_subscription and plan is None and active_subscription.plan:
        plan = (
            db.query(Plan)
            .options(joinedload(Plan.features))
            .filter(Plan.code == active_subscription.plan)
            .first()
        )

    if plan is None:
        plan = db.query(Plan).options(joinedload(Plan.features)).filter(Plan.code == "free").first()

    return plan


KEY = "curator_enabled"
MEAL_LIMIT = "daily_meal_recognition_limit"


def active_grant(now=None):
    """SQL form of the curator decision, also used in list and private media queries."""
    now = now or datetime.utcnow()
    manual = (UserFeatureOverride.feature_key == KEY) & (
        UserFeatureOverride.expires_at.is_(None) | (UserFeatureOverride.expires_at > now)
    )
    allow = manual & (UserFeatureOverride.value_type == "boolean") & UserFeatureOverride.value_bool.is_(True)
    option = exists().where(
        AddonGrant.user_id == User.id,
        AddonGrant.code == "curator",
        AddonGrant.status == "active",
        AddonGrant.starts_at <= now,
        AddonGrant.ends_at > now,
    )
    return (User.status == "active") & (
        User.feature_overrides.any(allow) | (~User.feature_overrides.any(manual) & option)
    )


def can_curate(db: Session, user_id: int) -> bool:
    return db.query(User.id).filter(User.id == user_id, active_grant()).first() is not None


def eligible(addon, code):
    return "*" in addon.eligible or code in addon.eligible


def resolve_access(db: Session, user_id: int):
    now = datetime.utcnow()
    plan = _resolve_plan(db, user_id)
    code = plan.code if plan else "free"
    values = {row.feature_key: _feature_value(row) for row in plan.features} if plan else {}
    values[KEY] = False  # never a base plan privilege
    for key in ("ai_chat_enabled", "additives_enabled"):
        values.setdefault(key, code == "premium")
    if code == "standard":
        values.setdefault(MEAL_LIMIT, 10)
    sources = {k: "included" if code != "free" and v else "free" for k, v in values.items()}
    active = {
        g.code: g
        for g in db.query(AddonGrant)
        .filter(
            AddonGrant.user_id == user_id,
            AddonGrant.status == "active",
            AddonGrant.starts_at <= now,
            AddonGrant.ends_at > now,
        )
        .all()
    }
    options = []
    for addon in db.query(Addon).order_by(Addon.code):
        key = addon.code + "_enabled"
        grant = active.get(addon.code)
        included = bool(values.get(key))
        allowed = eligible(addon, code)
        # Disabling new sales does not revoke a period already granted.
        if allowed and (grant or included):
            for k, v in addon.features.items():
                old = values.get(k)
                if isinstance(v, bool):
                    values[k] = bool(old or v)
                elif isinstance(v, int):
                    values[k] = -1 if -1 in (old, v) else max(old or 0, v)
                if old != values.get(k):
                    sources[k] = "included" if included else "option"
        options.append(
            dict(
                code=addon.code,
                display_name=addon.display_name,
                included=included,
                eligible=allowed and addon.is_active,
                grant_id=grant.id if grant else None,
                ends_at=grant.ends_at.isoformat() + "Z" if grant else None,
            )
        )
    for override in db.query(UserFeatureOverride).filter(
        UserFeatureOverride.user_id == user_id,
        UserFeatureOverride.expires_at.is_(None) | (UserFeatureOverride.expires_at > now),
    ):
        values[override.feature_key] = _feature_value(override)
        sources[override.feature_key] = "manual"
    # Legacy clients may still ask about availability. Opt-in is a separate profile field.
    values["allergens_enabled"] = True
    sources["allergens_enabled"] = "free"
    values[KEY] = can_curate(db, user_id)
    for option in options:
        key = option["code"] + "_enabled"
        option.update(enabled=bool(values.get(key)), source=sources.get(key, "free"))
    return {"features": values, "sources": sources, "options": options}


def get_user_feature_value(db: Session, user_id: int, feature_key: str):
    if "meter_features" in db.info:
        return db.info["meter_features"].get(feature_key)
    return resolve_access(db, user_id)["features"].get(feature_key)


def is_feature_enabled(db: Session, user_id: int, feature_key: str, default: bool = False) -> bool:
    value = get_user_feature_value(db, user_id, feature_key)
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return default


def get_feature_limit(db: Session, user_id: int, feature_key: str, default: int = 0) -> int:
    value = get_user_feature_value(db, user_id, feature_key)
    if value is None:
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            return default
    return default


def build_features_map(db: Session, user: User) -> dict[str, Any]:
    return resolve_access(db, user.id)["features"]
