import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src.write import write_post, validate
from src.charts import render_visual
from src import state
from src import blobstore
from src.notify import send_gate2, tg_send
from src import research


def _data_race(item_id, angle):
    """Build, render and send the data-race video for approval. Returns the item, or None to fall back."""
    try:
        from src import race_data, race, blobstore
        from src.notify import send_gate2
        from src.write import tidy_caption
        spec = race_data.build_spec(angle)
        if not spec:
            return None
        out = race.render_race(spec, f"data/output/{item_id}_race.mp4")
        fid = blobstore.blob_upload(out, f"{item_id}_race.mp4")
        links = "\n".join(f"• {s['title']}: {s['url']}" for s in spec.get("source_links", []))
        deck = {"format": "video", "caption": spec.get("caption", ""), "playbook": "data-race",
                "first_comment": ("Data behind the video:\n" + links) if links else "",
                "sources": spec.get("source_links", []), "race_spec": {k: v for k, v in spec.items() if k != "caption"}}
        deck = tidy_caption(deck)
        state.set_stage(item_id, "drafted", deck=deck, visual_ids=[fid], visual_paths=[out])
        send_gate2(state.load(item_id))
        return state.load(item_id)
    except Exception as ex:
        print(f"  WARN data race failed: {ex}")
        return None


def build_first_comment(deck, research=None):
    """First comment that belongs to THIS post: the sources behind the facts the post
    actually uses (not every article the research skimmed), plus one lesser-known detail
    that didn't fit in the post. Links live here because links in the post cut reach."""
    import re as _re
    facts = (research or {}).get("facts", []) or []
    caption = str(deck.get("caption", ""))
    digits = lambda v: (_re.search(r"\d[\d,]*\.?\d*", str(v or "")) or [""])[0].replace(",", "")
    used = [f for f in facts if digits(f.get("value")) and digits(f.get("value")) in caption.replace(",", "")]
    # anything not in the post must still be ABOUT the post's subject (24 Nov: a SEBI post got
    # a 'Bonus' about Snapdeal buying Unicommerce, because research had skimmed that article)
    from src.context import _has
    cx = deck.get("context") or {}
    # only the specific subject keywords: single topic words like 'funds' let an unrelated
    # fund manager's fact through on 25 Nov
    keys = list(cx.get("keywords") or [])
    if not keys:
        keys = [w for w in _re.findall(r"\b[A-Z][A-Za-z]{2,}\b", caption.split("\n")[0])][:4]
    on_topic = lambda f: bool(keys) and _has(f"{f.get('claim','')} {f.get('quote','')}", keys)
    ordered = used + [f for f in facts if f not in used and f.get("status") == "verified" and on_topic(f)]
    srcs, seen = [], set()
    titles = {x.get("url"): x.get("title", "") for x in deck.get("sources") or []}
    for f in ordered:
        for x in f.get("sources", []):
            pub, url = x.get("publisher", ""), x.get("url", "")
            if not url or pub in seen or "news.google.com" in url:
                continue
            seen.add(pub)
            srcs.append(f"• {pub}: {url}")
            break
        if len(srcs) == 2:
            break
    if not srcs:
        return ""                       # nothing solid to point to: no comment
    extra = next((f for f in facts if int(f.get("surprise") or 0) >= 4 and f not in used and on_topic(f)), None)
    bonus = f"Bonus: {extra['claim'][:110]}\n\n" if extra else ""
    return (bonus + "Sources:\n" + "\n".join(srcs[:2]))


def _weak(deck, unchecked, research_=None):
    p = deck.get("panel") or {}
    no_facts = research_ is not None and not (research_ or {}).get("facts")   # 28 Dec: Akasa '8%' had no source
    return no_facts or bool(unchecked) or bool(p and not p.get("passed"))


def _gate(deck, angle, unchecked):
    """24 Dec RCA: the panel only warned, and weak drafts went out. Now a weak draft is rewritten
    from the next-best story once, and the stronger of the two goes ahead."""
    alts = angle.get("_alternates") or []
    if not _weak(deck, unchecked, angle.get("research")) or not alts or angle.get("playbook") == "data-race":
        return deck, angle, unchecked
    from src import schedule
    from src.guard import autofix
    # a story with no verified facts can't win: its numbers may be invented
    score = lambda d, u, a: ((d.get("panel") or {}).get("score", 0) - (15 if u else 0)
                             - (40 if not (a.get("research") or {}).get("facts") else 0))
    best = (deck, angle, unchecked)
    for alt in alts[:2]:                         # up to two other stories
        try:
            a2, _ = schedule.fit(dict(alt))
            a2["research"] = research.research(a2)
            w2 = write_post(a2)
            if w2.get("status") == "clarify":
                continue
            d2 = autofix(w2.get("post", w2))
            validate(d2)
            u2 = research.audit_numbers(d2, a2["research"])
            s1, s2 = score(best[0], best[2], best[1]), score(d2, u2, a2)
            print(f"  gate: current best {s1}, other story {s2}")
            if s2 > s1:
                d2.setdefault("_quality_notes", []).append(f"switched to another story (score {s1} -> {s2})")
                best = (d2, a2, u2)
            if not _weak(best[0], best[2], best[1].get("research")):
                break
        except Exception as ex:
            print(f"  WARN gate: other story failed: {ex}")
    return best


