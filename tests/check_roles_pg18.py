"""Run from the repo root with PostgreSQL 18 tools in PATH. Never use an existing database."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    if not subprocess.check_output(["initdb", "--version"], text=True).split()[-1].startswith("18."):
        raise RuntimeError("PostgreSQL 18 required")
    with tempfile.TemporaryDirectory(prefix="mm-roles-", dir="/tmp") as work:
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        env.update(PGHOST=work, PGPORT="55438", PYTHONPATH=str(Path.cwd()), PYTHON_DOTENV_DISABLED="1")

        def run(*args, sql=None):
            subprocess.run(args, env=env, check=True, input=sql, text=True)

        data = str(Path(work) / "data")
        run("initdb", "-D", data, "-A", "trust", "-E", "UTF8", "--locale=C")
        run("pg_ctl", "-D", data, "-o", f"-h '' -k {work} -p 55438", "-l", work + "/pg.log", "start")
        try:
            for name in ("roles_legacy", "roles_clean"):
                run("createdb", name)
                env["DATABASE_URL"] = f"postgresql+psycopg://localhost/{name}?host={work}&port=55438"
                if name == "roles_legacy":
                    run(sys.executable, "-m", "alembic", "upgrade", "029_user_foods")
                    run("psql", "-X", name, "-v", "ON_ERROR_STOP=1", sql=LEGACY)
                    run(sys.executable, "-m", "alembic", "upgrade", "030_curator_consent")
                    run(
                        "psql",
                        "-X",
                        name,
                        "-v",
                        "ON_ERROR_STOP=1",
                        sql="""
                        -- Mirror the application's naive UTC subscription timestamps.
                        SET TIME ZONE 'UTC';
                        INSERT INTO subscriptions(user_id,plan,status,provider,started_at,ends_at)
                        VALUES (104,'basic_month','active','admin',now(),now()+interval '1 day'),
                               (104,'pro_month','active','admin',now(),now()+interval '2 days'),
                               (101,'basic_month','active','admin',now()-interval '2 days',now()-interval '1 day');
                    """,
                    )
                    conflict = subprocess.run(
                        [sys.executable, "-m", "alembic", "upgrade", "head"],
                        env=env,
                        capture_output=True,
                        text=True,
                    )
                    assert conflict.returncode and "overlapping_users=1" in conflict.stderr, conflict.stderr[
                        -500:
                    ]
                    run(
                        "psql",
                        "-X",
                        name,
                        "-v",
                        "ON_ERROR_STOP=1",
                        sql="""
                        DO $$ BEGIN ASSERT (SELECT count(*)=3 FROM subscriptions WHERE status='active'); END $$;
                        UPDATE subscriptions SET status='cancelled' WHERE user_id=104 AND plan='pro_month';
                    """,
                    )
                for _ in range(2):
                    run(sys.executable, "-m", "alembic", "upgrade", "head")
                if name == "roles_legacy":
                    run("psql", "-X", name, "-v", "ON_ERROR_STOP=1", sql=CHECK)
                else:
                    # Import the application only after binding the private socket.
                    os.environ.update(env)
                    sys.path.insert(0, str(Path.cwd()))
                    check_concurrency()
                    check_addons()
                    check_sessions()
                    check_replaced_logout(work)
                    run(sys.executable, "tests/check_ai_pg18.py")
                    run(sys.executable, "tests/check_meal_save_pg18.py")
        finally:
            run("pg_ctl", "-D", data, "stop", "-m", "fast")


LEGACY = """
insert into users(id,role,status) values (101,'curator','active'),(102,'admin','active'),(103,'admin','active'),(104,'user','active');
insert into allergens(user_id,allergen_key) values(104,'shellfish'),(104,'dairy');
insert into curator_user_assignments(curator_id,user_id,created_by_admin_id) values(101,104,102),(102,104,102);
"""

CHECK = """
DO $$
BEGIN
assert (select count(*)=0 from users where allergen_check_enabled is distinct from false);
assert (select count(*)=2 from allergens where user_id=104 and allergen_key in ('dairy','shellfish'));
assert (select version_num='033_ai_attempts' from alembic_version);
assert (select count(*)=3 from subscriptions);
assert (select count(*)=1 from subscriptions where status='expired');
assert (select count(*)=1 from subscriptions where status='active');
assert (select count(*)=2 from users where id in (101,102) and curator_code is not null);
assert (select count(*)=2 from user_feature_overrides where user_id in (101,102) and feature_key='curator_enabled' and value_bool);
assert (select count(*)=2 from users where role='admin');
assert (select role='user' from users where id=101);
assert (select curator_code is null from users where id=103);
assert (select count(*)=2 from curator_user_assignments where confirmed_at is null and created_by_admin_id=102);
END $$;
"""


def check_concurrency():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from fastapi import HTTPException
    from app.db.session import SessionLocal
    from app.db.models import User, CuratorUserAssignment
    from app.routers.admin import update_user
    from app.schemas.admin import AdminUserUpdateRequest
    from app.routers.my_curators import lookup, confirm, Lookup, Confirmation
    from app.services.curator_access import set_grant
    from sqlalchemy import text

    with SessionLocal() as db:
        assert db.scalar(text("select current_database()")) == "roles_clean"
        assert db.scalar(text("select current_setting('server_version')")).startswith("18")
        assert db.query(User).count() == 0
        db.add_all([User(id=i, role="admin" if i < 3 else "user", status="active") for i in range(1, 5)])
        db.commit()
        set_grant(db, db.get(User, 3), True, 1)
        db.commit()
        code = db.get(User, 3).curator_code
        challenge = lookup(Lookup(code=code), db.get(User, 4), db)["confirmation"]

    for action in ["block", "demote", "self-demote", "confirm"]:
        sync = Barrier(2)

        def race(actor):
            with SessionLocal() as db:
                admin = db.get(User, actor)
                owner = db.get(User, 4)
                sync.wait(timeout=5)
                try:
                    if action == "confirm":
                        return confirm(Confirmation(confirmation=challenge, consent=True), owner, db)["id"]
                    target = actor if action == "self-demote" else 3 - actor
                    body = (
                        AdminUserUpdateRequest(status="blocked")
                        if action == "block"
                        else AdminUserUpdateRequest(role="user")
                    )
                    update_user(target, body, admin, db)
                    return 200
                except HTTPException as e:
                    return e.status_code

        with ThreadPoolExecutor(2) as pool:
            results = sorted(pool.map(race, [1, 2]))
        print(action, results)
        with SessionLocal() as db:
            if action == "confirm":
                assert results[0] == results[1] and db.query(CuratorUserAssignment).count() == 1
            else:
                assert results in ([200, 403], [200, 409])
                assert db.query(User).filter_by(role="admin", status="active").count() == 1
                db.query(User).filter(User.id.in_([1, 2])).update({"role": "admin", "status": "active"})
                db.commit()


def check_sessions():
    """Hold the first refresh before insertion until the competitor finishes or waits on its lock."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import monotonic, sleep

    from fastapi import HTTPException
    from sqlalchemy import event, text

    from app.auth.service import _issue_token_pair, logout_user, refresh_tokens
    from app.db.models import RefreshToken, User
    from app.db.session import SessionLocal
    from app.routers.admin import block_user

    for uid, action in enumerate(("refresh", "logout", "block"), 51):
        paused, resume = Event(), Event()
        with SessionLocal() as db:
            user = User(id=uid, status="active")
            db.add(user)
            db.commit()
            pair = _issue_token_pair(db, user)

        def rotate():
            with SessionLocal() as db:

                @event.listens_for(db, "before_flush", once=True)
                def pause(*args):
                    paused.set()
                    assert resume.wait(10)

                return refresh_tokens(db, refresh_token=pair.refresh_token)

        def compete():
            with SessionLocal() as db:
                try:
                    if action == "refresh":
                        refresh_tokens(db, refresh_token=pair.refresh_token)
                    elif action == "logout":
                        logout_user(db, refresh_token=pair.refresh_token)
                    else:
                        block_user(uid, db.get(User, 1), db)
                    return 200
                except HTTPException as error:
                    return error.status_code

        with ThreadPoolExecutor(2) as pool, SessionLocal() as observer:
            first = pool.submit(rotate)
            try:
                assert paused.wait(5)
                second = pool.submit(compete)
                deadline = monotonic() + 5
                while not second.done() and not observer.scalar(
                    text(
                        "SELECT EXISTS (SELECT FROM pg_stat_activity WHERE datname=current_database() "
                        "AND cardinality(pg_blocking_pids(pid))>0)"
                    )
                ):
                    assert monotonic() < deadline
                    sleep(0.01)
                assert not second.done(), "Concurrent operation did not wait for rotation"
            finally:
                resume.set()
            child = first.result()
            result = second.result()
            print("refresh x", action, result)
            assert result == (401 if action == "refresh" else 200)
        with SessionLocal() as db:
            assert db.query(RefreshToken).filter_by(user_id=uid).count() == 2
            if action != "refresh":
                try:
                    refresh_tokens(db, refresh_token=child.refresh_token)
                except HTTPException as error:
                    assert error.status_code == (401 if action == "logout" else 403)
                else:
                    raise AssertionError("A closed session was refreshed")


