"""src/watchdog.py — stateless replacement for telegram_bot.check_stuck().

The polling loop used to run check_stuck() every couple of seconds with an
in-memory `warned` set. With no always-on loop, run this on a schedule
(GitHub Actions cron, see .github/workflows/watchdog.yml). It warns ONCE per
item by persisting a `warned` flag onto the item in the Sheet.

  python -m src.watchdog
"""
import time
from src import state
from src.notify import tg_send

STUCK_SECONDS = 900   # 15 min in topic_approved/approved => the triggered job likely failed


MAX_AUTO_RETRIES = 2


def _live():
    import os
    return (os.environ.get("LIVE_POSTING") or "true").lower() in ("1", "true", "yes", "live")


def run():
    """Self-healing: a job that died (item stuck for 15+ min) is re-triggered automatically,
    up to MAX_AUTO_RETRIES times. Only after that does it ask you to step in."""
    from src.gh_trigger import trigger
    job_for = {"topic_approved": "job2", "approved": "job3", "voice_received": "job2"}
    for st in ("topic_approved", "approved", "voice_received"):
        for it in state.list_by_stage(st):
            if it.get("warned") or time.time() - it.get("updated", 0) <= STUCK_SECONDS:
                continue
            tries = int(it.get("auto_retries", 0))
            if tries < MAX_AUTO_RETRIES:
                try:
                    if job_for[st] == "job3":
                        trigger("job3", item_id=it["id"], live=_live())
                    else:
                        trigger(job_for[st], item_id=it["id"])
                    state.set_stage(it["id"], st, auto_retries=tries + 1)
                    tg_send(f"🔁 #{it['id']} looked stuck in {st}; restarted it automatically "
                            f"(attempt {tries + 1}/{MAX_AUTO_RETRIES}).")
                    continue
                except Exception as ex:
                    print(f"  auto-retry failed: {ex}")
            tg_send(f"⚠️ #{it['id']} is still stuck in {st} after {tries} automatic retries. "
                    f"Send /retry, or /restart for a clean draft.")
            state.set_stage(it["id"], st, warned=True)


def clock():
    """The posting clock runs here too (not only on Render).

    cron-job.org calls GitHub every 30 min to start this workflow, and GitHub never
    sleeps. Render's free tier answered cron-job.org with '503' without waking up
    (23 Nov), so the schedule must not depend on Render. tick() is idempotent:
    extra runs never post twice."""
    import os
    from src.scheduler import tick
    from src.gh_trigger import trigger
    live = (os.environ.get("LIVE_POSTING") or "true").lower() in ("1", "true", "yes", "live")
    print("clock:", tick(trigger, live=live))


if __name__ == "__main__":
    for step in (run, clock):          # one failing never stops the other
        try:
            step()
        except Exception as e:
            print(f"{step.__name__} failed: {e!r}")
            try:
                tg_send(f"🚨 {step.__name__} hit an error: {str(e)[:200]}")
            except Exception:
                pass