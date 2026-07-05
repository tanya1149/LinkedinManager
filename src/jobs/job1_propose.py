import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src.decide import decide
from src import state
from src import sheets

def run(top_n=1, force_backlog_contains=None):
    backlog = sheets.get_backlog(open_only=True)
    chosen = []

    # 1. Handle explicit manual bypass/force flag
    if force_backlog_contains:
        match = [b for b in backlog if force_backlog_contains.lower() in b.get("idea", "").lower()]
        assert match, f"No open backlog idea containing '{force_backlog_contains}'"
        kept, _ = decide(backlog=[match[0]], trends=[])
        chosen = [a for a in kept if a.get("source_type") == "backlog"][:top_n]
    
    # 2. Strict Priority Pass: Try Backlog First
    elif backlog:
        print(f"Evaluating {len(backlog)} open backlog ideas...")
        kept, _ = decide(backlog=backlog, trends=[], use_sheet=False)
        chosen = [a for a in kept if a.get("source_type") == "backlog"][:top_n]

    # 3. Fallback Pass: If no backlog ideas yielded an angle, use live trends
    if not chosen and not force_backlog_contains:
        print("No backlog ideas available or selected. Falling back to fresh trends...")
        kept, _ = decide(backlog=[], use_sheet=False) # Will auto-fetch trends inside decide()
        chosen = kept[:top_n]

    if not chosen:
        print("No angles survived guards."); return []

    items = []
    for a in chosen:
        it = state.create(a)
        items.append(it)
        
        # If this came from a backlog item, immediately lock it in the sheet
        if a.get("source_type") == "backlog" and a.get("why_now"):
            sheets.update_backlog_status(a["why_now"], new_status="Proposed")
            
        print(f"  proposed {it['id']} [{a.get('source_type','?')}|{a['domain']}] {a['headline'][:60]}")
        
    print(f"PROPOSED {len(items)} item(s) (awaiting Gate 1)")
    return items

if __name__ == "__main__":
    force = None
    for arg in sys.argv[1:]:
        if arg.startswith("--backlog="):
            force = arg.split("=", 1)[1]
    run(force_backlog_contains=force)