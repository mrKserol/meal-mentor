from datetime import datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.db.models import Additive, Plan, PlanFeature, UserFeatureOverride, Subscription, FeatureUsage
from app.main import app
from test_curator_access import BASE, preview

pytest_plugins = ["test_curator_access"]

ENT = "/users/me/entitlements"
ADMIN = "/admin/users/3"
SUB = ADMIN + "/grant-subscription"


def op(**values):
    return {"operation_id": str(uuid4()), **values}


@pytest.fixture
def store(api):
    call, session, _ = api
    with session() as db:
        from app.db.models import Addon

        for key in ("curator", "ai_chat", "additives"):
            features = {key + "_enabled": True}
            if key == "ai_chat":
                features["daily_ai_chat_messages_limit"] = 7
            db.add(
                Addon(
                    code=key,
                    display_name=key,
                    eligible=["*"] if key == "curator" else ["standard", "premium"],
                    features=features,
                )
            )
        for i, code in enumerate(("free", "standard", "premium"), 1):
            db.add(Plan(id=i, code=code, name=code, price_amount=0))
            db.flush()
            for key, value in {
                "food_photo_recognition_enabled": True,
                "daily_ai_requests_limit": 30,
                "daily_photo_recognition_limit": 15,
                "monthly_photo_recognition_limit": 300,
                "monthly_label_analysis_limit": 30,
            }.items():
                db.add(
                    PlanFeature(
                        plan_id=i,
                        feature_key=key,
                        feature_name=key,
                        value_type="boolean" if value is True else "limit",
                        value_bool=True if value is True else None,
                        value_int=int(value),
                    )
                )
        db.commit()
    return call, session


def addon(call, code):
    return call(1, ADMIN + "/addons", op(code=code, days=12))


def test_subscription_and_option_periods(store):
    call, session = store
    grant = op(plan_id=2, days=5)
    first = call(1, SUB, grant).json()
    assert call(1, SUB, grant).json()["id"] == first["id"]
    assert call(1, SUB, op(plan_id=3)).status_code == 409
    assert addon(call, "additives").is_success
    assert not call(3, ENT).json()["features"]["ai_chat_enabled"]
    assert addon(call, "ai_chat").is_success
    assert addon(call, "ai_chat").status_code == 409
    rights = call(3, ENT).json()
    assert rights["sources"]["ai_chat_enabled"] == "option"
    assert rights["features"]["additives_enabled"]
    assert call(4, ENT).json()["features"]["additives_enabled"] is False

    def action(row, name, **extra):
        return call(1, f"/admin/subscriptions/{row['id']}/{name}", op(confirmed=True, **extra)).json()

    renewed = action(first, "extend", days=4)
    assert datetime.fromisoformat(renewed["ends_at"]) - datetime.fromisoformat(first["ends_at"]) == timedelta(
        days=4
    )
    premium = action(renewed, "change", plan_id=3, days=2)
    assert call(3, ENT).json()["sources"]["ai_chat_enabled"] == "included"
    assert addon(call, "additives").status_code == 409
    standard = action(premium, "change", plan_id=2, days=2)
    assert call(3, ENT).json()["sources"]["ai_chat_enabled"] == "option"
    assert not call(1, f"/admin/subscriptions/{standard['id']}/cancel", {}).is_success
    action(standard, "cancel")
    assert call(3, ENT).json()["plan"]["code"] == "free"
    assert not call(3, ENT).json()["features"]["ai_chat_enabled"]
    with session() as db:
        assert db.query(Subscription).filter_by(status="active").count() == 0
        assert db.query(Subscription).count() == 4


