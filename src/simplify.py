"""
The "mom test": could a smart adult who has never worked in business or finance
understand every line of this post in one read?

1. mom_test(deck)  -> a 0-100 score plus the exact problems (unexplained jargon and
                      short forms, long sentences, long words). Pure code, no AI.
2. simplify(deck)  -> if the score is below the bar, the AI rewrites the post in plain
                      words, explaining each term once with an everyday comparison.
                      Numbers and sources must stay exactly as they are.
"""
import sys, os, re, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PASS_SCORE = 75
MAX_PASSES = 2

# Terms a non-business reader won't know -> the plain meaning to give the writer as a hint.
JARGON = {
    "m&a": "one company buying another",
    "acquisition": "one company buying another",
    "saas": "software you pay for every month, like a Netflix subscription for work tools",
    "valuation": "what investors think the whole company is worth",
    "ipo": "the first time a company sells its shares to the public on the stock market",
    "listing": "when a company's shares start trading on the stock market",
    "stake": "a share of ownership in a company",
    "equity": "ownership in a company",
    "mdr": "the small fee a shop pays the bank on each digital payment",
    "merchant discount rate": "the small fee a shop pays the bank on each digital payment",
    "interchange": "the fee banks charge each other on a card payment",
    "gmv": "the total value of everything sold on a platform",
    "arr": "the yearly subscription income a company can count on",
    "ebitda": "profit before interest, taxes and some accounting costs",
    "unit economics": "whether the company makes or loses money on each customer or order",
    "cac": "what it costs to win one new customer",
    "burn": "how fast a company is spending its cash",
    "runway": "how many months a company can survive on the cash it has",
    "moat": "something that makes a business hard to copy",
    "liquidity": "how easily something can be turned into cash",
    "basis points": "hundredths of a percent (100 basis points = 1%)",
    "bps": "hundredths of a percent",
    "nbfc": "a lending company that is not a bank",
    "tam": "the total size of the market",
    "b2b": "businesses selling to other businesses",
    "d2c": "brands selling straight to customers online",
    "p2m": "a person paying a shop",
    "series a": "a startup's first big round of investor money",
    "capex": "money spent on big long-term things like factories or machines",
    "opex": "everyday running costs",
    "margin": "how much of each rupee of sales is left as profit",
    "repo rate": "the rate at which the RBI lends money to banks",
    "fintech": "a technology company that offers money services",
    "monetisation": "how a company makes money from its users",
    "monetization": "how a company makes money from its users",
    "upside": "the possible gain",
    "headwinds": "problems that slow things down",
    "tailwinds": "conditions that help things grow",
    "consolidation": "big players buying up smaller ones",
    "secondary sale": "existing owners selling their shares to new investors",
    "private placement": "selling shares directly to a few big investors instead of the public",
    "market cap": "the total value of all a company's shares",
    "market capitalisation": "the total value of all a company's shares",
    "aum": "the total money a fund manages",
    "fpi": "foreign investors buying Indian shares and bonds",
    "proceeds": "the money raised",
    "premium": "how much more than the usual price",
    "volatility": "how wildly the price swings up and down",
    "fundamentals": "the real business: sales, profit and growth",
    "institutional": "big investors like banks, mutual funds and pension funds",
    "post-ipo": "after the shares start trading",
    "first-day pop": "the jump in share price on the first day of trading",
    "multiples": "how many times its yearly profit or sales a company is valued at",
    "dilution": "existing owners' share getting smaller when new shares are issued",
    "pivot": "a big change in what the company does",
    "vertical": "one specific industry",
    "go-to-market": "how a company finds and sells to customers",
    "gtm": "how a company finds and sells to customers",
}

# Short forms most Indian readers already know; everything else must be explained once.
EVERYDAY = {"UPI", "AI", "CEO", "EMI", "ATM", "GST", "IT", "US", "USA", "UK", "TV", "OTP", "PAN",
            "KYC", "ID", "SIM", "IPL", "OK", "PM", "CM", "FY", "Q1", "Q2", "Q3", "Q4", "GDP",
            "SBI", "HDFC", "ICICI", "TCS", "LIC", "EV", "PDF", "HR", "MBA", "IIT", "IIM"}


def _deck_text(deck):
    """All reader-facing text in a deck, as separate strings."""
    out = [str(deck.get("caption", "") or "")]
    for s in deck.get("slides", []) or []:
        if isinstance(s, str):            # defensive: a slide given as plain text
            out.append(s)
            continue
        if not isinstance(s, dict):
            continue
        for k in ("title", "subtitle", "header", "kicker"):
            if s.get(k):
                out.append(str(s[k]))
        st = s.get("stat") or {}
        if isinstance(st, dict):
            out += [str(st.get("label", "")), str(st.get("compare", ""))]
        for b in s.get("bullets", []) or []:
            out += [str(b.get("point", "")), str(b.get("detail", ""))] if isinstance(b, dict) else [str(b)]
        ch = s.get("chart") or {}
        out += [str(ch.get(k, "")) for k in ("title", "subtitle", "takeaway")]
    for k in ("chart", "card"):
        d = deck.get(k) or {}
        out += [str(d.get(x, "")) for x in ("title", "subtitle", "takeaway", "label", "context")]
    return [t for t in out if t and t.strip()]


