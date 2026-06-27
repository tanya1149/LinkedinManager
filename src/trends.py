import sys, os, requests, feedparser
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Queries aligned to Tanya's 4 pillars
NEWS_QUERIES = [
    "AI jobs future of work India 2026",
    "career strategy young professionals India",
    "fintech product India 2026",
    "Indian startup layoffs hiring funding 2026",
]
REDDIT_SUBS = ["developersIndia", "IndianWorkplace", "fintech"]

# Google News prefers a browser-like header
BROWSER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
}

# Reddit API requires a transparent bot-like header; fake browsers get 403 blocks
REDDIT_HEADERS = {
    "User-Agent": "macos:com.linkedinmanager.app:v1.0.0 (by /u/developer_account)"
}

def fetch_news():
    out = []
    for q in NEWS_QUERIES:
        url = f"https://news.google.com/rss/search?q={requests.utils.quote(q)}&hl=en-IN&gl=IN&ceid=IN:en"
        try:
            # We use requests here to pass the browser headers, then feed the result to feedparser
            r = requests.get(url, headers=BROWSER_HEADERS, timeout=15)
            feed = feedparser.parse(r.content)
            for e in feed.entries[:6]:
                out.append({"title": e.title.strip(), "source": "news", "url": e.link})
        except Exception as ex:
            print(f"  WARN news {q}: {ex}")
    return out

def fetch_reddit():
    out = []
    for sub in REDDIT_SUBS:
        # WORKAROUND: Use Reddit's RSS feed instead of the locked-down JSON API
        url = f"https://www.reddit.com/r/{sub}/top/.rss?t=week"
        try:
            # We use the BROWSER_HEADERS since RSS is meant for standard readers
            r = requests.get(url, headers=BROWSER_HEADERS, timeout=15)
            r.raise_for_status() # This triggers the except block if we get a 403 or 404
            
            # feedparser reads the XML just like it does for Google News
            feed = feedparser.parse(r.content)
            
            for e in feed.entries[:8]:
                out.append({
                    "title": e.title.strip(), 
                    "source": f"r/{sub}",
                    "url": e.link
                })
        except Exception as ex:
            # Catch clause ensures the engine survives and keeps proposing angles
            print(f"  WARN reddit RSS {sub}: {ex}")
            
    return out

def fetch_x():
    out = []
    # The Workaround: We use Google News to fetch recently indexed X threads
    # based on your domains, bypassing X's API paywall entirely.
    x_queries = [
        '"AI" OR "startups" site:twitter.com',
        '"fintech" OR "product management" site:twitter.com'
    ]
    
    for q in x_queries:
        url = f"https://news.google.com/rss/search?q={requests.utils.quote(q)}&hl=en-IN&gl=IN&ceid=IN:en"
        try:
            r = requests.get(url, headers=BROWSER_HEADERS, timeout=15)
            r.raise_for_status() 
            
            feed = feedparser.parse(r.content)
            
            for e in feed.entries[:4]:  # Pull top 4 tweets per query
                # Google News sometimes appends " - Twitter" to the title, let's clean it
                clean_title = e.title.replace(" - Twitter", "").replace(" - X", "").strip()
                out.append({
                    "title": clean_title, 
                    "source": "X (via Google)",
                    "url": e.link
                })
        except Exception as ex:
            print(f"  WARN X/Twitter fallback {q}: {ex}")
            
    return out

def get_trends():
    items = fetch_news() + fetch_reddit() + fetch_x()
    # dedup by lowercased title
    seen, deduped = set(), []
    for it in items:
        k = it["title"].lower()
        if k not in seen:
            seen.add(k); deduped.append(it)
            
    if len(deduped) < 10:
        raise RuntimeError(f"FAIL-LOUD: only {len(deduped)} trends fetched; "
                           "feeds may be down. Aborting rather than posting blind.")
    return deduped

if __name__ == "__main__":
    trends = get_trends()
    print(f"\nFetched {len(trends)} unique trends:\n")
    for i, t in enumerate(trends, 1):
        print(f"{i:>2}. [{t['source']:>16}] {t['title'][:90]}")
    print("\nPHASE 2 PASS")