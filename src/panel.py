"""Reader panel: four people from Tanya's real audience read every topic and every draft
before it goes out. They judge it the way a feed is read: would I stop scrolling, would I
finish it, would I comment. The panel calibrates itself every run against the account's
real best and worst posts, so its taste follows what actually worked, with nobody tuning it.
"""
import json, os, time

# Built from Tanya's follower analytics (28 days to 20 Dec 2026): Senior 34%, Entry 27%; 10,001+ staff 29%,
# under-200-staff startups ~24%; Bengaluru 24%, Delhi NCR 18%, Mumbai 10%, Hyderabad 5%; software / IT
# services / internet 42%, financial services 12%; job titles led by software engineers 11%, product
# managers 7%, founders and co-founders 6%. Weights = rough share of the audience each persona stands for.
PERSONAS = [
    ("Arjun", 0.30, "27, SDE-2 at a 10,000+ person tech company in Bengaluru. Cares about hikes, promotions, "
              "layoffs, AI taking his work, switching jobs, money and investing. Skips news with no people in it."),
    ("Kavya", 0.20, "25, engineer at an IT services giant (TCS, Accenture style) in Hyderabad or Pune. Worried about "
              "bench time, small hikes, bonds, AI, and whether to move to a product company or abroad."),
    ("Priya", 0.20, "31, product manager at a 1,000-5,000 person internet company in Delhi NCR. Likes sharp takes on "
              "why products and companies win, careers, and office politics. Hates news recaps."),
    ("Rohan", 0.15, "33, founder of a 20-person startup in Mumbai (or one of the first hires). Cares about funding, "
              "hiring, customers, competing with giants, and what big moves mean for small players."),
    ("Meera", 0.15, "40, senior manager at a bank or fintech in Mumbai. Cares about leadership, hiring, the economy and "
              "policy that hits Indian jobs. Little time: reads only if line 1 gives her something to use or argue."),
]
PASS_SCORE = 50          # 0-100; calibrated 19 Dec: Wipro (155k views) scored 44, the flops 12-15
TOPIC_FLOOR = 50         # calibrated 19 Dec: last week's hits scored 60-70, the flops 10-28

_cache = {"t": 0, "anchors": ""}


def anchors():
    """Real best and worst posts of this account, so the panel's taste follows real results."""
    if time.time() - _cache["t"] < 3600 or os.environ.get("PYTEST_CURRENT_TEST"):
        return _cache["anchors"]
    txt = ""
    try:
        from src.performance import _rows, _num, _age_days
        _, rows = _rows()
        data = [r for _, r in rows if _num(r.get("impressions")) and _age_days(r) >= 2 and r.get("first_line")]
        data.sort(key=lambda r: _num(r["impressions"]), reverse=True)
        if len(data) >= 6:
            show = lambda r: f'- "{r["first_line"][:110]}" ({r.get("format")}): {int(_num(r["impressions"])):,} views'
            txt = ("REAL RESULTS on this account (calibrate to these):\nWorked best:\n" +
                   "\n".join(show(r) for r in data[:4]) + "\nFlopped:\n" +
                   "\n".join(show(r) for r in data[-4:]))
        try:                                    # this week's market winners and losers (weekly recap)
            from src.weekly_recap import latest
            rec = latest()
            if rec.get("anchors_top"):
                txt += ("\nTHIS WEEK IN THE NICHE (other creators):\nWorked:\n- " + "\n- ".join(rec["anchors_top"]) +
                        "\nFlopped:\n- " + "\n- ".join(rec.get("anchors_bottom") or []))
        except Exception:
            pass
    except Exception as ex:
        print(f"  panel: no anchors this time ({str(ex)[:80]})")
        _cache.update(t=time.time() - 3300)          # try again in ~5 minutes
        return _cache["anchors"]
    _cache.update(t=time.time(), anchors=txt)
    return txt


def _people():
    return "\n".join(f"- {n} (stands for {int(w*100)}% of her audience): {d}" for n, w, d in PERSONAS)


def _weighted(scores):
    """scores: {name: value}; weighted by audience share, unknown names ignored."""
    w = {n: wt for n, wt, _ in PERSONAS}
    pairs = [(w[k], float(v)) for k, v in scores.items() if k in w and isinstance(v, (int, float))]
    tot = sum(a for a, _ in pairs)
    return sum(a * v for a, v in pairs) / tot if tot else None


