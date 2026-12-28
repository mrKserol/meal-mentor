"""Called only from check_roles_pg18 in its private cluster."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4
from zoneinfo import ZoneInfo
import os
import subprocess
import sys
import time

import httpx
from fastapi import HTTPException
from openai import APITimeoutError
from sqlalchemy import text

from app.db.models import AIReservation, FeatureUsage, User, UserFeatureOverride
from app.db.session import SessionLocal
from app.infrastructure.ai import openai_client
from app.routers import users
from app.services import ai_quota


def run(uid, token):
    with SessionLocal() as db:
        try:
            result = users.analyze_my_meal_text(
                users.WebAnalyzeTextBody(text="egg", operation_id=token), db.get(User, uid), db
            )
            return result["status"]
        except HTTPException as error:
            if error.status_code == 409 and error.detail.startswith("pending:"):
                return "pending"
            return error.status_code


def reply(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


def check():
    now = datetime(2026, 12, 28, 23, 59, tzinfo=ZoneInfo("Asia/Yekaterinburg"))
    with SessionLocal() as db:
        for uid in (80, 81):
            db.add(User(id=uid, timezone="Asia/Yekaterinburg"))
            db.flush()
            for key, limit in ((ai_quota.GENERAL, -1), (ai_quota.MEAL_LIMIT, 10)):
                db.add(UserFeatureOverride(user_id=uid, feature_key=key, value_type="limit", value_int=limit))
        db.commit()

    good = reply('{"ingredients":{"egg":100}}')
    primary, backup = Mock(), Mock()
    send = primary.chat.completions.create
    fallback = backup.chat.completions.create
    fallback.return_value = good
    token = uuid4()
    sync = Barrier(4)

    def race():
        sync.wait(timeout=5)
        return run(80, token)

    with patch.object(openai_client, "create_timeweb_ai_client", return_value=primary), patch.object(
        openai_client, "create_openai_client", return_value=backup
    ), patch.object(ai_quota, "_user_now", lambda tz: now):
        send.side_effect = lambda **kw: time.sleep(0.12) or good
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda _: race(), range(4)))
            print("simultaneous deliveries", results, flush=True)
            assert "success" in results and set(results) <= {"success", "pending"}
        assert run(80, token) == "success"
        send.assert_called_once()
        assert run(81, token) == "success" and send.call_count == 2
        for exc in (
            TimeoutError(),
            TimeoutError("timeout"),
            ConnectionResetError(),
            APITimeoutError(request=httpx.Request("POST", "https://example.invalid")),
        ):
            key = uuid4()
            send.side_effect = exc
            assert run(80, key) == 409
            now += timedelta(days=1)
            assert run(80, key) == 409
        assert send.call_count == 6 and fallback.call_count == 0
        for content in ('{"ingredients":{}', '{"ingredients":[]}', "bad json"):
            key = uuid4()
            send.side_effect = [reply(content)]
            assert run(80, key) == run(80, key) == "error"
        assert send.call_count == 9 and fallback.call_count == 0
        send.side_effect = httpx.ConnectError("refused")
        assert run(80, uuid4()) == "success" and fallback.call_count == 1

        key = uuid4()
        proc = subprocess.run([sys.executable, __file__, str(key)], timeout=20)
        assert proc.returncode == 42
        assert run(80, key) == "pending" and send.call_count == 10
        with SessionLocal() as db:
            ops = db.query(AIReservation).filter_by(user_id=80)
            pending = ops.filter_by(status="pending").one()
            assert pending.attempts[0]["status"] == "pending"
            assert ops.filter_by(status="unknown").count() == 4
            assert ops.filter_by(status="invalid").count() == 3
            assert ops.filter_by(status="success").count() == 2
            assert sum(len(x.attempts) for x in ops) == 11
            counters = db.query(FeatureUsage).filter_by(user_id=80)
            assert sum(x.used_count for x in counters.filter_by(feature_key=ai_quota.GENERAL)) == 10
            assert sum(x.used_count for x in counters.filter_by(feature_key=ai_quota.MEAL_LIMIT)) == 7
            op = pending.operation
            ai_quota.reconcile(
                db, 80, op, actor_id=1, evidence="test-case-42", outcome="accepted", expected_attempts=1
            )
            assert pending.status == "invalid" and pending.audit[-1]["actor"] == 1
            assert sum(x.used_count for x in counters.filter_by(feature_key=ai_quota.MEAL_LIMIT)) == 6
            assert sum(x.used_count for x in counters.filter_by(feature_key=ai_quota.GENERAL)) == 10
        assert run(80, key) == 409 and send.call_count == 10
    print(
        "PG18: concurrent replay, accounts, midnight, unknown, invalid, fallback, process exit, reconciliation OK"
    )


if __name__ == "__main__":
    with SessionLocal() as db:
        if db.scalar(text("select current_database()")) != "roles_clean" or not os.environ[
            "PGHOST"
        ].startswith("/tmp/mm-roles-"):
            raise RuntimeError("Run via check_roles_pg18")
    openai_client.TIMEWEB_AI_TOKEN = "local"
    openai_client.OPENAI_API_KEY = "local"
    if len(sys.argv) > 1:
        client = Mock()
        client.chat.completions.create.side_effect = lambda **kw: os._exit(42)
        openai_client.create_timeweb_ai_client = lambda _: client
        openai_client.create_openai_client = lambda _: client
        run(80, sys.argv[1])
    else:
        check()
