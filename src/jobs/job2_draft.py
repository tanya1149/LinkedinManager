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
        assert item["stage"] in ("topic_approved", "proposed", "proposed_notified"), \
            f"item {item_id} is '{item['stage']}', expected approval state"
            
        fb = " ".join(f["text"] for f in item["feedback_log"])
        angle = dict(item["angle"])
        if fb:
            angle["extra_direction"] = fb
                
        deck = write_post(angle)
        validate(deck)
        paths = render_visual(deck)                    
        
        visual_ids = [blobstore.blob_upload(p, f"{item_id}_{i}.png") for i, p in enumerate(paths)]
        
        # Save updated drafted status
        updated_item = state.set_stage(item_id, "drafted", deck=deck,
                                       visual_ids=visual_ids, visual_paths=paths)
        
        print(f"  drafted {item_id}: format={deck['format']} visual_ids={len(visual_ids)}")
        
        # PUSH: Instantly push the completed assets notification to Telegram
        send_gate2(updated_item)
        return updated_item

    except Exception as ex:
        tg_send(f"⚠️ job2_draft failed for #{item_id}: {ex}")
        raise

if __name__ == "__main__":
    import sys as _s
    if len(_s.argv) > 1:
        run(_s.argv[1])