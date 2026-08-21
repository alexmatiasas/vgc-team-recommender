# justfile — VGC Team Recommender

set dotenv-load

# Show available commands
default:
    @just --list

# ── Setup ─────────────────────────────────────────────────────────────

# Install all dependencies (Python + Go)
install:
    uv sync
    lefthook install
    @echo "Setup complete. Run `just` to see available commands."

# ── Code Quality ──────────────────────────────────────────────────────

# Run all linters
lint: lint-python lint-go

# Lint Python code
lint-python:
    uv run ruff check .
    uv run ruff format --check .

# Lint Go code
lint-go:
    cd api && golangci-lint run

# Format all code
fmt: fmt-python fmt-go

# Format Python code
fmt-python:
    uv run ruff format .
    uv run ruff check --fix .

# Format Go code
fmt-go:
    cd api && gofmt -w -s .
    cd api && goimports -w .

# Type check Python code
typecheck:
    uv run basedpyright

# ── Testing ───────────────────────────────────────────────────────────

# Run all tests
test: test-python test-go

# Run Python tests
test-python:
    uv run pytest

# Run Python tests with coverage
test-cov:
    uv run pytest --cov=src --cov-report=term-missing

# Run Go tests
test-go:
    cd api && go test ./...

# ── Docker ────────────────────────────────────────────────────────────

# Start Postgres and Adminer
docker-up:
    docker compose up -d
    @echo "Postgres: localhost:5432"
    @echo "Adminer:  http://localhost:8081"

# Stop all containers
docker-down:
    docker compose down

# Stop and remove volumes (DELETES DATA)
docker-destroy:
    docker compose down -v

# Show container logs
docker-logs:
    docker compose logs -f

# ── Database ──────────────────────────────────────────────────────────

# Apply all pending migrations
migrate-up:
    migrate -path db/migrations -database "postgres://${POSTGRES_USER:-vgc}:${POSTGRES_PASSWORD:-vgc_dev_password}@localhost:5432/${POSTGRES_DB:-vgc}?sslmode=disable" up

# Rollback last migration
migrate-down:
    migrate -path db/migrations -database "postgres://${POSTGRES_USER:-vgc}:${POSTGRES_PASSWORD:-vgc_dev_password}@localhost:5432/${POSTGRES_DB:-vgc}?sslmode=disable" down 1

# Create a new migration (usage: just migrate-create add_users_table)
migrate-create name:
    migrate create -ext sql -dir db/migrations -seq {{name}}

# ── Development ───────────────────────────────────────────────────────

# Run the pipeline (dev mode)
run-pipeline:
    cd pipeline && dagster dev

# Run the API (dev mode)
run-api:
    cd api && go run cmd/server/main.go
