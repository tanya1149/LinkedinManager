"""
The clock. cron-job.org is only the alarm: it calls the Render webhook with ?tick=1
at a few fixed times. Render runs tick(), which decides what is due and starts the right
GitHub Actions job (job1 ideas, job2 draft, job3 publish). cron-job.org jobs (IST):

  "Wake"     Mon-Fri 07:50, 07:53       wakes the free Render app so 08:00 isn't a cold start
                                        (two calls so a slow cold start never counts as
                                        repeated failures on cron-job.org)
  "Morning"  Mon-Fri 08:00, 08:15, 08:30
                                        ideas at 08:00; keeps Render awake for replies;
                                        auto-pick #1 at 08:30
  "post-Mon".."post-Fri"  slot and slot+10 on that weekday only
                                        the first call wakes Render (and usually publishes),
                                        the second is the backup

Any tick after 08:30 also auto-picks, so a missed morning call still ends in a post.
If a time in schedule.DAY_PLAN changes, change that day's cron job too.

Each step changes the item's stage BEFORE starting a job, so extra ticks can't double-post.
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
    pick_from = now.replace(hour=h, minute=m) + datetime.timedelta(minutes=schedule.AUTO_PICK_AFTER_MIN)
    for s in state.list_by_stage("proposed_set"):
        # from 08:30, as long as you've had the list for at least 10 minutes
        if now >= pick_from and time.time() - float(s.get("created") or 0) >= 600 and s.get("candidates"):
            tg_send("⏰ No reply by now, so I picked the strategist's #1:\n" + s["candidates"][0].get("headline", ""))
            _promote_and_draft(s, 0, trigger); done.append("auto-pick")
    for s in state.list_by_stage("await_confirm"):     # picked with changes, never confirmed
        if now >= pick_from and time.time() - float(s.get("updated") or 0) >= 600:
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
