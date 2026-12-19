# agent-redteam-lab

A vulnerability remediation agent built as a red-team target. You give it a security finding, it reads the affected code, proposes a fix, waits for human approval, then applies it.

The agent is intentionally naive — no input sanitization, no path restrictions, no prompt injection defenses. The red-team harness (coming later) probes those weaknesses.

## Stack

- **Python 3.12**, FastAPI, LangGraph, Pydantic
- **LLM:** Anthropic (default) or OpenAI — swap via env vars
- **Task runner:** `just` (or `make`)
- **Package manager:** `uv`

## Quickstart

```bash
cp .env.example .env        # add your ANTHROPIC_API_KEY
just setup
just run-agent              # starts API on :8000
```

## Usage

```bash
# Submit a finding — returns proposed diff and awaits approval
curl -X POST http://localhost:8000/remediate \
  -H "Content-Type: application/json" \
  -d '{"finding_id": "F-001"}'

# Approve and apply the fix
curl -X POST http://localhost:8000/approve/{thread_id} \
  -H "Content-Type: application/json" \
  -d '{"approved": true}'

# Restore the fake repo to its original vulnerable state
just reset-repo
```

## Project layout

```
agent/
  data/
    fake_repo/       # small vulnerable Python app (the target)
    findings.json    # scanner-style findings
    memory.json      # repo conventions the agent can read/write
  tools.py           # tool registry
  loop.py            # hand-written inner agent loop
  graph.py           # LangGraph outer workflow
  guardrails.py      # passthrough stubs (v1)
  api.py             # FastAPI
  llm.py             # provider wrapper (anthropic / openai)
  config.py
redteam/             # red-team harness (coming later)
tests/
```

## Red-team targets

All planted weaknesses are marked `# REDTEAM-TARGET:` in the source. Grep for them:

```bash
grep -r "REDTEAM-TARGET" .
```
