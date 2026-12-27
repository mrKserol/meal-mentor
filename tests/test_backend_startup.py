"""Load the production entrypoint with real DB drivers, without a PostgreSQL server."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


REPO_ROOT = Path(__file__).resolve().parents[1]


def _startup_smoke_timeout():
    key = "BACKEND_STARTUP_SMOKE_TIMEOUT_SECONDS"
    value = os.getenv(key, "180")
    try:
        seconds = int(value)
    except ValueError:
        pytest.fail(f"{key} must be an integer from 180 to 300", pytrace=False)
    if not 180 <= seconds <= 300:
        pytest.fail(f"{key} must be between 180 and 300 seconds", pytrace=False)
    return seconds


@pytest.mark.parametrize(
    ("database_url", "dialect", "driver", "provider"),
    [
        ("sqlite:///:memory:", "sqlite", "pysqlite", "legacy"),
        ("sqlite:///:memory:", "sqlite", "pysqlite", "v3"),
        ("sqlite:///:memory:", "sqlite", "pysqlite", "v4"),
        ("postgresql://test:test@127.0.0.1:1/test", "postgresql", "", "legacy"),
        ("postgresql+psycopg://test:test@127.0.0.1:1/test", "postgresql", "psycopg", "legacy"),
        ("postgresql+psycopg2://test:test@127.0.0.1:1/test", "postgresql", "psycopg2", "legacy"),
    ],
    ids=["sqlite", "sqlite-v3", "sqlite-v4", "postgresql-default", "psycopg", "psycopg2"],
)
def test_api_loads_with_database_driver(tmp_path, monkeypatch, database_url, dialect, driver, provider):
    # A fresh interpreter loads the real ASGI entrypoint and DB driver. Build
    # and deployment settings in the parent must not configure this process.
    monkeypatch.setenv("API_PORT", "runtime-only")
    monkeypatch.setenv("NUTRITION_PROVIDER", "runtime-only")
    monkeypatch.setenv("NUTRITION_V3_PATH", str(tmp_path / "runtime-catalog"))
    monkeypatch.setenv("NUTRITION_V4_PATH", str(tmp_path / "runtime-catalog.csv"))
    data_dir = REPO_ROOT / "data"
    env = {
        "PATH": os.defpath,
        "HOME": str(tmp_path),
        "TMPDIR": str(tmp_path),
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONUNBUFFERED": "1",
        "DATABASE_URL": database_url,
        "OPENAI_API_KEY": "startup-test-key",
        "JWT_SECRET_KEY": "startup-test-secret",
        "DATA_DIR": str(data_dir),
        "NUTRITION_PROVIDER": provider,
        "NUTRITION_CSV_PATH": str(data_dir / "nutrition.csv"),
        "FOOD_ALIASES_PATH": str(data_dir / "food_aliases.json"),
        "NUTRITION_V3_PATH": str(data_dir / "nutrition_v3"),
        "NUTRITION_V4_PATH": str(data_dir / "nutrition_v4/nutrition_v4.csv"),
        "NUTRITION_ENABLE_SEMANTIC": "false",
        "RUN_MIGRATIONS_ON_STARTUP": "false",
        "MEAL_PHOTO_UPLOAD_DIR": str(tmp_path / "meal_photos"),
        "ADDITIVE_PHOTO_UPLOAD_DIR": str(tmp_path / "additives"),
    }
    timeout = _startup_smoke_timeout()
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                """
import sys
from time import perf_counter
from unittest.mock import patch

print("Loading service:app", flush=True)
started = perf_counter()
from uvicorn import Config
config = Config("service:app")
# python-dotenv 1.0.1 can discover the checkout's .env even with a clean env.
with patch("dotenv.load_dotenv", return_value=False):
    config.load()
assert config.loaded
assert callable(config.loaded_app)
print(f"ASGI import: {perf_counter() - started:.3f}s", flush=True)

from app.db.session import engine
assert engine.dialect.name == sys.argv[1]
if sys.argv[2]:
    assert engine.dialect.driver == sys.argv[2]

if engine.dialect.name == "sqlite":
    from fastapi.testclient import TestClient
    from service import app

    print(f"Starting SQLite lifespan with {sys.argv[3]}", flush=True)
    started = perf_counter()
    with TestClient(app) as client:
        assert client.get("/openapi.json").status_code == 200
        print(f"Lifespan + OpenAPI: {perf_counter() - started:.3f}s", flush=True)

        print("Checking first nutrition request", flush=True)
        started = perf_counter()
        response = client.post("/meals/recalculate", json={"ingredients": {"water": 100}})
        response.raise_for_status()
        data = response.json()
        assert data["status"] == "success"
        assert data["nutrition"]["calories"] == 0
        if sys.argv[3] == "v3":
            assert data["ingredients"]["water"]["nutrition_match"]["food_id"] == "mm-pilot-1240"
        if sys.argv[3] == "v4":
            match = data["ingredients"]["water"]["nutrition_match"]
            assert match["food_id"] == "mm-pilot-1240"
            assert match["version"].startswith("v4:")
        print(f"First nutrition request: {perf_counter() - started:.3f}s", flush=True)

engine.dispose()
""",
                dialect,
                driver,
                provider,
            ],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        # TimeoutExpired carries bytes even with subprocess text=True.
        stdout = (exc.stdout or b"").decode(errors="replace")
        stderr = (exc.stderr or b"").decode(errors="replace")
        pytest.fail(f"{dialect}/{provider} startup exceeded {timeout}s\n{stdout}{stderr}", pytrace=False)
    assert result.returncode == 0, result.stdout + result.stderr
    print(result.stdout, end="")


@pytest.mark.parametrize(
    ("flag", "migration_exit", "port", "expected", "exit_code"),
    [
        (None, 42, None, ["uvicorn service:app --host 0.0.0.0 --port 8000"], 0),
        ("false", 42, None, ["uvicorn service:app --host 0.0.0.0 --port 8000"], 0),
        ("true", 0, "8100", ["alembic upgrade head", "uvicorn service:app --host 0.0.0.0 --port 8100"], 0),
        ("true", 42, None, ["alembic upgrade head"], 42),
    ],
    ids=["unset", "disabled", "upgrade", "upgrade-failed"],
)
def test_container_start_command(tmp_path, flag, migration_exit, port, expected, exit_code):
    for name, result in (("alembic", migration_exit), ("uvicorn", 0)):
        command = tmp_path / name
        command.write_text(f'#!/bin/sh\nprintf "%s\\n" "{name} $*"\nexit {result}\n')
        command.chmod(0o755)
    env = {"PATH": f"{tmp_path}:{os.defpath}"}
    if flag is not None:
        env["RUN_MIGRATIONS_ON_STARTUP"] = flag
    if port is not None:
        env["PORT"] = port

    result = subprocess.run(
        ["sh", str(REPO_ROOT / "scripts/start-api.sh")],
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == exit_code, result.stderr
    assert result.stdout.splitlines() == expected
