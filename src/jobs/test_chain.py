import sys, os, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src.jobs import job1_propose, job2_draft, job3_publish
from src import state

shutil.rmtree("data/state", ignore_errors=True)

# Job 1: propose
items = job1_propose.run(top_n=1)
assert items, "FAIL: nothing proposed"
iid = items[0]["id"]
assert state.load(iid)["stage"] == "proposed"

# --- simulate Gate 1: you approve the topic (with a tweak) ---
state.add_feedback(iid, "tie it harder to the India angle")
state.set_stage(iid, "topic_approved")

# Job 2: draft (must consume that feedback)
job2_draft.run(iid)
d = state.load(iid)
assert d["stage"] == "drafted", "FAIL: not drafted"
assert d["deck"] and d["deck"]["caption"], "FAIL: no draft caption"

# --- simulate Gate 2: you approve the post ---
state.set_stage(iid, "approved")

# Job 3: publish (DRY — no real post)
urn = job3_publish.run(iid, dry_run=True)
assert state.load(iid)["stage"] == "published", "FAIL: not published"
assert urn, "FAIL: no urn"

print("\nchain: proposed -> topic_approved -> drafted -> approved -> published OK")
print("PHASE (jobs) PASS")