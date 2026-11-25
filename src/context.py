"""
Context guard: a stranger must know WHAT the post is about within 2 lines and from the
picture alone. Catchy hooks kept dropping the subject (23 Nov: "charger rage" post never
said 'EV chargers in India'; the Apple post never said who sued whom, where, or why).

  brief(angle)        -> {"topic", "who", "what", "context_line", "keywords"}
  issues(deck, b)     -> list of what is unclear (empty = clear)
  ensure(deck, b)     -> fixes it in code, no AI needed (always works)

Rules checked:
  1. Caption lines 1-2 name the topic (a keyword) AND say who/what (an actor, or the
     plain context line itself).
  2. The visual names the topic: card topic/headline/context, cover kicker/title/subtitle,
     or chart title/subtitle.
"""
import json, re

RULE = """THE CONTEXT RULE (non-negotiable; a reader who missed the news must get it in 2 lines):
- Line 1 (the hook) may be bold and catchy, but it MUST name the subject in plain words
  (e.g. 'EV chargers', 'Apple', 'the RBI'), not just a mood ('charger rage', 'a 781-page fight').
- Line 2 is the CONTEXT LINE: who did what, to whom, where, and why it matters, in one plain
  sentence. Use this one (you may shorten it, never drop the who/what): "{context_line}"
- The visual must also say what this is about on its own: put the topic on the card/cover
  (field "topic" for a stat-card, "kicker" for the carousel cover, the chart subtitle for a chart).
- Never write 'a startup', 'a company', 'the regulator' when the name is known: name it."""


def _norm(t):
    return " " + re.sub(r"[^a-z0-9]+", " ", str(t or "").lower()) + " "


def _has(text, words):
    """True if any keyword appears; 'EV charging' also matches 'EV chargers' (word stems)."""
    toks = _norm(text).split()
    for w in words or []:
        parts = _norm(w).split()
        if parts and all(any(t.startswith(p[:5] if len(p) > 5 else p) and
                             (len(p) > 5 or t == p or t.rstrip("s") == p) for t in toks) for p in parts):
            return True
    return False


def brief(angle, chat_json=None, system=""):
    """Plain facts of the story, made once per draft. Falls back to the angle's own fields."""
    head = angle.get("headline", "")
    b = {"topic": head, "who": [], "what": angle.get("why_now", ""),
         "context_line": angle.get("why_now", "") or head, "keywords": []}
    if chat_json:
        from src.research import fact_sheet
        res = angle.get("research") or {}
        titles = "\n".join(f"- {s.get('publisher','')}: {s.get('title','')}" for s in (res.get("sources") or [])[:8])
        user = f"""Story behind a LinkedIn post.
Angle: {head}
Why now: {angle.get('why_now','')}
News headlines read:
{titles}
{fact_sheet(res)[:2500]}

State the plain facts a reader needs to understand what this post is about. Use ONLY what is
in the headlines/facts above; never guess a name.
Return JSON:
{{"topic": "2-5 words, e.g. 'EV charging in India'",
  "who": ["the companies/people/government bodies the story is ABOUT (not the publisher), as named in the news; [] if none"],
  "what": "what actually happened, one short plain sentence",
  "context_line": "one plain sentence, max 160 characters: who did what, to whom, where, and why it matters now",
  "keywords": ["1-3 SPECIFIC words without which a reader can't tell what this is about: the
               product, thing or named party (e.g. 'EV charger', 'Apple'). NEVER generic words
               like 'India', 'lawsuit', 'crisis', 'startup', 'growth', 'etiquette'"]}}"""
        try:
            out = chat_json(system or "You state news facts plainly and accurately.", user,
                            temperature=0.1, role="strict", effort="low")
            if isinstance(out, dict) and out.get("context_line"):
                b.update({k: out[k] for k in ("topic", "who", "what", "context_line", "keywords") if out.get(k)})
        except Exception as ex:
            print(f"  WARN context brief failed: {ex}")
    b["who"] = [str(w) for w in (b.get("who") or []) if str(w).strip()][:5]
    kw = [str(k) for k in (b.get("keywords") or []) if str(k).strip()]
    if not kw:                                  # fallback: capitalised words of the topic
        kw = re.findall(r"[A-Z][A-Za-z0-9]+(?:\s[A-Z][A-Za-z0-9]+)*", b.get("topic", "")) or [b.get("topic", "")]
    generic = {"india", "indian", "lawsuit", "crisis", "startup", "startups", "growth", "market",
               "etiquette", "shortage", "problem", "company", "companies", "business", "news", "tech"}
    kw = [k for k in kw if k.strip().lower() not in generic] or kw
    b["keywords"] = kw[:4]
    b["context_line"] = str(b.get("context_line") or "")[:200]
    return b


def _visual_text(deck):
    fmt = deck.get("format")
    if fmt in ("stat-card", "tweet-card"):
        c = deck.get("card") or {}
        return " ".join(str(c.get(k, "")) for k in ("topic", "headline", "label", "context", "text"))
    if fmt == "carousel":
        cover = next((s for s in deck.get("slides") or [] if isinstance(s, dict) and s.get("type") == "cover"), {})
        return " ".join(str(cover.get(k, "")) for k in ("kicker", "title", "subtitle"))
    if fmt == "chart":
        c = deck.get("chart") or {}
        return " ".join(str(c.get(k, "")) for k in ("title", "subtitle"))
    return None                                 # text-only post: no visual to check


