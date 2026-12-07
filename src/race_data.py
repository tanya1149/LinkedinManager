"""
Data race (Wednesday, every second week): find a real time series for a story and turn it
into a race spec for src/race.py. Nothing is invented:

  1. the AI names the metric, the players, and where a history table lives (Wikipedia + the
     news the normal research step already read),
  2. it extracts dated values WITH an exact quote from a source,
  3. a value is kept only if that quote really is in the source text, contains the number and
     sits near the player's name,
  4. not enough clean data (3+ players, 15+ points, 3+ years) -> None, and the day falls back
     to the normal one-picture post.
"""
import re, json, time, datetime, requests
from src.llm import chat_json

MIN_PLAYERS, MIN_POINTS, MIN_YEARS = 3, 15, 3.0
UA = {"User-Agent": "LinkedInManager/1.0 (research bot)"}


def _wiki_tables(title):
    """Plain text of a Wikipedia page, tables kept as 'cell | cell' rows."""
    try:
        r = requests.get("https://en.wikipedia.org/w/api.php", headers=UA, timeout=25, params={
            "action": "parse", "page": title, "prop": "text", "format": "json", "redirects": 1})
        html = r.json()["parse"]["text"]["*"]
    except Exception:
        return ""
    html = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", html, flags=re.S)
    html = re.sub(r"<sup[^>]*>.*?</sup>", "", html, flags=re.S)
    html = re.sub(r"</t[dh]>", " | ", html); html = re.sub(r"</tr>|<br\s*/?>|</p>|</li>", "\n", html)
    txt = re.sub(r"<[^>]+>", " ", html)
    txt = re.sub(r"&nbsp;|&#160;", " ", txt); txt = re.sub(r"&amp;", "&", txt)
    return re.sub(r"[ \t]+", " ", txt)


def _norm(s): return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def _num(v):
    m = re.search(r"-?\d[\d,]*\.?\d*", str(v or ""))
    return float(m.group(0).replace(",", "")) if m else None


def _t(period):
    """'2019-04' / 'Apr 2019' / '2019' / 'FY2019' -> decimal year (mid-month / mid-year)."""
    s = str(period or "").strip()
    m = re.match(r"(\d{4})-(\d{1,2})", s)
    if m: return int(m.group(1)) + (int(m.group(2)) - 0.5) / 12
    for i, mon in enumerate(["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"]):
        m = re.search(mon + r"[a-z]*\.?\s*,?\s*(\d{4})", s.lower())
        if m: return int(m.group(1)) + (i + 0.5) / 12
    m = re.search(r"(\d{4})", s)
    return int(m.group(1)) + 0.5 if m else None