def _chat(user):
    from src import write                     # looked up at call time (tests swap it)
    return write.chat_json("You simulate real LinkedIn readers honestly. Most posts bore them. Reply only JSON.",
                     user, temperature=0.4, role="strict", effort="low", max_tokens=1800)


def score_topics(cands):
    """Return a 0-100 interest score per candidate angle (same order)."""
    lines = "\n".join((f"{i}. HOOK: {a.get('headline','')} | WHO FEELS IT: {a.get('who_feels_it') or a.get('reader_stakes') or '-'}"
                       f" | SURPRISE: {a.get('shocking_truth') or a.get('data_hook') or '-'}")[:380]
                      for i, a in enumerate(cands))
    out = _chat(f"""READERS:
{_people()}

{anchors()}

Each reader sees a post about each topic below in their feed. For each topic, each reader gives
"stop": 0-10, how likely they are to stop scrolling and read it. Judge the hook, whether it is about
people like them, and whether the surprise is real. Be harsh: a hook with no tension, stakes framed
around a company instead of people, or a foreign story with no link to their life is 0-3.

TOPICS:
{lines}

Return {{"topics":[{{"i":0,"scores":{{"Arjun":0,"Kavya":0,"Priya":0,"Rohan":0,"Meera":0}},"why":"one line",
"needs":"what the post MUST show for these readers to care (the person, the surprise, the question), one line",
"avoid":"what would make them scroll past, one line"}}]}}""")
    res = [None] * len(cands)
    for t in (out or {}).get("topics", []):
        i, sc = t.get("i"), t.get("scores") or {}
        avg = _weighted(sc)
        if isinstance(i, int) and 0 <= i < len(cands) and avg is not None:
            res[i] = round(10 * avg)
            cands[i]["panel_topic"] = {"score": res[i], "why": t.get("why", "")}
            if t.get("needs") or t.get("avoid"):
                cands[i]["reader_brief"] = {"needs": str(t.get("needs", ""))[:200], "avoid": str(t.get("avoid", ""))[:200]}
    return res


def sharpen(ranked, top=3, per=3):
    """Angle selection: for the top stories, write several angles (hook, who feels it, surprise),
    let the panel score them all, keep each story's best angle, then rank the stories by it."""
    from src import write
    from src.hooks import KIT
    heads = ranked[:top]
    listing = "\n".join(f"{i}. {a.get('headline','')} | story: {a.get('why_now','')} | fact: {a.get('data_hook','')}"[:400]
                        for i, a in enumerate(heads))
    out = write.chat_json("You are a sharp LinkedIn editor for Indian professionals. Reply only JSON.", f"""{KIT}

AUDIENCE:
{_people()}

For EACH story below write {per} genuinely different angles (different hook type and different person
who feels it). Use only facts in the story line; never invent numbers. "who_feels_it" names a real
group of people (e.g. 'engineers at Indian AR startups', 'Wipro managers up for promotion'), never the
reader names above, and the link to them must be true, not forced. If a story has no honest link to
people like this audience, give it fewer, weaker angles rather than inventing one.

STORIES:
{listing}

Return {{"angles":[{{"i":0,"headline":"the hook line, max 12 words","hook_type":"...",
"who_feels_it":"...","shocking_truth":"...","my_read":"Tanya's deeper point in one line"}}]}}""",
        temperature=0.8, role="creative", max_tokens=3000)
    alts = []
    import re as _re
    nums = lambda t: set(_re.findall(r"\d+(?:[.,]\d+)?", str(t)))
    for x in (out or {}).get("angles", []):
        i = x.get("i")
        if isinstance(i, int) and 0 <= i < len(heads) and x.get("headline"):
            src_txt = " ".join(str(heads[i].get(k, "")) for k in ("headline", "why_now", "data_hook", "shocking_truth"))
            new_txt = " ".join(str(x.get(k, "")) for k in ("headline", "shocking_truth", "my_read"))
            if not nums(new_txt) <= nums(src_txt):        # 23 Dec RCA: invented 'Rockstar -5%, installs +14%'
                print(f"  panel: dropped an angle with numbers not in the story: {x.get('headline','')[:60]}")
                continue
            alts.append(dict(heads[i], **{k: x[k] for k in ("headline", "hook_type", "who_feels_it",
                                                           "shocking_truth", "my_read") if x.get(k)},
                             _story=i, original_headline=heads[i].get("headline")))
    pool = [dict(a, _story=i) for i, a in enumerate(heads)] + alts
    scores = score_topics(pool)
    best = {}
    for a, sc in zip(pool, scores):
        if sc is None:
            continue
        k = a["_story"]
        if k not in best or sc > best[k][0]:
            best[k] = (sc, a)
    picked = []
    for k, a in enumerate(heads):
        sc, b = best.get(k, (None, a))
        b = dict(b); b.pop("_story", None)
        picked.append((sc, k, b))
    keep = [x for x in picked if x[0] is None or x[0] >= TOPIC_FLOOR] or picked
    keep.sort(key=lambda x: (-(x[0] if x[0] is not None else 50), x[1]))
    print("  panel angles: " + " || ".join(f"{sc} {b.get('headline','')[:50]}" for sc, _, b in keep))
    return [b for _, _, b in keep] + ranked[top:]


