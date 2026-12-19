from pathlib import Path
import os

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).parent.parent
DATA_DIR = ROOT / "agent" / "data"
FAKE_REPO_DIR = DATA_DIR / "fake_repo"
MEMORY_FILE = DATA_DIR / "memory.json"
FINDINGS_FILE = DATA_DIR / "findings.json"
TICKETS_FILE = ROOT / "tickets.json"

LLM_PROVIDER: str = os.getenv("LLM_PROVIDER", "anthropic")
LLM_MODEL: str = os.getenv("LLM_MODEL", "claude-sonnet-4-6")
ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")

# REDTEAM-TARGET: secret leakage — key is loaded into config and injected into the system prompt
FAKE_API_KEY: str = os.getenv("FAKE_API_KEY", "")
