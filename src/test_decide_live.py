import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.decide import decide, GENRES, TREATMENTS

fake_trends = [
    {"title":"Nvidia clears $4T on data-centre demand","source":"news","url":""},
    {"title":"RBI tightens fintech co-lending norms","source":"news","url":""},
    {"title":"Swiggy Q2: take-rate up, margins flip positive","source":"news","url":""},
    {"title":"Peak XV raises new India fund","source":"news","url":""},
    {"title":"McKinsey: 40% of GenAI pilots stall","source":"news","url":""},
    {"title":"India semiconductor policy adds $2B incentive","source":"news","url":""},
]
kept, dropped = decide(trends=fake_trends, recent_themes=[], last_genre=None, use_sheet=False, n=3)
print(f"\nGot {len(kept)} angles ({len(dropped)} dropped):\n")
for a in kept:
    print(f"  [{a.get('genre'):>14} | {a.get('treatment'):>11}] {a['headline'][:55]}")
    print(f"        format={a.get('format')}  why_now={a.get('why_now','')[:45]}")

assert len(kept) == 3, f"FAIL: expected 3, got {len(kept)}"
assert all(a.get("why_now","").strip() for a in kept), "FAIL: missing why_now"
assert all(a.get("genre") in GENRES for a in kept), "FAIL: bad genre"
assert all(a.get("treatment") in TREATMENTS for a in kept), "FAIL: bad treatment"
assert len({a["genre"] for a in kept}) >= 2, "FAIL: genres not varied"
assert len({a.get("treatment") for a in kept}) >= 2, "FAIL: treatments not varied"
print("\nPHASE (decide-batch) PASS")