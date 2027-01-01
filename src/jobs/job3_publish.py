import sys, os, time, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from src import state, sheets
from src.linkedin_client import post_text
from src import blobstore 

# NOTE: multi-image / chart upload helpers come with the publish phase; for now
# text posts publish fully; visual posts publish caption + flag manual-attach.
def _post_media(fmt, caption, deck, visuals, angle, item_id):
    if fmt == "poll" and (deck.get("poll") or {}).get("options"):
        from src.linkedin_client import post_poll
        return post_poll(caption, deck["poll"]["question"], deck["poll"]["options"])
    if fmt == "video" and visuals:
        from src.linkedin_client import post_video
        return post_video(caption, visuals[0], title=angle.get("headline", "")[:100])
    if fmt == "text" or not visuals:
        from src.linkedin_client import post_text
        return post_text(caption)
    if fmt == "carousel":
        # LinkedIn organic carousels = a multi-page PDF "document" post.
        from src.render import images_to_pdf
        from src.linkedin_client import post_document
        pdf = images_to_pdf(visuals, f"data/output/_pub_{item_id}.pdf")
        title = ((deck.get("slides") or [{}])[0].get("title")
                 or angle.get("headline", "Carousel"))[:100]
        return post_document(caption, pdf, title=title)
    from src.linkedin_client import post_images       # chart / stat-card / tweet-card -> single image
    return post_images(caption, visuals)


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
        dest = f"data/output/_pub_{item_id}_{i}{os.path.splitext(fid)[1] or '.png'}"
        visuals.append(blobstore.blob_download(fid, dest))
    if not visuals:
        visuals = item.get("visual_paths") or []
    
    if dry_run:
        kind = ("pdf-document" if fmt == "carousel"
                else "text" if (fmt == "text" or not visuals) else "image")
        print(f"  [DRY] would post format={fmt} as {kind}, caption {len(caption)}ch, "
              f"pages/images={len(visuals)}")
        # a dry run must never touch the item or the sheet (7 Dec: a dry retry marked a real post 'published')
        print("  [DRY] nothing posted, item left as it was")
        return "urn:li:share:DRYRUN"
    try:
        from src.linkedin_client import token_ok
        if not token_ok():
            from src.notify import tg_send
            tg_send("🔑 LinkedIn login has EXPIRED, so today's post can't go out. "
                    "Ask Claude to renew it (takes 2 minutes); the post stays ready and goes out right after.")
            raise SystemExit("LinkedIn token expired")
    except ImportError:
        pass
    try:
        urn = _post_media(fmt, caption, deck, visuals, angle, item_id)
    except Exception as ex:
        # 1 Jan 2027: an image upload error (LinkedIn 426) stopped the whole post. Never again:
        # if the picture/video/PDF can't be posted, the post still goes out as text.
        from src.linkedin_client import post_text
        from src.notify import tg_send
        print(f"  WARN media post failed ({ex}); posting as text so the day is not missed")
        text = caption
        card = (deck.get("card") or {}).get("text") if isinstance(deck.get("card"), dict) else ""
        if card and card.split("\n")[0].strip() not in text:
            text = card.strip() + "\n\n" + text
        urn = post_text(text)
        fmt = "text"
        try:
            tg_send(f"⚠️ The image/video upload failed ({str(ex)[:120]}), so today's post went out as text. Claude should check it.")
        except Exception:
            pass
        
    print(f"  published format={fmt} with {len(visuals)} slide/image(s)")
    state.set_stage(item_id, "published", post_urn=urn)          # first: a retry can never post twice
    # --------------------------------

    # log to Sheet's Published tab (feeds future non-repetition + metrics)
    try:
      sheets.append_published({
        "post_link": f"https://www.linkedin.com/feed/update/{urn}",
        "date": datetime.date.today().isoformat(),
        "domain": angle.get("domain", ""),
        "theme_signature": angle.get("theme_signature", ""),
        "format": fmt, "note": angle.get("headline", "")[:80],
        # what made this post: used later to learn what works
        "playbook": deck.get("playbook") or angle.get("playbook", ""),
        "archetype": angle.get("archetype", ""), "genre": angle.get("genre", ""),
        "hook_pattern": (deck.get("hook") or {}).get("pattern", ""),
        "written_by": deck.get("written_by", ""),
        "mom_score": (deck.get("mom_test") or {}).get("score", ""),
        "panel_score": (deck.get("panel") or {}).get("score", ""),
        "first_line": str(deck.get("caption", "")).split("\n")[0][:120],
        "posted_at": __import__("src.schedule", fromlist=["now"]).now().strftime("%a %H:%M"),
        "auto_approved": "yes" if item.get("auto_approved") else "",
      })
    except Exception as ex:
        print(f"  WARN post is live but the Published sheet row failed: {ex}")
    print(f"PUBLISHED {item_id} -> {urn}  (logged to Sheet)")
    if not dry_run:
        from src.notify import tg_send
        tg_send(f"✅ Published to LinkedIn:\nhttps://www.linkedin.com/feed/update/{urn}")
        fc = (deck.get("first_comment") or "").strip()
        if not fc:
            tg_send("ℹ️ This post went out without a first comment: there were no verified sources to cite.")
        if fc:
            try:
                import time as _t
                from src.linkedin_client import post_comment
                delay = int(os.environ.get("FIRST_COMMENT_DELAY", "90"))   # 1-2 min after the post
                tg_send(f"⏳ Adding the first comment in about {delay // 60 or 1} min…")
                _t.sleep(delay)
                post_comment(urn, fc)
                tg_send("💬 First comment added.")
            except Exception as ex:   # never fail the publish because of the comment
                tg_send(f"⚠️ Post is live, but the first comment failed ({str(ex)[:120]}). "
                        f"Paste it yourself:\n\n{fc}")
    elif deck.get("first_comment"):
        print(f"  [DRY] would add first comment ({len(deck['first_comment'])} chars)")
    return urn

def run_safely(item_id, dry_run=True):
    """LinkedIn sometimes answers 5xx/429 or drops the connection. Those calls create nothing, so one
    more try after 30 s is safe; any other error (e.g. 401) fails at once with a clear Telegram note."""
    import requests as _rq
    for attempt in (1, 2):
        try:
            return run(item_id, dry_run=dry_run)
        except (_rq.ConnectionError, _rq.Timeout) as ex:
            err = ex
        except _rq.HTTPError as ex:
            code = getattr(ex.response, "status_code", 0)
            if code not in (429, 500, 502, 503, 504):
                raise
            err = ex
        if (state.load(item_id) or {}).get("stage") != "approved":
            return None                                   # it went through after all
        print(f"  LinkedIn hiccup ({err}); retrying in 30 s")
        time.sleep(30)
    return run(item_id, dry_run=dry_run)


if __name__ == "__main__":
    import sys as _s
    iid = _s.argv[1]
    dry = "--live" not in _s.argv
    if iid == "__check__":              # health check: is the LinkedIn login on GitHub working? posts nothing
        import requests, config
        from src.notify import tg_send
        r = requests.get("https://api.linkedin.com/v2/userinfo",
                         headers={"Authorization": f"Bearer {config.get('LINKEDIN_ACCESS_TOKEN')}"}, timeout=20)
        ok = r.status_code == 200
        name = r.json().get("name", "") if ok else ""
        msg = (f"✅ LinkedIn login on GitHub works (signed in as {name}). Posting is ready." if ok
               else f"❌ LinkedIn login on GitHub is NOT working (HTTP {r.status_code}).")
        print(msg); tg_send(msg)
        _s.exit(0 if ok else 1)
    run(iid, dry_run=dry)