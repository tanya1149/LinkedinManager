import os
from dotenv import load_dotenv

load_dotenv()

# Every key the project will eventually need, tagged with the phase that first uses it.
CONFIG_KEYS = {
    "LINKEDIN_CLIENT_ID":     "phase1",
    "LINKEDIN_CLIENT_SECRET": "phase1",
    "LINKEDIN_ACCESS_TOKEN":  "phase1",
    "LINKEDIN_REFRESH_TOKEN": "phase1",
    "LINKEDIN_PERSON_URN":    "phase1",
    "LLM_API_KEY":            "phase3",
    "GOOGLE_SHEETS_ID":       "phase6",
    "GOOGLE_SA_JSON":         "phase6",
    "TELEGRAM_BOT_TOKEN":     "phase6",
    "TELEGRAM_CHAT_ID":       "phase6",
    "GH_PAT":                 "deploy",
    "GH_REPO":                "deploy",
    "GDRIVE_FOLDER_ID":       "deploy",
}

_secrets_blob = None

def get(key, default=None):
    """Read a setting from the environment / .env. On GitHub Actions, every repo secret is
    also available through SECRETS_JSON, so a new secret works without editing the workflow."""
    v = os.getenv(key)
    if v:
        return v
    global _secrets_blob
    if _secrets_blob is None:
        import json
        try:
            _secrets_blob = json.loads(os.getenv("SECRETS_JSON") or "{}")
        except ValueError:
            _secrets_blob = {}
    return _secrets_blob.get(key) or default

def status():
    """Return {key: (phase, is_set)} for every expected config key."""
    return {k: (phase, bool(os.getenv(k))) for k, phase in CONFIG_KEYS.items()}