import sys, os, time, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src import state, sheets
from src.linkedin_client import post_text
from src import blobstore 

# NOTE: multi-image / chart upload helpers come with the publish phase; for now
# text posts publish fully; visual posts publish caption + flag manual-attach.
def run(item_id, dry_run=True):
    item = state.load(item_id)
    assert item, f"no item {item_id}"
    assert item["stage"] == "approved", \
        f"item {item_id} is '{item['stage']}', expected 'approved'"
    deck, angle = item["deck"], item["angle"]
    caption, fmt = deck["caption"], deck["format"]
    
    # --- NEW IMAGE PUBLISH LOGIC ---
    ids = item.get("visual_ids") or []
    visuals = []
    for i, fid in enumerate(ids):
        dest = f"data/output/_pub_{item_id}_{i}.png"
        visuals.append(blobstore.blob_download(fid, dest))
    if not visuals:
        visuals = item.get("visual_paths") or []
    
    if dry_run:
        print(f"  [DRY] would post format={fmt}, caption {len(caption)}ch, "
              f"images={len(visuals)}")
        urn = "urn:li:share:DRYRUN"
    elif fmt == "text" or not visuals:
        from src.linkedin_client import post_text
        urn = post_text(caption)
    else:
        from src.linkedin_client import post_images
        urn = post_images(caption, visuals)
        # carousel/chart/stat-card all attach now
        
    print(f"  published format={fmt} with {len(visuals)} image(s)")
    # --------------------------------

    # log to Sheet's Published tab (feeds future non-repetition + metrics)
    sheets.append_published({
        "post_link": f"https://www.linkedin.com/feed/update/{urn}",
        "date": datetime.date.today().isoformat(),
        "domain": angle.get("domain", ""),
        "theme_signature": angle.get("theme_signature", ""),
        "format": fmt, "note": angle.get("headline", "")[:80],
    })
    state.set_stage(item_id, "published", post_urn=urn)
    print(f"PUBLISHED {item_id} -> {urn}  (logged to Sheet)")
    return urn

if __name__ == "__main__":
    import sys as _s
    iid = _s.argv[1]
    dry = "--live" not in _s.argv
    run(iid, dry_run=dry)