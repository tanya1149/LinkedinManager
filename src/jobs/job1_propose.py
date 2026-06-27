import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src.decide import decide
from src import state

def run(top_n=1):
    """Pick angles, persist the best as 'proposed' items awaiting Gate 1."""
    kept, dropped = decide()                       # live: trends + Sheet history + backlog
    if not kept:
        print("No angles survived guards this cycle."); return []
    chosen = kept[:top_n]
    items = [state.create(a) for a in chosen]
    for it in items:
        a = it["angle"]
        print(f"  proposed {it['id']}  [{a.get('source_type','?')}|{a['domain']}] "
              f"{a['headline'][:60]}  format={a.get('format')}")
    print(f"PROPOSED {len(items)} item(s) (awaiting Gate 1)")
    return items

if __name__ == "__main__":
    run(top_n=1)