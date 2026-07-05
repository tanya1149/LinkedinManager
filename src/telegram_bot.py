import sys, os, time, requests
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config
from src import state
from src.decide import revise_angle
from src.gh_trigger import trigger
from src import blobstore

API = lambda m: f"https://api.telegram.org/bot{config.get('TELEGRAM_BOT_TOKEN')}/{m}"
CHAT = lambda: config.get("TELEGRAM_CHAT_ID")
CURRENT_FILE = "data/state/bot_current.txt"
OFFSET_FILE = "data/state/tg_offset.txt"
STUCK_SECONDS = 900  # 15 min without advancing => warn (cloud job likely failed)

APPROVE = {"ok", "okay", "approve", "approved", "yes", "y", "go", "publish", "post", "👍", "✅"}
REJECT  = {"no", "n", "reject", "skip", "kill", "drop", "❌"}

# ---- telegram I/O ----
def tg_send(text):
    requests.post(API("sendMessage"), json={"chat_id": CHAT(), "text": text}, timeout=30)

def tg_photo(path):
    if not path or not os.path.exists(path):
        return
    with open(path, "rb") as f:
        requests.post(API("sendPhoto"), data={"chat_id": CHAT()},
                      files={"photo": f}, timeout=60)

def tg_updates(offset):
    r = requests.get(API("getUpdates"),
                     params={"offset": offset, "timeout": 30}, timeout=40)
    return r.json().get("result", [])

# ---- small persistence helpers (bot-runtime pointers, local to the VM) ----
def _read(p, default=""):
    return open(p).read().strip() if os.path.exists(p) else default

def _write(p, v):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    open(p, "w").write(str(v))

def load_current():
    return _read(CURRENT_FILE) or None

def save_current(iid):
    _write(CURRENT_FILE, iid or "")

def clear_current():
    save_current("")

# ---- pure reply classifier (unit-tested offline) ----
def interpret_reply(text):
    t = text.strip().lower()
    if t in APPROVE:
        return "approve"
    if t in REJECT:
        return "reject"
    return "revise"          # anything else = subjective feedback

# ---- gate messages ----
def send_gate1(item):
    a = item["angle"]
    tg_send(
        f"📋 GATE 1 — Topic & Angle  (#{item['id']})\n\n"
        f"Headline: {a.get('headline')}\n"
        f"Domain: {a.get('domain')}  |  Format: {a.get('format')}\n"
        f"Hook: {a.get('hook_type')}\n"
        f"Why now: {a.get('why_now')}\n"
        f"Data hook: {a.get('data_hook')}\n\n"
        f"Reply: 'ok' to build it, 'no' to skip, or type changes to revise.")

def send_gate2(item):
    from src import sheets
    deck = item["deck"] or {}
    ids = item.get("visual_ids") or []
    local = item.get("visual_paths") or []
    has_visual = bool(ids or local)
    header = f"📝 GATE 2 — Final Post  (#{item['id']})  [{deck.get('format')}]"
    tg_send(f"{header}\n\nCAPTION:\n{deck.get('caption','')}"
            + ("\n\n(visual below)" if has_visual else ""))
    if ids:                                   # portable path: fetch from Drive
        for i, fid in enumerate(ids):
            tmp = f"data/output/_gate2_{item['id']}_{i}.png"
            try:
                blobstore.blob_download(fid, tmp)
                tg_photo(tmp)
            except Exception as ex:
                tg_send(f"(couldn't fetch visual {i}: {ex})")
    else:                                     # local fallback (dev on your Mac)
        for p in local:
            tg_photo(p)
    tg_send("Reply: 'ok' to publish, 'no' to discard, or type changes to revise.")

