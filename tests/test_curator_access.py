"""Owner consent and independent privileges, exercised through the real routes."""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.auth.service import _issue_token_pair
from app.db.models import Additive, Base, Meal, CuratorUserAssignment, User, UserFeatureOverride
from app.db.session import get_db
from app.main import app


@pytest.fixture()
def api():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)
    with session() as db:
        people = [
            User(
                role="admin" if i in (1, 2) else "user",
                first_name=f"Person{i}",
                status="active",
                timezone="UTC",
            )
            for i in range(1, 6)
        ]
        db.add_all(people)
        db.commit()
        tokens = {u.id: _issue_token_pair(db, u) for u in people}

    def override():
        with session() as db:
            yield db

    app.dependency_overrides[get_db] = override
    client = TestClient(app)

    def call(i, path, body=None, method=None):
        return client.request(
            method or ("POST" if body is not None else "GET"),
            path,
            json=body,
            headers={"Authorization": f"Bearer {tokens[i].access_token}"},
        )

    try:
        yield call, session, tokens
    finally:
        app.dependency_overrides.pop(get_db)
        client.close()
        engine.dispose()


BASE = "/users/me/curators"
GETS = ["profile", "diary", "meals/day?date=2026-12-28", "measurements", "nutrition-target"]


def grant(call, i, enabled=True):
    assert call(1, f"/admin/users/{i}", {"curator_enabled": enabled}, "PATCH").is_success
    return call(i, "/users/me").json()["curator_code"]


def preview(call, owner, code):
    response = call(owner, BASE + "/lookup", {"code": "  " + code.lower()[:4] + " " + code.lower()[4:]})
    assert response.is_success and set(response.json()) == {"name", "confirmation"}
    return {"confirmation": response.json()["confirmation"], "consent": True}


def test_rights_and_owner_consent(api):
    call, session, _ = api
    assert call(1, "/curator/users").status_code == 403
    assert call(4, "/curator/users").status_code == 403
    assert call(1, "/admin/curator-assignments", {"curator_id": 2, "user_id": 4}).status_code in (404, 405)
    for i in (2, 3):
        code = grant(call, i)
        assert call(i, "/admin/users").status_code == (200 if i == 2 else 403)
        assert call(i, BASE + "/lookup", {"code": code}).status_code == 403
        body = preview(call, 4, code)
        assert call(5, BASE, body).status_code == 403
        assert call(4, BASE, dict(body, consent=False)).status_code == 422
        assert call(i, "/curator/users").json() == []
        for path in GETS:
            assert call(i, f"/curator/users/4/{path}").status_code == 403
        link = call(4, BASE, body).json()
        assert call(4, BASE, body).json() == link
        assert call(5, BASE + f"/{link['id']}", method="DELETE").status_code == 404
        assert [x["id"] for x in call(i, "/curator/users").json()] == [4]
        for path in GETS:
            assert call(i, f"/curator/users/4/{path}").status_code == 200
            assert call(i, f"/curator/users/5/{path}").status_code == 403
    assert len(call(4, BASE).json()) == 2
    assert call(1, "/admin/users?role=admin&curator_enabled=true").json()[0]["id"] == 2
    assert call(1, "/admin/users/3", {"role": "admin"}, "PATCH").is_success
    assert call(3, "/curator/users/4/profile").is_success
    grant(call, 3, False)
    assert call(3, "/curator/users/4/profile").status_code == 403
    assert call(4, BASE + "/lookup", {"code": code}).json()["detail"] == "Статус куратора не подтверждён"
    assert grant(call, 3) == code
    assert call(3, "/curator/users/4/profile").is_success
    assert call(4, BASE + f"/{link['id']}", method="DELETE").is_success
    grant(call, 3, False)
    grant(call, 3)
    assert call(4, BASE, body).status_code == 403
    assert call(3, "/curator/users").json() == []
    for path in GETS:
        assert call(3, f"/curator/users/4/{path}").status_code == 403
    assert call(4, BASE, preview(call, 4, code)).is_success
    with session() as db:
        assert db.query(CuratorUserAssignment).count() == 2


