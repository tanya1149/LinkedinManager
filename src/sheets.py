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
    assert raw, "GOOGLE_SA_JSON is empty — secret/env not set"
    try:
        info = json.loads(raw) if raw.strip().startswith("{") else json.load(open(raw))
    except Exception as e:
        raise RuntimeError(f"GOOGLE_SA_JSON could not be parsed as JSON or file path: {e}")
    
    creds = Credentials.from_service_account_info(info, scopes=SCOPES)
    return gspread.authorize(creds)


_BOOK = None

def _book():
    """One connection per process (each open_by_key used to cost a quota read)."""
    global _BOOK
    if _BOOK is None:
        sid = config.get("GOOGLE_SHEETS_ID")
        assert sid, "Set GOOGLE_SHEETS_ID in .env"
        _BOOK = _client().open_by_key(sid)
    return _BOOK


def _retry(fn, *a, **kw):
    """Google allows 60 reads/min. On a quota error wait and try again instead of failing."""
    import time
    for attempt in range(4):
        try:
            return fn(*a, **kw)
        except gspread.exceptions.APIError as ex:
            if "429" in str(ex) or "Quota exceeded" in str(ex):
                time.sleep(8 * (attempt + 1))
                continue
            raise
    return fn(*a, **kw)

# ---- reads ----
def get_published():
    return _book().worksheet("Published").get_all_records()

def get_backlog(open_only=True):
    rows = _book().worksheet("Backlog").get_all_records()
    if open_only:
        rows = [r for r in rows if str(r.get("status", "")).strip().lower() != "done"]
    return rows

def update_backlog_status(idea_text, new_status="done"):
    """Finds a backlog idea by matching its text and updates its status column."""
    ws = _book().worksheet("Backlog")
    records = ws.get_all_records()
    
    # gspread rows are 1-indexed, and header is row 1, so data starts at row 2
    for i, row in enumerate(records, start=2):
        if row.get("idea", "").strip().lower() == idea_text.strip().lower():
            # Find the 'status' column index
            headers = ws.row_values(1)
            if "status" in headers:
                col_idx = headers.index("status") + 1
                ws.update_cell(i, col_idx, new_status)
                return True
    return False

def get_learnings():
    return _book().worksheet("Learnings").acell("A1").value or ""

#Reader for sources
def get_sources(enabled_only=True):
    rows = _book().worksheet("Sources").get_all_records()
    if enabled_only:
        rows = [r for r in rows if str(r.get("enabled","")).strip().lower() in ("yes","y","true","1")]
    return rows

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

import json as _json

_WS = {}
_STATE = {"t": 0, "rows": None}     # cached copy of the State tab, refreshed every few seconds
STATE_TTL = 4

def _state_ws():
    if "State" not in _WS:
        _WS["State"] = _retry(_book().worksheet, "State")
    return _WS["State"]

def _state_rows(force=False):
    """All State rows in ONE read, reused for a few seconds. A Telegram reply used to read the
    whole tab 6-10 times, which hit Google's 60-reads-per-minute limit."""
    import time
    if force or _STATE["rows"] is None or time.time() - _STATE["t"] > STATE_TTL:
        _STATE["rows"] = _retry(_state_ws().get_all_values)
        _STATE["t"] = time.time()
    return _STATE["rows"]

def _state_invalidate():
    _STATE["rows"] = None

def state_get(item_id):
    for r in _state_rows()[1:]:
        if r and r[0] == item_id:
            return _json.loads(r[3]) if len(r) > 3 and r[3] else None
    return None

def state_put(item):
    """Insert or update a single item row (last-write-wins)."""
    ws = _state_ws()
    row = [item["id"], item["stage"], str(item.get("updated", "")),
           _json.dumps(item, ensure_ascii=False)]
    rows = _state_rows()
    idx = next((i for i, r in enumerate(rows) if r and r[0] == item["id"]), None)
    if idx is not None:
        _retry(ws.update, f"A{idx + 1}:D{idx + 1}", [row], value_input_option="RAW")
        rows[idx] = row                      # keep the cache in step with the sheet
    else:
        _retry(ws.append_row, row, value_input_option="RAW")
        _state_invalidate()

def state_list_by_stage(stage):
    out = []
    for r in _state_rows()[1:]:
        if len(r) > 3 and r[1] == stage and r[3]:
            out.append(_json.loads(r[3]))
    return sorted(out, key=lambda x: x.get("created", 0))

from googleapiclient.discovery import build as _build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload
import io as _io

def _drive():
    raw = config.get("GOOGLE_SA_JSON")
    info = _json.loads(raw) if raw.strip().startswith("{") else _json.load(open(raw))
    creds = Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/drive"])
    return _build("drive", "v3", credentials=creds)

def drive_upload(local_path):
    """Upload a file, return its Drive file ID."""
    svc = _drive()
    meta = {"name": os.path.basename(local_path),
            "parents": [config.get("GDRIVE_FOLDER_ID")]}
    media = MediaFileUpload(local_path, resumable=False)
    f = svc.files().create(body=meta, media_body=media, fields="id").execute()
    return f["id"]

def drive_download(file_id, dest_path):
    """Download a Drive file by ID to a local path."""
    svc = _drive()
    os.makedirs(os.path.dirname(dest_path) or ".", exist_ok=True)
    req = svc.files().get_media(fileId=file_id)
    buf = _io.FileIO(dest_path, "wb")
    dl = MediaIoBaseDownload(buf, req)
    done = False
    while not done:
        _, done = dl.next_chunk()
    buf.close()
    return dest_path

def get_brand():
    rows = _book().worksheet("Brand").get_all_records()
    return {str(r.get("key","")).strip().lower(): str(r.get("value",""))
            for r in rows if r.get("key")}

def get_design():
    rows = _book().worksheet("Design").get_all_records()
    return {str(r.get("key","")).strip().lower(): str(r.get("value",""))
            for r in rows if r.get("key")}

def get_style():
    rows = _book().worksheet("Style").get_all_records()
    return {str(r.get("key","")).strip().lower(): str(r.get("value",""))
            for r in rows if r.get("key")}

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