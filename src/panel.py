"""Reader panel: four people from Tanya's real audience read every topic and every draft
before it goes out. They judge it the way a feed is read: would I stop scrolling, would I
finish it, would I comment. The panel calibrates itself every run against the account's
real best and worst posts, so its taste follows what actually worked, with nobody tuning it.
"""
import json, os, time

PERSONAS = [
    ("Arjun", "29, software engineer at a Bengaluru product company. Cares about his job, pay, "
              "layoffs, AI at work, switching jobs, money and investing. Skips global tech news that "
              "doesn't touch India or his career."),
    ("Meera", "41, senior manager at a bank in Mumbai. Cares about leadership, hiring, careers, "
              "the economy, policy that hits Indian companies. Has little time; reads only if line 1 "
              "promises something she can use or argue about."),
    ("Rohan", "34, startup founder in Gurugram. Cares about business models, funding, D2C, fintech, "
              "why companies win or die. Hates news recaps; wants a sharp, non-obvious take."),
    ("Sunita", "55, smart non-tech reader in Pune, a teacher. Reads LinkedIn for interesting stories. "
               "Gets lost in jargon, US sports, or foreign context she can't place. A good story still "
               "pulls her in even if it isn't about her."),
]
PASS_SCORE = 40          # 0-100; calibrated 19 Dec: Wipro (155k views) scored 44, the flops 12-15
TOPIC_FLOOR = 45         # calibrated 19 Dec: last week's hits scored 60-70, the flops 10-28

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
    except Exception as ex:
        print(f"  panel: no anchors this time ({str(ex)[:80]})")
        _cache.update(t=time.time() - 3300)          # try again in ~5 minutes
        return _cache["anchors"]
    _cache.update(t=time.time(), anchors=txt)
    return txt


def _people():
    return "\n".join(f"- {n}: {d}" for n, d in PERSONAS)


def _chat(user):
    from src import write                     # looked up at call time (tests swap it)
    return write.chat_json("You simulate real LinkedIn readers honestly. Most posts bore them. Reply only JSON.",
                     user, temperature=0.4, role="strict", effort="low", max_tokens=1800)


def score_topics(cands):
    """Return a 0-100 interest score per candidate angle (same order)."""
    lines = "\n".join(f"{i}. {a.get('headline','')} | {a.get('angle') or a.get('why_it_matters') or ''}"[:260]
                      for i, a in enumerate(cands))
    out = _chat(f"""READERS:
{_people()}

{anchors()}

Each reader sees a post about each topic below in their feed. For each topic, each reader gives
"stop": 0-10, how likely they are to stop scrolling and read it. Be harsh: foreign news with no
Indian or career stake, or a recap with no tension, is 0-3 for most of them.

TOPICS:
{lines}

Return {{"topics":[{{"i":0,"scores":{{"Arjun":0,"Meera":0,"Rohan":0,"Sunita":0}},"why":"one line"}}]}}""")
    res = [None] * len(cands)
    for t in (out or {}).get("topics", []):
        i, sc = t.get("i"), t.get("scores") or {}
        vals = [float(v) for v in sc.values() if isinstance(v, (int, float))]
        if isinstance(i, int) and 0 <= i < len(cands) and vals:
            res[i] = round(10 * sum(vals) / len(vals))
            cands[i]["panel_topic"] = {"score": res[i], "why": t.get("why", "")}
    return res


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
Return {{"readers":[{{"name":"Arjun","stop":0,"finish":0,"act":0,"confused":false,"note":"..."}}],
"fix": "the single most important change that would make more of them stop and read"}}""")
    rs = [r for r in (out or {}).get("readers", []) if isinstance(r, dict)]
    if not rs:
        raise ValueError("panel returned nothing")
    num = lambda r, k: float(r.get(k) or 0)
    score = round(sum(5 * num(r, "stop") + 3 * num(r, "finish") + 2 * num(r, "act") for r in rs) / len(rs))
    confused = [r.get("name") for r in rs if r.get("confused")]
    return {"score": score, "passed": score >= PASS_SCORE and len(confused) <= 1,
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
    out = write.chat_json(write.system_write(), f"""Four real readers read this draft and were not hooked (score {first['score']}/100).
What they said: {json.dumps(first['notes'], ensure_ascii=False)}
Most important fix: {first['fix']}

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
    second = review(cand)
    print(f"  panel after rewrite: {second['score']}/100")
    if second["score"] > first["score"]:
        cand["panel"] = second
        cand.setdefault("_quality_notes", []).append(f"reader panel rewrite {first['score']}->{second['score']}")
        return cand
    deck.setdefault("_quality_notes", []).append(f"reader panel {first['score']}/100: {first['fix'][:120]}")
    return deck