def test_option_curator_consent_and_override(store):
    call, session = store
    assert addon(call, "ai_chat").status_code == 409
    row = addon(call, "curator").json()
    code = call(3, "/users/me").json()["curator_code"]
    assert call(3, "/curator/users/4/profile").status_code == 403
    link = call(4, BASE, preview(call, 4, code)).json()
    path = "/curator/users/4/profile"
    assert call(3, path).is_success
    assert call(1, ADMIN, {"curator_enabled": False}, "PATCH").is_success
    assert call(3, path).status_code == 403
    assert call(1, ADMIN + "/feature-overrides/curator_enabled", method="DELETE").is_success
    assert call(3, path).is_success
    assert call(1, f"/admin/addon-grants/{row['id']}/revoke", op()).is_success
    assert call(3, path).status_code == 403
    second = addon(call, "curator").json()
    assert call(3, path).is_success
    assert call(3, "/users/me").json()["curator_code"] == code
    from app.db.models import AddonGrant

    with session() as db:
        db.get(AddonGrant, second["id"]).ends_at = datetime.utcnow() - timedelta(seconds=1)
        db.commit()
    assert call(3, path).status_code == 403
    assert call(1, ADMIN + "/addons").json()["history"][0]["status"] == "expired"
    assert call(4, BASE + f"/{link['id']}", method="DELETE").is_success
    assert addon(call, "curator").is_success
    assert call(3, path).status_code == 403


def test_shared_ten(store, monkeypatch):
    call, session = store
    from app.routers import users

    assert call(1, SUB, op(plan_id=2)).is_success
    model = Mock(return_value=Mock(to_api_dict=lambda: {"status": "success", "ingredients": {"rice": 100}}))
    for fn in (
        "analyze_meal_from_image_base64",
        "analyze_meal_from_text",
        "analyze_meal_from_image_and_text",
    ):
        monkeypatch.setattr(users, fn, model)
    text = "/users/me/meals/analyze-text"
    body = {"operation_id": str(uuid4()), "text": "тест"}
    for i in range(6):
        assert call(3, "/users/me/meals/analyze", {"image_base64": "YWJj", "comment": "test"}).is_success
    for i in range(3):
        assert call(3, text, {"text": "еда"}).is_success
    assert call(3, text, body).is_success and call(3, text, body).is_success
    assert call(3, text, {"text": "ещё"}).status_code == 403
    assert (
        call(3, "/users/me/meals/analyze-image-text", {"image_base64": "YWJj", "text": "ещё"}).status_code
        == 403
    )
    assert model.call_count == 10
    with session() as db:
        assert (
            db.query(FeatureUsage)
            .filter_by(user_id=3, feature_key="daily_ai_requests_limit")
            .one()
            .used_count
            == 10
        )


def test_additive_history(store, monkeypatch):
    call, session = store
    from app.routers import user_additives

    fn = Mock(return_value={"status": "success"})
    monkeypatch.setattr(user_additives, "analyze_additive_label_from_image_base64", fn)
    path = "/users/me/additives"
    body = {"additive_name": "test"}
    assert call(3, path, body).status_code == 403
    assert call(3, path + "/analyze", {"image_base64": "YWJj"}).status_code == 403
    fn.assert_not_called()
    call(1, SUB, op(plan_id=3))
    row = call(3, path, body).json()
    assert call(3, path + "/analyze", {"image_base64": "YWJj"}).is_success
    with session() as db:
        assert (
            db.query(FeatureUsage)
            .filter_by(user_id=3, feature_key="daily_ai_requests_limit")
            .one()
            .used_count
            == 1
        )
        db.query(Subscription).update({"ends_at": datetime.utcnow() - timedelta(seconds=1)})
        db.commit()
    item = path + "/" + str(row["id"])
    assert call(3, item).is_success and call(3, item, body, "PATCH").status_code == 403
    assert call(3, item, method="DELETE").is_success


def test_anonymous_legacy_rejected():
    client = TestClient(app)
    for path in (
        "/meals/analyze",
        "/meals/analyze-text",
        "/meals/analyze-image-text",
        "/meals/log",
        "/generate_response",
        "/meals/1/items",
        "/subscriptions/order",
    ):
        assert client.post(path, json={}).status_code in (401, 403)