def check_replaced_logout(work):
    from datetime import datetime
    from unittest.mock import patch

    from fastapi.testclient import TestClient
    from app.auth.service import _issue_token_pair, refresh_tokens
    from app.db.models import Meal, User
    from app.db.session import SessionLocal
    from app.main import app

    path = "4/original/" + "d" * 32 + ".jpg"
    file = Path(work) / path
    file.parent.mkdir(parents=True)
    file.write_bytes(b"fixture")
    url = "/media/meal_photos/" + path
    with SessionLocal() as db:
        db.add(Meal(user_id=4, meal_datetime=datetime.utcnow(), meal_photo_large=url))
        db.commit()
        user = db.get(User, 4)
        first = _issue_token_pair(db, user)
        other = _issue_token_pair(db, user)
        middle = refresh_tokens(db, refresh_token=first.refresh_token)
        latest = refresh_tokens(db, refresh_token=middle.refresh_token)
    with patch.dict(os.environ, MEAL_PHOTO_UPLOAD_DIR=work), TestClient(app) as client:

        def read(pair):
            return client.get(url, headers={"Authorization": f"Bearer {pair.access_token}"})

        assert read(latest).content == b"fixture"
        assert client.post("/auth/logout", json={"refresh_token": first.refresh_token}).status_code == 204
        for pair in (first, middle, latest):
            assert read(pair).status_code == 401
        assert read(other).content == b"fixture"
        assert client.post("/auth/refresh", json={"refresh_token": other.refresh_token}).is_success
        print("replaced logout: all descendants denied, other device active")


