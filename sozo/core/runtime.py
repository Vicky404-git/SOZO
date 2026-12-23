# sozo/core/runtime.py

import os
from pathlib import Path
from dotenv import load_dotenv

# =========================================================
# GLOBAL PATHS
# =========================================================

SOZO_DIR = Path.home() / ".sozo"
DB_PATH = SOZO_DIR / "sozo.db"
VAULT_PATH = SOZO_DIR / "vault"
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
ENV_PATH = REPO_ROOT / ".env"

# =========================================================
# ENV
# =========================================================

for candidate_env in (SOZO_DIR / ".env", Path.cwd() / ".env", ENV_PATH):
    if candidate_env.exists():
        load_dotenv(candidate_env, override=False)

# =========================================================
# HELPERS
# =========================================================

def get_groq_api_key():
    return os.getenv("GROQ_API_KEY")


def get_manual_path() -> Path | None:
    candidates = (
        SOZO_DIR / "MANUAL.md",
        Path.cwd() / "docs" / "normal" / "MANUAL.md",
        REPO_ROOT / "docs" / "normal" / "MANUAL.md",
        Path.cwd() / "MANUAL.md",
        REPO_ROOT / "MANUAL.md",
    )
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None
