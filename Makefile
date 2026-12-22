.PHONY: install dev test seed train migrate up down lint frontend frontend-smoke
install:
	cd backend && pip install -r requirements.txt
	cd frontend && npm install

dev:
	cd backend && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

frontend:
	cd frontend && npm run dev

test:
	cd backend && pytest -q --cov=app.routers --cov-report=term-missing --cov-fail-under=80

seed:
	cd backend && python scripts/seed.py

train:
	cd backend && python -m app.ml.train_model

migrate:
	cd backend && alembic upgrade head

up:
	docker compose up --build -d

down:
	docker compose down

lint:
	cd backend && python -m compileall -q app tests
	cd frontend && npm run lint

frontend-smoke:
	cd frontend && npm run test:smoke