def _drop_unverified(deck, nums):
    """Remove the lines that carry numbers the fact sheet can't back (keeps at least 2 caption lines)."""
    import re
    pat = re.compile(r"(?<![\d.,])(" + "|".join(re.escape(str(n)) for n in nums) + r")(?![\d])")
    def clean(text):
        lines = str(text).split("\n")
        kept = [l for l in lines if not pat.search(l)]
        return "\n".join(kept) if len([l for l in kept if l.strip()]) >= 2 else text
    d = dict(deck)
    if d.get("caption"):
        d["caption"] = clean(d["caption"])
    if isinstance(d.get("card"), dict) and d["card"].get("text"):
        d["card"] = dict(d["card"], text=clean(d["card"]["text"]))
    d.setdefault("_quality_notes", []).append("removed lines with unchecked numbers: " + ", ".join(map(str, nums[:6])))
    return d


def _publish_if_late(item_id):
    """28 Dec: the draft was ready at 19:22, after the slot, and nothing ticked again that evening.
    If today's slot has already passed, publish right away instead of waiting for the next tick."""
    try:
        from src import schedule
        from src.gh_trigger import trigger
        import os
        slot = schedule.slot()
        it = state.load(item_id) or {}
        if not slot or schedule.now() < slot or it.get("stage") not in ("drafted", "drafted_notified"):
            return False
        live = (os.environ.get("LIVE_POSTING") or "true").lower() in ("1", "true", "yes", "live")
        state.set_stage(item_id, "approved", auto_approved=True)
        trigger("job3", item_id=item_id, live=live)
        tg_send("⏰ Today's slot has passed, so the draft is going live now. First comment follows in ~90s.")
        return True
    except Exception as ex:
        print(f"  WARN publish-if-late failed: {ex}")
        return False


def run(item_id):
    try:
        item = state.load(item_id)
        assert item, f"no item {item_id}"
        if item["stage"] == "voice_received":          # Video Saturday: her voice note is in
            from src import video_day
            return video_day.finish(item_id)
        
        # FIX 1: Tighten the allowed stage so it ONLY drafts approved topics
        assert item["stage"] == "topic_approved", \
            f"item {item_id} is '{item['stage']}', expected 'topic_approved'"
            
        fb = " ".join(f["text"] for f in item["feedback_log"])
        angle = dict(item["angle"])
        if fb:
            angle["extra_direction"] = fb
        from src import schedule
        angle, fit_note = schedule.fit(angle)      # today's plan decides the format
        if fit_note:
            print(f"  plan: {fit_note}")
                
        # multi-source research: verified facts the writer is allowed to use
        try:
            angle["research"] = research.research(angle)
        except Exception as ex:
            print(f"  WARN research failed, writing without a fact sheet: {ex}")
            angle["research"] = {"facts": [], "sources": []}

        if angle.get("playbook") == "data-race":       # every second Wednesday
            done = _data_race(item_id, angle)
            if done:
                return done
            angle = dict(angle, playbook="one-liner", format="tweet-card")
            tg_send("ℹ️ Couldn't find enough verified history for a data-race video on this story, "
                    "so today is a one-picture card instead.")
        if angle.get("playbook") == "video-story":     # Video Saturday: story + script, then wait for her voice
            from src import video_day
            video_day.make_and_send_script(item_id, angle)
            return item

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
        deck, angle, unchecked = _gate(deck, angle, unchecked)
        if not (angle.get("research") or {}).get("facts"):           # nothing verified: strip every number
            import re as _re
            nums = sorted(set(_re.findall(r"\d+(?:[.,]\d+)?", " ".join([str(deck.get("caption", "")),
                          str((deck.get("card") or {}).get("text", "")) if isinstance(deck.get("card"), dict) else ""]))))
            unchecked = list(unchecked or []) + [n for n in nums if n not in (unchecked or []) and len(n) <= 7]       # weak draft -> try the next story
        if unchecked:
            deck = _drop_unverified(deck, unchecked)                 # never publish an unchecked number
            unchecked = research.audit_numbers(deck, angle["research"])
        if unchecked:
            deck.setdefault("_quality_notes", []).append(
                "numbers not found in the verified fact sheet, please check: " + ", ".join(unchecked[:8]))
        deck["first_comment"] = build_first_comment(deck, angle.get("research"))
        deck["fact_summary"] = [f"{f['claim']} ({f['status']}; " + ", ".join(x["publisher"] for x in f["sources"]) + ")"
                                for f in angle["research"].get("facts", [])[:8]]
        if fit_note:
            deck.setdefault("_quality_notes", []).append("Format: " + fit_note)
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
        _publish_if_late(item_id)
        return updated_item

    except Exception as ex:
        tg_send(f"⚠️ job2_draft failed for #{item_id}: {ex}")
        raise

if __name__ == "__main__":
    import sys as _s
    if len(_s.argv) > 1:
        run(_s.argv[1])