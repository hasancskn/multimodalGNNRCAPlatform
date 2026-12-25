#!/bin/sh
set -e

echo "[nexus-rca] Running Alembic database migrations..."
alembic upgrade head

echo "[nexus-rca] Starting Nexus RCA FastAPI server..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 1
