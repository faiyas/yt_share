#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
PORT="${PORT:-$(.venv/bin/python -c "import os; from dotenv import load_dotenv; load_dotenv(); print(os.getenv('PORT', '8090'))")}"
exec .venv/bin/uvicorn main:app --host 0.0.0.0 --port "$PORT" --workers 1