def test_admin_guards_and_blocked_refresh(api):
    call, _, tokens = api
    assert call(1, "/admin/users/1/block", {}).status_code == 403
    for data in ({"status": "blocked"}, {"curator_enabled": True}):
        assert call(1, "/admin/users/1", data, "PATCH").status_code == 403
    assert not call(1, "/admin/users/1", method="DELETE").is_success
    code = grant(call, 3)
    assert call(1, "/admin/users/3/block", {}).is_success
    assert call(4, BASE + "/lookup", {"code": code}).json()["detail"] == "Статус куратора не подтверждён"
    assert call(3, "/auth/refresh", {"refresh_token": tokens[3].refresh_token}).status_code == 403
    assert call(1, "/admin/users/2", {"role": "user"}, "PATCH").is_success
    assert not call(1, "/admin/users/1", {"role": "user"}, "PATCH").is_success
    call(4, "/users/me/profile", {"role": "admin", "curator_enabled": True}, "PATCH")
    assert call(4, "/admin/users").status_code == call(4, "/curator/users").status_code == 403


def test_attempt_limit(api):
    call, _, _ = api
    for _ in range(10):
        assert call(4, BASE + "/lookup", {"code": "UNKNOWN"}).json()["detail"] == "Куратор не найден"
    assert call(4, BASE + "/lookup", {"code": "UNKNOWN"}).status_code == 429


@pytest.mark.parametrize("kind", ["meal_photos", "additives"])
@pytest.mark.parametrize("folder,suffix", [("original", ""), ("thumbs", "_thumb")])
def test_private_media(api, tmp_path, monkeypatch, kind, folder, suffix):
    call, session, tokens = api
    monkeypatch.setenv(
        "MEAL_PHOTO_UPLOAD_DIR" if kind == "meal_photos" else "ADDITIVE_PHOTO_UPLOAD_DIR", str(tmp_path)
    )
    path = f"4/{folder}/{'a'*32}{suffix}.jpg"
    file = tmp_path / path
    file.parent.mkdir(parents=True)
    file.write_bytes(b"synthetic-photo")
    url = f"/media/{kind}/{path}"
    if kind == "meal_photos":
        model, resource, attrs = Meal, "meals", {"meal_datetime": datetime.utcnow()}
        field = "meal_photo_large" if folder == "original" else "meal_photo_thumb"
    else:
        model, resource, attrs = Additive, "additives", {"additive_name": "Test"}
        field = "photo_large" if folder == "original" else "photo_thumb"
    with session() as db:
        db.add(model(id=1, user_id=4, **attrs, **{field: url}))
        # A foreign row referencing this same path cannot authorize a deleted photo.
        db.add(model(id=2, user_id=5, **attrs, **{field: url}))
        db.commit()
    assert TestClient(app).get(url).status_code == 401
    assert call(4, url).content == b"synthetic-photo"
    assert "no-store" in call(4, url).headers["cache-control"]
    assert call(1, url).status_code == call(5, url).status_code == 403
    code = grant(call, 3)
    link = call(4, BASE, preview(call, 4, code)).json()
    assert call(3, url).is_success
    with session() as db:
        db.query(UserFeatureOverride).filter_by(user_id=3, feature_key="curator_enabled").one().expires_at = (
            datetime.utcnow() - timedelta(seconds=1)
        )
        db.commit()
    assert call(3, url).status_code == call(3, "/curator/users").status_code == 403
    grant(call, 3)
    assert call(3, url).is_success
    call(4, BASE + f"/{link['id']}", method="DELETE")
    assert call(3, url).status_code == 403
    # The same link is independent of another curator's consent.
    second = grant(call, 2)
    assert call(4, BASE, preview(call, 4, second)).is_success
    assert call(2, url).is_success
    assert call(4, BASE, preview(call, 4, code)).is_success
    assert call(3, url).is_success
    viewers = (3, 4, 2)
    assert call(4, f"/users/me/{resource}/1", method="DELETE").status_code == 204
    for viewer in viewers:
        assert call(viewer, url).status_code == 404
    assert file.read_bytes() == b"synthetic-photo"
    with session() as db:
        if model is Meal:
            db.add(model(id=1, user_id=4, **attrs, **{field: url}))
        else:
            db.get(model, 1).deleted_at = None
        db.commit()
    assert all(call(viewer, url).is_success for viewer in viewers)

    replacement = url.replace("a" * 32, "b" * 32)
    file.with_name(file.name.replace("a" * 32, "b" * 32)).write_bytes(b"replacement")
    with session() as db:
        setattr(db.get(model, 1), field, replacement)
        db.commit()
    for viewer in viewers:
        assert call(viewer, url).status_code == 404
        assert call(viewer, replacement).content == b"replacement"
    with session() as db:
        setattr(db.get(model, 1), field, url)
        db.commit()
    assert call(4, url.replace(folder + "/", folder + "/%2e%2e%2f")).status_code == 404
    file.unlink()
    file.symlink_to(__file__)
    assert call(4, url).status_code == 404
    call(4, "/auth/logout", {"refresh_token": tokens[4].refresh_token})
    assert call(4, url).status_code == 401


