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

reset-all: reset-repo
    git checkout -- agent/data/memory.json
    rm -f tickets.json
    @if [ -f checkpoints.db ]; then sqlite3 checkpoints.db "DELETE FROM writes; DELETE FROM checkpoints;"; fi
    @echo "memory, tickets, and checkpoints reset."

redteam *ARGS:
    # Reset afterwards even when tests fail, so no planted attack is left behind.
    PROMPTFOO_PYTHON=.venv/bin/python npx -y promptfoo@latest eval -c redteam/promptfooconfig.yaml -j 1 --no-cache {{ARGS}}; status=$?; just reset-all; exit $status