# ---- apply a classified reply; returns 'advance' | 'resend' ----
# trigger_fn / reviser injectable so the offline logic test can pass fakes.
def handle_reply(item, action, text, live=False,
                 reviser=revise_angle, trigger_fn=trigger):
    iid, stage = item["id"], item["stage"]
    
    if stage in ("proposed", "proposed_notified"):                                   # GATE 1
        if action == "approve":
            state.set_stage(iid, "topic_approved")
            trigger_fn("job2", item_id=iid)                   
            tg_send("  Approved — building the draft in the cloud, back in ~2 min.")
            return "advance"
        if action == "reject":
            state.set_stage(iid, "rejected")
            
            # If it was a backlog item, release it back to 'open'
            if item["angle"].get("source_type") == "backlog":
                from src import sheets
                sheets.update_backlog_status(item["angle"]["why_now"], new_status="open")
            
            # Automatically fire Job 1 to get a replacement idea
            trigger_fn("job1")
            
            tg_send("Skipped. 🔄 Triggering the cloud to fetch a new proposal...")
            return "advance"
            
        item["feedback_log"].append({"t": time.time(), "text": text})
        log = [f["text"] for f in item["feedback_log"]]     
        new_angle = reviser(item["angle"], log)             
        state.set_stage(iid, "proposed", angle=new_angle, feedback_log=item["feedback_log"])
        return "resend"
        
    if stage in ("drafted", "drafted_notified"):                                    # GATE 2
        if action == "approve":
            state.set_stage(iid, "approved")
            trigger_fn("job3", item_id=iid, live=live)        
            tg_send("  Approved — publishing now.")
            return "advance"
        if action == "reject":
            state.set_stage(iid, "rejected")
            tg_send("Discarded.")
            return "advance"
            
        item["feedback_log"].append({"t": time.time(), "text": text})
        state.set_stage(iid, "topic_approved", feedback_log=item["feedback_log"])
        
        trigger_fn("job2", item_id=iid)
        tg_send("  Revising the draft in the cloud, back shortly.")
        return "advance"                                      
        
    return "advance"


def main(live=False):
    offset = int(_read(OFFSET_FILE, "0") or 0)
    tg_send("  Conductor online." + ("  (LIVE posting)" if live else "  (dry-run)"))
    warned = set()
    
    while True:
        # 1. Surface ANY new items waiting to be sent and lock them in "notified" state
        item = pending_item()
        if item:
            save_current(item["id"])
            if item["stage"] == "proposed":
                send_gate1(item)
                state.set_stage(item["id"], "proposed_notified")
            elif item["stage"] == "drafted":
                send_gate2(item)
                state.set_stage(item["id"], "drafted_notified")

        # 2. Process Telegram replies
        for u in tg_updates(offset):
            offset = u["update_id"] + 1
            _write(OFFSET_FILE, offset)
            
            msg = u.get("message") or {}
            if str(msg.get("chat", {}).get("id")) != str(CHAT()):
                continue
                
            text = msg.get("text", "")
            cur_id = load_current()
            cur = state.load(cur_id) if cur_id else None
            
            if not cur or not text:
                continue
                
            result = handle_reply(cur, interpret_reply(text), text, live=live)
            if result == "advance":
                clear_current()
                
        check_stuck(warned)
        time.sleep(2)

def pending_item():
    for it in state.list_by_stage("proposed") + state.list_by_stage("drafted"):
        return it
    return None

def check_stuck(warned):
    """Warn ONCE per item if it sits too long after a trigger. `warned` is a set."""
    for st in ("topic_approved", "approved"):
        for it in state.list_by_stage(st):
            if it["id"] in warned:
                continue
            if time.time() - it.get("updated", 0) > STUCK_SECONDS:
                tg_send(f"⚠️ Item #{it['id']} stuck in {st} for "
                        f"{STUCK_SECONDS//60} min — check GitHub Actions.")
                warned.add(it["id"])

# ---- main loop ----
# def main(live=False):
#     offset = int(_read(OFFSET_FILE, "0") or 0)
#     tg_send("🟢 Conductor online." + ("  (LIVE posting)" if live else "  (dry-run)"))
#     warned = set()          # near the top, before the while
        
#     while True:
#         # surface an item waiting at a gate
#         iid = load_current()
#         item = state.load(iid) if iid else None
#         if not item or item["stage"] not in ("proposed", "drafted"):
#             item = pending_item()
#             if item:
#                 save_current(item["id"])
#                 (send_gate1 if item["stage"] == "proposed" else send_gate2)(item)
#             else:
#                 clear_current()

#         # process your replies
#         for u in tg_updates(offset):
#             offset = u["update_id"] + 1
#             _write(OFFSET_FILE, offset)
#             msg = u.get("message") or {}
#             if str(msg.get("chat", {}).get("id")) != str(CHAT()):
#                 continue
#             text = msg.get("text", "")
#             cur = state.load(load_current()) if load_current() else None
#             if not cur or not text:
#                 continue
#             result = handle_reply(cur, interpret_reply(text), text, live=live)
#             if result == "advance":
#                 clear_current()
#             else:  # resend revised version at the same gate
#                 cur = state.load(cur["id"])
#                 (send_gate1 if cur["stage"] == "proposed" else send_gate2)(cur)

#         check_stuck(warned)
#         time.sleep(2)

if __name__ == "__main__":
    if "--whoami" in sys.argv:
        for u in tg_updates(0):
            c = (u.get("message") or {}).get("chat", {})
            if c:
                print("chat_id:", c.get("id"), "| name:", c.get("first_name"))
        sys.exit()
    main(live="--live" in sys.argv)