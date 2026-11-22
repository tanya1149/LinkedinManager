import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src.write import write_post, validate
from src.charts import render_visual
from src import state
from src import blobstore
from src.notify import send_gate2, tg_send
from src import research


def build_first_comment(deck):
    """First comment = where the facts came from (links in the post body cut reach,
    links in the first comment don't). Max 3 sources, one per publisher."""
    srcs, seen = [], set()
    for x in deck.get("sources") or []:
        pub, url = x.get("publisher", ""), x.get("url", "")
        if not url or pub in seen or "news.google.com" in url:
            continue
        seen.add(pub)
        srcs.append(f"• {pub}: {x.get('title', '')[:80]}\n{url}")
        if len(srcs) == 3:
            break
    if not srcs:
        return ""
    return ("Sources I went through for this 👇\n\n" + "\n\n".join(srcs) +
            "\n\nSeen a number I missed? Drop it below.")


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
                
        # multi-source research: verified facts the writer is allowed to use
        try:
            angle["research"] = research.research(angle)
        except Exception as ex:
            print(f"  WARN research failed, writing without a fact sheet: {ex}")
            angle["research"] = {"facts": [], "sources": []}

        try:
            wrapper = write_post(angle)
        except Exception as ex:
            # self-correct: one more try with only the essential steps
            print(f"  WARN draft failed ({ex}); retrying in safe mode")
            tg_send(f"🔧 #{item_id}: first draft attempt failed ({str(ex)[:80]}). Retrying in safe mode…")
            wrapper = write_post(dict(angle, safe_mode=True))
        if wrapper.get("status") == "clarify":
            # the writer needs direction before drafting: ask on Telegram and stop here
            tg_send(f"✍️ Before I draft #{item_id}:\n{wrapper.get('message', '')}")
            return item
        from src.guard import autofix
        deck = autofix(wrapper.get("post", wrapper))
        validate(deck)
        unchecked = research.audit_numbers(deck, angle["research"])
        if unchecked:
            deck.setdefault("_quality_notes", []).append(
                "numbers not found in the verified fact sheet, please check: " + ", ".join(unchecked[:8]))
        deck["first_comment"] = build_first_comment(deck)
        deck["fact_summary"] = [f"{f['claim']} ({f['status']}; " + ", ".join(x["publisher"] for x in f["sources"]) + ")"
                                for f in angle["research"].get("facts", [])[:8]]
        if deck.get("_quality_notes"):
            tg_send(f"ℹ️ #{item_id} quality fixes: " + "; ".join(deck["_quality_notes"]))
        try:
            paths = render_visual(deck)
        except Exception as ex:
            # visual failed: retry once, then fall back to a text post instead of failing
            print(f"  WARN render failed ({ex}); retrying")
            try:
                paths = render_visual(deck)
            except Exception as ex2:
                tg_send(f"🔧 #{item_id}: couldn't render the visual ({str(ex2)[:80]}). Sending as a text post.")
                deck["format"] = "text"
                paths = []                    
        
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