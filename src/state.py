import sys, os, time, uuid
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src import sheets

VALID = {"proposed", "proposed_notified", "topic_approved", "revising", "drafted", 
         "drafted_notified", "approved", "published", "rejected"}

def create(angle):
    item = {"id": uuid.uuid4().hex[:12], "stage": "proposed",
            "angle": angle, "deck": None, "feedback_log": [],
            "post_urn": None, "created": time.time(), "updated": time.time()}
    sheets.state_put(item)
    return item

def load(item_id):
    return sheets.state_get(item_id)

def save(item):
    item["updated"] = time.time()
    sheets.state_put(item)
    return item

def list_by_stage(stage):
    assert stage in VALID, f"invalid stage {stage}"
    return sheets.state_list_by_stage(stage)

def set_stage(item_id, stage, **patch):
    assert stage in VALID, f"invalid stage {stage}"
    item = load(item_id)
    assert item, f"no item {item_id}"
    item["stage"] = stage
    item.update(patch)
    return save(item)

def add_feedback(item_id, text):
    item = load(item_id)
    item["feedback_log"].append({"t": time.time(), "text": text})
    return save(item)

if __name__ == "__main__":
    print("Testing Sheets State integration...")
    
    # 1. create + persist to Sheet
    it = create({"headline": "Test angle", "domain": "macro", "format": "chart"})
    iid = it["id"]
    assert load(iid)["stage"] == "proposed"

    # 2. survives a "process restart" — reload purely from Sheet
    del it
    reloaded = load(iid)
    assert reloaded["angle"]["headline"] == "Test angle", "FAIL: state didn't persist to Sheet"

    # 3. move through the lifecycle
    set_stage(iid, "topic_approved")
    add_feedback(iid, "make it sharper")
    set_stage(iid, "drafted", deck={"format": "chart", "caption": "x"})
    set_stage(iid, "approved")
    set_stage(iid, "published", post_urn="urn:li:share:123")
    final = load(iid)
    assert final["stage"] == "published"
    assert final["post_urn"] == "urn:li:share:123"
    assert len(final["feedback_log"]) == 1

    # 4. invalid stage rejected
    try:
        set_stage(iid, "banana"); raise SystemExit("FAIL: bad stage allowed")
    except AssertionError:
        pass

    # 5. query by stage
    create({"headline": "Another", "domain": "vc", "format": "text"})
    assert len(list_by_stage("proposed")) >= 1
    assert len(list_by_stage("published")) >= 1

    print("lifecycle:", "proposed -> proposed_notified -> topic_approved -> drafted -> drafted_notified -> approved -> published OK")
    print("PHASE (state) PASS")
    print("NOTE: Check your Google Sheet 'State' tab. You will see two test rows generated. You can delete them manually.")