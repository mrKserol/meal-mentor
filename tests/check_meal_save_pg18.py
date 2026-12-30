"""Run via check_roles_pg18.py against its private PostgreSQL 18 cluster."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import event, text

from app.auth.security import create_access_token
from app.db.models import Meal, MealItem, MealItemNutrition, User
from app.db.nutrition_columns import MEAL_ITEM_NUTRITION_KEYS
from app.db.session import SessionLocal, engine
from app.main import app


def check():
    os.environ["NUTRITION_PROVIDER"] = "v4"
    uid = 901
    with SessionLocal() as db:
        assert db.scalar(text("select current_database()")) == "roles_clean"
        assert db.scalar(text("show server_version")).startswith("18.")
        assert db.scalar(text("select inet_server_addr()")) is None
        db.add(User(id=uid, timezone="UTC"))
        db.commit()

    token, _ = create_access_token(uid)
    client = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    path = "/users/me/meals/save"
    raw = {"рис": {"grams": 150, "state": "cooked", "nutrition_context": "prepared_dish"}}
    entries = client.post("/users/me/meals/recalculate", json={"ingredients": raw}).json()["ingredients"]
    assert len(entries["рис"]["nutrients"]) == 74

    def snapshot():
        with SessionLocal() as db:
            rows = db.query(Meal, MealItem, MealItemNutrition).join(Meal.items).join(MealItem.nutrition)
            return [
                (meal.id, item.id, nut.id, item.nutrition_snapshot, tuple(getattr(nut, k) for k in MEAL_ITEM_NUTRITION_KEYS))
                for meal, item, nut in rows.filter(Meal.user_id == uid).order_by(Meal.id)
            ]

    for index, mode in enumerate(("text", "manual", "conflict"), 1):
        data = dict(source_type="text", ingredients=entries, save_operation_id=str(uuid4()))
        if mode != "manual":
            data.update(prediction="Рис", user_text="Рис 150 г")
        other = dict(data, prediction="Другое блюдо") if mode == "conflict" else data
        inserts = []
        sync = Barrier(2)

        def before_insert(_conn, _cursor, statement, _params, _context, _many):
            # Both SELECTs have missed. Force the losing INSERT down the rollback/replay path.
            if statement.startswith("INSERT INTO web_meal_photo_operations"):
                inserts.append(_conn)
                sync.wait(timeout=10)

        event.listen(engine, "before_cursor_execute", before_insert)
        try:
            with ThreadPoolExecutor(2) as pool:
                results = list(pool.map(lambda body: client.post(path, json=body), [data, other]))
        finally:
            event.remove(engine, "before_cursor_execute", before_insert)
        assert len(set(inserts)) == 2
        statuses = sorted(r.status_code for r in results)
        assert statuses == ([200, 409] if mode == "conflict" else [200, 200]), [r.text for r in results]
        winner = next(i for i, response in enumerate(results) if response.is_success)
        saved = results[winner].json()
        if mode != "conflict":
            assert results[0].json() == results[1].json()
        rows = snapshot()
        assert len(rows) == index and rows[-1][0] == saved["meal_id"]
        assert len(rows[-1][3]["per_100g"]) == 74
        assert client.post(path, json=[data, other][winner]).json() == saved
        assert snapshot() == rows
        with SessionLocal() as db:
            assert db.query(Meal).filter_by(user_id=uid).count() == index
            assert db.query(MealItem).join(Meal).filter(Meal.user_id == uid).count() == index
        print(mode, statuses, "meal/item/nutrition IDs", [r[:3] for r in rows], "74 fields unchanged")


if __name__ == "__main__":
    check()
