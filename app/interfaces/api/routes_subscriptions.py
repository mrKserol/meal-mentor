from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth.telegram_channel import telegram_actor
from app.db.session import get_db
from app.db.repository import (
    get_active_subscription,
    get_user_by_telegram_id,
)

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"], dependencies=[Depends(telegram_actor)])

class OrderBody(BaseModel):
    telegram_id: int
    plan: str


@router.get("/status")
def subscription_status(telegram_id: int = Query(...), db: Session = Depends(get_db)):
    user = get_user_by_telegram_id(db, telegram_id)
    if not user:
        return {"active": False, "subscription": None}
    sub = get_active_subscription(db, user.id)
    if not sub:
        return {"active": False, "subscription": None}
    return {
        "active": True,
        "subscription": {
            "id": sub.id,
            "plan": sub.plan,
            "status": sub.status,
            "provider": sub.provider,
            "payment_status": sub.payment_status,
            "started_at": sub.started_at.isoformat() if sub.started_at else None,
            "ends_at": sub.ends_at.isoformat() if sub.ends_at else None,
        },
    }


@router.post("/order")
def create_order(body: OrderBody, db: Session = Depends(get_db)):
    return {"status": "unavailable", "message": "Оплата пока недоступна. Обратитесь к администратору."}
