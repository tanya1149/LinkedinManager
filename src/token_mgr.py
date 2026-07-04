import sys, os, time, requests
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
from src.linkedin_auth import set_env

TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"

def refresh_access_token():
    """Mint a fresh access token from the stored refresh token."""
    rt = config.get("LINKEDIN_REFRESH_TOKEN")
    assert rt, "No refresh token available — re-auth or use the reminder fallback."
    r = requests.post(TOKEN_URL, data={
        "grant_type": "refresh_token", "refresh_token": rt,
        "client_id": config.get("LINKEDIN_CLIENT_ID"),
        "client_secret": config.get("LINKEDIN_CLIENT_SECRET"),
    })
    r.raise_for_status()
    tok = r.json()
    set_env("LINKEDIN_ACCESS_TOKEN", tok["access_token"])
    os.environ["LINKEDIN_ACCESS_TOKEN"] = tok["access_token"]  # update live process too
    if tok.get("refresh_token"):                                # rotation, if returned
        set_env("LINKEDIN_REFRESH_TOKEN", tok["refresh_token"])
    return tok["access_token"], tok.get("expires_in")

def ensure_valid_token():
    """Cheap liveness check; refresh if the current token is rejected."""
    from src.linkedin_client import get_person_urn
    try:
        get_person_urn()                 # 200 = token still good
        return "valid"
    except Exception:
        refresh_access_token()           # 401 etc -> renew
        get_person_urn()                 # must pass now
        return "refreshed"

if __name__ == "__main__":
    print("Testing refresh flow...")
    new_token, exp = refresh_access_token()
    print(f"refreshed access_token (len {len(new_token)}), expires_in ~{exp//86400} days")
    status = ensure_valid_token()
    print("ensure_valid_token ->", status)
    print("PHASE (token-refresh) PASS")