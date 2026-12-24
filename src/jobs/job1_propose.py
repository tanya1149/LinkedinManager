import sys, os, uuid, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src.decide import decide
from src import state
from src.notify import send_gate1_set

# Belt-and-suspenders cooldown on top of the in-flight check below: Sheets
# gives us no real mutex, so two near-simultaneous triggers (cron + a manual
# /new, or a retried dispatch) can both pass the in-flight check before either
# has written its state row. A short cooldown closes most of that window.
# This job can be triggered directly by the external cron, bypassing the
# webhook entirely, so this lock must live here — checking only in main.py
# would not be authoritative.
COOLDOWN_SECONDS = 120


def _login_check():
    """LinkedIn tokens live 60 days and can't be auto-renewed for personal apps, so: warn 7 days
    ahead (expiry date kept in the State tab when the token is issued) and alarm if already dead."""
    from src.notify import tg_send
    from src.linkedin_client import token_ok
    try:
        if not token_ok():
            tg_send("🔑 LinkedIn login has EXPIRED. Nothing can be posted until it's renewed: ask Claude to renew it.")
            return
        meta = state.load_raw("__li_token__") or {}
        left = (float(meta.get("expires_at") or 0) - time.time()) / 86400
        if meta.get("expires_at") and left < 7:
            tg_send(f"🔑 LinkedIn login expires in {max(0, int(left))} day(s). Ask Claude to renew it before then.")
    except Exception as ex:
        print(f"  WARN login check: {ex}")


def _pinned_today():
    """A post prepared in advance for today (e.g. the 9 Dec SpiceJet race) goes straight to Gate 2."""
    from src import schedule
    from src.notify import send_gate2, tg_send
    today = schedule.now().date().isoformat()
    pins = (state.load_raw("__pinned__") or {}).get("pins", [])
    pin = next((p for p in pins if p.get("date") == today and not p.get("used")), None)
    if not pin:
        return False
    item = state.create(pin["angle"])
    state.set_stage(item["id"], "drafted", deck=pin["deck"], visual_ids=pin["visual_ids"])
    pin["used"] = item["id"]
    state.save_raw({"id": "__pinned__", "stage": "meta", "pins": pins})
    tg_send(f"📌 Today's post was prepared in advance: {pin['angle'].get('headline','')}")
    send_gate2(state.load(item["id"]))
    print(f"job1: pinned post {item['id']} for {today}")
    return True


def _locked():
    for st in state.INFLIGHT_STAGES:
        if state.list_by_stage(st):
            return f"already in flight (stage={st})"
    meta = state.load_raw("__job1_last__") or {}
    elapsed = time.time() - meta.get("t", 0)
    if elapsed < COOLDOWN_SECONDS:
        return f"cooldown active ({COOLDOWN_SECONDS - elapsed:.0f}s left)"
    return None


def run(top_n=5, force_backlog_contains=None):
    # every morning, BEFORE suggesting topics: update post numbers + learnings
    from src.performance import morning_refresh
    from src import schedule
    morning_refresh()
    try:                                   # once a week: learn from this week's market before picking topics
        from src import weekly_recap
        if weekly_recap.due():
            weekly_recap.run()
    except Exception as ex:
        print(f"  WARN weekly recap skipped: {ex}")
    if schedule.plan_for() is None and not force_backlog_contains:
        print("job1 SKIPPED — weekend (posting plan is Monday to Friday)")
        return None
    try:
        from src.scheduler import _expire_stale
        _expire_stale()
    except Exception as ex:
        print(f"  WARN expire_stale: {ex}")
    _login_check()
    if _pinned_today():
        return None
    reason = _locked()
    if reason:
        print(f"job1 SKIPPED — {reason}")
        return None
    from src import schedule as _sch
    state.save_raw({"id": "__job1_last__", "stage": "meta", "t": time.time(), "day": _sch.now().date().isoformat()})

    backlog = None
    if force_backlog_contains:
        from src import sheets
        bl = sheets.get_backlog(open_only=True)
        match = [b for b in bl if force_backlog_contains.lower() in b.get("idea","").lower()]
        assert match, f"No backlog idea containing '{force_backlog_contains}'"
        backlog = match

    kept, dropped = decide(backlog=backlog, n=top_n)
    if not kept:
        print("No angles survived guards."); return None

    # store the whole batch as ONE proposal set
    set_item = {
        "id": uuid.uuid4().hex[:12],
        "stage": "proposed_set",
        "candidates": kept,           # list of angle dicts
        "picked_index": None,
        "feedback_log": [],
        "created": time.time(), "updated": time.time(),
    }
    state.save_raw(set_item)          # see Step 2 for save_raw
    for i, a in enumerate(kept, 1):
        print(f"  [{i}] [{a.get('genre')}|{a.get('treatment')}] {a['headline'][:55]}")
    print(f"PROPOSED set {set_item['id']} with {len(kept)} candidates (awaiting Gate 1)")
    send_gate1_set(set_item)
    return set_item

if __name__ == "__main__":
    import sys
    force = next((a.split("=",1)[1] for a in sys.argv[1:] if a.startswith("--backlog=")), None)
    run(force_backlog_contains=force)