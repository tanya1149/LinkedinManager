import sys, os, shutil
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src import state
from src.telegram_bot import interpret_reply, handle_reply

# 1. classifier
assert interpret_reply("ok") == "approve"
assert interpret_reply("YES") == "approve"
assert interpret_reply("no") == "reject"
assert interpret_reply("make it sharper and tie to RBI") == "revise"
print("classifier OK")

triggered = []
fake_trigger = lambda job, item_id="", live=False: triggered.append((job, item_id))
fake_revise  = lambda angle, text: {**angle, "headline": angle["headline"] + " [rev]"}

# 2. GATE 1 revise -> feedback logged, angle changed, stays proposed, resend
it = state.create({"headline": "Base", "domain": "macro", "format": "text", "why_now": "w"})
r = handle_reply(it, "revise", "sharper", reviser=fake_revise, trigger_fn=fake_trigger)
assert r == "resend" and state.load(it["id"])["stage"] == "proposed"
assert state.load(it["id"])["angle"]["headline"].endswith("[rev]")
print("gate1 revise OK")

# 3. GATE 1 approve -> topic_approved + job2 triggered, advance
r = handle_reply(state.load(it["id"]), "approve", "ok", trigger_fn=fake_trigger)
assert r == "advance" and state.load(it["id"])["stage"] == "topic_approved"
assert ("job2", it["id"]) in triggered
print("gate1 approve -> job2 triggered OK")

# 4. simulate cloud job2 finishing: set drafted, then GATE 2 approve -> job3
state.set_stage(it["id"], "drafted", deck={"format": "text", "caption": "x"*900}, visual_paths=[])
r = handle_reply(state.load(it["id"]), "approve", "ok", trigger_fn=fake_trigger)
assert r == "advance" and state.load(it["id"])["stage"] == "approved"
assert ("job3", it["id"]) in triggered
print("gate2 approve -> job3 triggered OK")

# 5. reject
it2 = state.create({"headline": "B", "domain": "vc", "format": "text", "why_now": "w"})
handle_reply(it2, "reject", "no", trigger_fn=fake_trigger)
assert state.load(it2["id"])["stage"] == "rejected"
print("reject OK")

# cleanup test rows from the Sheet
for x in (it["id"], it2["id"]):
    pass  # optionally delete rows manually from State tab
print("PHASE (bot-logic) PASS")