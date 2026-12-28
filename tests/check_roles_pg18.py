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
                for _ in range(2):
                    run(sys.executable, "-m", "alembic", "upgrade", "head")
                if name == "roles_legacy":
                    run("psql", "-X", name, "-v", "ON_ERROR_STOP=1", sql=CHECK)
                else:
                    # Import the application only after binding the private socket.
                    os.environ.update(env)
                    sys.path.insert(0, str(Path.cwd()))
                    check_concurrency()
        finally:
            run("pg_ctl", "-D", data, "stop", "-m", "fast")


LEGACY = """
insert into users(id,role,status) values (101,'curator','active'),(102,'admin','active'),(103,'admin','active'),(104,'user','active');
insert into curator_user_assignments(curator_id,user_id,created_by_admin_id) values(101,104,102),(102,104,102);
"""

CHECK = """
DO $$
BEGIN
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


if __name__ == "__main__":
    main()
