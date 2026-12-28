"""Reserve all budgets in one short transaction before contacting a provider."""

from datetime import date
from time import monotonic, sleep
from uuid import uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy.exc import IntegrityError

from app.db.models import AIReservation, FeatureUsage, User, WebMealPhotoOperation
from app.services.feature_access import MEAL_LIMIT, resolve_access
from app.services.usage_limits import _user_now, check_limit_only_or_raise, increment_usage


def _cached(db, key, operation):
    # The reservation and pending draft are committed together. Concurrent retries
    # never start a second call, even if the first process dies after dispatch.
    deadline = monotonic() + 8
    while True:
        entry = db.get(WebMealPhotoOperation, key)
        if entry and entry.response:
            return entry.response
        reservation = db.get(AIReservation, (key[0], operation))
        if not entry or (reservation and reservation.status == "unknown") or monotonic() >= deadline:
            raise HTTPException(409, "Результат операции пока не подтверждён")
        db.rollback()
        sleep(0.05)


def _unknown(problem):
    text = str(problem).casefold()
    return isinstance(problem, (TimeoutError, ConnectionError)) or any(
        item in text for item in ("timeout", "timed out", "connection reset", "connection error", "таймаут")
    )


def metered(db, user, kind, check, record, invoke, *, operation_id=None, cache_key=None, success="success"):
    uid = user.id
    key = (uid, str(operation_id), cache_key) if operation_id and cache_key else None
    operation = f"{kind}:{operation_id or uuid4()}:{cache_key or ''}"
    if key:
        if db.get(WebMealPhotoOperation, key):
            return _cached(db, key, operation)
        entry = WebMealPhotoOperation(user_id=uid, draft_id=key[1], operation=key[2], response={})
        db.add(entry)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            return _cached(db, key, operation)
    if not db.query(User.id).filter_by(id=uid, status="active").with_for_update(key_share=True).first():
        raise HTTPException(403, "Доступ закрыт")
    if db.get(AIReservation, (uid, operation)):
        raise HTTPException(409, "Операция уже принята")
    periods = {}
    db.info["meter_time"] = _user_now(user.timezone)
    db.info["meter_periods"] = periods
    try:
        db.info["meter_features"] = resolve_access(db, uid)["features"]
        check(db, user)
        if kind in ("photo", "text") and MEAL_LIMIT in db.info["meter_features"]:
            check_limit_only_or_raise(db, uid, MEAL_LIMIT, "daily", user.timezone)
            increment_usage(db, uid, MEAL_LIMIT, "daily", timezone=user.timezone, commit=False)
        record(db, user, commit=False)
        db.add(AIReservation(user_id=uid, operation=operation, status="pending", periods=periods))
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        for name in ("meter_time", "meter_periods", "meter_features"):
            db.info.pop(name, None)

    def settle(state, result=None):
        db.query(User.id).filter_by(id=uid).with_for_update(key_share=True).one()
        reservation = db.get(AIReservation, (uid, operation))
        if state == "failed":
            for feature, (period, start) in periods.items():
                counter = (
                    db.query(FeatureUsage)
                    .filter_by(
                        user_id=uid,
                        feature_key=feature,
                        period_type=period,
                        period_start=date.fromisoformat(start),
                    )
                    .one()
                )
                if counter.used_count == 1:
                    db.delete(counter)
                else:
                    counter.used_count -= 1
            if key:
                db.delete(entry)
            db.delete(reservation)
        else:
            reservation.status = state
            if key and state == "success":
                entry.response = jsonable_encoder(result)
        db.commit()

    try:
        result = invoke()
    except Exception as exc:
        db.rollback()
        settle("unknown" if _unknown(exc) else "failed")
        raise
    if isinstance(result, dict) and result.get("status") != success:
        settle("unknown" if _unknown(result.get("error")) else "failed")
    else:
        settle("success", result)
    return result
