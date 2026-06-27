import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.decide import decide
from src import sheets

backlog = sheets.get_backlog(open_only=True)
kept, dropped = decide()   # live: real trends + real Sheet history + backlog
print(f"\nGenerated {len(kept)} angles ({len(dropped)} dropped by guards):\n")
for a in kept:
    tag = a.get("source_type", "?")
    print(f"  [{tag:>7}|{a['domain']:>14}] {a['headline'][:64]}")
    print(f"           why_now: {a['why_now'][:70]}")

assert kept, "FAIL: every angle dropped — check guards/prompt"
assert all(a["why_now"].strip() for a in kept), "FAIL: angle missing why_now"
if backlog:
    has_backlog = any(a.get("source_type") == "backlog" for a in kept)
    print("\n  backlog idea used:", "YES" if has_backlog else "no (none fit this week's trends — OK)")
print("\nPHASE (decide-live) PASS")