.PHONY: setup run-agent reset-repo test lint

setup:
	uv sync --all-extras

run-agent:
	uv run uvicorn agent.api:app --reload --port 8000

reset-repo:
	rm -rf agent/data/fake_repo
	cp -r agent/data/fake_repo_pristine agent/data/fake_repo
	@echo "fake_repo restored to original state."

test:
	uv run pytest tests/ -v

lint:
	uv run ruff check .
	uv run mypy agent/
