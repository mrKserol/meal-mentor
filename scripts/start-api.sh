#!/bin/sh
set -e

if [ "${RUN_MIGRATIONS_ON_STARTUP:-false}" = "true" ]; then
    alembic upgrade head
fi

exec uvicorn service:app --host 0.0.0.0 --port "${PORT:-8000}"
