"""
Self-correcting guard rails for the drafting pipeline.

Every optional AI pass (plain-language rewrite, hook, number repair) runs inside guarded():
if it crashes or returns a broken post, the previous good version is kept and a note is
added. autofix() then repairs anything still out of shape (wrong slide count, missing
cover/CTA, missing card) or downgrades the format instead of failing the whole job.
"""
import copy, re, traceback

MIN_SLIDES, MAX_SLIDES = 3, 9


def problems(deck):
    """List what is structurally wrong with a post. Empty list = publishable shape."""
    p = []
    if not isinstance(deck, dict):
        return ["post is not an object"]
    if not str(deck.get("caption") or "").strip():
        p.append("empty caption")
    fmt = deck.get("format")
    if fmt == "carousel":
        sl = [s for s in deck.get("slides") or [] if isinstance(s, dict)]
        if not MIN_SLIDES <= len(sl) <= MAX_SLIDES:
            p.append(f"carousel has {len(sl)} slides")
    elif fmt == "tweet-card":
        if not (isinstance(deck.get("card"), dict) and str(deck["card"].get("text") or "").strip()):
            p.append("tweet-card without text")
    elif fmt == "stat-card":
        if not (isinstance(deck.get("card"), dict) and deck["card"].get("big_stat")):
            p.append("stat-card without a number")
    elif fmt == "poll":
        pl = deck.get("poll") if isinstance(deck.get("poll"), dict) else {}
        opts = [o for o in pl.get("options") or [] if str(o).strip()]
        if not str(pl.get("question") or "").strip() or not 2 <= len(opts) <= 4:
            p.append("poll without a question or 2-4 options")
    elif fmt == "chart":
        ch = deck.get("chart")
        if not (isinstance(ch, dict) and ch.get("series") and ch.get("x_labels")):
            p.append("chart without data")
    return p


def _short(s, n):
    s = " ".join(str(s or "").split())
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0].rstrip(",;:-")
    return cut if len(cut) >= n // 2 else s[:n]


def fix_poll(deck):
    """LinkedIn limits: question <= 140 chars, 2-4 options of <= 30 chars, no duplicates."""
    pl = deck.get("poll")
    if not isinstance(pl, dict):
        return deck
    opts = pl.get("options") or []
    if isinstance(opts, str):
        opts = [o for o in re.split(r"\n|\s*/\s*|\s*\|\s*", opts)]
    clean = []
    for o in opts:
        o = _short(o.get("text") if isinstance(o, dict) else o, 30)
        if o and o.lower() not in [c.lower() for c in clean]:
            clean.append(o)
    pl["options"] = clean[:4]
    raw = " ".join(str(pl.get("question") or "").split())
    pl["question"] = raw if len(raw) <= 140 else _short(raw, 139).rstrip("?,.") + "?"
    return deck


def guarded(name, fn, deck, *args, **kwargs):
    """Run one optional pass safely. Keep the old post if the pass breaks it."""
    before = copy.deepcopy(deck)
    try:
        after = fn(copy.deepcopy(deck), *args, **kwargs)
    except Exception as ex:
        print(f"  GUARD: '{name}' crashed, keeping previous version: {ex}")
        traceback.print_exc()
        before.setdefault("_quality_notes", []).append(f"skipped {name} (error)")
        return before
    new_p, old_p = problems(after), problems(before)
    if len(new_p) > len(old_p):
        print(f"  GUARD: '{name}' broke the post ({new_p}), keeping previous version")
        before.setdefault("_quality_notes", []).append(f"skipped {name} (it broke the layout)")
        return before
    return after


def autofix(deck, fallback_caption=""):
    """Repair what can be repaired, downgrade what can't. Never raises."""
    from src.write import normalize
    deck = normalize(deck if isinstance(deck, dict) else {})
    notes = deck.setdefault("_quality_notes", [])
    if not str(deck.get("caption") or "").strip():
        deck["caption"] = fallback_caption or ""
    deck.setdefault("mode", "A")
    if deck.get("mode") not in ("A", "B"):
        deck["mode"] = "A"
    fmt = deck.get("format")

    if fmt == "carousel":
        slides = [s for s in deck.get("slides") or [] if isinstance(s, dict)]
        for s in slides:
            s.setdefault("type", "content")
        if slides and slides[0].get("type") != "cover":
            first = deck["caption"].split("\n")[0][:90]
            slides.insert(0, {"type": "cover", "title": first, "subtitle": ""})
        if slides and slides[-1].get("type") != "cta":
            slides.append({"type": "cta", "header": "Save this for later.",
                           "subtitle": "What should I tear down next?"})
        if len(slides) > MAX_SLIDES:            # keep cover + best middle + cta
            slides = slides[:MAX_SLIDES - 1] + [slides[-1]]
        if len(slides) < MIN_SLIDES:
            notes.append(f"carousel had only {len(slides)} usable slides -> sent as text post")
            deck["format"] = "text"
            deck.pop("slides", None)
        else:
            deck["slides"] = slides
    if deck.get("format") == "stat-card" and problems(deck):
        notes.append("image card had no verified number -> sent as text post")
        deck["format"] = "text"; deck.pop("card", None)
    if deck.get("format") == "chart" and problems(deck):
        notes.append("chart had no data -> sent as text post")
        deck["format"] = "text"; deck.pop("chart", None)
    if deck.get("format") == "tweet-card" and problems(deck):
        notes.append("tweet card had no text -> sent as text post")
        deck["format"] = "text"; deck.pop("card", None)
    if deck.get("format") == "poll":
        fix_poll(deck)
        if problems(deck):
            notes.append("poll had no usable question/options -> sent as text post")
            deck["format"] = "text"; deck.pop("poll", None)
    if deck.get("format") not in ("text", "carousel", "stat-card", "chart", "tweet-card", "poll"):
        deck["format"] = "text"
    return deck
