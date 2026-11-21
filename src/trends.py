import sys, os, requests, feedparser
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

UA = {"User-Agent": "tanya-linkedin-bot/1.0 (contact: tanya)"}
MIN_TRENDS = 10   # floor across ALL sources combined

def _fetch_feed(url):
    """Fetch with a real UA, then parse — avoids Google News blocking feedparser's default UA."""
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}, timeout=15)
    r.raise_for_status()
    return feedparser.parse(r.text)

def _summary(e, limit=220):
    """Plain-text RSS summary (strips HTML) so angles get more than a bare headline."""
    import re, html
    raw = e.get("summary", "") or e.get("description", "") or ""
    txt = html.unescape(re.sub(r"<[^>]+>", " ", raw))
    txt = re.sub(r"\s+", " ", txt).strip()
    title = e.get("title", "").strip()
    if txt.startswith(title):          # Google News often repeats the title
        txt = txt[len(title):].strip(" -–")
    return txt[:limit]

def _news(query):
    url = f"https://news.google.com/rss/search?q={requests.utils.quote(query)}&hl=en-IN&gl=IN&ceid=IN:en"
    return [{"title": e.title.strip(), "source": "news", "url": e.link, "summary": _summary(e)}
            for e in _fetch_feed(url).entries[:6]]

def _news_section(section):
    url = f"https://news.google.com/rss/headlines/section/topic/{section.upper()}?hl=en-IN&gl=IN&ceid=IN:en"
    return [{"title": e.title.strip(), "source": f"news:{section}", "url": e.link, "summary": _summary(e)}
            for e in _fetch_feed(url).entries[:6]]

def _rss(url):
    from urllib.parse import urlparse
    return [{"title": e.title.strip(), "source": f"rss:{urlparse(url).netloc.replace('www.','')}",
             "url": e.get("link",""), "summary": _summary(e)}
            for e in _fetch_feed(url).entries[:6]]

def _hackernews(query):
    r = requests.get("https://hn.algolia.com/api/v1/search",
                     params={"query": query, "tags": "story", "hitsPerPage": 6},
                     headers=UA, timeout=15)
    r.raise_for_status()
    return [{"title": h["title"].strip(), "source": "hn",
             "url": h.get("url") or f"https://news.ycombinator.com/item?id={h['objectID']}"}
            for h in r.json().get("hits", []) if h.get("title")]

def _reddit(subreddit):
    # uses OAuth key if present (avoids 429), else anonymous best-effort
    from src import reddit_auth
    token = reddit_auth.get_token()  # returns None if no key configured
    headers = dict(UA)
    base = "https://www.reddit.com"
    if token:
        headers["Authorization"] = f"bearer {token}"
        base = "https://oauth.reddit.com"
    r = requests.get(f"{base}/r/{subreddit}/top.json?t=week&limit=8", headers=headers, timeout=15)
    r.raise_for_status()
    return [{"title": c["data"]["title"].strip(), "source": f"r/{subreddit}",
             "url": "https://reddit.com"+c["data"]["permalink"]}
            for c in r.json()["data"]["children"]]

def _google_trends(geo="IN"):
    """What people are searching for right now (any topic), with the news item behind it.
    These are sparks for lateral angles, not business news."""
    f = _fetch_feed(f"https://trends.google.com/trending/rss?geo={geo}")
    out = []
    for e in f.entries[:15]:
        kw = e.get("title", "").strip()
        if not kw or not kw.isascii():       # skip non-English keywords (the model can't research them well)
            continue
        traffic = e.get("ht_approx_traffic", "")
        news = e.get("ht_news_item_title", "")
        out.append({"title": f"Trending search: '{kw}' ({traffic} searches)",
                    "source": f"trends:{geo}", "url": e.get("ht_news_item_url", ""),
                    "summary": f"Why it's trending: {news}" if news else ""})
    return out

DISPATCH = {"google_trends": _google_trends, "news": _news, "news_section": _news_section, "hackernews": _hackernews,
            "reddit": _reddit, "rss": _rss}

def get_trends():
    from src import sheets
    try:
        sources = sheets.get_sources()
    except Exception as ex:
        print(f"  WARN sources tab unreadable, using fallback: {ex}")
        sources = [{"type":"news","query_or_url":"AI India business 2026"},
                   {"type":"news_section","query_or_url":"business"},
                   {"type":"hackernews","query_or_url":"AI"}]
    # Always add the default publisher + official feeds, so discovery never depends on
    # one source. Set INCLUDE_PUBLISHER_FEEDS=0 to use only the Sources tab.
    if os.environ.get("INCLUDE_PUBLISHER_FEEDS", "1") != "0":
        from src.research import PUBLISHER_FEEDS
        have = {str(s.get("query_or_url", "")).strip() for s in sources}
        sources = list(sources) + [{"type": "rss", "query_or_url": u}
                                   for _, u, _ in PUBLISHER_FEEDS if u not in have]
        sources += [{"type": "google_trends", "query_or_url": g} for g in ("IN", "US")]
    # fetch all sources in parallel (30+ feeds one by one took over a minute)
    from concurrent.futures import ThreadPoolExecutor
    def _one(s):
        t, arg = s.get("type","").strip(), str(s.get("query_or_url","")).strip()
        fn = DISPATCH.get(t)
        if not fn or not arg:
            return []
        try:
            return fn(arg)
        except Exception as ex:
            print(f"  WARN source {t}:{arg[:30]} failed: {ex}")   # soft-fail per source
            return []
    items = []
    with ThreadPoolExecutor(max_workers=12) as pool:
        for res in pool.map(_one, sources):
            items += res

    # Per source visibility:
    from collections import Counter
    counts = Counter(it["source"] for it in items)
    print("  source counts:", dict(counts))
    
    # dedup by lowercased title
    seen, deduped = set(), []
    for it in items:
        k = it["title"].lower()
        if k and k not in seen:
            seen.add(k); deduped.append(it)
    if len(deduped) < MIN_TRENDS:
        raise RuntimeError(f"FAIL-LOUD: only {len(deduped)} trends across all sources; "
                           "check the Sources tab / connectivity.")
    return deduped

if __name__ == "__main__":
    trends = get_trends()
    print(f"\n{len(trends)} unique trends across sources:\n")
    by_src = {}
    for t in trends:
        by_src.setdefault(t["source"], 0); by_src[t["source"]] += 1
    for src, n in sorted(by_src.items()):
        print(f"  {src:>16}: {n}")
    print("\nsample:")
    for t in trends[:8]:
        print(f"  [{t['source']:>12}] {t['title'][:70]}")
    print("\nPHASE (trends-multi) PASS")