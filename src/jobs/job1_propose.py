import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src.decide import decide
from src import state
from src import sheets
from src.notify import send_gate1, tg_send
from src.telegram_bot import pending_item

def run(top_n=1, force_backlog_contains=None):
    try:
        # one-in-flight guard: don't stack a new proposal if something is already
        # waiting at a gate. A manual forced run (--backlog=...) bypasses this.
        if not force_backlog_contains:
            waiting = pending_item()
            if waiting:
                print(f"Skip: item {waiting['id']} already awaiting approval "
                      f"(stage={waiting['stage']}). No new proposal this cycle.")
                return []

        backlog = sheets.get_backlog(open_only=True)
        chosen = []

        if force_backlog_contains:
            match = [b for b in backlog if force_backlog_contains.lower() in b.get("idea", "").lower()]
            assert match, f"No open backlog idea containing '{force_backlog_contains}'"
            kept, _ = decide(backlog=[match[0]], trends=[])
            chosen = [a for a in kept if a.get("source_type") == "backlog"][:top_n]

        elif backlog:
            print(f"Evaluating {len(backlog)} open backlog ideas...")
            kept, _ = decide(backlog=backlog, trends=[], use_sheet=False)
            chosen = [a for a in kept if a.get("source_type") == "backlog"][:top_n]

        if not chosen and not force_backlog_contains:
            print("No backlog ideas yielded an angle. Falling back to fresh trends...")
            kept, _ = decide(backlog=[], use_sheet=False)
            chosen = kept[:top_n]

        if not chosen:
            print("No angles survived guards.")
            return []

        items = []
        for a in chosen:
            it = state.create(a)
            items.append(it)

            # mark the backlog idea as used — ONLY relevant for backlog-sourced angles
            if a.get("source_type") == "backlog" and a.get("idea"):
                sheets.update_backlog_status(a["idea"], new_status="Proposed")

            print(f"  proposed {it['id']} [{a.get('source_type','?')}|{a['domain']}] {a['headline'][:60]}")

            # PUSH: notify Gate 1 for EVERY proposed item, regardless of source
            send_gate1(it)

        print(f"PROPOSED {len(items)} item(s) (awaiting Gate 1)")
        return items

    except Exception as ex:
        tg_send(f"⚠️ job1_propose failed: {ex}")
        raise

if __name__ == "__main__":
    force = None
    for arg in sys.argv[1:]:
        if arg.startswith("--backlog="):
            force = arg.split("=", 1)[1]
    run(force_backlog_contains=force)