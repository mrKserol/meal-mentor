from __future__ import annotations

from datetime import datetime
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user
from app.core.config import AI_CHAT_DISCLAIMER_VERSION, OPENAI_CHAT_MODEL
from app.db.models import AiChatMessage, AiChatThread, User
from app.db.session import get_db
from app.routers.consents import get_current_ai_chat_consent
from app.schemas.ai_chat import (
    AiChatBootstrapResponse,
    AiChatLimitsResponse,
    AiChatMessageResponse,
    AiChatMessagesPageResponse,
    AiChatSendRequest,
    AiChatSendResponse,
)
from app.services.feature_access import get_feature_limit, is_feature_enabled
from app.services.ai_quota import metered
from app.services.ai_chat_context import build_ai_chat_context
from app.services.ai_chat_llm import generate_ai_chat_reply
from app.services.ai_chat_safety import detect_medical_risk
from app.services.usage_limits import (
    check_ai_chat_limits,
    check_feature_enabled_or_raise,
    get_usage_count,
    record_ai_chat_usage,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/ai-chat", tags=["ai-chat"])
CHAT_MESSAGES_PAGE_SIZE = 10

FALLBACK_WELCOME_MESSAGE = (
    "Привет! Я Meal-Mentor — твой ИИ-помощник по дневнику питания.\n\n"
    "Пока я не буду делать поспешных выводов. Можешь спросить меня о рационе за последние дни, "
    "белке, клетчатке, воде или о том, что лучше улучшить сегодня.\n\n"
    "Будем двигаться спокойно и без пищевой паники."
)


def _message_response(row: AiChatMessage) -> AiChatMessageResponse:
    return AiChatMessageResponse.from_orm(row)


def _has_ai_chat_consent(db: Session, user_id: int) -> bool:
    return get_current_ai_chat_consent(db, user_id) is not None


def get_or_create_active_thread(db: Session, user_id: int) -> AiChatThread:
    thread = (
        db.query(AiChatThread)
        .filter(AiChatThread.user_id == user_id, AiChatThread.status == "active")
        .order_by(AiChatThread.updated_at.desc(), AiChatThread.id.desc())
        .first()
    )
    if thread is not None:
        return thread
    now = datetime.utcnow()
    thread = AiChatThread(user_id=user_id, status="active", created_at=now, updated_at=now)
    db.add(thread)
    db.flush()
    return thread


def _recent_messages(db: Session, thread_id: int, limit: int) -> list[AiChatMessage]:
    rows = (
        db.query(AiChatMessage)
        .filter(AiChatMessage.thread_id == thread_id)
        .order_by(AiChatMessage.created_at.desc(), AiChatMessage.id.desc())
        .limit(limit)
        .all()
    )
    return list(reversed(rows))


def get_latest_messages_page(
    db: Session,
    thread_id: int,
    limit: int = CHAT_MESSAGES_PAGE_SIZE,
) -> tuple[list[AiChatMessage], bool, int | None]:
    rows = (
        db.query(AiChatMessage)
        .filter(AiChatMessage.thread_id == thread_id)
        .order_by(AiChatMessage.id.desc())
        .limit(limit + 1)
        .all()
    )
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    messages = list(reversed(page_rows))
    oldest_message_id = messages[0].id if messages else None
    return messages, has_more, oldest_message_id


def _llm_history(rows: list[AiChatMessage]) -> list[dict]:
    return [
        {"role": row.role, "content": row.content}
        for row in rows
        if row.role in {"user", "assistant", "system"} and row.content
    ]


def _add_message(
    db: Session,
    *,
    thread: AiChatThread,
    user_id: int,
    role: str,
    content: str,
    metadata: dict | None = None,
) -> AiChatMessage:
    now = datetime.utcnow()
    message = AiChatMessage(
        thread_id=thread.id,
        user_id=user_id,
        role=role,
        content=content,
        model=(metadata or {}).get("model"),
        prompt_tokens=(metadata or {}).get("prompt_tokens"),
        completion_tokens=(metadata or {}).get("completion_tokens"),
        total_tokens=(metadata or {}).get("total_tokens"),
        extra_metadata=metadata or {},
        created_at=now,
    )
    thread.last_message_at = now
    thread.updated_at = now
    db.add(message)
    db.add(thread)
    db.flush()
    return message


@router.get("/bootstrap", response_model=AiChatBootstrapResponse)
def bootstrap_ai_chat(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _has_ai_chat_consent(db, current_user.id):
        return AiChatBootstrapResponse(
            thread_id=None,
            disclaimer_required=True,
            disclaimer_version=AI_CHAT_DISCLAIMER_VERSION,
            messages=[],
            has_more_messages=False,
            oldest_message_id=None,
        )

    if not db.query(AiChatMessage.id).filter_by(user_id=current_user.id).first():
        check_feature_enabled_or_raise(db, current_user.id, "ai_chat_enabled")
    thread = get_or_create_active_thread(db, current_user.id)
    messages = _recent_messages(db, thread.id, limit=1)
    if not messages:
        content = FALLBACK_WELCOME_MESSAGE
        meta = {"kind": "local_welcome"}
        welcome = _add_message(
            db,
            thread=thread,
            user_id=current_user.id,
            role="assistant",
            content=content,
            metadata=meta,
        )
        db.commit()
        db.refresh(welcome)
    else:
        db.commit()

    messages, has_more, oldest_message_id = get_latest_messages_page(
        db=db,
        thread_id=thread.id,
        limit=CHAT_MESSAGES_PAGE_SIZE,
    )
    return AiChatBootstrapResponse(
        thread_id=thread.id,
        disclaimer_required=False,
        disclaimer_version=AI_CHAT_DISCLAIMER_VERSION,
        messages=[_message_response(row) for row in messages],
        has_more_messages=has_more,
        oldest_message_id=oldest_message_id,
    )


@router.post("/message", response_model=AiChatSendResponse)
def send_ai_chat_message(
    payload: AiChatSendRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _has_ai_chat_consent(db, current_user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="AI Chat disclaimer is required")

    text = payload.message.strip()
    if not text:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="message is required")

    def invoke():
        thread = get_or_create_active_thread(db, current_user.id)
        previous = _llm_history(_recent_messages(db, thread.id, limit=20))
        context = build_ai_chat_context(db, current_user)
        context["risk_context"] = detect_medical_risk(text)
        db.commit()
        content, meta = generate_ai_chat_reply(user_message=text, context=context, previous_messages=previous)
        user_message = _add_message(
            db,
            thread=thread,
            user_id=current_user.id,
            role="user",
            content=text,
            metadata={"kind": "user_message"},
        )
        meta = {**meta, "kind": "assistant_message", "model": meta.get("model") or OPENAI_CHAT_MODEL}
        assistant_message = _add_message(
            db, thread=thread, user_id=current_user.id, role="assistant", content=content, metadata=meta
        )
        return dict(thread=thread.id, user=user_message.id, assistant=assistant_message.id)

    try:
        ids = metered(
            db,
            current_user,
            "chat",
            check_ai_chat_limits,
            record_ai_chat_usage,
            invoke,
            operation_id=payload.operation_id,
            input_data=text,
            success=None,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("AI chat reply generation failed: %s", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Не удалось получить ответ Meal-Mentor. Попробуйте ещё раз.",
        ) from exc

    if "thread" not in ids:
        raise HTTPException(503, "Не удалось получить ответ.")
    messages = db.query(AiChatMessage).filter_by(user_id=current_user.id, thread_id=ids["thread"])
    user_message = messages.filter_by(id=ids["user"]).first()
    assistant_message = messages.filter_by(id=ids["assistant"]).first()
    if not user_message or not assistant_message:
        raise HTTPException(409, "История удалена")
    return AiChatSendResponse(
        thread_id=ids["thread"],
        user_message=_message_response(user_message),
        assistant_message=_message_response(assistant_message),
    )


@router.get("/messages", response_model=AiChatMessagesPageResponse)
def get_ai_chat_messages(
    before_id: int | None = Query(default=None),
    limit: int = Query(default=CHAT_MESSAGES_PAGE_SIZE, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not _has_ai_chat_consent(db, current_user.id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="AI Chat disclaimer is required")
    thread = (
        db.query(AiChatThread)
        .filter(AiChatThread.user_id == current_user.id, AiChatThread.status == "active")
        .order_by(AiChatThread.updated_at.desc(), AiChatThread.id.desc())
        .first()
    )
    if thread is None:
        return AiChatMessagesPageResponse(messages=[], has_more=False, oldest_message_id=None)

    query = db.query(AiChatMessage).filter(AiChatMessage.thread_id == thread.id)
    if before_id is not None:
        query = query.filter(AiChatMessage.id < before_id)

    rows = query.order_by(AiChatMessage.id.desc()).limit(limit + 1).all()
    has_more = len(rows) > limit
    page_rows = rows[:limit]
    messages = list(reversed(page_rows))
    oldest_message_id = messages[0].id if messages else None
    return AiChatMessagesPageResponse(
        messages=[_message_response(row) for row in messages],
        has_more=has_more,
        oldest_message_id=oldest_message_id,
    )


@router.delete("/messages", status_code=204)
def clear_history(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(AiChatMessage).filter_by(user_id=current_user.id).delete(synchronize_session=False)
    db.query(AiChatThread).filter_by(user_id=current_user.id).delete(synchronize_session=False)
    db.commit()


@router.get("/limits", response_model=AiChatLimitsResponse)
def get_ai_chat_limits(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    enabled = is_feature_enabled(db, current_user.id, "ai_chat_enabled", default=False)
    daily_limit = get_feature_limit(db, current_user.id, "daily_ai_chat_messages_limit", default=0)
    used_today = get_usage_count(
        db=db,
        user_id=current_user.id,
        feature_key="daily_ai_chat_messages_limit",
        period_type="daily",
        timezone=current_user.timezone,
    )
    general = get_feature_limit(db, current_user.id, "daily_ai_requests_limit", default=0)
    used_general = get_usage_count(
        db, current_user.id, "daily_ai_requests_limit", "daily", current_user.timezone
    )
    budgets = [(n, used) for n, used in ((daily_limit, used_today), (general, used_general)) if n != -1]
    remaining = min((max(n - used, 0) for n, used in budgets), default=None)
    return AiChatLimitsResponse(
        enabled=enabled,
        daily_limit=daily_limit,
        used_today=used_today,
        remaining_today=remaining,
    )
