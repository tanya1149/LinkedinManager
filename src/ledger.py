import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

LEDGER_PATH = "data/ledger.json"

def load():
    if not os.path.exists(LEDGER_PATH):
        return []
    return json.load(open(LEDGER_PATH))

def save(rows):
    os.makedirs(os.path.dirname(LEDGER_PATH), exist_ok=True)
    json.dump(rows, open(LEDGER_PATH, "w"), indent=2, ensure_ascii=False)

def recent_themes(n=12):
    return [r["theme_signature"] for r in load()[-n:]]

def last_pillar():
    rows = load()
    return rows[-1]["domain"] if rows else None

def add_entry(entry):
    rows = load(); rows.append(entry); save(rows)