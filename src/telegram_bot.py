import sys, os, time, json, requests
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config
from src import state
from src.decide import revise_angle
from src.jobs import job2_draft, job3_publish

API = lambda m: f"https://api.telegram.org/bot{config.get('TELEGRAM_BOT_TOKEN')}/{m}"
CHAT = lambda: config.get("TELEGRAM_CHAT_ID")
CURRENT_FILE = "data/state/bot_current.txt"
OFFSET_FILE = "data/state/tg_offset.txt"

APPROVE = {"ok", "okay", "approve", "approved", "yes", "y", "go", "publish", "post", "👍", "✅"}
REJECT  = {"no", "n", "reject", "skip", "kill", "drop", "❌"}

# ---- telegram I/O ----
def tg_send(text):
    requests.post(API("sendMessage"), json={"chat_id": CHAT(), "text": text}, timeout=30)

def tg_photo(path):
    if not path or not os.path.exists(path): return
    with open(path, "rb") as f:
        requests.post(API("sendPhoto"), data={"chat_id": CHAT()},
                      files={"photo": f}, timeout=60)

def tg_updates(offset):
    r = requests.get(API("getUpdates"),
                     params={"offset": offset, "timeout": 30}, timeout=40)
    return r.json().get("result", [])

# ---- small persistence helpers (crash-safe pointers) ----
def _read(p, default=""):
    return open(p).read().strip() if os.path.exists(p) else default

def _write(p, v):
    os.makedirs(os.path.dirname(p), exist_ok=True); open(p, "w").write(str(v))

def load_current(): return _read(CURRENT_FILE) or None
def save_current(iid): _write(CURRENT_FILE, iid or "")
def clear_current(): save_current("")

# ---- pure reply classifier (unit-tested offline) ----
def interpret_reply(text):
    t = text.strip().lower()
    if t in APPROVE: return "approve"
    if t in REJECT:  return "reject"
    return "revise"          # anything else = subjective feedback

# ---- gate messages ----
def send_gate1(item):
    a = item["angle"]
    tg_send(
        f"📋 GATE 1 — Topic & Angle  (#{item['id']})\n\n"
        f"Headline: {a['headline']}\n"
        f"Domain: {a.get('domain')}  |  Format: {a.get('format')}\n"
        f"Hook: {a.get('hook_type')}\n"
        f"Why now: {a.get('why_now')}\n"
        f"Data hook: {a.get('data_hook')}\n\n"
        f"Reply: 'ok' to build it, 'no' to skip, or type changes to revise.")

def send_gate2(item):
    deck = item["deck"]
    if item.get("visual_paths"):
        tg_send(f"📝 GATE 2 — Final Post  (#{item['id']})  [{deck['format']}]\n\n"
                f"CAPTION:\n{deck['caption']}")
        for p in item.get("visual_paths") or []:
            tg_photo(p)
    else:
        tg_send(f"📝 GATE 2 — Final Post  (#{item['id']})  [text]\n\n{deck['caption']}")
    tg_send("Reply: 'ok' to publish, 'no' to discard, or type changes to revise.")

# ---- apply a classified reply; returns 'advance' | 'resend' ----
def handle_reply(item, action, text, live=False,
                 reviser=revise_angle, drafter=job2_draft.run, publisher=job3_publish.run):
    iid, stage = item["id"], item["stage"]
    if stage == "proposed":                                  # GATE 1
        if action == "approve":
            state.set_stage(iid, "topic_approved")
            drafter(iid)                                     # build draft -> 'drafted'
            return "advance"
        if action == "reject":
            state.set_stage(iid, "rejected"); tg_send("Skipped. 👍"); return "advance"
        state.add_feedback(iid, text)                        # revise
        new_angle = reviser(item["angle"], text)
        state.save({**state.load(iid), "angle": new_angle})
        return "resend"
    if stage == "drafted":                                   # GATE 2
        if action == "approve":
            state.set_stage(iid, "approved")
            publisher(iid, dry_run=not live)
            return "advance"
        if action == "reject":
            state.set_stage(iid, "rejected"); tg_send("Discarded. 👍"); return "advance"
        state.add_feedback(iid, text)                        # revise -> re-draft
        state.set_stage(iid, "topic_approved")
        drafter(iid)
        return "resend"
    return "advance"

def pending_item():
    for it in state.list_by_stage("proposed") + state.list_by_stage("drafted"):
        return it
    return None

# ---- main loop ----
def main(live=False):
    offset = int(_read(OFFSET_FILE, "0") or 0)
    tg_send("🟢 Conductor online." + ("  (LIVE posting)" if live else "  (dry-run)"))
    while True:
        iid = load_current()
        item = state.load(iid) if iid else None
        if not item or item["stage"] not in ("proposed", "drafted"):
            item = pending_item()
            if item:
                save_current(item["id"])
                (send_gate1 if item["stage"] == "proposed" else send_gate2)(item)
            else:
                clear_current()
        
        try:
            updates = tg_updates(offset)
        except Exception as e:
            print(f"Telegram connection error: {e}")
            time.sleep(5)
            continue

        for u in updates:
            offset = u["update_id"] + 1
            _write(OFFSET_FILE, offset)
            msg = u.get("message") or {}
            if str(msg.get("chat", {}).get("id")) != str(CHAT()):
                continue
            text = msg.get("text", "")
            cur = state.load(load_current()) if load_current() else None
            if not cur or not text:
                continue
            result = handle_reply(cur, interpret_reply(text), text, live=live)
            if result == "advance":
                clear_current()
            else:  # resend revised version
                cur = state.load(cur["id"])
                (send_gate1 if cur["stage"] == "proposed" else send_gate2)(cur)
        time.sleep(1)

if __name__ == "__main__":
    if "--whoami" in sys.argv:
        try:
            for u in tg_updates(0):
                c = (u.get("message") or {}).get("chat", {})
                if c: print("chat_id:", c.get("id"), "| name:", c.get("first_name"))
        except Exception as e:
            print(f"Error fetching updates: {e}")
        sys.exit()
    main(live="--live" in sys.argv)