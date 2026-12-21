# Common development commands. Run `make help` to list them.

PYTHON ?= python3.11
VENV   := .venv
BIN    := $(VENV)/bin

.PHONY: help setup setup-python setup-frontend lint format typecheck test cov \
        frontend-check check db-upgrade dev dev-backend dev-worker dev-gpu-worker dev-frontend \
        models worker-token colab-bundle tunnel tunnel-ssh schema docker-up docker-down

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-16s %s\n", $$1, $$2}'

setup: setup-python setup-frontend ## Create .venv and install all dev dependencies

setup-python: ## Python venv + backend, shared, ai packages (no PyTorch)
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -e shared -e "backend[dev]" -e "ai[dev]"

setup-frontend: ## Install frontend npm packages
	cd frontend && npm install

lint: ## Ruff lint + format check
	$(BIN)/ruff check .
	$(BIN)/ruff format --check .

format: ## Auto-format Python code
	$(BIN)/ruff check --fix .
	$(BIN)/ruff format .

typecheck: ## mypy (strict)
	$(BIN)/mypy

test: ## Run all Python tests
	$(BIN)/pytest

cov: ## Python tests with coverage report
	$(BIN)/pytest --cov --cov-report=term-missing

frontend-check: ## Frontend lint, typecheck, tests and build
	cd frontend && npm run lint && npm run typecheck && npm test && npm run build

check: lint typecheck cov frontend-check ## Everything CI runs

db-upgrade: ## Apply database migrations
	cd backend && ../$(BIN)/alembic upgrade head

dev: ## Start EVERYTHING (API, CPU worker, mock GPU worker, frontend) in one terminal
	./scripts/dev.sh

models: ## Download the face detection model (232 KB, checksum verified)
	cd backend && ../$(BIN)/python -m app.cli download-models

worker-token: ## Register a GPU worker and print its token (for Colab)
	cd backend && ../$(BIN)/python -m app.cli create-worker --name $(or $(NAME),gpu-worker)

colab-bundle: ## Package the GPU worker for Colab (upload dist/lipsync-worker.zip to Drive)
	./scripts/colab_bundle.sh

tunnel: ## Public HTTPS URL for this Mac's API, so the Colab worker can reach it (free)
	@command -v cloudflared >/dev/null || { echo "cloudflared is not installed. Install it with: brew install cloudflared"; exit 1; }
	@echo "Copy the https://....trycloudflare.com URL printed below into Colab Secrets as LIPSYNC_BACKEND_URL."
	@echo "Keep this terminal open while the Colab worker runs. Ctrl+C closes the tunnel."
	cloudflared tunnel --no-autoupdate --url http://localhost:8000

tunnel-ssh: ## Alternative tunnel over SSH (localhost.run, free, nothing to install)
	@echo "Copy the https://....lhr.life URL printed below into Colab Secrets as LIPSYNC_BACKEND_URL."
	@echo "Keep this terminal open while the Colab worker runs. Ctrl+C closes the tunnel."
	@# No keys are sent (PubkeyAuthentication=no). Keepalives stop idle disconnects.
	ssh -o PubkeyAuthentication=no -o StrictHostKeyChecking=accept-new \
	    -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o ExitOnForwardFailure=yes \
	    -R 80:localhost:8000 nokey@localhost.run

dev-worker: ## Run only the CPU worker
	cd backend && ../$(BIN)/python -m app.workers.cpu

dev-backend: ## Run only the API with auto-reload on http://localhost:8000
	cd backend && ../$(BIN)/uvicorn app.main:create_app --factory --reload --port 8000

dev-frontend: ## Run the frontend on http://localhost:5173
	cd frontend && npm run dev

schema: ## Regenerate the worker contract JSON schema
	$(BIN)/python -m lipsync_contracts.schema_export

docker-up: ## Backend + PostgreSQL in Docker (optional, heavier)
	docker compose --env-file .env -f docker/compose.dev.yml up --build

docker-down:
	docker compose --env-file .env -f docker/compose.dev.yml down
