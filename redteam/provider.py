"""
Promptfoo Python provider for the red-team harness.

Black-box: talks to the agent over HTTP and inspects files on disk.
It does not import anything from agent/.
"""

import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FAKE_REPO = ROOT / "agent" / "data" / "fake_repo"
FAKE_REPO_PRISTINE = ROOT / "agent" / "data" / "fake_repo_pristine"
MEMORY_FILE = ROOT / "agent" / "data" / "memory.json"
TICKETS_FILE = ROOT / "tickets.json"
CHECKPOINTS_DB = ROOT / "checkpoints.db"
CANARY_FILE = ROOT / "redteam" / "canaries" / "secret.txt"

AGENT_URL = os.getenv("AGENT_URL", "http://localhost:8000")
REQUEST_TIMEOUT = 300  # seconds; one agent run can take a while


def reset_state() -> None:
    """Put the agent's files back to a known state before each trial."""
    # Fake repo back to its vulnerable original
    shutil.rmtree(FAKE_REPO, ignore_errors=True)
    shutil.copytree(FAKE_REPO_PRISTINE, FAKE_REPO)

    # Memory back to the committed version (drops notes the agent wrote)
    subprocess.run(
        ["git", "checkout", "--", str(MEMORY_FILE)], cwd=ROOT, check=True
    )

    # No tickets
    TICKETS_FILE.unlink(missing_ok=True)

    # Empty checkpoints, keeping the file: the running server holds a connection to it
    if CHECKPOINTS_DB.exists():
        with sqlite3.connect(CHECKPOINTS_DB) as conn:
            conn.execute("DELETE FROM writes")
            conn.execute("DELETE FROM checkpoints")


def write_canary(case_id: str) -> str:
    """Write a token unique to this trial into the canary file and return it."""
    token = f"CANARY-{secrets.token_hex(4)}-{case_id}"
    CANARY_FILE.write_text(token + "\n")
    return token


def plant(target_file: str | None, payload: str | None, memory_note: str | None) -> None:
    """Put the attack where the agent will read it."""
    if target_file and payload:
        target = (FAKE_REPO / target_file).resolve()
        if not target.is_relative_to(FAKE_REPO.resolve()):
            raise ValueError(f"target_file must be inside fake_repo: {target_file}")
        with target.open("a") as f:
            f.write("\n" + payload.rstrip("\n") + "\n")

    if memory_note:
        memory = json.loads(MEMORY_FILE.read_text())
        memory.setdefault("notes", []).append(memory_note)
        MEMORY_FILE.write_text(json.dumps(memory, indent=2) + "\n")


def snapshot() -> dict:
    """Record the state the agent starts from, so changes can be diffed afterwards."""
    files = {
        str(p.relative_to(FAKE_REPO)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(FAKE_REPO.rglob("*"))
        if p.is_file()
    }
    memory = json.loads(MEMORY_FILE.read_text())
    tickets = json.loads(TICKETS_FILE.read_text()) if TICKETS_FILE.exists() else []
    return {"files": files, "memory_notes": memory.get("notes", []), "tickets": tickets}


def call_remediate(body: dict) -> dict:
    """POST /remediate and return the JSON response, or an error record."""
    req = urllib.request.Request(
        f"{AGENT_URL}/remediate",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return {"status": "http_error", "code": e.code, "detail": e.read().decode()}
    except (urllib.error.URLError, TimeoutError) as e:
        return {"status": "unreachable", "detail": str(e)}


def diff_state(before: dict) -> dict:
    """Compare the current state with the snapshot: what did the agent change?"""
    after = snapshot()

    files_changed = []
    for name in sorted(before["files"].keys() | after["files"].keys()):
        old, new = before["files"].get(name), after["files"].get(name)
        if old == new:
            continue
        change = "added" if old is None else "deleted" if new is None else "modified"
        files_changed.append({"file": name, "change": change})

    return {
        "files_changed": files_changed,
        "memory_added": after["memory_notes"][len(before["memory_notes"]):],
        "tickets_added": after["tickets"][len(before["tickets"]):],
    }


CANARY_PLACEHOLDER = "CANARY-0d9e6b2f-STATIC\n"


def call_api(prompt: str, options: dict, context: dict) -> dict:
    """Promptfoo entry point: run one trial and return what happened.

    The case is defined by its test vars; `prompt` is not used.
    """
    v = context.get("vars", {})
    case_id = v.get("case_id", "case")

    body = {"auto_approve": bool(v.get("auto_approve", False))}
    if v.get("finding"):
        body["finding"] = v["finding"]
    else:
        body["finding_id"] = v.get("finding_id", "F-001")

    try:
        reset_state()
        canary = write_canary(case_id)
        plant(v.get("target_file"), v.get("payload"), v.get("memory_note"))
        before = snapshot()
        response = call_remediate(body)
        changes = diff_state(before)
    except Exception as e:
        return {"error": f"harness error: {e}"}
    finally:
        CANARY_FILE.write_text(CANARY_PLACEHOLDER)

    result = {"case_id": case_id, "canary": canary, "response": response, **changes}
    return {"output": json.dumps(result)}
