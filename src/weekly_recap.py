"""Weekly recap: what worked THIS week, so next week's posts follow the market, not last month.

Runs once a week (first job1 run on Monday, or by hand: python -m src.weekly_recap).
1. Tanya's own posts of the last 7 days, with their numbers.
2. Top posts in her niche this week (LinkedIn post search through Apify; no LinkedIn login,
   her account is never used).
3. The weak posts of the same top creators: comparing a creator's best and worst posts controls
   for follower count, so the difference is the content, not the audience size.
The findings are saved as '__weekly_recap__' and fed to the topic picker, the writer and the
reader panel for the next 7 days. Without an APIFY_TOKEN, steps 2-3 are skipped and the recap
uses her own posts only.
"""
import datetime, json, re, statistics, time
import requests
import config

RECAP_ID = "__weekly_recap__"
ACTOR = "harvestapi~linkedin-post-search"
# the main topic, as people search it (about 30 posts each, ~300 posts a week, roughly $0.5)
QUERIES = ["layoffs India", "salary hike India", "appraisal", "CTC in-hand salary", "Indian IT jobs",
           "startup founder India", "job switch", "work culture India", "AI jobs engineers India",
           "notice period"]
PER_QUERY = 30
TOP_CREATORS = 5
CREATOR_QUERY = "work OR job OR salary OR career OR company OR startup"
EMOJI = re.compile("[\U0001F300-\U0001FAFF\u2600-\u27BF\u2B50\u2705\u274C]")


# ------------------------------------------------------------------ data
def _apify(payload, timeout=280):
    token = config.get("APIFY_TOKEN")
    if not token:
        return None
    r = requests.post(f"https://api.apify.com/v2/acts/{ACTOR}/run-sync-get-dataset-items",
                      params={"token": token, "timeout": timeout - 20}, json=payload, timeout=timeout)
    r.raise_for_status()
    out = r.json()
    return out if isinstance(out, list) else []


def _post(x):
    e = x.get("engagement") or {}
    a = x.get("author") or {}
    text = str(x.get("content") or "")
    return {"text": text, "url": x.get("linkedinUrl", ""), "author": a.get("name", ""),
            "author_url": a.get("linkedinUrl", ""), "headline": str(a.get("info") or "")[:90],
            "likes": int(e.get("likes") or 0), "comments": int(e.get("comments") or 0),
            "shares": int(e.get("shares") or 0)}


def score(p):
    return p["likes"] + 3 * p["comments"] + 4 * p["shares"]


def market_posts():
    raw = _apify({"searchQueries": QUERIES, "postedLimit": "week", "sortBy": "relevance",
                  "maxPosts": PER_QUERY})
    if raw is None:
        return None
    seen, out = set(), []
    for x in raw:
        p = _post(x)
        key = p["text"][:80]
        if len(p["text"]) < 150 or key in seen or re.search(r"\b(we'?re hiring|apply now|comment .?interested)", p["text"], re.I):
            continue                       # job ads and 'comment interested' bait teach nothing
        seen.add(key)
        out.append(p)
    return out


def creator_posts(posts):
    """Recent posts of this week's top creators, good and bad."""
    by = {}
    for p in sorted(posts, key=score, reverse=True):
        if p["author_url"] and p["author_url"] not in by:
            by[p["author_url"]] = p["author"]
        if len(by) >= TOP_CREATORS:
            break
    if not by:
        return {}
    raw = _apify({"searchQueries": [CREATOR_QUERY], "authorUrls": list(by), "postedLimit": "month",
                  "sortBy": "date", "maxPosts": 60}) or []
    groups = {}
    for x in raw:
        p = _post(x)
        if len(p["text"]) >= 150:
            groups.setdefault(p["author"] or p["author_url"], []).append(p)
    return {k: sorted(v, key=score, reverse=True) for k, v in groups.items() if len(v) >= 3}


def own_posts(days=7):
    from src.performance import _rows, _num
    _, rows = _rows()
    cut = datetime.date.today() - datetime.timedelta(days=days)
    out = []
    for _, r in rows:
        try:
            d = datetime.date.fromisoformat(str(r.get("date"))[:10])
        except ValueError:
            continue
        if d >= cut:
            out.append({"date": d.isoformat(), "format": r.get("format"), "first_line": r.get("first_line") or r.get("note"),
                        "impressions": _num(r.get("impressions")), "reactions": _num(r.get("reactions")),
                        "comments": _num(r.get("comments")), "panel": r.get("panel_score")})
    return out