def _syllables(word):
    w = word.lower()
    groups = re.findall(r"[aeiouy]+", w)
    n = len(groups) - (1 if w.endswith("e") and len(groups) > 1 else 0)
    return max(1, n)


def _explained(term, text):
    """True if the term is followed (within ~60 chars) by a bracket, dash or 'means/is when'."""
    for m in re.finditer(re.escape(term), text, flags=re.I):
        after = text[m.end(): m.end() + 60]
        if re.match(r"(\s*[\w'’]+){0,2}\s*(\(|—|–| - |:|,? which|,? i\.e\.|,? meaning| means| is when| is the| =)", after):
            return True
    return False


def _jargon_issues(text, where):
    """Caption and slides are read separately, so each must explain its own terms."""
    issues, lower = [], text.lower()
    for term, meaning in JARGON.items():
        if re.search(r"(?<![a-z])" + re.escape(term) + r"(?![a-z])", lower) and not _explained(term, text):
            issues.append(f"jargon '{term}' in {where}: replace it with plain words (it means: {meaning})")
    # short forms inside brackets are either sources '(WSJ)' or already the explained form
    # 'merchant discount rate (MDR)', so only check the text outside brackets
    outside = re.sub(r"\([^)]*\)", " ", text)
    for ac in sorted(set(re.findall(r"\b[A-Z][A-Z&]{1,5}\b", outside))):
        if ac in EVERYDAY or ac.lower() in JARGON:
            continue
        if not _explained(ac, text):
            issues.append(f"short form '{ac}' in {where} not explained")
    return issues


def mom_test(deck):
    texts = _deck_text(deck)
    full = "\n".join(texts)
    plain = re.sub(r"[#→•*]", " ", full)
    cap = re.sub(r"[#→•*]", " ", deck.get("caption", ""))
    rest = re.sub(r"[#→•*]", " ", "\n".join(texts[1:] if texts and texts[0] == deck.get("caption", "") else texts))
    issues = _jargon_issues(cap, "caption") + (_jargon_issues(rest, "slides/visual") if rest.strip() else [])

    # 3. sentence length and long words
    sentences = [s for s in re.split(r"(?<=[.!?])\s+|\n+", plain) if len(s.split()) >= 3]
    words = re.findall(r"[A-Za-z]+", plain)
    avg_len = sum(len(s.split()) for s in sentences) / max(len(sentences), 1)
    long_words = [w for w in words if _syllables(w) >= 4 and len(w) > 8]
    long_ratio = len(long_words) / max(len(words), 1)
    too_long = [s.strip()[:60] for s in sentences if len(s.split()) > 22]
    if avg_len > 15:
        issues.append(f"sentences too long (average {avg_len:.0f} words; aim for 12 or fewer)")
    for s in too_long[:3]:
        issues.append(f"split this long sentence: '{s}...'")
    if long_ratio > 0.06:
        issues.append(f"too many long words ({', '.join(sorted(set(long_words))[:6])}); use shorter everyday words")

    # newsletter check: is this a news recap, or Tanya's own teardown?
    cap_lines = [l.strip() for l in deck.get("caption", "").splitlines() if len(l.split()) >= 4]
    news_words = r"\b(announced|reported|said|says|according to|launched|raised|unveiled|revealed|statement|told reporters)\b"
    voice_words = r"\b(I|I'm|I've|my read|my take|here's what|underneath|the real|what nobody|most coverage|everyone (is|'s) (saying|talking)|let's open|look closer|dig)\b"
    news_lines = sum(1 for l in cap_lines if re.search(news_words, l, re.I))
    has_voice = bool(re.search(voice_words, deck.get("caption", ""), re.I))
    if cap_lines and (news_lines / len(cap_lines) > 0.3 or not has_voice):
        issues.append("reads like a newsletter: keep the news to ONE line, then show Tanya's own dig "
                      "('here's what's underneath', 'my read:') and what most coverage misses")

    brackets = len(re.findall(r"\([^)]{12,}\)", plain))
    if brackets > 3:
        issues.append(f"{brackets} bracket explanations make it clunky; replace words with plain ones and keep at most 2 brackets")

    score = 100
    score -= 4 * max(0, brackets - 3)
    score -= 20 if any(i.startswith("reads like a newsletter") for i in issues) else 0
    score -= 7 * sum(1 for i in issues if i.startswith(("jargon", "short form")))
    score -= max(0, avg_len - 12) * 3
    score -= 4 * len(too_long)
    score -= max(0, long_ratio - 0.04) * 300
    score = int(max(0, min(100, round(score))))
    return {"score": score, "passed": score >= PASS_SCORE, "issues": issues,
            "avg_sentence_words": round(avg_len, 1)}


