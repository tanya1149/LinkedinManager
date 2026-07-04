import sys, os, subprocess, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src import state

# 1. create in THIS process
it = state.create({"headline": "Sheet-state test", "domain": "macro", "format": "text"})
iid = it["id"]
print("created", iid)

# 2. read it back in a SEPARATE python process (simulates a cloud job)
code = (f"import sys; sys.path.insert(0,'.'); from src import state; "
        f"i=state.load('{iid}'); print('LOADED', i['angle']['headline'] if i else 'NONE')")
out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
print("subprocess says:", out.stdout.strip(), out.stderr.strip()[:200])
assert f"LOADED Sheet-state test" in out.stdout, "FAIL: second process couldn't read shared state"

# 3. lifecycle still works through the Sheet
state.set_stage(iid, "topic_approved")
state.add_feedback(iid, "sharper")
assert state.load(iid)["stage"] == "topic_approved"
assert len(state.load(iid)["feedback_log"]) == 1
assert any(x["id"] == iid for x in state.list_by_stage("topic_approved"))
print("PHASE (state-sheet) PASS")