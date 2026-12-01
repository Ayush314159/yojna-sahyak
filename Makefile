.PHONY: up down lint test eval-smoke

up:
	docker compose up -d --build

down:
	docker compose down

lint:
	uv run ruff check .
	uv run mypy agent pipelines evals
	cd gateway && npm run lint && npm run typecheck

test:
	uv run pytest
	cd gateway && npm test

eval-smoke:
	@echo "Phase 0 placeholder: eval-smoke will run 20 synthetic personas in Phase 3."
