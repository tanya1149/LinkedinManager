"""
Multi-source, verified research for one angle.

Flow:
  1. find_articles  : search ~12 publisher + official RSS feeds for the angle's search terms,
                      keep at most 2 articles per publisher (so no single outlet dominates).
  2. fetch_text     : download each article and extract the readable text.
  3. extract_facts  : the LLM pulls out numeric facts, each with an EXACT quote.
  4. verify         : code checks the quote really appears in the article text and that the
                      number appears in the quote. Anything that fails is thrown away.
  5. corroborate    : the same number from 2+ different publishers (or 1 official source
                      such as RBI) is marked "verified"; otherwise "single-source".

The writer then gets a fact sheet and may use ONLY these numbers.
"""
import sys, os, re, html, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from urllib.parse import urlparse
import requests, feedparser

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/124 Safari/537.36"}

# (publisher name, feed url, tier). tier "official" = primary source, verified on its own.
PUBLISHER_FEEDS = [
    ("Economic Times",       "https://economictimes.indiatimes.com/rssfeedsdefault.cms", "publisher"),
    ("Mint",                 "https://www.livemint.com/rss/companies", "publisher"),
    ("Mint Markets",         "https://www.livemint.com/rss/markets", "publisher"),
    ("Business Standard",    "https://www.business-standard.com/rss/latest.rss", "publisher"),
    ("Moneycontrol",         "https://www.moneycontrol.com/rss/latestnews.xml", "publisher"),
    ("Hindu BusinessLine",   "https://www.thehindubusinessline.com/feeder/default.rss", "publisher"),
    ("The Hindu Business",   "https://www.thehindu.com/business/feeder/default.rss", "publisher"),
    ("Inc42",                "https://inc42.com/feed/", "publisher"),
    ("YourStory",            "https://yourstory.com/feed", "publisher"),
    ("BBC Business",         "https://feeds.bbci.co.uk/news/business/rss.xml", "publisher"),
    ("TechCrunch",           "https://techcrunch.com/feed/", "publisher"),
    ("Economic Times",       "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms", "publisher"),
    ("Economic Times",       "https://economictimes.indiatimes.com/tech/rssfeeds/13357270.cms", "publisher"),
    ("Economic Times",       "https://economictimes.indiatimes.com/industry/rssfeeds/13352306.cms", "publisher"),
    ("Mint",                 "https://www.livemint.com/rss/money", "publisher"),
    ("Mint",                 "https://www.livemint.com/rss/technology", "publisher"),
    ("Mint",                 "https://www.livemint.com/rss/economy", "publisher"),
    ("Business Standard",    "https://www.business-standard.com/rss/companies-101.rss", "publisher"),
    ("Business Standard",    "https://www.business-standard.com/rss/markets-106.rss", "publisher"),
    ("Business Standard",    "https://www.business-standard.com/rss/economy-102.rss", "publisher"),
    ("Moneycontrol",         "https://www.moneycontrol.com/rss/business.xml", "publisher"),
    ("Hindu BusinessLine",   "https://www.thehindubusinessline.com/money-and-banking/feeder/default.rss", "publisher"),
    ("Hindu BusinessLine",   "https://www.thehindubusinessline.com/economy/feeder/default.rss", "publisher"),
    ("BBC Technology",       "https://feeds.bbci.co.uk/news/technology/rss.xml", "publisher"),
    ("RBI press releases",   "https://www.rbi.org.in/pressreleases_rss.xml", "official"),
    ("SEBI",                 "https://www.sebi.gov.in/sebirss.xml", "official"),
]
OFFICIAL_DOMAINS = ("rbi.org.in", "npci.org.in", "sebi.gov.in", "pib.gov.in", "mospi.gov.in",
                    "nseindia.com", "bseindia.com", "worldbank.org", "imf.org", "sec.gov")

MAX_PER_DOMAIN = 2
MAX_ARTICLES = 6
MIN_TEXT_CHARS = 600
_feed_cache = {}

STOP = set("""the a an and or of to in on for with from by at is are was were be been this that
these those it its as into over after before vs versus about new how why what who will can
india indian""".split())


# ---------------------------------------------------------------------------
# 1. find articles
# ---------------------------------------------------------------------------
def _feeds():
    """Default feeds plus any extra rows in the sheet's ResearchFeeds tab (optional)."""
    feeds = list(PUBLISHER_FEEDS)
    try:
        from src import sheets
        for r in sheets.get_research_feeds():
            if r.get("url"):
                feeds.append((r.get("name") or urlparse(r["url"]).netloc, r["url"],
                              r.get("tier") or "publisher"))
    except Exception:
        pass
    return feeds


