from datetime import datetime, timedelta, timezone
import json
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from jose import jwt
import pytest
import requests
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.auth import google_oidc, service
from app.auth.security import create_access_token
from app.db.models import Base, Meal, RefreshToken, User, UserAuthIdentity
from app.db.session import get_db
from app.main import app


YANDEX_REDIRECT_URI = "https://example.test/auth/yandex/callback"


@pytest.fixture
def db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        yield session
    engine.dispose()


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setattr("app.main.init_db", lambda: None)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    with TestClient(app) as test_client:
        yield test_client


@pytest.mark.parametrize("path", ["/auth/telegram", "/auth/telegram/callback"])
def test_legacy_telegram_login_cannot_create_a_session(client, db, path):
    response = client.post(path, json={})

    assert response.status_code == 404
    assert path not in client.get("/openapi.json").json()["paths"]
    assert db.query(RefreshToken).count() == 0


@pytest.fixture
def yandex_profile(monkeypatch):
    profile = {
        "id": "yandex-user",
        "login": "diary-user",
        "default_email": "diary@example.com",
        "first_name": "Анна",
    }
    monkeypatch.setattr(service, "YANDEX_CLIENT_ID", "test-client")
    monkeypatch.setattr(service, "YANDEX_CLIENT_SECRET", "test-secret")
    monkeypatch.setattr(service, "YANDEX_REDIRECT_URI", YANDEX_REDIRECT_URI)
    monkeypatch.setattr(service, "ADMIN_BOOTSTRAP_EMAILS", "")
    token = Mock(status_code=200)
    token.json.return_value = {"access_token": "yandex-test-token"}
    userinfo = Mock(status_code=200)
    userinfo.json.return_value = profile
    monkeypatch.setattr(service.requests, "post", Mock(return_value=token))
    monkeypatch.setattr(service.requests, "get", Mock(return_value=userinfo))
    return profile


