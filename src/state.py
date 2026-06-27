import sys, os, json, uuid, time, tempfile
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

STATE_DIR = "data/state"
VALID = {"proposed", "topic_approved", "revising", "drafted",
         "approved", "published", "rejected"}

def _path(item_id):
    return os.path.join(STATE_DIR, f"{item_id}.json")

def _atomic_write(path, obj):
    # write to temp then rename — a crash mid-write can't corrupt the record
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path))
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)

def create(angle):
    item = {"id": uuid.uuid4().hex[:12], "stage": "proposed",
            "angle": angle, "deck": None, "feedback_log": [],
            "post_urn": None, "created": time.time(), "updated": time.time()}
    _atomic_write(_path(item["id"]), item)
    return item

def load(item_id):
    p = _path(item_id)
    if not os.path.exists(p):
        return None
    return json.load(open(p))

def save(item):
    item["updated"] = time.time()
    _atomic_write(_path(item["id"]), item)
    return item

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

def list_by_stage(stage):
    if not os.path.isdir(STATE_DIR):
        return []
    out = []
    for fn in os.listdir(STATE_DIR):
        if fn.endswith(".json"):
            it = json.load(open(os.path.join(STATE_DIR, fn)))
            if it["stage"] == stage:
                out.append(it)
    return sorted(out, key=lambda x: x["created"])

if __name__ == "__main__":
    import shutil
    shutil.rmtree(STATE_DIR, ignore_errors=True)   # clean slate for the test

    # 1. create + persist
    it = create({"headline": "Test angle", "domain": "macro", "format": "chart"})
    iid = it["id"]
    assert load(iid)["stage"] == "proposed"

    # 2. survives a "process restart" — reload purely from disk
    del it
    reloaded = load(iid)
    assert reloaded["angle"]["headline"] == "Test angle", "FAIL: state didn't persist"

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
    assert len(list_by_stage("proposed")) == 1
    assert len(list_by_stage("published")) == 1

    print("lifecycle:", "proposed -> topic_approved -> drafted -> approved -> published OK")
    print("PHASE (state) PASS")