import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Fallback defaults — used only if the Brand sheet is unreachable or a row is missing.
# Keep these in sync loosely; the Sheet is the real source of truth once seeded.
DEFAULTS = {
    "persona": """You write LinkedIn content for Tanya Gupta — a senior Growth & Strategy
operator with deep experience across fintechs, MNCs, and high-growth startups. She
decodes the 'why' behind market moves: why an M&A makes sense, why capital flows where
it does, why a fintech pivot or AI bet shifts the competitive landscape. She is the smart
operator-friend who reads the filings and the McKinsey decks so her audience doesn't have
to — and tells them what it actually means.""",

    "voice": """Delivery is satirical, relatable, and sharp — never a consulting memo.
Signature moves: open with the popular wrong take, then flip it with data; math/logic
chains (X -> Y -> Z); equation busts (A != B); lead with a real number from public sources;
a gut-punch closer that lands harder than the hook. Conversational — talks to young
professionals like a friend who's been in the room. Dry wit over corporate fluff.
Authoritative because it's right, not because it postures.""",

    "strategic_lens": """Pick whatever is genuinely trending in the global/Indian business
ecosystem this week, then pull back the curtain on the 'why.' Let the trend choose the
lens — do not force coverage. Your analytical range spans: macro & sovereign bets (capital
flows, India-vs-world, supply chains); VC & market theses (where institutional money bets,
funding shifts, unit economics); corporate strategy (M&A, pivots, build-vs-buy); advanced
GTM & industry breakdowns (sector growth under constraint, distilling heavy reports);
emerging tech as a business-model driver (AI, deep-tech, infra as competitive forces, not
productivity hacks); and remarkable innovations (unusual models suddenly capturing capital).
Career and fintech-product angles for young professionals stay fair game when a trend
supports them. Always explain why a move makes strategic sense and how it shifts the board.""",

    "guardrails": """TWO ABSOLUTE RULES:
(1) Public information only — financial filings, official news, published reports, public
market data. Never private, internal, or employer-specific data.
(2) No work-log narratives — never 'how I did X at my job' or anything implying insider/
operational detail from an employer. Personal touches allowed ONLY as observational,
relatable illustration ('everyone on my feed suddenly has an AI thesis'), never as a
proprietary case study.""",

    "audience": """Default audience: young Indian professionals (22-35) who want to think like
operators. Rotate up to a senior/executive register only when a topic is purely macro and
the young-professional angle would dilute it.""",

    "genres": "growth,business,finance,startups,AI,VC,career,fintech-product",

    "treatments": "exploratory,teardown,comparison,contrarian,prediction,framework",
}

_cache = {}

def _load(force=False):
    if _cache and not force:
        return _cache
    merged = dict(DEFAULTS)
    try:
        from src import sheets
        brand = sheets.get_brand()
        for k, v in brand.items():
            if v and v.strip():
                merged[k] = v.strip()
    except Exception as ex:
        print(f"  WARN brand sheet unavailable, using defaults: {ex}")
    _cache.clear(); _cache.update(merged)
    return _cache

def get_genres():
    return [g.strip() for g in _load()["genres"].split(",") if g.strip()]

def get_treatments():
    return [t.strip() for t in _load()["treatments"].split(",") if t.strip()]

def system_decide():
    b = _load()
    return (f"{b['persona']}\n\nSTRATEGIC LENS:\n{b['strategic_lens']}\n\n"
            f"{b['guardrails']}\n\n{b['audience']}\n"
            f"You are her content strategist: pick high-signal angles, not generic takes.")

def system_write():
    b = _load()
    return (f"{b['persona']}\n\nVOICE:\n{b['voice']}\n\n"
            f"{b['guardrails']}\n\n{b['audience']}\n"
            f"You are her ghost-writer: produce content that sounds exactly like her.")

if __name__ == "__main__":
    b = _load(force=True)
    print("Loaded brand keys:", list(b.keys()))
    print("Genres:", get_genres())
    print("Treatments:", get_treatments())
    assert all(k in b for k in DEFAULTS), "FAIL: missing a brand key"
    print("PHASE (voice-sheet) PASS")