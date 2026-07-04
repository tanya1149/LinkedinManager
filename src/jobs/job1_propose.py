import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src.decide import decide
from src import state

def run(top_n=1, force_backlog_contains=None):
    """Pick angles. If force_backlog_contains is set, build around the matching
    backlog idea instead of trend-picking."""
    from src import sheets
    if force_backlog_contains:
        backlog = sheets.get_backlog(open_only=True)
        match = [b for b in backlog
                 if force_backlog_contains.lower() in b.get("idea", "").lower()]
        assert match, f"No open backlog idea containing '{force_backlog_contains}'"
        idea = match[0]
        # decide() accepts an explicit backlog list — pass only the forced one
        from src.decide import decide
        kept, dropped = decide(backlog=[idea])
        # keep only angles the LLM tagged as backlog-derived, if any
        chosen = [a for a in kept if a.get("source_type") == "backlog"] or kept
        chosen = chosen[:top_n]
    else:
        kept, dropped = decide()
        chosen = kept[:top_n]

    if not chosen:
        print("No angles survived guards."); return []
    items = [state.create(a) for a in chosen]
    for it in items:
        a = it["angle"]
        print(f"  proposed {it['id']}  [{a.get('source_type','?')}|{a['domain']}] "
              f"{a['headline'][:60]}  format={a.get('format')}")
    print(f"PROPOSED {len(items)} item(s) (awaiting Gate 1)")
    return items

if __name__ == "__main__":
    force = None
    for arg in sys.argv[1:]:
        if arg.startswith("--backlog="):
            force = arg.split("=", 1)[1]
    run(force_backlog_contains=force)