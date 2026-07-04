import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src.write import write_post, validate
from src.charts import render_visual
from src import state
from src import sheets
from src import blobstore 

def run(item_id):
    """Build full draft + visual for a topic-approved item -> 'drafted' (awaiting Gate 2)."""
    item = state.load(item_id)
    assert item, f"no item {item_id}"
    assert item["stage"] == "topic_approved", \
        f"item {item_id} is '{item['stage']}', expected 'topic_approved'"
    
    # fold any Gate-1 feedback into the angle before drafting
    fb = " ".join(f["text"] for f in item["feedback_log"])
    angle = dict(item["angle"])
    if fb:
        angle["extra_direction"] = fb
        
    deck = write_post(angle)
    validate(deck)
    paths = render_visual(deck)                    # [] for text, image path(s) otherwise
    # visual_ids = [sheets.drive_upload(p) for p in paths]   # upload to Drive
    visual_ids = [blobstore.blob_upload(p, f"{item_id}_{i}.png") for i,p in enumerate(paths)]
    state.set_stage(item_id, "drafted", deck=deck,
                    visual_ids=visual_ids, visual_paths=paths) 
    
    print(f"  drafted {item_id}: format={deck['format']}  caption={len(deck['caption'])}ch  "
          f"visuals={len(paths)}")
    print("DRAFTED (awaiting Gate 2)")
    return state.load(item_id)

if __name__ == "__main__":
    import sys as _s
    run(_s.argv[1])     # usage: python -m src.jobs.job2_draft <item_id>