"""
The clock. cron-job.org calls the Render webhook every 10 minutes with ?tick=<secret>
(this also keeps the free Render app awake). Each tick moves the day along:

  08:00  start job1 (topic ideas) if it hasn't run today            [weekdays]
  08:30  no reply at Gate 1 -> auto-pick the strategist's #1 and draft it
  slot   draft waiting at Gate 2 with no reply -> auto-approve and publish (+ first comment)
  slot   you approved early -> publish now
  any    expire stale items so they never block the next day

Every step changes the item's stage BEFORE triggering a job, so repeated ticks can't
double-post.
"""
import time, datetime
from src import state, schedule
from src.notify import tg_send


def _today(ts):
    try:
        return datetime.datetime.fromtimestamp(float(ts), schedule.IST).date() == schedule.now().date()
    except (TypeError, ValueError):
        return False


def _expire_stale():
    """Old unanswered items would block job1 forever ('already in flight')."""
    limits = {"proposed": 20, "proposed_notified": 20, "proposed_set": 20, "await_confirm": 20,
              "topic_approved": 20,
              "drafted": 48, "drafted_notified": 48, "scheduled": 48}
    for st, hours in limits.items():
        for it in state.list_by_stage(st):
            if time.time() - float(it.get("updated") or it.get("created") or 0) > hours * 3600:
                state.set_stage(it["id"], "rejected", expired=True)
                print(f"  expired stale {st} item {it['id']}")


def tick(trigger, live=True):
    from src.telegram_bot import _promote_and_draft
    now = schedule.now()
    if now.weekday() >= 5:
        return "weekend"
    _expire_stale()
    done = []
    h, m = map(int, schedule.JOB1_AT.split(":"))

    # 1. 08:00: topic ideas (once a day)
    # job1 writes __job1_last__ itself (and uses it as a 2-min cooldown), so the clock keeps
    # its own marker; either one means "already started today"
    today = now.date().isoformat()
    ran = state.load_raw("__job1_last__") or {}
    mine = state.load_raw("__tick_job1__") or {}
    ran_today = ran.get("day") == today or _today(ran.get("t")) or mine.get("day") == today
    if (now.hour, now.minute) >= (h, m) and not ran_today and now.hour < 14:
        state.save_raw({"id": "__tick_job1__", "stage": "meta", "day": today})
        trigger("job1"); done.append("job1")

    # 2. Gate 1 unanswered for 30 min: auto-pick #1
    for s in state.list_by_stage("proposed_set"):
        if time.time() - float(s.get("created") or 0) >= schedule.AUTO_PICK_AFTER_MIN * 60 and s.get("candidates"):
            tg_send("⏰ No reply by now, so I picked the strategist's #1:\n" + s["candidates"][0].get("headline", ""))
            _promote_and_draft(s, 0, trigger); done.append("auto-pick")
    for s in state.list_by_stage("await_confirm"):     # picked with changes, never confirmed
        if time.time() - float(s.get("updated") or 0) >= schedule.AUTO_PICK_AFTER_MIN * 60:
            _promote_and_draft(s, s.get("picked_index") or 0, trigger); done.append("auto-confirm")

    # 3. publish at today's slot
    slot = schedule.slot()
    if slot and now >= slot:
        for st in ("scheduled", "drafted", "drafted_notified"):
            for it in state.list_by_stage(st):
                auto = st != "scheduled"
                if auto and time.time() - float(it.get("updated") or 0) > 20 * 3600:
                    continue                    # never auto-publish an old, forgotten draft
                state.set_stage(it["id"], "approved", auto_approved=auto)
                trigger("job3", item_id=it["id"], live=live)
                tg_send(("⏰ No reply, so I auto-approved it. " if auto else "🗓 ") +
                        f"Publishing now ({schedule.plan_for()['label']}, {schedule.plan_for()['time']} slot). "
                        "First comment follows in ~90s.")
                done.append(f"publish {it['id']}")
                return ", ".join(done)          # one post per day
    return ", ".join(done) or "nothing to do"
