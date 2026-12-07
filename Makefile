.PHONY: install lint typecheck test check up down migrate api

install:     ## Install dependencies into .venv
	uv sync

lint:        ## Lint and format check
	uv run ruff check .
	uv run ruff format --check .

typecheck:
	uv run mypy

test:
	uv run pytest --cov=claimsintel --cov-report=term-missing

check: lint typecheck test

up:          ## Start Postgres, Neo4j and the API
	docker compose up -d --build

down:
	docker compose down

migrate:
	uv run alembic upgrade head

api:         ## Run the API locally with reload
	uv run uvicorn claimsintel.api.app:app --reload
