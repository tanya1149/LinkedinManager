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
    angle = dict(s["candidates"][idx])
    # keep the next two picks, so a draft the reader panel rejects can switch story (24 Dec)
    angle["_alternates"] = [{k: v for k, v in c.items() if k not in ("research", "_alternates")}
                            for j, c in enumerate(s["candidates"]) if j != idx][:2]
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

    # ---- Video Saturday ----
    if stage == "video_script":
        if action == "reject":
            state.set_stage(iid, "rejected"); tg_send("OK, no video this week.")
            return "advance"
        if action == "approve":
            tg_send("🎙 Waiting for your voice note: record the script above and send it here.")
            return "advance"
        item["feedback_log"].append({"t": time.time(), "text": text})
        state.set_stage(iid, "topic_approved", feedback_log=item["feedback_log"])
        trigger_fn("job2", item_id=iid)
        tg_send("✍️ Rewriting the video script with your note, back in ~3 min.")
        return "advance"
    if stage == "video_ready":
        low = (text or "").strip().lower()
        if "redo" in low or "record again" in low or "re-record" in low:
            from src.video_day import script_html
            from src.notify import tg_html
            state.set_stage(iid, "video_script", voice_file_id=None, publish_at=None)
            tg_html(script_html(item["story"]))
            tg_send("🎙 Send a new voice note whenever you're ready.")
            return "advance"
        if low.startswith("caption:"):
            deck = dict(item.get("deck") or {}, caption=text.split(":", 1)[1].strip())
            state.set_stage(iid, "video_ready", deck=deck)
            tg_send("✏️ Caption updated. Still posts at the same time unless you say 'ok' now.")
            return "advance"
        if action == "approve":
            import re as _re
            pa = float(item.get("publish_at") or 0)
            if pa > time.time() + 60 and not _re.search(r"\b(now|immediately|right away|asap)\b", low):
                tg_send(f"🗓 Approved. It goes out at {time.strftime('%H:%M', time.gmtime(pa + 5.5 * 3600))} IST "
                        "(the best Saturday slot). Reply 'post now' to publish immediately.")
                return "advance"
            state.set_stage(iid, "approved")
            trigger_fn("job3", item_id=iid, live=live)
            tg_send("🚀 Posting the video now.")
            return "advance"
        if action == "reject":
            state.set_stage(iid, "rejected"); tg_send("Discarded the video.")
            return "advance"
        tg_send("Reply 'ok' to post now, 'redo voice' to record again, 'caption: …' to change the caption, or 'no'.")
        return "advance"
    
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
    for it in state.list_by_stage("video_ready") + state.list_by_stage("video_script") + \
               state.list_by_stage("proposed") + state.list_by_stage("proposed_notified") + \
               state.list_by_stage("drafted") + state.list_by_stage("drafted_notified"):
        return it
    return None

def main(live=False):
    """Harmless local polling fallback preserved for offline dev mode."""
    print("Local dev polling loop initialized. (Call set_webhook.py --delete to use)")