def _login_with_yandex(client, code):
    response = client.post(
        "/auth/yandex/callback",
        json={"code": code, "state": "test-state", "redirect_uri": YANDEX_REDIRECT_URI, "timezone": "UTC"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_yandex_first_login_creates_account_and_session(client, db, yandex_profile):
    login = _login_with_yandex(client, "first-code")
    user_id = login["user"]["id"]

    assert login["is_new_user"] is True
    assert login["profile_completed"] is False
    me = client.get("/users/me", headers={"Authorization": f"Bearer {login['access_token']}"})
    assert me.status_code == 200
    assert me.json()["id"] == user_id
    identity = db.query(UserAuthIdentity).filter_by(provider="yandex", provider_user_id=yandex_profile["id"]).one()
    assert identity.user_id == user_id
    assert db.query(RefreshToken).filter_by(user_id=user_id).count() == 1


def test_yandex_repeat_login_opens_existing_diary(client, db, yandex_profile):
    user = User(email="existing@example.com", telegram_id=12345, timezone="UTC")
    db.add(user)
    db.flush()
    user_id = user.id
    meal = Meal(user_id=user_id, meal_datetime=datetime(2026, 1, 1, 12), meal_type="lunch")
    db.add_all([
        meal,
        UserAuthIdentity(user_id=user_id, provider="yandex", provider_user_id=yandex_profile["id"]),
        UserAuthIdentity(user_id=user_id, provider="telegram", provider_user_id="12345"),
    ])
    db.flush()
    meal_id = meal.id
    db.commit()

    login = _login_with_yandex(client, "repeat-code")
    assert login["is_new_user"] is False
    assert login["user"]["id"] == user_id

    headers = {"Authorization": f"Bearer {login['access_token']}"}
    assert client.get("/users/me/diary", headers=headers).status_code == 200
    diary_day = client.get("/users/me/meals/day", params={"date": "2026-01-01"}, headers=headers)
    assert diary_day.status_code == 200, diary_day.text
    assert [item["id"] for item in diary_day.json()["items"]] == [meal_id]
    assert db.query(User).count() == 1
    assert db.get(User, user_id).telegram_id == 12345
    telegram_identity = db.query(UserAuthIdentity).filter_by(provider="telegram", provider_user_id="12345").one()
    assert telegram_identity.user_id == user_id


@pytest.fixture(scope="module")
def google_test_keys():
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    private_pem = private_key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
    )
    return private_pem, public_key.decode()


@pytest.fixture
def google_provider(monkeypatch, google_test_keys):
    private_key, public_key = google_test_keys
    certificates = Mock(status=200, data=json.dumps({"test-key": public_key}).encode())
    monkeypatch.setattr(google_oidc, "Request", lambda: Mock(return_value=certificates))
    monkeypatch.setattr(google_oidc, "GOOGLE_CLIENT_ID", "google-test-client")
    monkeypatch.setattr(google_oidc, "GOOGLE_CLIENT_SECRET", "test-secret")
    monkeypatch.setattr(google_oidc, "GOOGLE_REDIRECT_URI", "https://example.test/auth/google/callback")

    def stub_token(expected_nonce, **overrides):
        now = datetime.now(timezone.utc)
        claims = {
            "iss": "https://accounts.google.com",
            "aud": "google-test-client",
            "iat": now,
            "exp": now + timedelta(minutes=5),
            "nonce": expected_nonce,
            "sub": "google-subject",
            "email": "google@example.com",
            "email_verified": True,
            "given_name": "Анна",
        } | overrides
        token = jwt.encode(claims, private_key, algorithm="RS256", headers={"kid": "test-key"})
        post = Mock(return_value=Mock(status_code=200, json=Mock(return_value={"id_token": token})))
        monkeypatch.setattr(google_oidc, "requests", Mock(post=post, RequestException=requests.RequestException))
        return post

    return stub_token


def _google_flow(client, google_provider, headers=None, *, register=False, **claims):
    path = "/auth/google/link/start" if headers else "/auth/google/start"
    response = client.post(path, headers=headers, json=None if headers else {"create_account": register})
    assert response.status_code == 200, response.text
    start = response.json()
    params = parse_qs(urlsplit(start["authorization_url"]).query)
    assert params["state"] == [start["state"]]
    assert params["code_challenge_method"] == ["S256"]
    assert params["redirect_uri"] == ["https://example.test/auth/google/callback"]
    post = google_provider(params["nonce"][0], **claims)
    payload = {
        "code": "google-code",
        "state": start["state"],
        "code_verifier": start["code_verifier"],
        "timezone": "UTC",
        "create_account": register,
    }
    return payload, post


def _bearer(user):
    token, _ = create_access_token(user.id)
    return {"Authorization": f"Bearer {token}"}


def test_google_registers_once_and_identifies_the_user_by_sub_after_email_change(client, db, google_provider):
    path = "/auth/google/callback"
    sign_in, _ = _google_flow(client, google_provider)
    assert client.post(path, json=sign_in).status_code == 409
    assert db.query(User).count() == 0

    first, post = _google_flow(client, google_provider, register=True)
    registration = client.post(path, json=first)
    assert registration.status_code == 200, registration.text
    assert registration.json()["is_new_user"] is True
    user_id = registration.json()["user"]["id"]
    assert post.call_args.kwargs["data"]["code_verifier"] == first["code_verifier"]
    assert post.call_args.kwargs["data"]["redirect_uri"] == "https://example.test/auth/google/callback"

    second, _ = _google_flow(client, google_provider, email="changed@example.com")
    repeat = client.post(path, json=second)
    assert repeat.status_code == 200, repeat.text
    assert repeat.json()["is_new_user"] is False
    assert repeat.json()["user"]["id"] == user_id
    assert db.query(User).count() == 1
    assert db.query(UserAuthIdentity).filter_by(provider="google", provider_user_id="google-subject").one().user_id == user_id


def test_google_email_collision_requires_explicit_link_and_preserves_yandex_diary(client, db, google_provider, yandex_profile):
    user = User(email="Google@example.com", telegram_id=67890, timezone="UTC")
    db.add_all([
        user,
        UserAuthIdentity(user=user, provider="yandex", provider_user_id=yandex_profile["id"]),
        Meal(user=user, meal_datetime=datetime(2026, 1, 2, 12), meal_type="lunch"),
    ])
    db.commit()
    user_id = user.id

    anonymous, _ = _google_flow(client, google_provider, register=True)
    assert client.post("/auth/google/callback", json=anonymous).status_code == 409
    assert db.query(User).count() == 1
    assert db.query(UserAuthIdentity).filter_by(provider="google").count() == 0
    assert db.query(RefreshToken).count() == 0
    assert client.post("/auth/google/link/start").status_code == 401
    assert client.post("/auth/google/link", json=anonymous).status_code == 401

    yandex = _login_with_yandex(client, "before-google-link")
    headers = {"Authorization": f"Bearer {yandex['access_token']}"}
    link, _ = _google_flow(client, google_provider, headers=headers)
    assert client.post("/auth/google/link", json=link, headers=headers).status_code == 204
    assert db.query(RefreshToken).count() == 1

    existing, _ = _google_flow(client, google_provider)
    login = client.post("/auth/google/callback", json=existing)
    assert login.status_code == 200, login.text
    assert login.json()["user"]["id"] == user_id
    google_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
    diary = client.get("/users/me/meals/day", params={"date": "2026-01-02"}, headers=google_headers)
    assert diary.status_code == 200
    assert len(diary.json()["items"]) == 1
    assert _login_with_yandex(client, "after-google-link")["user"]["id"] == user_id

    yandex_profile["id"] = "unlinked-yandex-account"
    yandex_profile["default_email"] = "google@example.com"
    response = client.post(
        "/auth/yandex/callback",
        json={"code": "different-yandex", "state": "test-state", "redirect_uri": YANDEX_REDIRECT_URI},
    )
    assert response.status_code == 409
    assert db.query(User).count() == 1


def test_google_link_rejects_another_session_and_cannot_move_a_subject(client, db, google_provider):
    owner = User(email="owner@example.com")
    other = User(email="other@example.com")
    db.add_all([owner, other, UserAuthIdentity(user=owner, provider="google", provider_user_id="google-subject")])
    db.commit()

    payload, post = _google_flow(client, google_provider, headers=_bearer(owner))
    assert client.post("/auth/google/callback", json=payload).status_code == 400
    assert client.post("/auth/google/link", json=payload, headers=_bearer(other)).status_code == 400
    post.assert_not_called()
    assert client.post("/auth/google/link", json=payload, headers=_bearer(owner)).status_code == 204

    other_payload, _ = _google_flow(client, google_provider, headers=_bearer(other))
    assert client.post("/auth/google/link", json=other_payload, headers=_bearer(other)).status_code == 409
    assert db.query(UserAuthIdentity).filter_by(provider="google").one().user_id == owner.id


@pytest.mark.parametrize("overrides", [
    {"aud": "different-client"},
    {"iss": "https://example.test"},
    {"exp": 0},
    {"nonce": "different-nonce"},
    {"sub": ""},
])
def test_google_rejects_invalid_id_token_claims(client, db, google_provider, overrides):
    payload, _ = _google_flow(client, google_provider, **overrides)
    assert client.post("/auth/google/callback", json=payload).status_code == 401
    assert db.query(User).count() == 0
    assert db.query(RefreshToken).count() == 0


def test_google_blocks_invalid_state_before_code_exchange(client, google_provider):
    payload, post = _google_flow(client, google_provider)
    assert client.post("/auth/google/callback", json={**payload, "state": "bad-state"}).status_code == 400
    assert client.post("/auth/google/callback", json={**payload, "code_verifier": "a" * 64}).status_code == 400
    assert client.post("/auth/google/callback", json={**payload, "create_account": True}).status_code == 400
    post.assert_not_called()


def test_google_rejects_an_invalid_signature(client, db, google_provider):
    payload, post = _google_flow(client, google_provider, register=True)
    token = post.return_value.json.return_value["id_token"]
    header, claims, signature = token.split(".")
    post.return_value.json.return_value["id_token"] = ".".join([
        header, claims, ("A" if signature[0] != "A" else "B") + signature[1:],
    ])

    assert client.post("/auth/google/callback", json=payload).status_code == 401
    assert db.query(RefreshToken).count() == 0


def test_google_registration_requires_verified_email(client, db, google_provider):
    payload, _ = _google_flow(client, google_provider, register=True, email_verified=False)

    assert client.post("/auth/google/callback", json=payload).status_code == 400
    assert db.query(User).count() == 0