def check_addons():
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from unittest.mock import Mock, patch
    from uuid import uuid4

    from fastapi import HTTPException
    from app.db.models import User, Plan, Subscription, FeatureUsage, AddonGrant
    from app.db.session import SessionLocal
    from app.routers import users
    from app.schemas.admin import AdminGrantSubscriptionRequest
    from app.services.access_changes import subscription, issue, Issue
    from app.services.feature_access import resolve_access
    from app.services.usage_limits import increment_usage

    with SessionLocal() as db:
        standard = db.query(Plan).filter_by(code="standard").one()
        plan_id = standard.id
        assert standard.price_amount is None
        assert resolve_access(db, 4)["features"]["daily_ai_requests_limit"] == 3

    model = Mock(return_value=Mock(to_api_dict=lambda: {"status": "success", "ingredients": {"rice": 100}}))
    for action in ("grant", "option", "last recognition"):
        sync = Barrier(2)

        def race(actor):
            with SessionLocal() as db:
                admin = db.get(User, actor)
                owner = db.get(User, 4)
                sync.wait(timeout=5)
                try:
                    if action == "grant":
                        subscription(
                            db, admin, 4, "grant", AdminGrantSubscriptionRequest(plan_id=plan_id, days=3)
                        )
                    elif action == "option":
                        issue(db, admin, 4, Issue(code="ai_chat", days=3))
                    elif actor == 1:
                        users.analyze_my_meal_image(
                            users.WebAnalyzeImageBody(image_base64="YWJj", photo_draft_id=uuid4()), owner, db
                        )
                    else:
                        users.analyze_my_meal_text(
                            users.WebAnalyzeTextBody(text="тест", operation_id=uuid4()), owner, db
                        )
                    return 200
                except HTTPException as e:
                    return e.status_code

        with patch.object(users, "analyze_meal_from_image_base64", model), patch.object(
            users, "analyze_meal_from_text", model
        ), ThreadPoolExecutor(2) as pool:
            result = sorted(pool.map(race, [1, 2]))
        print(action, result)
        assert result == [200, 403 if action == "last recognition" else 409]
        with SessionLocal() as db:
            if action == "option":
                assert db.query(Subscription).filter_by(status="active").count() == 1
                assert db.query(AddonGrant).filter_by(status="active").count() == 1
                increment_usage(
                    db, 4, "daily_meal_recognition_limit", "daily", 9, timezone=db.get(User, 4).timezone
                )
            elif action == "last recognition":
                assert model.call_count == 1
                assert (
                    db.query(FeatureUsage)
                    .filter_by(user_id=4, feature_key="daily_meal_recognition_limit")
                    .one()
                    .used_count
                    == 10
                )
                assert (
                    db.query(FeatureUsage)
                    .filter_by(user_id=4, feature_key="daily_ai_requests_limit")
                    .one()
                    .used_count
                    == 1
                )


if __name__ == "__main__":
    main()
