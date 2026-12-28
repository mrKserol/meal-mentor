"""One logical reservation per account, operation kind and intent. No network I/O under locks."""

from datetime import date, datetime
from hashlib import sha256
from time import monotonic, sleep
from uuid import uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy.exc import IntegrityError

from app.db.models import AIReservation, FeatureUsage, User, WebMealPhotoOperation
from app.infrastructure.ai.openai_client import attempt_sink
from app.services.feature_access import MEAL_LIMIT, resolve_access
from app.services.usage_limits import _user_now, check_limit_only_or_raise, increment_usage

GENERAL = "daily_ai_requests_limit"


def _lock(db, uid):
    if not db.query(User.id).filter_by(id=uid, status="active").with_for_update().first():
        raise HTTPException(403, "Доступ закрыт")


def _cached(db, key, operation):
    deadline = monotonic() + 2
    while True:
        db.rollback()
        row = db.get(AIReservation, (key[0], operation))
        entry = db.get(WebMealPhotoOperation, key)
        if entry and entry.response:
            return entry.response
        state = row.status if row else "unknown"
        if state != "pending" or monotonic() >= deadline:
            raise HTTPException(409, f"{state}: результат операции не подтверждён")
        db.rollback()
        sleep(0.05)


def _release(db, row, keep_general):
    for feature, (period, start) in row.periods.items():
        if keep_general and feature == GENERAL:
            continue
        counter = (
            db.query(FeatureUsage)
            .filter_by(
                user_id=row.user_id,
                feature_key=feature,
                period_type=period,
                period_start=date.fromisoformat(start),
            )
            .with_for_update()
            .populate_existing()
            .one()
        )
        if counter.used_count <= 0:
            raise ValueError("Inconsistent quota counter")
        if counter.used_count == 1:
            db.delete(counter)
        else:
            counter.used_count -= 1


def reconcile(db, uid, operation, *, actor_id, outcome, evidence, expected_attempts):
    """Operator-only, after checking provider records and stopping any stranded worker."""
    if outcome not in ("rejected", "accepted") or not evidence.strip() or len(evidence) > 128:
        raise ValueError("Provider evidence required")
    if not db.query(User.id).filter_by(id=actor_id, role="admin", status="active").first():
        raise HTTPException(403)
    _lock(db, uid)
    row = (
        db.query(AIReservation)
        .filter_by(user_id=uid, operation=operation)
        .with_for_update()
        .populate_existing()
        .one()
    )
    if row.status not in ("pending", "unknown") or len(row.attempts) != expected_attempts:
        raise HTTPException(409, "Operation changed")
    if outcome == "rejected" and any(a["status"] == "accepted" for a in row.attempts):
        raise HTTPException(409, "Already accepted")
    row.audit = [
        *row.audit,
        dict(
            actor=actor_id,
            evidence=evidence,
            outcome=outcome,
            previous=row.status,
            attempts=expected_attempts,
            at=datetime.utcnow().isoformat(),
        ),
    ]
    if row.attempts and row.attempts[-1]["status"] in ("pending", "unknown"):
        last = row.attempts[-1]
        row.attempts = [
            *row.attempts[:-1],
            {
                **last,
                "status": outcome,
                "reported_status": last["status"],
                "reconciled_at": row.audit[-1]["at"],
            },
        ]
    _release(db, row, keep_general=outcome == "accepted")
    row.status = "invalid" if outcome == "accepted" else "rejected"
    db.commit()


def metered(
    db,
    user,
    kind,
    check,
    record,
    invoke,
    *,
    operation_id=None,
    cache_key=None,
    input_data=None,
    success="success",
):
    uid = user.id
    if cache_key is None:
        raw = input_data if isinstance(input_data, bytes) else input_data.encode()
        cache_key = kind + ":" + sha256(raw).hexdigest()
    prefix = f"{kind}:{operation_id or uuid4()}:"
    operation = prefix + cache_key
    key = (uid, str(operation_id), cache_key) if operation_id else None
    _lock(db, uid)
    row = None
    if key:
        entry = db.get(WebMealPhotoOperation, key)
        row = db.get(AIReservation, (uid, operation))
        if (row and row.status != "rejected") or (entry and not row):
            return _cached(db, key, operation)
        if (
            not row
            and db.query(AIReservation.operation)
            .filter(AIReservation.user_id == uid, AIReservation.operation.startswith(prefix))
            .first()
        ):
            raise HTTPException(409, "Этот идентификатор уже использован для другого запроса")
        if not entry:
            entry = WebMealPhotoOperation(user_id=uid, draft_id=key[1], operation=cache_key, response={})
            db.add(entry)
            try:
                db.flush()
            except IntegrityError:
                return _cached(db, key, operation)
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
        if row is None:
            row = AIReservation(user_id=uid, operation=operation)
            db.add(row)
        else:
            row.audit = [
                *row.audit,
                dict(previous="rejected", periods=row.periods, at=datetime.utcnow().isoformat()),
            ]
        started = datetime.utcnow()
        row.status, row.periods, row.created_at = "pending", periods, started
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        for name in ("meter_time", "meter_periods", "meter_features"):
            db.info.pop(name, None)

    def pending():
        current = (
            db.query(AIReservation)
            .filter_by(user_id=uid, operation=operation)
            .with_for_update()
            .populate_existing()
            .one()
        )
        if current.status != "pending" or current.created_at != started:
            raise HTTPException(409, "Operation already resolved")
        return current

    last = None

    def track(attempt):
        nonlocal last
        current = pending()
        if attempt["status"] == "pending":
            current.attempts = [*current.attempts, attempt]
        else:
            attempt["finished"] = datetime.utcnow().isoformat()
            current.attempts = [*current.attempts[:-1], attempt]
        db.commit()
        last = attempt

    token = attempt_sink.set(track)
    error = None
    try:
        result = invoke()
    except Exception as exc:
        db.rollback()
        error = exc
        result = None
    finally:
        attempt_sink.reset(token)

    _lock(db, uid)
    row = pending()
    ok = not error and isinstance(result, dict) and result.get("status") == success
    if kind in ("photo", "text") and ok and not result.get("ingredients"):
        result = {"status": "error", "error": "Не удалось определить состав блюда."}
        ok = False
    if last and last["status"] in ("unknown", "pending"):
        row.status = "unknown"
    elif ok and (not last or last["status"] == "accepted"):
        row.status = "success"
    elif last and last["status"] == "accepted":
        row.status = "invalid"
        last.update(
            stage="decode", error=last.get("error") or (type(error).__name__ if error else "InvalidResult")
        )
        row.attempts = [*row.attempts[:-1], last]
        _release(db, row, keep_general=True)
        if kind != "label" or not result or result.get("status") not in ("unreadable", "no_label"):
            result = {"status": "error", "error": "Не удалось обработать ответ модели."}
        else:
            result = {"status": result["status"]}
    elif isinstance(error, (TimeoutError, ConnectionError)) and not last:
        row.status = "unknown"
    else:
        row.status = "rejected"
        _release(db, row, keep_general=False)
    state = row.status
    if key and state in ("success", "invalid"):
        entry.response = jsonable_encoder(result)
    db.commit()
    if state == "unknown":
        raise HTTPException(409, "unknown: результат операции не подтверждён")
    if error and state != "invalid":
        raise error
    return result
