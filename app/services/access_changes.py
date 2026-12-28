"""Serialized manual changes. No checkout or payment side effects."""

from datetime import datetime, timedelta
from uuid import UUID, uuid4
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError

from app.db.models import AccessEvent, AddonGrant, Plan, Subscription, User
from app.services.feature_access import resolve_access
from app.services.curator_access import ensure_code


class Operation(BaseModel):
    operation_id: UUID = Field(default_factory=uuid4)


class Confirm(Operation):
    confirmed: Literal[True]


class Extend(Confirm):
    days: int = Field(gt=0)


class Change(Confirm):
    plan_id: int
    days: int | None = Field(default=None, gt=0)


class Issue(Operation):
    code: Literal["curator", "ai_chat", "additives"]
    days: int = Field(gt=0)


def end(start, days):
    try:
        return start + timedelta(days=days)
    except (OverflowError, TypeError):
        raise HTTPException(422, "Некорректный срок")


def execute(db, actor, uid, action, payload, model, apply):
    user = db.query(User).filter_by(id=uid).with_for_update().populate_existing().first()
    if not user:
        raise HTTPException(404, "Пользователь не найден")
    request = payload.model_dump(mode="json", exclude={"operation_id"})
    operation = str(payload.operation_id)
    previous = db.get(AccessEvent, operation)
    if previous:
        if (previous.actor_id, previous.user_id, previous.action, previous.request) != (
            actor.id,
            uid,
            action,
            request,
        ):
            raise HTTPException(409, "Этот идентификатор операции уже использован")
        return db.get(model, previous.result_id)
    try:
        row = apply(user, datetime.utcnow())
        db.flush()
        db.add(
            AccessEvent(
                operation_id=operation,
                actor_id=actor.id,
                user_id=uid,
                action=action,
                request=request,
                result_id=row.id,
            )
        )
        db.commit()
        db.refresh(row)
        return row
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Операция конфликтует с другим изменением")


def subscription(db, actor, uid, action, payload, sub_id=None):
    if sub_id is not None:
        uid = db.query(Subscription.user_id).filter_by(id=sub_id).scalar()
        if uid is None:
            raise HTTPException(404, "Подписка не найдена")

    def apply(user, now):
        old = db.query(Subscription).filter_by(user_id=uid, status="active").first()
        if old and old.ends_at and old.ends_at <= now:
            old.status = "expired"
            db.flush()
            old = None
        if action == "grant" and old:
            raise HTTPException(409, "У пользователя уже есть действующая подписка")
        if action != "grant" and (not old or old.id != sub_id):
            raise HTTPException(409, "Подписка больше не активна")
        if action == "cancel":
            old.status = "cancelled"
            old.updated_at = now
            user.subscription_status = "Free"
            return old
        if action == "extend":
            plan = old.plan_ref or db.query(Plan).filter_by(code=old.plan).first()
        else:
            plan = db.get(Plan, payload.plan_id)
        if not plan or not plan.is_active or plan.code == "free":
            raise HTTPException(409, "Тариф недоступен")
        if action == "change" and (plan.id == old.plan_id or plan.code == old.plan):
            raise HTTPException(409, "Для текущего тарифа выберите продление")
        until = end(max(now, old.ends_at) if action == "extend" else now, payload.days or plan.period_days)
        if old:
            old.status = "extended" if action == "extend" else "replaced"
            old.updated_at = now
            db.flush()
        user.subscription_status = plan.name
        row = Subscription(
            user_id=uid,
            plan_id=plan.id,
            plan=plan.code,
            started_at=now,
            ends_at=until,
            status="active",
            provider="admin",
            payment_status="manual",
            activated_by_admin_id=actor.id,
        )
        db.add(row)
        return row

    return execute(db, actor, uid, f"base:{action}:{sub_id}", payload, Subscription, apply)


def issue(db, actor, uid, payload):
    def apply(user, now):
        if uid == actor.id:
            raise HTTPException(403, "Нельзя выдать себе опцию")
        option = next((x for x in resolve_access(db, uid)["options"] if x["code"] == payload.code), None)
        if not option or not option["eligible"] or option["included"]:
            raise HTTPException(409, "Опция уже включена или недоступна на тарифе")
        if option["source"] == "manual":
            raise HTTPException(409, "Сначала снимите ручное переопределение")
        old = db.query(AddonGrant).filter_by(user_id=uid, code=payload.code, status="active").first()
        if old:
            if old.ends_at > now:
                raise HTTPException(409, "Опция уже активна")
            old.status = "expired"
            db.flush()
        if payload.code == "curator":
            ensure_code(db, user)
        row = AddonGrant(
            user_id=uid,
            code=payload.code,
            status="active",
            source="manual",
            starts_at=now,
            ends_at=end(now, payload.days),
        )
        db.add(row)
        return row

    return execute(db, actor, uid, "issue", payload, AddonGrant, apply)


def revoke(db, actor, grant_id, payload):
    uid = db.query(AddonGrant.user_id).filter_by(id=grant_id).scalar()

    def apply(user, now):
        row = db.get(AddonGrant, grant_id)
        if row.status != "active" or row.ends_at <= now:
            raise HTTPException(409, "Опция уже не действует")
        row.status = "revoked"
        row.revoked_at = now
        return row

    return execute(db, actor, uid, f"revoke:{grant_id}", payload, AddonGrant, apply)