def cold_read(deck, b, chat_json):
    """A strict model sees ONLY lines 1-2 and the picture text, like a scroller would, and says
    whether it can tell the subject and who did what. Returns issues (empty = clear)."""
    lines = [l for l in str(deck.get("caption") or "").split("\n") if l.strip()]
    user = f"""You are a LinkedIn reader who has NOT seen today's news. You see only this:
LINE 1: {lines[0] if lines else ''}
LINE 2: {lines[1] if len(lines) > 1 else ''}
IMAGE TEXT: {_visual_text(deck) or '(no image)'}

The real story is: {b.get('context_line','')}
From what you see ALONE (not from the real story), can you tell:
(a) subject_clear: what thing/company this is about?
(b) story_clear: the core event of the real story: who did what to whom, and about what
    (e.g. 'X sued Y over Z', 'India has too few EV chargers, so drivers fight over them')?
    If LINE 1-2 leave out who did it, to whom, or what it is about, story_clear = false.
(c) visual_clear: does the image text alone say what the topic is?
Be strict: a catchy phrase like 'charger rage' or 'a 781-page lawsuit' alone does NOT tell you,
and 'Apple's new rule' does not tell you who sued or why.
Return JSON: {{"subject_clear": true/false, "story_clear": true/false, "visual_clear": true/false}}"""
    try:
        out = chat_json("You judge clarity strictly and honestly.", user, temperature=0, role="strict", effort="low")
    except Exception as ex:
        print(f"  WARN cold read failed: {ex}")
        return []
    found = []
    if out.get("subject_clear") is False:
        found.append(f"first 2 lines don't name the topic ({b['topic']})")
    elif out.get("story_clear") is False:
        found.append("first 2 lines don't say who did what")
    if _visual_text(deck) is not None and out.get("visual_clear") is False:
        found.append(f"the visual doesn't say what it is about ({b['topic']})")
    return found


def issues(deck, b, chat_json=None):
    out = []
    lines = [l for l in str(deck.get("caption") or "").split("\n") if l.strip()]
    first2 = " ".join(lines[:2])
    if not _has(first2, b["keywords"]):
        out.append(f"first 2 lines don't name the topic ({b['topic']})")
    elif b["who"] and not (_has(first2, b["who"]) or _has(first2, b["keywords"][1:])):
        out.append(f"first 2 lines don't say who is involved ({', '.join(b['who'][:3])})")
    vis = _visual_text(deck)
    if vis is not None and not _has(vis, b["keywords"]):
        out.append(f"the visual doesn't say what it is about ({b['topic']})")
    if chat_json:                               # words may be there; is the story actually clear?
        for f in cold_read(deck, b, chat_json):
            if f.split(" (")[0][:12] not in " ".join(out):
                out.append(f)
    return out


def _short(t, n=110):
    t = str(t or "").strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def _label_visual(deck, b):
    """Every visual carries a small topic label, so it makes sense when shared on its own."""
    topic, fmt = b.get("topic", ""), deck.get("format")
    if not topic:
        return
    if fmt in ("stat-card", "tweet-card"):
        deck.setdefault("card", {}).setdefault("topic", topic)
        if not deck["card"].get("topic"):
            deck["card"]["topic"] = topic
    elif fmt == "carousel":
        for s in deck.get("slides") or []:
            if isinstance(s, dict) and s.get("type") == "cover":
                k = str(s.get("kicker") or "").strip()
                if not k or k.upper() in ("TEARDOWN", "DEBATE", "FRAMEWORK", "DATA STORY", "THREAD") \
                        or not _has(k, b["keywords"]):
                    s["kicker"] = topic
                break


def ensure(deck, b, chat_json=None):
    """Make the subject unmissable. The fix itself is code (inserting the plain context line,
    putting the topic on the visual), so it works even when every AI provider is down."""
    _label_visual(deck, b)
    found = issues(deck, b, chat_json)
    if not found:
        deck["context"] = {**b, "checked": "clear"}
        return deck
    lines = str(deck.get("caption") or "").split("\n")
    if any(i.startswith("first 2 lines") for i in found) and b.get("context_line"):
        lines.insert(1, b["context_line"])      # hook stays on line 1, context becomes line 2
        deck["caption"] = "\n".join(lines)
    topic = b.get("topic", "")
    fmt = deck.get("format")
    if any(i.startswith("the visual") for i in found) and topic:
        if fmt in ("stat-card", "tweet-card"):
            card = deck.setdefault("card", {})
            card["topic"] = topic
            if fmt == "stat-card" and not _has(card.get("context", ""), b["keywords"]) and b.get("context_line"):
                card["context"] = _short(b["context_line"])
        elif fmt == "carousel":
            for s in deck.get("slides") or []:
                if isinstance(s, dict) and s.get("type") == "cover":
                    s["kicker"] = topic
                    if b.get("context_line") and not _has(s.get("subtitle", ""), b["keywords"]):
                        s["subtitle"] = _short(b["context_line"])
                    break
        elif fmt == "chart":
            ch = deck.setdefault("chart", {})
            ch["subtitle"] = f"{topic} · {ch.get('subtitle','')}".strip(" ·")
    left = issues(deck, b)                      # re-check by words only (cheap, deterministic)
    deck["context"] = {**b, "checked": "fixed: " + "; ".join(found) if not left else "STILL UNCLEAR: " + "; ".join(left)}
    if left:
        deck.setdefault("_quality_notes", []).append("Context unclear: " + "; ".join(left))
    return deck
