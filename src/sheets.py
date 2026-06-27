import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gspread
from google.oauth2.service_account import Credentials
import config
from src import ledger

SCOPES = ["https://www.googleapis.com/auth/spreadsheets",
          "https://www.googleapis.com/auth/drive"]

def _client():
    raw = config.get("GOOGLE_SA_JSON")
    assert raw, "Set GOOGLE_SA_JSON in .env (path to sa.json, or the raw JSON)"
    info = json.loads(raw) if raw.strip().startswith("{") else json.load(open(raw))
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    return gspread.authorize(creds)

def _book():
    sid = config.get("GOOGLE_SHEETS_ID")
    assert sid, "Set GOOGLE_SHEETS_ID in .env"
    return _client().open_by_key(sid)

# ---- reads ----
def get_published():
    return _book().worksheet("Published").get_all_records()

def get_backlog(open_only=True):
    rows = _book().worksheet("Backlog").get_all_records()
    if open_only:
        rows = [r for r in rows if str(r.get("status", "")).strip().lower() != "done"]
    return rows

def get_learnings():
    return _book().worksheet("Learnings").acell("A1").value or ""

# ---- writes ----
def append_published(entry):
    ws = _book().worksheet("Published")
    headers = ws.row_values(1)
    ws.append_row([entry.get(h, "") for h in headers], value_input_option="USER_ENTERED")

def update_learnings(text):
    _book().worksheet("Learnings").update_acell("A1", text)

# ---- sync Sheet -> local ledger (so decide.py uses real history unchanged) ----
def sync_to_ledger():
    rows = get_published()
    entries = [{"theme_signature": r.get("theme_signature", ""),
                "domain": r.get("domain", ""),
                "format": r.get("format", ""),
                "engagement_rate": r.get("engagement_rate", "")}
               for r in rows if r.get("theme_signature")]
    ledger.save(entries)
    return len(entries)

if __name__ == "__main__":
    pub, back = get_published(), get_backlog()
    print(f"Published rows: {len(pub)} | Open backlog ideas: {len(back)}")
    if back:
        print("  e.g. idea:", back[0].get("idea", "")[:60])

    # write round-trip on Learnings (no clutter, restores original)
    original = get_learnings()
    update_learnings("__selftest__")
    assert get_learnings() == "__selftest__", "FAIL: write/read mismatch"
    update_learnings(original)
    print("Write round-trip: OK")

    n = sync_to_ledger()
    assert os.path.exists("data/ledger.json"), "FAIL: ledger not written"
    print(f"Synced {n} themes into data/ledger.json")
    print("PHASE (sheets) PASS")