.PHONY: check lint types hooks-test test db fmt up down schema output benchmark evaluate key-left bundle

# The same checks as CI, plus the tests of the assistant's guard hook.
check: lint types hooks-test test

lint:
	uv run ruff check .
	uv run ruff format --check .
	@! grep -rnE "pytest\.mark\.(skip|xfail)|pytest\.skip\(" tests || (echo "A skipped test is a silent green. Remove the skip." && exit 1)

types:
	uv run mypy

hooks-test:
	uv run python -m unittest discover -s .claude/hooks -q

# The tests run on a real PostgreSQL 16, in a database of their own.
test: db
	uv run pytest

db:
	docker compose up -d --wait db

fmt:
	uv run ruff format .
	uv run ruff check --fix .

up:
	docker compose up --build

down:
	docker compose down

# The CREATE TABLE statements, exported from the migrations.
schema:
	uv run alembic upgrade head --sql > schema.sql

output:
	uv run python -m scripts.output

benchmark:
	uv run python -m scripts.benchmark

evaluate:
	uv run python -m scripts.evaluate

# What is left on the key. One request, and no model call.
key-left:
	uv run python -m scripts.key_left

# Scans the whole history for secrets, then creates the git bundle.
bundle:
	gitleaks git . --no-banner --redact
	git bundle create $(NAME).bundle --all
	git bundle verify $(NAME).bundle
