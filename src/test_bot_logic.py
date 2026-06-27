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

shutil.rmtree("data/state", ignore_errors=True)
fake_draft = lambda iid: state.set_stage(iid, "drafted",
                deck={"format": "text", "caption": "x"*900}, visual_paths=[])
fake_pub   = lambda iid, dry_run=True: state.set_stage(iid, "published", post_urn="urn:DRY")
fake_revise = lambda angle, text: {**angle, "headline": angle["headline"] + " [rev]"}

# 2. GATE 1 revise -> feedback logged, angle changed, stays proposed, resend
it = state.create({"headline": "Base", "domain": "macro", "format": "text", "why_now": "w"})
r = handle_reply(it, "revise", "sharper", reviser=fake_revise, drafter=fake_draft)
assert r == "resend" and state.load(it["id"])["stage"] == "proposed"
assert state.load(it["id"])["angle"]["headline"].endswith("[rev]")
assert len(state.load(it["id"])["feedback_log"]) == 1
print("gate1 revise OK")

# 3. GATE 1 approve -> topic_approved -> drafted (via fake drafter), advance
r = handle_reply(state.load(it["id"]), "approve", "ok", drafter=fake_draft)
assert r == "advance" and state.load(it["id"])["stage"] == "drafted"
print("gate1 approve -> drafted OK")

# 4. GATE 2 approve -> published (via fake publisher), advance
r = handle_reply(state.load(it["id"]), "approve", "ok", publisher=fake_pub)
assert r == "advance" and state.load(it["id"])["stage"] == "published"
print("gate2 approve -> published OK")

# 5. reject path
it2 = state.create({"headline": "B", "domain": "vc", "format": "text", "why_now": "w"})
handle_reply(it2, "reject", "no")
assert state.load(it2["id"])["stage"] == "rejected"
print("reject OK")

print("PHASE (bot-logic) PASS")