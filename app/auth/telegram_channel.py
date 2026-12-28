"""Authenticated bot-to-API transport. No bot credential in HTTP requests."""

import hmac
import time
from uuid import uuid5, NAMESPACE_URL

from fastapi import Depends, HTTPException, Request

from app.core.config import TELEGRAM_BOT_TOKEN
from app.db.repository import get_user_by_telegram_id
from app.db.session import get_db


def update_intent(update):
    return str(uuid5(NAMESPACE_URL, f"mealmentor:telegram:{update.effective_user.id}:{update.update_id}"))


def bot_headers(path, uid, stamp=None, *, method="POST"):
    if not TELEGRAM_BOT_TOKEN:
        raise HTTPException(403, "Telegram channel is not configured")
    stamp = stamp or str(int(time.time()))
    message = f"mealmentor:telegram:{method}:{path}:{uid}:{stamp}".encode()
    return {
        "X-Bot-User": str(uid),
        "X-Bot-Time": stamp,
        "X-Bot-Proof": hmac.digest(TELEGRAM_BOT_TOKEN.encode(), message, "sha256").hex(),
    }


async def telegram_actor(request: Request, db=Depends(get_db)):
    path = request.scope["path"].removeprefix(request.scope.get("root_path", ""))
    headers = request.headers
    if headers.get("Authorization"):
        from app.auth.dependencies import get_current_user, require_bound_session, oauth2_scheme

        user = require_bound_session(request, get_current_user(request, await oauth2_scheme(request), db))
        raw = str(user.telegram_id)
        if (
            not user.telegram_id
            or path == "/users/register"
            or (path == "/users/profile" and request.method == "PATCH")
        ):
            raise HTTPException(403)
    else:
        stamp = headers.get("X-Bot-Time", "")
        raw = headers.get("X-Bot-User", "")
        if (
            not stamp.isdigit()
            or len(stamp) > 12
            or not raw.isdigit()
            or len(raw) > 18
            or abs(time.time() - int(stamp)) > 60
        ):
            raise HTTPException(401, "Trusted Telegram channel required")
        uid = int(raw)
        expected = bot_headers(path, uid, stamp, method=request.method)
        if not hmac.compare_digest(expected["X-Bot-Proof"].encode(), headers.get("X-Bot-Proof", "").encode()):
            raise HTTPException(403)
        user = get_user_by_telegram_id(db, uid)
        if (not user and path != "/users/register") or (user and user.status != "active"):
            raise HTTPException(403)
    body = (
        await request.json()
        if request.method in ("POST", "PATCH")
        and not headers.get("content-type", "").startswith("multipart/")
        and await request.body()
        else {}
    )
    for value in (
        body.get("telegram_id") if isinstance(body, dict) else None,
        request.query_params.get("telegram_id"),
    ):
        if value is not None and str(value) != raw:
            raise HTTPException(403)
    return user