def _load_feed(url):
    if url in _feed_cache:
        return _feed_cache[url]
    try:
        r = requests.get(url, headers=UA, timeout=15)
        r.raise_for_status()
        entries = feedparser.parse(r.text).entries
    except Exception as ex:
        print(f"  WARN research feed failed {url[:50]}: {ex}")
        entries = []
    _feed_cache[url] = entries
    return entries


def _terms(angle):
    """Single keywords to match in feeds. The model may return phrases like
    'Anthropic IPO gain'; split them so matching isn't all-or-nothing.
    The first keyword (the main named entity) is what an article must mention."""
    raw = [t for t in angle.get("search_terms") or [] if t and str(t).strip()]
    if not raw:   # fallback: meaningful words from the headline + data hook
        raw = re.findall(r"[A-Za-z][A-Za-z0-9&.\-]{2,}", f"{angle.get('headline','')} {angle.get('data_hook','')}")
    terms = []
    for phrase in raw:
        for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9&.\-]+", str(phrase)):
            w = w.lower().strip(".-")
            if len(w) >= 2 and w not in STOP and w not in terms:
                terms.append(w)
    return terms[:8]


def _plain(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def find_articles(angle, max_articles=MAX_ARTICLES):
    terms = _terms(angle)
    if not terms:
        return []
    main = terms[0]
    scored = []
    for name, url, tier in _feeds():
        for e in _load_feed(url):
            text = f"{e.get('title','')} {_plain(e.get('summary',''))}".lower()
            has = lambda t: re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", text)
            hits = sum(1 for t in terms if has(t))
            main_hit = bool(has(main))
            if main_hit or hits >= 2:          # must mention the main entity, or 2+ terms
                scored.append((hits + (1 if main_hit else 0), {
                    "publisher": name, "tier": tier, "title": e.get("title", "").strip(),
                    "url": e.get("link", ""), "domain": urlparse(e.get("link", "")).netloc.replace("www.", "")}))
    scored.sort(key=lambda x: x[0], reverse=True)
    out, per_domain, seen = [], {}, set()
    for _, a in scored:
        d = a["domain"]
        if not a["url"] or a["url"] in seen or per_domain.get(d, 0) >= MAX_PER_DOMAIN:
            continue
        seen.add(a["url"]); per_domain[d] = per_domain.get(d, 0) + 1
        out.append(a)
        if len(out) >= max_articles:
            break
    return out


# ---------------------------------------------------------------------------
# 2. fetch text
# ---------------------------------------------------------------------------
def fetch_text(url):
    try:
        import trafilatura
        r = requests.get(url, headers=UA, timeout=20)
        r.raise_for_status()
        return trafilatura.extract(r.text, include_comments=False, include_tables=True) or ""
    except Exception as ex:
        print(f"  WARN fetch failed {url[:60]}: {ex}")
        return ""


# ---------------------------------------------------------------------------
# 3-4. extract + verify
# ---------------------------------------------------------------------------
def _norm(s):
    s = (s or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", "-").replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip().lower()


def _digits(v):
    """'₹8,500 crore' -> '8500' ; '12.5%' -> '12.5'"""
    m = re.search(r"\d[\d,]*\.?\d*", str(v or ""))
    return m.group(0).replace(",", "").rstrip(".") if m else ""


def verify_fact(fact, text):
    """True only if the quote is really in the article and contains the number."""
    q, t = _norm(fact.get("quote")), _norm(text)
    if len(q) < 20 or q not in t:
        return False
    d = _digits(fact.get("value"))
    return bool(d) and d in q.replace(",", "")


def extract_facts(article, text, angle):
    from src.llm import chat_json
    user = f"""Angle being researched: {angle.get('headline')}
Article: "{article['title']}" ({article['publisher']})

ARTICLE TEXT:
{text[:4500]}

Extract up to 6 NUMERIC facts from the article text that are relevant to the angle.
Rules:
- 'quote' must be ONE sentence copied EXACTLY, character for character, from the article text.
- 'value' must be the number exactly as written in the quote (e.g. '₹8,500 crore', '12.5%').
- 'period' = the date/period the number refers to ('Oct 2026', 'FY26', 'Q2 2026'), or ''.
- 'attributed_to' = who the article says produced the number (e.g. 'NPCI', 'company filing'), or ''.
- Skip predictions phrased as opinion unless clearly attributed.
- 'surprise' 1-5: how few people would already know this (the headline number = 1;
  a buried detail, history, or hidden cost/link = 5). Prefer extracting surprising facts.
Return JSON: {{"facts":[{{"claim":"plain-English fact, max 20 words","value":"...","unit":"...",
"period":"...","attributed_to":"...","surprise":3,"quote":"..."}}]}}"""
    try:
        # "creative" rotation = spread these calls over all providers (each checks its own
        # quotes, and code verifies every quote, so accuracy doesn't depend on the model)
        facts = chat_json("You extract facts verbatim. Never paraphrase quotes.", user, role="creative",
                          effort="low",
                          temperature=0).get("facts", [])
    except Exception as ex:
        print(f"  WARN fact extraction failed for {article['publisher']}: {ex}")
        return []
    good = []
    for f in facts:
        d = _digits(f.get("value")) if isinstance(f, dict) else ""
        if re.fullmatch(r"(19|20)\d\d", d or ""):
            continue                     # a bare year is context, not a statistic
        if isinstance(f, dict) and verify_fact(f, text):
            f.update(publisher=article["publisher"], url=article["url"], domain=article["domain"],
                     tier=article["tier"])
            good.append(f)
    return good


# ---------------------------------------------------------------------------
# 5. corroborate
# ---------------------------------------------------------------------------
def _same_number(a, b):
    try:
        x, y = float(_digits(a["value"])), float(_digits(b["value"]))
    except ValueError:
        return False
    if x == 0 or y == 0:
        return x == y
    if abs(x - y) / max(abs(x), abs(y)) > 0.02:
        return False
    # same number is not enough: the two facts must be about the same thing
    ua, ub = _norm(a.get("unit", "")), _norm(b.get("unit", ""))
    if ua and ub and ua[:3] != ub[:3]:
        return False
    wa = {w for w in re.findall(r"[a-z]{4,}", _norm(a.get("claim", ""))) if w not in STOP}
    wb = {w for w in re.findall(r"[a-z]{4,}", _norm(b.get("claim", ""))) if w not in STOP}
    return len(wa & wb) >= 2


def corroborate(facts):
    groups = []
    for f in facts:
        for g in groups:
            if _same_number(g[0], f):
                g.append(f); break
        else:
            groups.append([f])
    out = []
    for g in groups:
        domains = sorted({f["domain"] for f in g})
        official = any(f["tier"] in ("official", "background") or f["domain"].endswith(OFFICIAL_DOMAINS) for f in g)
        lead = dict(g[0])
        lead["sources"] = [{"publisher": f["publisher"], "url": f["url"]} for f in g]
        lead["status"] = "verified" if (len(domains) >= 2 or official) else "single-source"
        out.append(lead)
    out.sort(key=lambda f: (f["status"] != "verified", -int(f.get("surprise") or 0), -len(f["sources"])))
    return out


# ---------------------------------------------------------------------------
# public entry points
# ---------------------------------------------------------------------------
def wiki_background(angle, n=2):
    """Background pages from Wikipedia (history, business model, past patterns): the
    lesser-known context that news articles skip."""
    terms = _terms(angle)
    if not terms:
        return []
    q = " ".join(t for t in (angle.get("search_terms") or terms)[:2])
    try:
        r = requests.get("https://en.wikipedia.org/w/api.php", headers=UA, timeout=15, params={
            "action": "query", "list": "search", "srsearch": q, "srlimit": n, "format": "json"})
        hits = r.json().get("query", {}).get("search", [])
    except Exception as ex:
        print(f"  WARN wikipedia search failed: {ex}")
        return []
    return [{"publisher": "Wikipedia", "tier": "background", "title": h["title"],
             "url": "https://en.wikipedia.org/wiki/" + h["title"].replace(" ", "_"),
             "domain": "wikipedia.org"} for h in hits]


def _wiki_text(title):
    try:
        r = requests.get("https://en.wikipedia.org/w/api.php", headers=UA, timeout=15, params={
            "action": "query", "prop": "extracts", "explaintext": 1, "titles": title, "format": "json"})
        pages = r.json().get("query", {}).get("pages", {})
        return next(iter(pages.values()), {}).get("extract", "")
    except Exception:
        return ""


def research(angle, max_articles=MAX_ARTICLES):
    t0 = time.time()
    articles = find_articles(angle, max_articles) + wiki_background(angle)
    # download + extract all articles AT THE SAME TIME, spread across every AI provider
    from concurrent.futures import ThreadPoolExecutor
    def _one(a):
        text = _wiki_text(a["title"]) if a["tier"] == "background" else fetch_text(a["url"])
        if len(text) < MIN_TEXT_CHARS:
            return a, None               # paywalled / blocked / empty
        return a, extract_facts(a, text, angle)
    used, facts = [], []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for a, got in pool.map(_one, articles):
            if got is None:
                continue
            used.append(a)
            facts += got
    facts = corroborate(facts)[:15]
    n_ver = sum(f["status"] == "verified" for f in facts)
    print(f"  research: {len(articles)} found, {len(used)} read, {len(facts)} facts "
          f"({n_ver} verified) from {len({a['domain'] for a in used})} publishers "
          f"in {time.time()-t0:.0f}s")
    return {"terms": _terms(angle), "facts": facts,
            "sources": [{"publisher": a["publisher"], "title": a["title"], "url": a["url"]} for a in used]}


def fact_sheet(res):
    """Text block for the writer prompt."""
    if not res or not res.get("facts"):
        return ("FACT SHEET: no verified numbers were found for this angle. Do NOT use precise "
                "statistics. Make the argument with logic, named examples and the news itself, "
                "and prefer the 'text' format.")
    lines = []
    for i, f in enumerate(res["facts"], 1):
        pubs = ", ".join(s["publisher"] for s in f["sources"])
        who = f" (data by {f['attributed_to']})" if f.get("attributed_to") else ""
        when = f" [{f['period']}]" if f.get("period") else ""
        tag = " [LESSER-KNOWN]" if int(f.get("surprise") or 0) >= 4 else ""
        lines.append(f"F{i} [{f['status'].upper()}]{tag} {f['claim']} — value: {f['value']}{when}{who} — reported by: {pubs}")
    return ("FACT SHEET (the ONLY numbers you may use; prefer VERIFIED ones and BUILD THE POST AROUND "
            "the LESSER-KNOWN facts, not the headline everyone saw; for SINGLE-SOURCE "
            "numbers name the publisher in the text, e.g. 'per Mint'):\n" + "\n".join(lines))


def audit_numbers(deck, res):
    """List numbers in the finished post that are not in the fact sheet (for a Telegram warning)."""
    allowed = {_digits(f["value"]) for f in (res or {}).get("facts", [])}
    texts = [deck.get("caption", "")]
    for s in deck.get("slides", []) or []:
        texts.append(_json_text(s))
    for k in ("chart", "card"):
        if deck.get(k):
            texts.append(_json_text(deck[k]))
    found = set()
    # map Unicode "bold" digits (used for LinkedIn emphasis) back to ASCII
    bold = {chr(0x1D7EC + i): str(i) for i in range(10)}
    texts = ["".join(bold.get(ch, ch) for ch in t) for t in texts]
    for t in texts:
        for m in re.findall(r"\d[\d,]*\.?\d*", t):
            d = m.replace(",", "").rstrip(".")
            if len(d) < 2 or re.fullmatch(r"(19|20)\d\d", d) or d in {"01", "02", "03", "04", "05", "06", "07", "08", "09", "10"}:
                continue              # skip years, step numbers, single digits
            found.add(d)
    return sorted(d for d in found if d not in allowed)


def _json_text(obj):
    import json
    return json.dumps(obj, ensure_ascii=False)


if __name__ == "__main__":
    angle = {"headline": "UPI's free ride may end, and small merchants pay first",
             "search_terms": ["UPI", "MDR", "merchant"]}
    arts = find_articles(angle)
    print(f"{len(arts)} candidate articles:")
    for a in arts:
        print(f"  [{a['publisher']}] {a['title'][:70]}")
    assert verify_fact({"quote": "UPI handled 20.7 billion transactions in October.", "value": "20.7"},
                       "Some intro. UPI handled 20.7 billion transactions in October. More text.")
    assert not verify_fact({"quote": "UPI handled 25 billion transactions in October.", "value": "25"},
                           "Some intro. UPI handled 20.7 billion transactions in October.")
    g = corroborate([{"value": "20.7 billion", "unit": "transactions", "claim": "UPI processed 20.7 billion transactions in October", "domain": "a.com", "tier": "publisher", "publisher": "A", "url": "u1"},
                     {"value": "20.70 bn", "unit": "transactions", "claim": "October UPI transactions hit 20.7 billion", "domain": "b.com", "tier": "publisher", "publisher": "B", "url": "u2"},
                     {"value": "20.7", "unit": "%", "claim": "Tata Motors shares rose 20.7 percent", "domain": "c.com", "tier": "publisher", "publisher": "C", "url": "u3"}])
    assert len(g) == 2 and len(g[0]["sources"]) == 2, g
    assert g[0]["status"] == "verified", g
    print("PHASE (research) PASS")
