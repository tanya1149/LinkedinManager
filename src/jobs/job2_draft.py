import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src.write import write_post, validate
from src.charts import render_visual
from src import state
from src import blobstore
from src.notify import send_gate2, tg_send

def run(item_id):
    try:
        item = state.load(item_id)
        assert item, f"no item {item_id}"
        
        # FIX 1: Tighten the allowed stage so it ONLY drafts approved topics
        assert item["stage"] == "topic_approved", \
            f"item {item_id} is '{item['stage']}', expected 'topic_approved'"
            
        fb = " ".join(f["text"] for f in item["feedback_log"])
        angle = dict(item["angle"])
        if fb:
            angle["extra_direction"] = fb
                
        deck = write_post(angle)
        validate(deck)
        paths = render_visual(deck)                    
        
        visual_ids = [blobstore.blob_upload(p, f"{item_id}_{i}.png") for i, p in enumerate(paths)]
        
        # FIX 2: Do not trust the return value of set_stage. Rebuild it in memory.
        state.set_stage(item_id, "drafted", deck=deck,
                        visual_ids=visual_ids, visual_paths=paths)
        
        updated_item = dict(item, stage="drafted", deck=deck,
                            visual_ids=visual_ids, visual_paths=paths)
        
        print(f"  drafted {item_id}: format={deck['format']} visual_ids={len(visual_ids)}")
        
        # PUSH: Send the in-memory rebuilt item to avoid crash
        send_gate2(updated_item)
        return updated_item

    except Exception as ex:
        tg_send(f"⚠️ job2_draft failed for #{item_id}: {ex}")
        raise

if __name__ == "__main__":
    import sys as _s
    if len(_s.argv) > 1:
        run(_s.argv[1])