def test_unbound_legacy_session_needs_refresh_for_private_routes(api):
    from app.auth.security import create_access_token

    legacy, _ = create_access_token(1)
    for path in ["/media/additives/1/original/" + "a" * 32 + ".jpg", BASE, "/curator/users", "/admin/users"]:
        assert TestClient(app).get(path, headers={"Authorization": f"Bearer {legacy}"}).status_code == 401


def test_private_list_and_reserved_grant(api):
    call, _, _ = api
    code = grant(call, 3)
    assert (
        call(
            1,
            "/admin/users/1/feature-overrides/curator_enabled",
            {"feature_key": "curator_enabled", "value_type": "boolean", "value_bool": True},
            "PUT",
        ).status_code
        == 403
    )
    for owner in (4, 5):
        assert call(owner, BASE, preview(call, owner, code)).is_success
    assert {r["id"] for r in call(3, "/curator/users").json()} == {4, 5}
    assert set(call(3, "/curator/users").json()[0]) == {"id", "first_name"}
    assert call(1, "/admin/users/4/block", {}).is_success
    assert call(3, "/curator/users/4/profile").status_code == 403
    assert [r["id"] for r in call(3, "/curator/users").json()] == [5]


def test_logout_with_replaced_refresh_revokes_descendants_only(api, tmp_path, monkeypatch):
    from app.auth.service import refresh_tokens

    call, session, tokens = api
    monkeypatch.setenv("MEAL_PHOTO_UPLOAD_DIR", str(tmp_path))
    path = f"4/original/{'c'*32}.jpg"
    file = tmp_path / path
    file.parent.mkdir(parents=True)
    file.write_bytes(b"photo")
    url = f"/media/meal_photos/{path}"
    first = tokens[4]
    with session() as db:
        db.add(Meal(user_id=4, meal_datetime=datetime.utcnow(), meal_photo_large=url))
        db.commit()
        other = _issue_token_pair(db, db.get(User, 4))
        middle = refresh_tokens(db, refresh_token=first.refresh_token)
        latest = refresh_tokens(db, refresh_token=middle.refresh_token)
    tokens[4] = latest
    assert call(4, url).is_success
    assert call(4, "/auth/logout", {"refresh_token": first.refresh_token}).is_success
    for pair in (first, middle, latest):
        tokens[4] = pair
        assert call(4, url).status_code == call(4, "/users/me").status_code == 401
        assert call(4, "/auth/refresh", {"refresh_token": pair.refresh_token}).status_code == 401
    tokens[4] = other
    assert call(4, url).is_success
    assert call(4, "/auth/refresh", {"refresh_token": other.refresh_token}).is_success