def verify_point(p, sources):
    """The quote must be in the source, carry the value, and mention the player near it."""
    src = sources.get(str(p.get("source")))
    if not src: return False
    text, q = _norm(src["text"]), _norm(p.get("quote"))
    if len(q) < 4 or q not in text: return False
    v = _num(p.get("value"))
    if v is None: return False
    digits = [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*\.?\d*", q)]
    if not any(abs(d - v) < 1e-6 for d in digits): return False
    name = _norm(p.get("entity")).split(" ")[0]
    i = text.find(q)
    window = text[max(0, i - 400): i + len(q) + 400]
    return bool(name) and name in window


def plan(angle):
    return chat_json("You are a data journalist. Reply only JSON.", f"""Story: {angle.get('headline')}
Context: {angle.get('why_now','')} | {angle.get('my_read','')}

We want a 30-second 'bar chart race' video: the same metric for 3-8 players over 3+ years,
from official/public data (regulators, company filings, government statistics).
Return JSON: {{"possible": true/false, "metric": "e.g. share of domestic air passengers",
"unit": "% or a short unit like ' cr' or '' ", "scope": "region/market, e.g. India or worldwide", "players": ["..."], "highlight": "the player the story is about",
"wikipedia_pages": ["exact English Wikipedia page titles likely to contain a yearly or monthly table of this metric"],
"why": "one line"}}
Prefer the scope where data is actually published; if the story is about India but only worldwide data
is likely, set scope to worldwide and say so in why.
Say possible=false if no such long, comparable series is likely to exist.""",
                     temperature=0.2, role="strict", effort="low", max_tokens=700)


def _relevant(text, players, limit=12000):
    """Only the lines/rows that name a player AND hold a number (tables can sit deep in a page)."""
    keys = [p.lower().split()[0] for p in players if p]
    keep = [ln.strip() for ln in re.split(r"\n+|(?<=[.!?])\s+(?=[A-Z])", text)
            if re.search(r"\d", ln) and any(k in ln.lower() for k in keys)]
    out = "\n".join(keep)
    return out[:limit]


def extract(sources, pl):
    blocks = "\n\n".join(f"[{k}] {v['title']}\n{_relevant(v['text'], pl.get('players', []))}" for k, v in sources.items())
    out = chat_json("You extract data points. Reply only JSON.", f"""Metric: {pl['metric']} (unit: {pl.get('unit','')}). Scope: {pl.get('scope','')} ONLY (ignore other regions)
Players: {', '.join(pl.get('players', []))}

SOURCES:
{blocks}

List every dated value of this metric for these players that the sources state.
For each: entity, period ("YYYY-MM" or "YYYY"), value (number only), source ("S1"...), quote
(the exact text from that source, copied character for character, that contains the value; for a
table row copy the row text). Do NOT compute, estimate or convert anything.
Return JSON: {{"points": [{{"entity":"","period":"","value":0,"source":"S1","quote":""}}]}}""",
                     temperature=0, role="strict", effort="medium", max_tokens=6000)
    return (out or {}).get("points", []) if isinstance(out, dict) else []


def build_spec(angle):
    """A verified race spec, or None (then the day falls back to the normal post)."""
    t0 = time.time()
    pl = plan(angle)
    if not isinstance(pl, dict) or not pl.get("possible"):
        print(f"  race: not possible ({(pl or {}).get('why','')})"); return None
    sources = {}
    for title in (pl.get("wikipedia_pages") or [])[:4]:
        txt = _wiki_tables(title)
        if len(txt) > 500:
            sources[f"S{len(sources)+1}"] = {"title": f"Wikipedia: {title}", "url": f"https://en.wikipedia.org/wiki/{title.replace(' ', '_')}", "text": txt}
    try:
        from src.research import fetch_text
        for s in ((angle.get("research") or {}).get("sources") or [])[:6]:
            txt = fetch_text(s["url"])
            if len(txt) > 400:
                sources[f"S{len(sources)+1}"] = {"title": f"{s.get('publisher','')}: {s.get('title','')}", "url": s["url"], "text": txt}
    except Exception as ex:
        print(f"  race: news fetch skipped ({ex})")
    if not sources:
        print("  race: no sources"); return None
    raw = extract(sources, pl)
    good = [p for p in raw if verify_point(p, sources) and _t(p.get("period"))]
    series, used = {}, set()
    for p in good:
        series.setdefault(p["entity"].strip(), {})[round(_t(p["period"]), 3)] = _num(p["value"])
        used.add(str(p["source"]))
    series = {n: sorted(v.items()) for n, v in series.items() if len(v) >= 2}
    pts = sum(len(v) for v in series.values())
    ts = [t for v in series.values() for t, _ in v]
    span = (max(ts) - min(ts)) if ts else 0
    print(f"  race: {len(raw)} extracted, {len(good)} verified, {len(series)} players, {pts} points, "
          f"{span:.1f} years, {time.time()-t0:.0f}s")
    if len(series) < MIN_PLAYERS or pts < MIN_POINTS or span < MIN_YEARS:
        return None
    hl = pl.get("highlight") if pl.get("highlight") in series else max(series, key=lambda n: len(series[n]))
    facts = "\n".join(f"{n}: " + ", ".join(f"{t:.2f}={v:g}" for t, v in s) for n, s in series.items())
    txt = chat_json("You write tight on-screen text for a data video. Reply only JSON.", f"""Story: {angle.get('headline')}
Metric: {pl['metric']} ({pl.get('unit','')}). Followed player: {hl}
VERIFIED DATA (decimal year = value):
{facts}

Return JSON: {{"tag":"TOPIC · REGION · YYYY–YY (max 28 chars, caps)",
"title_lead":"1-2 words, usually the followed player","title_rest":"2-4 words, a hook (question allowed)",
"subtitle":"what the bars measure, max 55 chars",
"events":[[decimal_year,"max 55 chars, states only what the data above shows",true]],  (2-5 events, true = slow down)
"outro":["line 1 max 32 chars","line 2 max 32 chars, the twist","short question max 26 chars"],
"caption":"500-900 chars, spoken, line 1 names the subject, line 2 the context, ends on a stance or real question, numbers ONLY from the data above, max 1 hashtag"}}""",
                     temperature=0.4, role="creative", effort="medium", max_tokens=2000)
    if not isinstance(txt, dict): return None
    src_line = "Source: " + ", ".join(sorted({sources[k]['title'].split(':')[0] for k in used}))[:120] + "."
    spec = {"tag": str(txt.get("tag", ""))[:30], "title_lead": str(txt.get("title_lead", hl))[:18],
            "title_rest": str(txt.get("title_rest", ""))[:24], "subtitle": str(txt.get("subtitle", pl["metric"]))[:60],
            "unit": pl.get("unit", "%"), "highlight": hl, "series": {n: [[t, v] for t, v in s] for n, s in series.items()},
            "events": [e for e in (txt.get("events") or []) if isinstance(e, list) and len(e) >= 2 and isinstance(e[0], (int, float))][:5],
            "outro": (txt.get("outro") or [])[:3], "sources": src_line,
            "caption": txt.get("caption", ""),
            "source_links": [{"title": sources[k]["title"], "url": sources[k]["url"]} for k in sorted(used)]}
    return spec
