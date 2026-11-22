import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src import state
from src.decide import revise_angle
from src.gh_trigger import trigger

# New stateless notification module imports
from src.notify import (tg_send, tg_photo, send_gate1, send_gate2, send_gate1_set,
                        send_gate1_confirm, parse_pick)

APPROVE = {"ok", "okay", "approve", "approved", "yes", "y", "go", "publish", "post", " "}
REJECT  = {"no", "n", "reject", "skip", "kill", "drop"}

def interpret_reply(text):
    t = text.strip().lower()
    if t in APPROVE:
        return "approve"
    if t in REJECT:
        return "reject"
    return "revise"

def handle_set_reply(s, text, live=False, trigger_fn=trigger, reviser=revise_angle):
    idx, feedback = parse_pick(text, len(s["candidates"]))
    if idx == "reject":
        # reject all -> re-run job1 for a fresh set
        state.set_stage(s["id"], "rejected")
        tg_send("All rejected. 🔄 Fetching a fresh set...")
        trigger_fn("job1")
        return "advance"
    if idx is None:
        tg_send("Didn't catch that — reply a number 1-%d, optionally with changes, or 'no'."
                % len(s["candidates"]))
        return "resend_none"   # keep waiting, don't re-send the whole set

    angle = s["candidates"][idx]
    if feedback:                                   # pick + revise
        s["feedback_log"].append({"t": __import__("time").time(), "text": feedback})
        angle = reviser(angle, [f["text"] for f in s["feedback_log"]])
        s["candidates"][idx] = angle
        s["picked_index"] = idx
        s["stage"] = "await_confirm"
        state.save_raw(s)
        send_gate1_confirm(s)          # show the revised single angle for confirmation
        return "resend_none"

    # clean pick -> promote to a real item and draft
    return _promote_and_draft(s, idx, trigger_fn)

def _promote_and_draft(s, idx, trigger_fn):
    angle = s["candidates"][idx]
    item = state.create(angle)                     # normal item, stage 'proposed'
    state.set_stage(item["id"], "topic_approved")
    state.set_stage(s["id"], "rejected")           # close the set
    trigger_fn("job2", item_id=item["id"])
    tg_send(f"✅ Picked #{idx+1} — building the draft in the cloud, ~2 min.")
    return "advance"

def handle_confirm_reply(s, text, trigger_fn=trigger, reviser=revise_angle):
    idx = s["picked_index"]
    if interpret_reply(text) == "approve":
        return _promote_and_draft(s, idx, trigger_fn)
    if interpret_reply(text) == "reject":
        state.set_stage(s["id"], "rejected"); tg_send("Dropped. 🔄 Fetching fresh set...")
        trigger_fn("job1"); return "advance"
    # more feedback -> revise again, compounding
    s["feedback_log"].append({"t": __import__("time").time(), "text": text})
    angle = reviser(s["candidates"][idx], [f["text"] for f in s["feedback_log"]])
    s["candidates"][idx] = angle; state.save_raw(s)
    send_gate1_confirm(s)
    return "resend_none"

def handle_reply(item, action, text, live=False,
                 reviser=revise_angle, trigger_fn=trigger):
    iid, stage = item["id"], item["stage"]
    
    if stage in ("proposed", "proposed_notified"):
        if action == "approve":
            state.set_stage(iid, "topic_approved")
            trigger_fn("job2", item_id=iid)                   
            tg_send("👍 Approved — building the draft in the cloud, back in ~2 min.")
            return "advance"
        if action == "reject":
            state.set_stage(iid, "rejected")
            if item["angle"].get("source_type") == "backlog":
                from src import sheets
                sheets.update_backlog_status(item["angle"]["why_now"], new_status="open")
            trigger_fn("job1")
            tg_send("Skipped. 🔄 Triggering the cloud to fetch a new proposal...")
            return "advance"
            
        item["feedback_log"].append({"t": time.time(), "text": text})
        log = [f["text"] for f in item["feedback_log"]]     
        new_angle = reviser(item["angle"], log)             
        state.set_stage(iid, "proposed", angle=new_angle, feedback_log=item["feedback_log"])
        return "resend"
        
    if stage in ("drafted", "drafted_notified"):
        if action == "approve":
            from src import schedule
            import re as _re
            slot = schedule.slot()
            now_wanted = bool(_re.search(r"\b(now|immediately|right away|asap)\b", text or "", _re.I))
            if slot and schedule.now() < slot and not now_wanted:
                state.set_stage(iid, "scheduled", publish_at=slot.timestamp())
                tg_send(f"🗓 Approved. Scheduled for {slot.strftime('%H:%M')} IST "
                        f"({schedule.plan_for()['label']}), the best slot today. Reply 'post now' to publish immediately.")
                return "advance"
            state.set_stage(iid, "approved")
            trigger_fn("job3", item_id=iid, live=live)
            tg_send("🚀 Approved — publishing now.")
            return "advance"
        if action == "reject":
            state.set_stage(iid, "rejected")
            tg_send("Discarded.")
            trigger_fn("job1")
            return "advance"
            
        item["feedback_log"].append({"t": time.time(), "text": text})
        state.set_stage(iid, "topic_approved", feedback_log=item["feedback_log"])
        trigger_fn("job2", item_id=iid)
        tg_send("🔄 Revising the draft in the cloud, back shortly.")
        return "advance"                                      
        
    return "advance"

def pending_item():
    # Returns items waiting at any validation gate phase
    for it in state.list_by_stage("proposed") + state.list_by_stage("proposed_notified") + \
               state.list_by_stage("drafted") + state.list_by_stage("drafted_notified"):
        return it
    return None

def main(live=False):
    """Harmless local polling fallback preserved for offline dev mode."""
    print("Local dev polling loop initialized. (Call set_webhook.py --delete to use)")