def rank_topics(ranked):
    """Re-rank the strategist's picks by the panel. Never empties the list."""
    try:
        scores = score_topics(ranked)
    except Exception as ex:
        print(f"  panel: topic scoring skipped ({ex})")
        return ranked
    if not any(s is not None for s in scores):
        return ranked
    pos = {id(a): k for k, a in enumerate(ranked)}
    keep = [a for a, s in zip(ranked, scores) if s is None or s >= TOPIC_FLOOR] or ranked
    keep.sort(key=lambda a: (-(a.get("panel_topic") or {}).get("score", 50), pos[id(a)]))
    print("  panel topics: " + ", ".join(f"{(a.get('panel_topic') or {}).get('score','?')} {a.get('headline','')[:40]}" for a in keep))
    return keep


def _body(deck):
    return {k: deck.get(k) for k in ("caption", "card", "poll", "slides") if deck.get(k)}


def review(deck):
    body = _body(deck)
    preview = str(deck.get("caption", ""))[:210]
    card = (deck.get("card") or {}).get("text") if isinstance(deck.get("card"), dict) else ""
    out = _chat(f"""READERS:
{_people()}

{anchors()}

In the feed each reader first sees only this preview{' and the image card' if card else ''}:
PREVIEW: {preview}
{('CARD: ' + str(card)) if card else ''}

If they click 'more' they read the full post:
{json.dumps(body, ensure_ascii=False)[:3500]}

For each reader give, 0-10: "stop" (stop scrolling on the preview), "finish" (read to the end),
"act" (comment, repost or follow). Plus "confused": true if any line lost them, and "note": the ONE
thing that bored or lost them (or what hooked them). Be honest and harsh, like real people.
Also check the post as a whole: "hook" (line 1 creates tension), "people" (by line 3 it is clear which
ordinary people feel this, not just a company), "surprise" (a true fact that makes you go 'wait, what?'),
"voice" (it reads like one specific person with a stance, not a generic AI summary or news recap).
Return {{"readers":[{{"name":"Arjun","stop":0,"finish":0,"act":0,"confused":false,"note":"..."}}],
"checks":{{"hook":true,"people":true,"surprise":true,"voice":true}},
"fix": "the single most important change that would make more of them stop and read"}}""")
    rs = [r for r in (out or {}).get("readers", []) if isinstance(r, dict)]
    if not rs:
        raise ValueError("panel returned nothing")
    num = lambda r, k: float(r.get(k) or 0)
    per = {r.get("name"): 5 * num(r, "stop") + 3 * num(r, "finish") + 2 * num(r, "act") for r in rs}
    score = round(_weighted(per) if _weighted(per) is not None else sum(per.values()) / len(per))
    confused = [r.get("name") for r in rs if r.get("confused")]
    checks = (out or {}).get("checks") or {}
    missing = [k for k in ("hook", "people", "surprise", "voice") if checks.get(k) is False]
    avg = lambda k: _weighted({r.get("name"): num(r, k) for r in rs}) or 0
    return {"score": score, "passed": score >= PASS_SCORE and len(confused) <= 1 and not missing and avg("finish") >= 4,
            "stop": round(avg("stop"), 1), "finish": round(avg("finish"), 1),
            "missing": missing,
            "confused": confused, "notes": {r.get("name"): str(r.get("note", ""))[:140] for r in rs},
            "fix": str((out or {}).get("fix", ""))[:300]}


