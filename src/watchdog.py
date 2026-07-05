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


def run():
    for st in ("topic_approved", "approved"):
        for it in state.list_by_stage(st):
            if it.get("warned"):
                continue
            if time.time() - it.get("updated", 0) > STUCK_SECONDS:
                tg_send(f"⚠️ Item #{it['id']} stuck in {st} for "
                        f"{STUCK_SECONDS // 60}+ min — check GitHub Actions.")
                # keep the same stage, just mark it so we don't warn again
                state.set_stage(it["id"], st, warned=True)


if __name__ == "__main__":
    run()