"""
Tanya's standing feedback ("this is how I like my posts"), saved once and applied to
every future post. Stored in the Google Sheet tab "Guidelines" so the Telegram bot
(Render) and the jobs (GitHub Actions) share the same list. You can also edit that tab
by hand: one rule per row; scope = angles | writing | visuals | all; active = yes/no.
"""
import sys, os, time, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TAB = "Guidelines"
HEADER = ["date", "scope", "guideline", "from_message", "active"]
_cache = {"t": 0, "rows": []}


def _ws():
    from src import sheets
    book = sheets._book()
    try:
        return book.worksheet(TAB)
    except Exception:
        ws = book.add_worksheet(title=TAB, rows=200, cols=len(HEADER))
        ws.append_row(HEADER)
        return ws


def load(force=False):
    if not force and time.time() - _cache["t"] < 300:
        return _cache["rows"]
    try:
        rows = [r for r in _ws().get_all_records()
                if str(r.get("active", "yes")).strip().lower() not in ("no", "n", "false", "0")
                and str(r.get("guideline", "")).strip()]
    except Exception as ex:
        print(f"  WARN guidelines unavailable: {ex}")
        rows = _cache["rows"]
    _cache.update(t=time.time(), rows=rows)
    return rows


def add(guideline, scope="all", from_message=""):
    _ws().append_row([datetime.date.today().isoformat(), scope, guideline.strip(),
                      from_message.strip()[:300], "yes"])
    _cache["t"] = 0


def as_text(scope):
    """Bullet list of active rules for one scope (plus 'all'), newest first."""
    rules = [r for r in load() if str(r.get("scope", "all")).strip().lower() in (scope, "all", "")]
    if not rules:
        return ""
    lines = "\n".join(f"- {r['guideline']}" for r in reversed(rules[-25:]))
    return ("TANYA'S STANDING FEEDBACK (she told us this directly; it OVERRIDES any default rule "
            "above when they conflict):\n" + lines)