def test_chat_no_paid_welcome_and_history(store, monkeypatch):
    from app.routers import ai_chat

    call, session = store
    welcome = Mock(side_effect=AssertionError("paid welcome"))
    monkeypatch.setattr(ai_chat, "generate_ai_chat_welcome", welcome, raising=False)
    monkeypatch.setattr(ai_chat, "generate_ai_chat_reply", lambda **kw: ("test", {}))
    call(1, SUB, op(plan_id=2))
    grant = addon(call, "ai_chat").json()
    assert call(3, "/api/ai-chat/message", {"message": "test"}).status_code == 403
    call(3, "/api/consents/ai-chat/accept", {})
    assert call(3, "/api/ai-chat/bootstrap").is_success
    welcome.assert_not_called()
    assert call(3, "/api/ai-chat/message", {"message": "test"}).is_success
    call(1, f"/admin/addon-grants/{grant['id']}/revoke", op())
    assert call(3, "/api/ai-chat/message", {"message": "test"}).status_code == 403
    assert len(call(3, "/api/ai-chat/messages").json()["messages"]) == 3
    assert call(3, "/api/ai-chat/messages", method="DELETE").is_success
    assert not call(3, "/api/ai-chat/messages").json()["messages"]


def test_bot_channel_uses_same_pool(store, monkeypatch):
    from app.auth import telegram_channel
    from app.routers import users
    from app.db.models import User

    call, session = store
    with session() as db:
        db.get(User, 3).telegram_id = 781
        db.add(
            UserFeatureOverride(
                user_id=3, feature_key="daily_ai_requests_limit", value_type="limit", value_int=1
            )
        )
        db.commit()
    monkeypatch.setattr(telegram_channel, "TELEGRAM_BOT_TOKEN", str(uuid4()))
    model = Mock(return_value=Mock(to_api_dict=lambda: {"status": "success", "ingredients": {"rice": 100}}))
    monkeypatch.setattr(users, "analyze_meal_from_text", model)
    path = "/meals/analyze-text"
    client = TestClient(app)
    assert (
        client.post(
            path, json={"text": "test", "telegram_id": 1}, headers=telegram_channel.bot_headers(path, 781)
        ).status_code
        == 403
    )
    assert client.post(
        path, json={"text": "test"}, headers=telegram_channel.bot_headers(path, 781)
    ).is_success
    assert call(3, "/users/me/meals/analyze-text", {"text": "test"}).status_code == 403
    model.assert_called_once()


def test_unknown_does_not_repeat_and_failure_releases(store, monkeypatch):
    from app.routers import users
    from app.db.models import AIReservation

    call, session = store
    call(1, SUB, op(plan_id=2))
    model = Mock(
        side_effect=[
            Mock(to_api_dict=lambda: {"status": "error", "error": "bad image"}),
            TimeoutError(),
        ]
    )
    monkeypatch.setattr(users, "analyze_meal_from_text", model)
    path = "/users/me/meals/analyze-text"
    body = op(text="test")
    assert call(3, path, body).json()["status"] == "error"
    with session() as db:
        assert db.query(FeatureUsage).count() == 0
    assert call(3, path, body).status_code == 409
    assert call(3, path, body).status_code == 409
    with session() as db:
        assert db.query(AIReservation).one().status == "unknown"
        assert db.query(FeatureUsage).filter_by(feature_key="daily_ai_requests_limit").one().used_count == 1
    assert model.call_count == 2


def test_override_limit_and_additive_retry(store, monkeypatch):
    from app.routers import user_additives

    call, session = store
    call(1, SUB, op(plan_id=2))
    addon(call, "additives")
    model = Mock(return_value={"status": "success"})
    monkeypatch.setattr(user_additives, "analyze_additive_label_from_image_base64", model)
    path = "/users/me/additives/analyze"
    body = op(image_base64="YWJj")
    for value, expected in [(0, 403), (-1, 200)]:
        key = "monthly_label_analysis_limit"
        assert call(
            1,
            ADMIN + "/feature-overrides/" + key,
            {"feature_key": key, "value_type": "limit", "value_int": value},
            "PUT",
        ).is_success
        assert call(3, path, body).status_code == expected
    assert call(3, path, body).json()["status"] == "success"
    model.assert_called_once()
    with session() as db:
        assert db.query(FeatureUsage).filter_by(feature_key="daily_ai_requests_limit").one().used_count == 1
        assert not db.query(FeatureUsage).filter_by(feature_key="daily_meal_recognition_limit").count()


