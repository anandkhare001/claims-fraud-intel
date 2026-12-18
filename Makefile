.PHONY: install lint typecheck test check up down migrate api site site-serve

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

site:        ## Build the GitHub Pages showcase into site/
	uv run python scripts/build_site_data.py --out site/data/site-data.json
	mkdir -p site/samples && cp docs/samples/*.png site/samples/

site-serve: site  ## Preview the showcase at http://localhost:8001
	python -m http.server 8001 -d site
