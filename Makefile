.PHONY: up down test migrate lint

up:
	docker compose -f infra/compose/docker-compose.yml up --build

down:
	docker compose -f infra/compose/docker-compose.yml down

test:
	python -m pytest -q

migrate:
	python -m alembic -c backend/services/identity/alembic.ini upgrade head
	python -m alembic -c backend/app/modules/audit/alembic.ini upgrade head
	python -m alembic -c backend/services/customer/alembic.ini upgrade head
	python -m alembic -c backend/services/los/alembic.ini upgrade head
	python -m alembic -c backend/app/modules/product_policy/alembic.ini upgrade head
	python -m alembic -c backend/app/modules/masters/alembic.ini upgrade head
	python -m alembic -c backend/app/modules/notification/alembic.ini upgrade head
	python -m alembic -c backend/app/modules/documents/alembic.ini upgrade head
	python -m alembic -c backend/app/modules/insurance/alembic.ini upgrade head
	PYTHONPATH=backend python -m app.modules.masters.seed

lint:
	python -m compileall -q backend/app backend/ayodhya gateway
	python -m pytest -q tests/test_architecture_boundaries.py