SIMPLIFY_RULES = """THE MOM TEST: rewrite this post so a smart 55-year-old who has never worked in
business, finance or tech understands every line in ONE read, and could explain it to a friend.
Keep the sharp opinion. Simple is not dumb.

Rules:
- Everyday words. If a 12-year-old wouldn't know a word, replace it or explain it.
- REPLACE jargon with plain words. Don't bolt a bracket onto it:
  'a 17% premium' -> '17% more than the launch price'; 'long-term upside' -> 'gains later';
  'volatility' -> 'big price swings'; 'proceeds' -> 'money raised'.
- Keep at most TWO bracket explanations in the whole post, only for the one or two terms the
  story is really about, written as an everyday Indian comparison (kirana shop, EMI, salary,
  rent, gold, a family business): 'IPO (when a company first sells its shares to the public)'.
- Line 2 (the context line) must be a complete, natural sentence a parent would say.
- Spell out short forms the first time: 'MDR (the fee a shop pays on each digital payment)'.
- One idea per sentence. Max 15 words per sentence.
- Right after the hook, line 2 tells the whole story in one plain sentence (who did what,
  where). No 'In simple words:' label, no arrows, no 'My read:' label: just talk.
- Make big numbers feel real with WORDS, not new numbers ('about four times what it sold for').
- Do NOT add, remove or change any number, date or source. Keep every number exactly as written.
- Keep the same structure, format, slide count and JSON schema. Slide headers stay short.
- Keep the takeaway line and the closing question in the caption.
- It must read as Tanya's own teardown, not a news summary: news in ONE line at most, then her
  dig in plain spoken lines. Only describe research she really did (reading the public sources);
  never invent interviews, conversations or job experiences.
- In carousels, a slide 'stat.compare' is plain text without a leading 'vs'.
- A bullet 'detail' is a short supporting fact in plain words, NEVER a source name.
  Sources go only in the slide's 'source' field and in brackets in the caption.
- A bullet 'detail' must add something NEW (the why, or what it means for the reader).
  If it would only repeat the point, leave it empty."""


def simplify(deck, angle=None, chat_json=None, system=""):
    """Run the mom test; if it fails, ask the AI to rewrite (up to MAX_PASSES times)."""
    if chat_json is None:
        from src.llm import chat_json
    result = mom_test(deck)
    for attempt in range(MAX_PASSES):
        if result["passed"]:
            break
        print(f"  mom test: {result['score']}/100, simplifying (pass {attempt + 1})")
        meta = {k: deck[k] for k in deck if k.startswith("_") or k in ("format", "playbook", "sources", "fact_summary", "written_by")}
        body = {k: v for k, v in deck.items() if k not in meta}
        user = f"""{SIMPLIFY_RULES}

PROBLEMS FOUND IN THIS DRAFT (fix all of them):
- """ + "\n- ".join(result["issues"]) + f"""

DRAFT (JSON):
{json.dumps(body, ensure_ascii=False)}

Return JSON: {{"post": {{...the full rewritten post, same schema...}}}}"""
        try:
            new = chat_json(system, user, temperature=0.4, role="strict").get("post")
        except Exception as ex:
            print(f"  WARN simplify pass failed: {ex}")
            break
        if not isinstance(new, dict) or not new.get("caption"):
            break
        new.update(meta)
        new_result = mom_test(new)
        if new_result["score"] >= result["score"]:
            deck, result = new, new_result
    deck["mom_test"] = {"score": result["score"], "issues": result["issues"][:5]}
    return deck


if __name__ == "__main__":
    hard = {"format": "carousel", "caption": "Mailchimp's $3.68B sale slashes the SaaS M&A price ceiling as "
            "consolidation accelerates and valuation multiples compress across the mid-market segment, "
            "while the MDR debate and NBFC liquidity headwinds intensify.",
            "slides": [{"type": "content", "header": "Cash dominates the payout",
                        "stat": {"value": "90%", "label": "cash portion", "compare": "vs 10% stock"}}]}
    easy = {"format": "text", "caption": "Intuit paid $12B for Mailchimp. Now it sells for $3.68B.\n\n"
            "In simple words: the buyer lost most of what it paid.\n"
            "→ A SaaS company (software you pay for monthly) is worth less when growth slows.\n"
            "→ Buyers now pay cash, not shares.\nWould you buy a shop that stopped growing?"}
    h, e = mom_test(hard), mom_test(easy)
    print("hard:", h["score"], h["issues"][:4])
    print("easy:", e["score"], e["issues"])
    assert h["score"] < PASS_SCORE <= e["score"], "FAIL: scoring does not separate hard from easy"
    print("PHASE (mom-test) PASS")
