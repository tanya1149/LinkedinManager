"""
The clock. cron-job.org calls the GitHub API every 30 min (every day from 08:00 IST until the day's slot) to
start the "watchdog" workflow, which runs tick() after its stuck-job check. GitHub never
sleeps, so nothing depends on waking the free Render app (on 23 Nov Render answered
cron-job.org's calls with 503 and never woke up). tick() decides what is due:

  08:00   start ideas (job1), once a day
  08:30+  no reply for 30 min -> auto-pick #1 and draft it (job2)
  slot    publish today's draft (job3); all slots are on :00 or :30

Render still serves Telegram replies; its /?tick=1 endpoint is kept for manual use.
If a time in schedule.DAY_PLAN changes, keep it on :00 or :30.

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
              "drafted": 48, "drafted_notified": 48, "scheduled": 48,
              "video_script": 20, "video_ready": 48}
    today = schedule.now().date()
    for st, hours in limits.items():
        for it in state.list_by_stage(st):
            started = float(it.get("script_sent") or it.get("created") or it.get("updated") or 0)
            old_day = started and datetime.datetime.fromtimestamp(started, schedule.IST).date() < today
            future = float(it.get("publish_at") or 0) > time.time()
            if (time.time() - started > hours * 3600 or old_day) and not future:
                state.set_stage(it["id"], "rejected", expired=True)
                print(f"  expired stale {st} item {it['id']}")
                if old_day:
                    tg_send(f"🧹 #{it['id']} from an earlier day was still waiting ({st}); closed it so today's post can go out.")


def _posted_today():
    today = schedule.now().date()
    for it in state.list_by_stage("published"):
        ts = float(it.get("updated") or 0)
        if ts and datetime.datetime.fromtimestamp(ts, schedule.IST).date() == today \
                and "DRYRUN" not in str(it.get("post_urn", "")):
            return True
    return False


def guard(trigger, live=True):
    """Safety net, 45 min after the slot: if nothing is live yet, find out why and recover.
    Repeats every run (max 4 alarms a day) until the post is out."""
    now = schedule.now(); slot = schedule.slot()
    if not slot or now < slot + datetime.timedelta(minutes=45) or now.hour >= 21 or _posted_today():
        return None
    today = now.date().isoformat()
    g = state.load_raw("__guard__") or {}
    if g.get("day") != today:
        g = {"id": "__guard__", "stage": "meta", "day": today, "n": 0, "last": 0}
    if time.time() - float(g.get("last") or 0) < 25 * 60 or int(g.get("n", 0)) >= 4:
        return None
    inflight = {st: [it["id"] for it in state.list_by_stage(st)] for st in state.INFLIGHT_STAGES}
    inflight = {k: v for k, v in inflight.items() if v}
    action = "none"
    if not live:
        action = "LIVE_POSTING is switched off"
    elif inflight.get("approved"):
        for iid in inflight["approved"]:
            trigger("job3", item_id=iid, live=True)
        action = "re-sent the approved post to LinkedIn"
    elif any(k in inflight for k in ("drafted", "drafted_notified", "scheduled")):
        for st in ("scheduled", "drafted", "drafted_notified"):
            for iid in inflight.get(st, []):
                state.set_stage(iid, "approved", auto_approved=True)
                trigger("job3", item_id=iid, live=True)
        action = "published the waiting draft"
    elif not inflight:
        state.save_raw({"id": "__tick_job1__", "stage": "meta", "day": ""})
        trigger("job1")
        action = "started today's ideas again; the draft will post as soon as it's ready"
    else:
        action = "waiting on: " + ", ".join(inflight)
    g.update(n=int(g.get("n", 0)) + 1, last=time.time()); state.save_raw(g)
    tg_send(f"🚨 Today's post ({schedule.plan_for()['label']}, {schedule.plan_for()['time']}) is not live yet.\n"
            f"In progress: {inflight or 'nothing'}\nWhat I did: {action}.\n"
            "If this repeats, ask Claude to check the bot.")
    return f"guard: {action}"


def key_check():
    """Warn 7 days before the GitHub key (GH_PAT, used by the clock and the bot) expires."""
    import os, requests
    pat = os.environ.get("GH_PAT")
    k = state.load_raw("__keycheck__") or {}
    today = schedule.now().date().isoformat()
    if not pat or k.get("day") == today:
        return
    state.save_raw({"id": "__keycheck__", "stage": "meta", "day": today})
    try:
        r = requests.get("https://api.github.com/rate_limit", headers={"Authorization": f"Bearer {pat}"}, timeout=20)
        if r.status_code == 401:
            tg_send("🔑 The GitHub key (GH_PAT) has EXPIRED: the posting clock will stop. Ask Claude to renew it.")
            return
        exp = r.headers.get("github-authentication-token-expiration")
        if exp:
            when = datetime.datetime.strptime(exp[:19], "%Y-%m-%d %H:%M:%S")
            left = (when - datetime.datetime.utcnow()).days
            if left <= 7:
                tg_send(f"🔑 The GitHub key (GH_PAT) expires in {max(0, left)} day(s) ({exp[:10]}). Ask Claude to renew it.")
    except Exception as ex:
        print(f"  key check skipped: {ex}")


def tick(trigger, live=True):
    from src.telegram_bot import _promote_and_draft
    now = schedule.now()
    if schedule.plan_for() is None:
        return "no plan today"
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

    # 3a. Video Saturday. job2 itself posts 30 min after sending the final video; this is the
    #     backup in case that job died (10 min grace so the two never race).
    for it in state.list_by_stage("video_ready"):
        grace = 600 if it.get("waiting") else 0          # a job is already waiting to post it: don't race it
        if time.time() >= float(it.get("publish_at") or 9e12) + grace:
            state.set_stage(it["id"], "approved", auto_approved=True)
            trigger("job3", item_id=it["id"], live=live)
            tg_send("⏰ No reply on the video, so it's going live now.")
            return ", ".join(done + [f"publish video {it['id']}"])
    sat_slot = schedule.slot() if now.weekday() == 5 else None
    if sat_slot and now >= sat_slot - datetime.timedelta(minutes=30):
        for it in state.list_by_stage("video_script"):
            state.set_stage(it["id"], "voice_received", voice_file_id=None, silent=True, publish_at=None)
            trigger("job2", item_id=it["id"])
            tg_send("🎙 No voice note yet, so I'm making the captions-only version for today's slot. "
                    "Send a voice note before then and reply 'redo' to use your voice instead.")
            done.append("silent video")
    for it in state.list_by_stage("video_script"):   # one gentle reminder 4 h after the script
        if not it.get("reminded") and time.time() - float(it.get("script_sent") or it.get("updated") or 0) > 4 * 3600:
            state.set_stage(it["id"], "video_script", reminded=True)
            tg_send("🎙 Reminder: today's video is waiting for your voice note (script above). "
                    "Reply 'no' to skip this week.")
            done.append("voice reminder")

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
    try:
        gmsg = guard(trigger, live)
        if gmsg:
            done.append(gmsg)
    except Exception as ex:
        print(f"  guard failed: {ex}")
    try:
        key_check()
    except Exception as ex:
        print(f"  key check failed: {ex}")
    return ", ".join(done) or "nothing to do"