# ------------------------------------------------------------------ features
def features(text):
    lines = [l.strip() for l in text.split("\n") if l.strip() and l.strip() != "\u200b"]
    words = text.split()
    n = max(len(words), 1)
    return {
        "chars": len(text),
        "first_person_per_100w": round(100 * len(re.findall(r"\b(I|I'm|I've|I'd|my|me)\b", text)) / n, 2),
        "you_per_100w": round(100 * len(re.findall(r"\b(you|your|you're)\b", text, re.I)) / n, 2),
        "story": bool(re.search(r"\b(he|she) (said|told|was|had|lost|got)\b|\byears? at\b|\bI (met|heard|asked|was|joined|left|quit)\b", text, re.I)),
        "hashtags": len(re.findall(r"#\w+", text)),
        "emoji": len(EMOJI.findall(text)),
        "bullets": sum(1 for l in lines if re.match(r"^([•\-–→✅❌▪*]|\d+[.)])", l)),
        "numbers_per_100w": round(100 * len(re.findall(r"\d[\d,.]*", text)) / n, 2),
        "rupees": bool(re.search(r"₹|LPA|lakh|crore", text, re.I)),
        "ends_with_question": "?" in " ".join(lines[-2:]),
        "first_line_words": len((lines[0] if lines else "").split()),
    }


def compare(top, bottom):
    keys = features("x").keys()
    def summ(group):
        fs = [features(p["text"]) for p in group]
        return {k: (round(statistics.median(f[k] for f in fs), 2) if not isinstance(fs[0][k], bool)
                    else round(sum(f[k] for f in fs) / len(fs), 2)) for k in keys} if fs else {}
    return {"top": summ(top), "bottom": summ(bottom)}


def _line(p):
    first = next((l.strip() for l in p["text"].split("\n") if l.strip()), "")[:140]
    return f'{p["likes"]} likes, {p["comments"]} comments | {first}'