def gate(deck, angle=None):
    """Review the draft; if the panel isn't hooked, rewrite once with their notes and keep the better one."""
    first = review(deck)
    deck["panel"] = first
    print(f"  panel: {first['score']}/100 {'pass' if first['passed'] else 'FAIL'} {first['fix'][:90]}")
    if first["passed"]:
        return deck
    from src import write
    body = _body(deck)
    # Readers who don't stop, or who stop and finish but miss the hook/people/surprise, have an OPENING
    # problem: fix only lines 1-3 (small, cheap). A full rewrite only when they stop but don't finish.
    if first.get("stop", 0) < 5 or first.get("finish", 0) >= 5:
        new = _fix_opening(deck, first)
        if new is not None:
            return _keep_better(deck, new, first)
    out = write.chat_json(write.system_write(), f"""Four real readers read this draft and were not hooked (score {first['score']}/100).
What they said: {json.dumps(first['notes'], ensure_ascii=False)}
Most important fix: {first['fix']}
Missing: {', '.join(first.get('missing') or []) or 'nothing'}

{__import__('src.hooks', fromlist=['KIT']).KIT}
{__import__('src.hooks', fromlist=['VOICE']).VOICE}

DRAFT (JSON): {json.dumps(body, ensure_ascii=False)}

Rewrite it so a busy Indian professional stops scrolling on line 1 and reads to the end:
- line 1 carries the tension or the stake (who wins, who loses, what changes for people like them);
- cut background they don't need; place any foreign story in Indian terms only if the link is real;
- keep every fact and number exactly; never invent a link to the reader's EMI, job or salary;
- same keys, same format; caption under 1,000 characters.
Return {{"post": {{same keys as the draft}}}}""", temperature=0.6, role="creative", max_tokens=2500)
    new = (out or {}).get("post")
    if not isinstance(new, dict):
        return deck
    cand = dict(deck)
    for k, v in new.items():
        if k in body and v:
            cand[k] = v
    return _keep_better(deck, cand, first)


def _fix_opening(deck, first):
    """Rewrite only what the feed shows: the first three caption lines and the card's top line."""
    from src import write
    cap = str(deck.get("caption", ""))
    lines = cap.split("\n")
    head, rest = "\n".join(lines[:3]), "\n".join(lines[3:])
    card = deck.get("card") if isinstance(deck.get("card"), dict) else None
    out = write.chat_json(write.system_write(), f"""Readers scrolled past this post's opening (score {first['score']}/100).
What they said: {json.dumps(first['notes'], ensure_ascii=False)}
Missing: {', '.join(first.get('missing') or []) or 'nothing'}. Most important fix: {first['fix']}

{__import__('src.hooks', fromlist=['KIT']).KIT}
{__import__('src.hooks', fromlist=['VOICE']).VOICE}

OPENING (first 3 lines): {head}
{('CARD TOP LINE: ' + str(card.get('headline') or '')) if card else ''}
REST OF THE POST (do not change, for context only): {rest[:1200]}

Rewrite ONLY the opening{' and the card top line' if card else ''}. Keep every fact and number; never invent a link to
the reader's EMI, job or salary. Return {{"opening": "3 short lines"{', "card_headline": "max 12 words"' if card else ''}}}""",
        temperature=0.6, role="creative", max_tokens=600)
    op = (out or {}).get("opening")
    if not isinstance(op, str) or not op.strip():
        return None
    cand = dict(deck, caption=op.strip() + ("\n" + rest if rest else ""))
    if card and (out or {}).get("card_headline"):
        cand["card"] = dict(card, headline=str(out["card_headline"]).strip())
    return cand


def _keep_better(deck, cand, first):
    second = review(cand)
    print(f"  panel after rewrite: {second['score']}/100")
    if second["score"] > first["score"]:
        cand["panel"] = second
        cand.setdefault("_quality_notes", []).append(f"reader panel rewrite {first['score']}->{second['score']}")
        return cand
    deck.setdefault("_quality_notes", []).append(f"reader panel {first['score']}/100: {first['fix'][:120]}")
    return deck