def test_option_and_manual_curator_share_media(store, tmp_path, monkeypatch):
    call, session = store
    monkeypatch.setenv("ADDITIVE_PHOTO_UPLOAD_DIR", str(tmp_path))
    path = "4/thumbs/" + "b" * 32 + "_thumb.jpg"
    file = tmp_path / path
    file.parent.mkdir(parents=True)
    file.write_bytes(b"fixture")
    url = "/media/additives/" + path
    grant = addon(call, "curator").json()
    assert call(3, url).status_code == 403
    code = call(3, "/users/me").json()["curator_code"]
    link = call(4, BASE, preview(call, 4, code)).json()
    assert call(4, url).status_code == call(3, url).status_code == 404
    with session() as db:
        db.add(Additive(user_id=4, additive_name="Test", photo_thumb=url))
        db.commit()
    assert call(3, url).content == b"fixture"
    assert call(1, ADMIN, {"curator_enabled": True}, "PATCH").is_success
    assert call(1, f"/admin/addon-grants/{grant['id']}/revoke", op()).is_success
    assert call(3, url).is_success
    assert call(4, BASE + f"/{link['id']}", method="DELETE").is_success
    assert call(3, url).status_code == 403


def test_legacy_identity_cannot_change_timezone_or_read_reports(store):
    call, session = store
    client = TestClient(app)
    assert client.patch("/users/profile", json={"telegram_id": 712, "timezone": "UTC"}).status_code == 401
    assert client.get("/reports/summary?telegram_id=712").status_code == 401


def test_telegram_registration_and_profile(store, monkeypatch):
    from app.auth import telegram_channel as channel

    monkeypatch.setattr(channel, "TELEGRAM_BOT_TOKEN", str(uuid4()))
    client = TestClient(app)
    path = "/users/register"
    proof = channel.bot_headers(path, 723)
    assert client.post(path, headers=proof, json={"telegram_id": 724}).status_code == 403
    assert client.post(path, headers=proof, json={"telegram_id": 723}).is_success
    path = "/users/profile"
    proof = channel.bot_headers(path, 723, method="GET")
    assert client.get(path, headers=proof, params={"telegram_id": 723}).is_success
    assert client.patch(path, headers=proof, json={"telegram_id": 723, "timezone": "UTC"}).status_code == 403
    assert client.patch(
        path,
        headers=channel.bot_headers(path, 723, method="PATCH"),
        json={"telegram_id": 723, "timezone": "UTC"},
    ).is_success


def test_included_chat_uses_option_budget_once_and_respects_override(store):
    call, session = store
    limit = "daily_ai_chat_messages_limit"
    assert call(1, SUB, op(plan_id=2)).is_success
    assert addon(call, "ai_chat").is_success
    with session() as db:
        db.add(PlanFeature(plan_id=2, feature_key=limit, feature_name=limit, value_type="limit", value_int=0))
        db.commit()
    key = "ai_chat_enabled"
    assert call(
        1,
        "/admin/plans/2/features/" + key,
        dict(feature_key=key, feature_name=key, value_type="boolean", value_bool=True),
        "PUT",
    ).is_success
    access = call(3, ENT).json()
    assert access["features"][limit] == 7
    assert access["sources"][limit] == "included"
    assert addon(call, "ai_chat").status_code == 409
    with session() as db:
        db.add(UserFeatureOverride(user_id=3, feature_key=limit, value_type="limit", value_int=0))
        db.commit()
    assert call(3, ENT).json()["features"][limit] == 0


def test_timed_curator_grant_after_override_expiry(store):
    from app.db.models import AddonGrant

    call, session = store
    grant = addon(call, "curator").json()
    code = call(3, "/users/me").json()["curator_code"]
    call(4, BASE, preview(call, 4, code)).raise_for_status()
    path = "/curator/users/4/profile"
    with session() as db:
        db.get(AddonGrant, grant["id"]).source = "test"
        db.add(
            UserFeatureOverride(
                user_id=3,
                feature_key="curator_enabled",
                value_type="boolean",
                value_bool=False,
                expires_at=datetime.utcnow() + timedelta(days=1),
            )
        )
        db.commit()
    assert call(3, path).status_code == 403
    with session() as db:
        db.query(UserFeatureOverride).filter_by(user_id=3, feature_key="curator_enabled").one().expires_at = (
            datetime.utcnow() - timedelta(seconds=1)
        )
        db.commit()
    assert call(3, path).is_success
    assert call(3, ENT).json()["sources"]["curator_enabled"] == "option"


