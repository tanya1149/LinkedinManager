import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src import state
from src.decide import revise_angle
from src.gh_trigger import trigger

# New stateless notification module imports
from src.notify import tg_send, tg_photo, send_gate1, send_gate2

APPROVE = {"ok", "okay", "approve", "approved", "yes", "y", "go", "publish", "post", " "}
REJECT  = {"no", "n", "reject", "skip", "kill", "drop"}

def interpret_reply(text):
    t = text.strip().lower()
    if t in APPROVE:
        return "approve"
    if t in REJECT:
        return "reject"
    return "revise"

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