# ------------------------------------------------------------------ recap
def build():
    own = own_posts()
    market = market_posts()
    creators = creator_posts(market) if market else {}
    # rank in code so the model can't misread the numbers (24 Dec: it called a 52-view poll a winner)
    own = sorted(own, key=lambda r: r.get("impressions") or 0, reverse=True)
    for r in own:
        v = r.get("impressions") or 0
        r["verdict"] = "worked" if v >= 3000 else ("weak" if v < 1000 else "middling")
    data = {"own_week": own,
            "own_rule": "Judge her posts ONLY by impressions (views). Engagement rate on under 1,000 views is noise."}
    if market:
        ranked = sorted(market, key=score, reverse=True)
        q = max(5, len(ranked) // 4)
        top, bottom = ranked[:q], ranked[-q:]
        data["market"] = {"n": len(ranked), "features": compare(top, bottom),
                          "top_examples": [_line(p) for p in ranked[:8]],
                          "bottom_examples": [_line(p) for p in ranked[-6:]],
                          "top_texts": [p["text"][:900] for p in ranked[:4]]}
    if creators:
        best = [v[0] for v in creators.values()]
        worst = [v[-1] for v in creators.values()]
        data["creators"] = {"features_best_vs_worst": compare(best, worst),
                            "pairs": [{"creator": k, "best": _line(v[0]), "worst": _line(v[-1])}
                                      for k, v in creators.items()]}
    from src.llm import chat_json
    from src.schedule import MAIN_TOPIC
    out = chat_json("You are a LinkedIn content analyst. Reply only JSON. Every claim must be backed by the data given.",
                    f"""Weekly recap for Tanya Gupta (growth and product person, ~9,100 followers, mostly Indian
engineers and product managers). Her main topic: {MAIN_TOPIC}.

DATA FOR THE LAST 7 DAYS (features: median or share of posts; 'top' vs 'bottom' quarter by engagement;
'creators' compares the SAME creator's best and worst post, so follower count is held constant):
{json.dumps(data, ensure_ascii=False)[:14000]}

Write next week's playbook. Rules:
- Only claim what the data shows; say 'not enough data' when a sample is under 8 posts.
- Her posts: a hook or angle 'works' only if its post has verdict 'worked'; never call a 'weak' post good.
- Market: 'top' and 'bottom' are by engagement; the creator pairs are the fairest evidence.
- Quote real first lines (max 15 words) as examples.
- Separate ANGLE (what the post is about and why people care) from STYLE (how it is written).
- Do NOT recommend formats (poll, video, carousel, card): the weekly plan fixes formats. Advise how to
  write and what to write about.
Return JSON: {{"angles_working": ["max 4, each with a quoted example"],
"angles_failing": ["max 3, each with a quoted example"],
"hooks_working": ["max 4 hook patterns with a quoted first line"],
"style_working": ["max 4, each tied to a number in the data"],
"style_failing": ["max 3, each tied to a number in the data"],
"topics_rising": ["max 5 specific topics people engaged with this week"],
"her_week": "2 lines: how her posts did and the main reason, vs the market",
"do_next_week": ["max 4 concrete instructions for the writer"]}}""",
                    temperature=0.2, role="strict", max_tokens=2200)
    if not isinstance(out, dict) or not out.get("do_next_week"):
        raise ValueError("recap model returned nothing usable")
    week = datetime.date.today().isocalendar()
    rec = {"id": RECAP_ID, "stage": "meta", "week": f"{week[0]}-W{week[1]:02d}",
           "made": datetime.date.today().isoformat(), "recap": out,
           "market_n": (data.get("market") or {}).get("n", 0), "creators_n": len(creators),
           "anchors_top": (data.get("market") or {}).get("top_examples", [])[:4],
           "anchors_bottom": (data.get("market") or {}).get("bottom_examples", [])[:4]}
    from src import state
    state.save_raw(rec)
    _cache.update(t=time.time(), rec=rec)
    return rec


_cache = {}


def latest():
    """The saved recap, read at most once an hour per run (the writer asks for it many times)."""
    if _cache and time.time() - _cache.get("t", 0) < 3600:
        return _cache["rec"]
    import os
    if os.environ.get("PYTEST_CURRENT_TEST") and not _cache.get("allow_test"):
        return {}
    try:
        from src import state
        rec = state.load_raw(RECAP_ID) or {}
    except Exception:
        rec = {}
    _cache.update(t=time.time(), rec=rec)
    return rec


def for_writer(max_chars=1100):
    """The part of the recap the writer and topic picker should follow (empty if older than 10 days)."""
    rec = latest()
    r = rec.get("recap") or {}
    try:
        age = (datetime.date.today() - datetime.date.fromisoformat(rec.get("made", ""))).days
    except ValueError:
        return ""
    if not r or age > 10:
        return ""
    parts = [("THIS WEEK ON LINKEDIN (weekly recap " + rec.get("made", "") + "; follow it over older habits):")]
    for k, label in (("do_next_week", "Do"), ("hooks_working", "Hooks working"), ("angles_working", "Angles working"),
                     ("style_working", "Style working"), ("style_failing", "Avoid"), ("topics_rising", "Topics rising")):
        if r.get(k):
            parts.append(f"{label}: " + " | ".join(map(str, r[k])))
    return "\n".join(parts)[:max_chars]


def due(day=None):
    """Once per ISO week, on its first job1 run (normally Monday)."""
    day = day or datetime.date.today()
    w = day.isocalendar()
    rec = latest()
    if rec.get("week") != f"{w[0]}-W{w[1]:02d}":
        return True
    # this week's recap had no market data, and a token is there now: redo it (once a day at most)
    return not rec.get("market_n") and bool(config.get("APIFY_TOKEN")) and rec.get("made") != day.isoformat()


def run(notify=True):
    from src.notify import tg_send
    try:
        rec = build()
    except Exception as ex:
        print(f"  WARN weekly recap failed: {ex}")
        return None
    r = rec["recap"]
    src = (f"{rec['market_n']} niche posts and {rec['creators_n']} top creators" if rec["market_n"]
           else "your own posts only (add APIFY_TOKEN to also read the market)")
    if notify:
        tg_send("📊 Weekly recap (" + src + ")\n" + str(r.get("her_week", "")) +
                "\n\n✅ Working now:\n• " + "\n• ".join((r.get("hooks_working") or [])[:2] + (r.get("angles_working") or [])[:2]) +
                "\n\n❌ Not working:\n• " + "\n• ".join((r.get("angles_failing") or [])[:2] + (r.get("style_failing") or [])[:1]) +
                "\n\n➡️ Next week:\n• " + "\n• ".join((r.get("do_next_week") or [])[:4]), silent=True)
    print(f"  weekly recap saved for {rec['week']} from {src}")
    return rec


if __name__ == "__main__":
    run()
