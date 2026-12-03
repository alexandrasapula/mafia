.PHONY: up down logs shell migrate test lint

up:
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f web worker

shell:
	docker compose exec web python manage.py shell

migrate:
	docker compose exec web python manage.py migrate

test:
	docker compose exec web pytest

lint:
	ruff check . && ruff format --check .
