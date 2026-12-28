"""Run from the repo root with PG18 tools in PATH. Uses only a temporary socket-only cluster."""

import os
from pathlib import Path
import subprocess
import sys
import tempfile

import sqlalchemy as sa
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory

ZONES = ("UTC", "Asia/Yekaterinburg", "America/New_York")
SEED = """
INSERT INTO users(id,role,status)
SELECT i, CASE WHEN i=101 THEN 'curator' ELSE 'user' END, 'active' FROM generate_series(101,108) i;
INSERT INTO subscriptions(user_id,plan,status,provider,started_at,ends_at)
SELECT uid,plan,'active','admin', t + start_h * interval '1 hour', t + end_h * interval '1 hour'
FROM (SELECT CURRENT_TIMESTAMP AT TIME ZONE 'UTC' AS t) clock
CROSS JOIN (VALUES
 (101,'basic_month',-48,2), (102,'basic_month',-48,-2), (103,'basic_month',-48,0),
 (104,'basic_month',NULL,2), (105,'basic_month',2,48), (106,'basic_month',-48,NULL),
 (107,'basic_month',-48,2), (107,'pro_month',-48,24), (108,'basic_month',-48,12), (108,'pro_month',-48,24)
) periods(uid,plan,start_h,end_h)
"""
PERIODS = "SELECT user_id,plan,started_at,ends_at FROM subscriptions ORDER BY user_id,plan"
STATUSES = "SELECT user_id,status FROM subscriptions ORDER BY user_id,plan"


def exact_boundary(url):
    # Use the same real transaction clock for seeding and running 031, with no sleep or tolerance.
    revision = ScriptDirectory.from_config(Config("alembic.ini")).get_revision("031_addons")
    engine = sa.create_engine(url, poolclass=sa.pool.NullPool)
    with engine.connect() as conn:
        for zone in ZONES:
            conn.execute(sa.text("SELECT set_config('TimeZone', :zone, true)"), {"zone": zone})
            conn.exec_driver_sql(
                """
                INSERT INTO users(id,role,status) VALUES (201,'user','active');
                WITH clock AS (SELECT CURRENT_TIMESTAMP AT TIME ZONE 'UTC' AS t)
                INSERT INTO subscriptions(user_id,plan,status,provider,started_at,ends_at)
                SELECT 201,'basic_month','active','admin',t - interval '1 day',t FROM clock
                UNION ALL
                SELECT 201,'pro_month','active','admin',t,t + interval '1 day' FROM clock
            """
            )
            with Operations.context(MigrationContext.configure(conn)):
                revision.module.upgrade()
            assert conn.exec_driver_sql(STATUSES).all() == [(201, "expired"), (201, "active")], zone
            conn.rollback()


def check_copy(env, upgrade):
    engine = sa.create_engine(
        env["DATABASE_URL"], connect_args={"options": env["PGOPTIONS"]}, poolclass=sa.pool.NullPool
    )

    def query(sql):
        with engine.begin() as conn:
            result = conn.exec_driver_sql(sql)
            return result.all() if result.returns_rows else None

    zone = env["PGOPTIONS"].split("=")[-1]
    assert query("SHOW TimeZone") == [(zone,)]
    assert (
        query(
            """SELECT data_type,is_nullable FROM information_schema.columns
        WHERE table_schema='public' AND table_name='subscriptions'
        AND column_name IN ('started_at','ends_at')"""
        )
        == [("timestamp without time zone", "YES")] * 2
    )
    periods = query(PERIODS)
    statuses = query(STATUSES)
    errors = []
    for invalid in (2, 0):
        failure = upgrade("head", expect_failure=True)
        expected = f"invalid={invalid}, overlapping_users=2"
        if expected not in failure:
            errors.append((zone, expected, failure.splitlines()[-1]))
        assert query(PERIODS) == periods and query(STATUSES) == statuses
        assert query("SELECT version_num FROM alembic_version") == [("027_web_meal_photo_operations",)]
        # Remove whole synthetic cases, never pick one of the conflicting subscriptions.
        if invalid:
            query("DELETE FROM subscriptions WHERE user_id IN (105,106)")
            periods, statuses = query(PERIODS), query(STATUSES)
    query("DELETE FROM subscriptions WHERE user_id IN (107,108)")
    before = query(PERIODS)
    upgrade("head")
    assert query("SELECT version_num FROM alembic_version") == [
        (ScriptDirectory.from_config(Config("alembic.ini")).get_current_head(),)
    ]
    assert query(PERIODS) == before
    statuses = query(STATUSES)
    print(zone, statuses, flush=True)
    if statuses != [(101, "active"), (102, "expired"), (103, "expired"), (104, "active")]:
        errors.append((zone, statuses))
    indexes = query("SELECT indexname,indexdef FROM pg_indexes WHERE schemaname='public' ORDER BY indexname")
    for name in ("uq_active_base", "uq_active_addon"):
        definition = dict(indexes)[name]
        assert "UNIQUE INDEX" in definition and "WHERE" in definition and "'active'" in definition
    grants = query("SELECT user_id,feature_key,value_bool,expires_at,reason FROM user_feature_overrides")
    assert grants == [(101, "curator_enabled", True, None, "legacy-030")]
    assert query("SELECT count(*) FROM addon_grants") == [(0,)]
    return (before, statuses, indexes, grants), errors


def main():
    if not subprocess.check_output(["initdb", "--version"], text=True).split()[-1].startswith("18."):
        raise RuntimeError("PostgreSQL 18 required")
    with tempfile.TemporaryDirectory(prefix="mm031-", dir="/tmp") as work:
        env = {k: v for k, v in os.environ.items() if not k.startswith("PG")}
        env.update(PGHOST=work, PGPORT="55439", PYTHONPATH=str(Path.cwd()), PYTHON_DOTENV_DISABLED="1")

        def run(*args, **kwargs):
            subprocess.run(args, env=env, check=True, text=True, **kwargs)

        def create(name, zone="UTC"):
            env["PGOPTIONS"] = f"-c TimeZone={zone}"
            env["DATABASE_URL"] = f"postgresql+psycopg://localhost/{name}?host={work}&port=55439"
            run("createdb", name)

        def upgrade(target, expect_failure=False):
            result = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", target], env=env, capture_output=True, text=True
            )
            assert bool(result.returncode) == expect_failure, result.stderr
            return result.stderr

        data, dump = work + "/data", work + "/027.dump"
        run("initdb", "-D", data, "-A", "trust", "-E", "UTF8", "--locale=C")
        run("pg_ctl", "-D", data, "-o", f"-h '' -k {work} -p 55439", "-l", work + "/pg.log", "start")
        try:
            create("seed")
            upgrade("027_web_meal_photo_operations")
            run("psql", "-X", "-v", "ON_ERROR_STOP=1", "seed", input=SEED)
            run("pg_dump", "-Fc", "-f", dump, "seed")
            snapshots, errors = [], []
            for i, zone in enumerate(ZONES):
                name = f"copy{i}"
                create(name, zone)
                run("pg_restore", "-e", "-d", name, dump)
                snapshot, failures = check_copy(env, upgrade)
                snapshots.append(snapshot)
                errors.extend(failures)
            assert not errors, errors
            assert snapshots[0] == snapshots[1] == snapshots[2]
            create("boundary")
            upgrade("030_curator_consent")
            exact_boundary(env["DATABASE_URL"])
            create("clean")
            upgrade("head")
            print("PASS: identical 027 -> head, preflight rollback, exact boundary, base -> head")
        finally:
            run("pg_ctl", "-D", data, "stop", "-m", "fast")


if __name__ == "__main__":
    main()