def test_local_day_and_new_correction(store, monkeypatch):
    from app.routers import users
    from app.services import ai_quota

    call, session = store
    assert call(1, SUB, op(plan_id=2)).is_success
    model = Mock(return_value=Mock(to_api_dict=lambda: {"status": "success", "ingredients": {"rice": 100}}))
    for fn in ("analyze_meal_from_image_base64", "analyze_meal_from_image_and_text"):
        monkeypatch.setattr(users, fn, model)
    from zoneinfo import ZoneInfo
    from app.db.models import User

    with session() as db:
        db.get(User, 3).timezone = "Asia/Yekaterinburg"
        db.commit()
    now = datetime(2026, 12, 28, 23, 59, tzinfo=ZoneInfo("Asia/Yekaterinburg"))
    monkeypatch.setattr(ai_quota, "_user_now", lambda tz: now)
    path = "/users/me/meals/analyze"
    photo = dict(photo_draft_id=str(uuid4()), image_base64="YWJj", comment="с рисом")
    for body in [photo, photo, dict(photo, photo_draft_id=str(uuid4()), correction="и с сыром")]:
        assert call(3, path, body).is_success
    now += timedelta(minutes=1)
    assert call(3, path, dict(photo, photo_draft_id=str(uuid4()), correction="добавить масло")).is_success
    assert model.call_count == 3
    with session() as db:
        counts = (
            db.query(FeatureUsage)
            .filter_by(user_id=3, feature_key="daily_meal_recognition_limit")
            .order_by(FeatureUsage.period_start)
            .all()
        )
        assert [(r.period_start.day, r.used_count) for r in counts] == [(28, 2), (29, 1)]


def test_owner_admin_keeps_commercial_controls_until_p1_8(store):
    call, _ = store
    key = "daily_ai_requests_limit"
    for actor, expected in ((3, 403), (1, 200)):
        base = f"/admin/users/{actor}"
        assert call(actor, base + "/grant-subscription", op(plan_id=2, days=5)).status_code == expected
        # Direct self-issue was already forbidden before 6B, unlike plan and override edits.
        assert call(actor, base + "/addons", op(code="ai_chat", days=5)).status_code == 403
        assert call(
            actor,
            base + "/feature-overrides/ai_chat_enabled",
            {"feature_key": "ai_chat_enabled", "value_type": "boolean", "value_bool": True},
            "PUT",
        ).status_code == expected
        response = call(
            actor,
            base + "/feature-overrides/" + key,
            {"feature_key": key, "value_type": "limit", "value_int": 10},
            "PUT",
        )
        assert response.status_code == expected
    access = call(1, ENT).json()
    assert access["plan"]["code"] == "standard"
    assert access["features"]["ai_chat_enabled"]
    assert access["features"][key] == 10


def test_subscription_catalog_uses_configured_plans_and_option_rules(store):
    from app.db.models import Addon

    call, session = store
    path = "/users/me/subscription-catalog"
    assert TestClient(app).get(path).status_code == 401
    with session() as db:
        db.get(Plan, 2).price_amount = None
        db.get(Addon, "curator").price_kopecks = 19900
        db.add(PlanFeature(plan_id=3, feature_key="additives_enabled",
                           feature_name="Добавки", value_type="boolean", value_bool=True))
        db.commit()

    catalog = call(3, path).json()
    assert catalog["current_plan_code"] == "free"
    assert catalog["ends_at"] is None
    plans = {plan["code"]: plan for plan in catalog["plans"]}
    assert plans["free"]["options"]["curator"] == "separate"
    assert plans["free"]["options"]["additives"] == "unavailable"
    assert plans["standard"]["options"]["additives"] == "separate"
    assert plans["standard"]["price"] is None
    assert plans["premium"]["options"]["additives"] == "included"
    assert next(item for item in catalog["options"] if item["code"] == "curator")["price_kopecks"] == 19900

    assert call(1, SUB, op(plan_id=2, days=5)).is_success
    assert call(3, "/users/me").json()["subscription_plan_code"] == "standard"
    assert call(3, path).json()["current_plan_code"] == "standard"
    assert call(3, path).json()["ends_at"]
    assert call(4, path).json()["current_plan_code"] == "free"
