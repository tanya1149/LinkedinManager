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

def get(key, default=None):
    return os.getenv(key, default)

def status():
    """Return {key: (phase, is_set)} for every expected config key."""
    return {k: (phase, bool(os.getenv(k))) for k, phase in CONFIG_KEYS.items()}