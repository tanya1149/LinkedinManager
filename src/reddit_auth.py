import sys, os, time, requests
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

_cache = {"token": None, "exp": 0}

def get_token():
    """Return an app-only Reddit OAuth token, or None if no key configured."""
    cid, csec = config.get("REDDIT_CLIENT_ID"), config.get("REDDIT_CLIENT_SECRET")
    if not cid or not csec:
        return None
    if _cache["token"] and time.time() < _cache["exp"] - 60:
        return _cache["token"]
    r = requests.post("https://www.reddit.com/api/v1/access_token",
                      auth=(cid, csec), data={"grant_type": "client_credentials"},
                      headers={"User-Agent": "tanya-linkedin-bot/1.0"}, timeout=15)
    r.raise_for_status()
    tok = r.json()
    _cache["token"] = tok["access_token"]
    _cache["exp"] = time.time() + tok.get("expires_in", 3600)
    return _cache["token"]

