.PHONY: setup build run test lint e2e

setup:
	uv sync --locked
	cd frontend && npm ci

build:
	cd frontend && npm run build

run:
	uv run uvicorn sentinel.main:app --host 127.0.0.1 --port 8765 --no-access-log

test:
	uv run pytest --cov=sentinel --cov-report=term-missing --cov-fail-under=80 -q

lint:
	uv run ruff check sentinel tests
	uv run ruff format --check sentinel tests

e2e:
	cd frontend && npm run test:e2e
