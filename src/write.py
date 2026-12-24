import sys, os, json, time, re, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.llm import chat_json
from src.voice import system_write
from src.direction import for_writing
from src import style

# ---------------------------------------------------------
# VISUAL LAYOUT PRESETS (Curated safely in code)
# ---------------------------------------------------------
WHITESPACE = {
    "airy":    {"padding": "90px", "gap": "34px"},
    "compact": {"padding": "60px", "gap": "20px"},
}

ICON_STYLE = {
    "none": "",
    "emoji-icons": "use a single emoji as a bullet marker instead of *",
}

# ---------------------------------------------------------
# CORE FUNCTIONS
# ---------------------------------------------------------
# Rules shared by every format. These fix the three big quality problems:
# made-up numbers, numbers with no reference point, and walls of text.
FACT_RULES = """FACT RULES (credibility comes first; one fake number ruins the post):
1. Use ONLY numbers from the FACT SHEET below. They were pulled from real articles and
   checked word for word. Do not add numbers from memory, and never round them into new ones
   (you may convert '84%' into '4 in 5').
2. Prefer facts marked VERIFIED (2+ publishers or an official source). For SINGLE-SOURCE
   facts, name the publisher in the text ('per Mint').
3. NEVER invent statistics, and NEVER use 'illustrative', 'estimated' or 'TBD' as a source.
   If the fact sheet is thin, make the point with logic and named examples, not data.
4. Every number needs a REFERENCE POINT so the reader knows if it is big or small:
   vs last year, vs a competitor, vs an average, or vs something familiar.
5. A chart or stat 'source' must be the publisher(s) or body listed for that fact."""

TEXT_RULES = """WRITING RULES (key points, not essays):
- Short and scannable. One idea per line. No sentence longer than 18 words.
- Never write a paragraph longer than 2 lines on mobile.
- Explain like a smart friend: plain words, no jargon unless explained.
- Strong verbs, concrete nouns. Cut 'in today's world', 'game-changer', 'landscape',
  'delve', 'unlock', 'leverage', 'it's not just X, it's Y'."""

STORY_INTENT_GUIDE = """CHOOSE THE DATA VIEW FROM THE STORY (set 'story_intent'; the code draws the matching chart):
- trend: how one thing changed over 3+ periods ('UPI doubled in two years') -> line
- ranking: who is biggest/smallest among 4+ items ('Jio leads 5G') -> sorted horizontal bars
- comparison: two or more things side by side across a few categories ('India vs US') -> grouped bars
- before-after: several items at two points in time ('kirana lost share to quick commerce') -> slope chart
- part-of-whole: shares of a total that add up to ~100% ('UPI is 84% of payments') -> 100% share bar
- gap-vs-benchmark: one value against an average/target ('only 23% vs 45% norm') -> bars + benchmark line
- ONE striking number with one comparison -> use a stat (stat-card / slide 'stat'), not a chart.
Pick the view that makes the claim in the headline obvious in 2 seconds. If the facts don't
fit any view (fewer than 3 data points), use a stat or plain text instead of a chart."""

CAPTION_SHAPE = """CAPTION SHAPE (500-900 characters, ONE idea, written the way Tanya would say it out loud;
from a teardown of 97 posts by top Indian creators, Nov 2026):
Line 1: the whole claim in ONE sentence (max 14 words) that names the subject. When the story
  has one, ANCHOR it on a name people already know (a famous founder, company, brand, film,
  cricketer, an Indian story everyone remembers), then twist it toward the reader.
Line 2: the context line: who did what, to whom, where, in plain words.
Then 3-6 short plain sentences, each on its own line: the 'because' chain (how it really works,
  who pays, what it means for the READER's own money, job or business). Talk, don't list.
  NO arrow or bullet lines ('→', '•', '-'), NO labels such as 'My read:', 'My take:',
  'In simple words:', 'Takeaway:', 'Bottom line:'.
Last line: EITHER a strong landing line that takes a clear stance, OR a real question people
  answer from their own life ('What did your distributor tell you when you started your SIP?').
  NEVER a quiz or prediction question ('Which company will…?', 'Which Indian startup should…?'),
  never 'Thoughts?' or 'Agree?'.
At most ONE hashtag, at the very end (none is fine). No links in the caption.
Use **double asterisks** around at most 1 short phrase you want bold."""


# ---------------------------------------------------------
# PLAYBOOKS: 4 proven post formats. decide.py picks one per angle.
# Built from 2026 format studies (Socialinsider, Buffer, van der Blom) and top-creator
# teardowns: carousels win on saves + dwell time, text wins on comments when it takes a
# clear position, single charts work when ONE picture tells the whole story.
# ---------------------------------------------------------
PLAYBOOKS = {
    "data-story": {
        "medium": "carousel",
        "goal": "saves + dwell time",
        "use_when": "there are 4+ real numbers that together explain a market move",
        "structure": """PLAYBOOK = DATA STORY ('the numbers behind the headline'), 6-8 slides:
1. cover: hook built on the most surprising number; kicker = the topic.
2. content 'What everyone sees': the headline story, one slide only.
3-4. one content slide per number: header = what the number means, stat = the number
     with its 'compare', 2 bullets = why it happened / what it changes.
5. ONE chart slide that shows the trend or gap (only with 3+ real data points).
6. content slide 'What this means for you': 3 bullets, practical.
7. cta: a line that lands harder than the hook + 'Save this' style CTA.""",
    },
    "framework": {
        "medium": "carousel",
        "goal": "saves + shares (reference material people come back to)",
        "use_when": "the angle is a 'how to think about / how to decide / how to spot' idea",
        "structure": """PLAYBOOK = FRAMEWORK ('N questions / N steps / N signals'), 5-8 slides:
1. cover: the promise as a number + outcome ('5 questions VCs ask before a Series A');
   kicker = who it's for.
2..N+1. one step per slide: stat.value = the step number ('01','02'...),
   stat.label = the step in max 8 words, bullets = 1-2 lines with a real example or number.
N+2. summary slide: header 'The whole framework', bullets = every step in max 6 words
     (this is the slide people screenshot; keep up to 5 bullets here).
last. cta: 'Save this for your next ___' + a specific question.""",
    },
    "teardown": {
        "medium": "carousel",
        "goal": "saves + 'never thought of it this way' comments",
        "use_when": "one company, product, deal or trend can be opened up layer by layer",
        "structure": """PLAYBOOK = CAREER & MONEY TEARDOWN ('let's open this up'), 6-7 slides, max 25 words per slide:
1. cover = the feed thumbnail, so it must work ALONE like a bold card: the sharpest true claim in max 10 words,
   kicker = the company or brand (never just 'TEARDOWN'), subtitle = what happened in plain words.
2. 'What everyone sees': the surface story (ONE slide).
3-5. one layer per slide, each through the eyes of people affected: what changes for employees (pay, roles,
     promotions), for customers (prices, choice) or for investors (returns). Use a 'stat' with a 'compare'
     wherever a real number proves the layer.
6. 'What most coverage misses': Tanya's conclusion in 2 bullets.
7. cta: one line that takes a stance + a question people answer from their own career, + 'Save this'.""",
    },
    "witty-trend": {
        "medium": "tweet-card",
        "goal": "comments + reach (people tag friends and answer the question)",
        "use_when": "a fun, trending moment (film, cricket, viral app, festival sale, meme) hides a business lesson",
        "structure": """PLAYBOOK = WITTY TREND (one image + short caption):
Hook (card line 1): the consequence hook (see THE HOOK THAT REACHED 100K), with a playful edge
where it fits (wordplay welcome, never silly or mean).
2-3 short spoken lines: the surprising business mechanics behind the fun.
One line: the lesson, said with a smile (no 'My read:' label).
End with an EASY question people answer from their own life ('Be honest: how many times
did you…?'). Professional humour only, no memes, no slang overload.""",
    },
    "lateral-take": {
        "medium": "text",
        "goal": "comments + reposts (fresh, surprising link)",
        "use_when": "a trending keyword or non-business story hides a business or money lesson",
        "structure": """PLAYBOOK = LATERAL TAKE (text only):
Hook: the unexpected link, naming the famous thing ('Everyone's watching X. The money is in Y.').
One line: what the trend is (the spark, keep it short).
3-4 short spoken lines: the business mechanics underneath, each with a real fact where possible.
One line: the pattern it reveals for the reader. End on a stance or a real-life question.""",
    },
    "contrarian-take": {
        "medium": "text",
        "goal": "comments + debate",
        "use_when": "there is a popular belief that the data or logic contradicts",
        "structure": """PLAYBOOK = CONTRARIAN TAKE (text only):
Hook: state the popular belief, then flip it ('Everyone says X. The numbers say Y.').
Context line: the news that sparked it, ONE short line.
3-4 short spoken lines with the receipts: each one real fact with its reference point.
One line naming who loses and who wins if you're right.
End on the stance, then ONE line that invites pushback from people who live it
('If you work in a bank, tell me where I'm wrong.'). Debate comes from a clear position
people can disagree with, not from a quiz.""",
    },
    "one-liner": {
        "medium": "tweet-card",
        "goal": "reach + reposts (one sharp line people screenshot and share)",
        "use_when": "one sharp observation, comparison or pattern can be said in under 45 words",
        "structure": """PLAYBOOK = ONE-LINER (a tweet-style card + a very short caption):
card.text: the whole post in 2-4 short lines, under 45 words, plain spoken English. Line 1 is
the consequence hook (see THE HOOK THAT REACHED 100K); otherwise the famous anchor first and the twist last (e.g. 'Tokyo to Kyoto: 2 hours by bullet train.
Mumbai to Pune: as long as by car. High-speed rail would change how India travels.').
Caption: 1-3 short lines: the context line (who/what/where) and one line of why it matters.
No hashtags needed.""",
    },
    "poll-take": {
        "medium": "poll",
        "goal": "votes + comments (a poll everyone has an opinion on, and a stance they argue with)",
        "use_when": "Sundays: a hot, divisive story (a double standard, a U-turn, a bold bet) where people split",
        "structure": """PLAYBOOK = POLL TAKE (text post + a LinkedIn poll, no image):
Hook: name the story and the uncomfortable part in line 1 ('Nvidia brought Jensen Huang back 11 days after he resigned.').
Context line: who did what, when, in one or two plain lines, with the dates/numbers that make it sharp.
Then the provocation: flip one detail, or name the double standard / the bet everyone avoids saying out loud.
Take a clear side in 1-2 lines. Strong, but fair: attack decisions and systems, never a private person;
allegations stay 'reported' or 'suspected', never stated as fact; no insults, no stereotypes.
Last line points to the poll ('Vote in the poll, and tell me why in the comments.'). Do NOT ask the
poll question in the caption too.
poll.question: max 140 characters, concrete and loaded with the story's own detail
('Same affair, same suspected spy. If Jensen were Jennifer, would Nvidia have called her back?').
poll.options: 2-4 options, each max 30 characters, real sides people pick (not 'Other'); one may be 'Not sure'.""",
    },
    "data-race": {
        "medium": "video",
        "goal": "reach + watch time (a moving chart people watch to the end and share)",
        "use_when": "every second Wednesday: a story backed by years of official numbers for 3+ players",
        "structure": "Handled by src/race_data.py (verified series) and src/race.py (the video).",
    },
    "video-story": {
        "medium": "video",
        "goal": "reach + watch time (a story people watch to the end, in Tanya's own voice)",
        "use_when": "Saturdays only: one comparison or trend that becomes a 5-7 beat visual story",
        "structure": "Handled by src/video_day.py (story beats, voice-over script, animation).",
    },
    "one-chart": {
        "medium": "chart",
        "goal": "dwell time + shares",
        "use_when": "one comparison or trend tells the whole story at a glance",
        "structure": """PLAYBOOK = ONE CHART (single image):
The chart title IS the insight. Caption: hook, context line, then 2-3 short spoken lines
(what happened, why, what it means for the reader), then a landing line with a stance.""",
    },
}

DEFAULT_PLAYBOOK = {"carousel": "teardown", "text": "lateral-take", "stat-card": "lateral-take",
                    "chart": "one-chart", "tweet-card": "one-liner"}


def playbook_menu():
    """Short description of each playbook, injected into decide.py's prompt."""
    return "\n".join(f"- {k}: {v['medium']} · best for {v['goal']} · use when {v['use_when']}"
                     for k, v in PLAYBOOKS.items())


def resolve_playbook(angle):
    """Returns (playbook_name or None, output medium). Playbook wins over 'format'."""
    pb = (angle.get("playbook") or "").strip().lower()
    fmt = (angle.get("format") or "").strip().lower()
    if pb in PLAYBOOKS and (not fmt or fmt == PLAYBOOKS[pb]["medium"]):
        return pb, PLAYBOOKS[pb]["medium"]
    # format was changed (e.g. Telegram feedback "make it a text post"): format wins
    fmt = fmt or "carousel"
    return DEFAULT_PLAYBOOK.get(fmt), fmt


def get_format_instructions(fmt):
    s = style.load()
    cap_spec = style.caption_spec()
    comp_rules = style.composition_rules()
    common = f"{FACT_RULES}\n\n{TEXT_RULES}\n\n{CAPTION_SHAPE}\nCOMPOSITION RULES: {comp_rules}"

    instructions = {
        "text": f"""Format = TEXT-ONLY. The caption IS the entire post — no attachment.
Return JSON in the 'post' object: {{"format":"text","caption":"<{cap_spec}>"}}
{common}""",

        "poll": f"""Format = POLL (the caption is the whole post text, plus a LinkedIn poll; no image).
Return JSON in the 'post' object: {{"format":"poll","caption":"<{cap_spec}>",
"poll":{{"question":"max 140 characters","options":["max 30 characters", "...2 to 4 options"]}}}}
{common}""",

        "tweet-card": f"""Format = TWEET-CARD (a short caption + ONE square image that looks like a bold tweet).
The card carries the idea; the caption only adds the context line and why it matters.
THE HOOK THAT REACHED 100K (IDBI card, 4 Dec: 'Even government bank jobs aren't safe.'):
card line 1 = the sharpest TRUE takeaway, max 12 words.
- Use a consequence hook ('Even X isn't Y anymore', 'Your X now depends on Y') ONLY when the story
  itself shows a REAL, DIRECT effect on that group (IDBI staff, Indian IT workers on H-1B).
- NEVER invent a link: no 'your EMI', 'your job', 'your salary' on a foreign or unrelated story
  (19 Dec review: 'Your steel job rides on this coal deal' and 'bets could cost you more than your
  EMI' read as clickbait and died at 104-775 impressions).
- When there is no direct effect, lead with the most surprising true fact or contradiction instead.
- Lines 2-3: the 1-2 facts that prove it. Last line: why it matters.

Return JSON in the 'post' object: {{"format":"tweet-card","mode":"A or B",
"caption":"700-900 characters in Tanya's voice: the story behind the card, her stance, one question",
"card":{{"topic":"what this is about, 2-5 plain words","text":"2-4 short lines, max 45 words, use \\n between lines"}}}}
{FACT_RULES}

{TEXT_RULES}""",

        "stat-card": f"""Format = STAT-CARD (caption + ONE portrait 1080x1350 image that stops the scroll).
Pick the single most arresting REAL public stat from the angle, and pair it with a
comparison number so the reader feels the scale.
Return JSON in the 'post' object: {{"format":"stat-card","mode":"A or B",
"caption":"<{cap_spec}>",
"card":{{"topic":"what this is about, 2-5 plain words, e.g. 'EV charging in India'",
"headline":"the hook, max 10 words, same idea as caption line 1, names the subject",
"big_stat":"e.g. $4T (max 6 characters)","label":"what it measures (max 6 words)",
"compare":{{"value":"e.g. $3.5T","label":"the reference point (max 6 words)"}},
"context":"who did what, in plain words (max 14 words)",
"source":"publisher + year"}}}}
{common}""",

        "chart": f"""Format = CHART (one data-viz image + caption). Only choose this when you have
at least 3 REAL data points from the fact sheet.
{STORY_INTENT_GUIDE}
STRICT CHART RULES:
1. title = the INSIGHT as a full statement, max 9 words ('UPI now handles 4 in 5 digital payments'),
   NOT a label ('UPI market share').
2. subtitle = exactly what is measured + unit + scope ('% of digital payment volume, India').
   x_title = what the x axis shows ('Financial year'); y_title = measure + unit ('Share of payments (%)').
3. unit = the unit for value labels: '%', '$B', '₹ Cr', 'x', 'M users' ...
4. Add a reference point: either a 'benchmark' line (industry average, target, competitor)
   or a comparison across time/cohorts. Set 'highlight' to the bar that proves the point.
5. Max 6 categories. Short x labels (max 12 characters).
6. source = publisher + year. Never 'illustrative'.
Return JSON in the 'post' object: {{"format":"chart","mode":"A or B",
"caption":"<{cap_spec}>",
"chart":{{"story_intent":"trend|ranking|comparison|before-after|part-of-whole|gap-vs-benchmark",
"title":"insight statement",
"subtitle":"what is measured, unit, scope","unit":"%",
"x_title":"x-axis title","y_title":"y-axis title with unit",
"x_labels":["..."],"series":[{{"name":"series label","values":[1,2,3]}}],
"highlight":"the x label to emphasise",
"benchmark":{{"label":"e.g. Industry average","value":25}} or null,
"source":"publisher + year","takeaway":"the 'so what' in max 10 words"}}}}
{common}""",

        "carousel": f"""Format = CAROUSEL. Default {s.get('carousel_slides_min', 6)}-{s.get('carousel_slides_max', 8)} slides, but honor any slide count the
user's revision instructions request. Allowed range: 3 to 9 slides total (including the
cover and the CTA). Never exceed 9.
A carousel is read in 2 seconds per slide. Each slide = ONE idea, mostly visual, very little text.
Slide types you may use:
  cover:   {{"type":"cover","kicker":"topic tag, 2-3 words","title":"the hook, max 10 words","subtitle":"the promise of the deck, max 14 words"}}
  content: {{"type":"content","slide_no":N,"header":"the finding as a statement, max 7 words",
            "stat":{{"value":"40%","label":"what it measures, max 8 words","compare":"the reference point WITHOUT a leading 'vs', max 8 words"}} or null,
            "bullets":[{{"point":"the key point, max 8 words","detail":"supporting fact, max 12 words"}}],
            "source":"publisher + year for any number on this slide"}}
  chart:   {{"type":"chart","slide_no":N,"header":"the insight the chart proves, max 9 words",
            "chart":{{"story_intent":"trend|ranking|comparison|before-after|part-of-whole|gap-vs-benchmark",
            "subtitle":"what is measured + unit","unit":"%",
            "x_title":"x-axis title","y_title":"y-axis title with unit",
            "x_labels":["..."],"series":[{{"name":"label","values":[1,2,3]}}],"highlight":"x label",
            "benchmark":{{"label":"...","value":0}} or null,"takeaway":"so-what, max 10 words","source":"publisher + year"}}}}
  cta:     {{"type":"cta","header":"closing line that lands harder than the hook","subtitle":"soft CTA, e.g. 'Save this for your next strategy review'"}}
CAROUSEL RULES:
- Max 3 bullets per content slide (max 2 if the slide has a stat). Prefer a stat + 2 bullets.
- At least half the content slides should have a 'stat' with a 'compare'.
- Use AT MOST ONE chart slide, and only with 3+ REAL data points. Otherwise skip it.
- Choose each slide's data view from the story: {STORY_INTENT_GUIDE}
- Never repeat a point across slides. Each slide must add something new.
- The deck must tell a story: hook -> what's happening -> why -> what it means -> what to do.
Return JSON in the 'post' object: {{"format":"carousel","mode":"A or B",
"caption":"<{cap_spec}>",
"slides":[ ...cover first, then content/chart slides, cta last... ]}}
{common}""",
    }
    return instructions.get(fmt, instructions["carousel"])


# ---------------------------------------------------------
# SAFETY NET: clean up whatever the model returns
# ---------------------------------------------------------
_BAD_SOURCES = ("illustrative", "tbd", "estimate", "hypothetical", "example", "n/a", "unknown")

def _real_source(src):
    src = str(src or "").strip().lower()
    return bool(src) and not any(b in src for b in _BAD_SOURCES)

def _chart_ok(ch):
    if not isinstance(ch, dict) or not _real_source(ch.get("source")):
        return False
    series = [x for x in ch.get("series", []) if x.get("values")]
    return bool(series) and len(ch.get("x_labels", [])) >= 2

def normalize(deck):
    """AI models sometimes return the right content in the wrong shape (a slide as a plain
    string, a bullet list as one string, card/chart as text). Fix the shape so later steps
    never crash on it."""
    if not isinstance(deck, dict):
        return {"caption": str(deck or "")}
    if not isinstance(deck.get("caption"), str):
        deck["caption"] = str(deck.get("caption") or "")
    slides = deck.get("slides")
    if slides is not None:
        if not isinstance(slides, list):
            slides = [slides]
        fixed = []
        for i, sl in enumerate(slides):
            if isinstance(sl, str):
                sl = {"type": "cover" if i == 0 else "content", "header": sl, "title": sl}
            if not isinstance(sl, dict):
                continue
            b = sl.get("bullets")
            if isinstance(b, str):
                sl["bullets"] = [x.strip(" -•→") for x in b.split("\n") if x.strip()]
            elif b is not None and not isinstance(b, list):
                sl["bullets"] = []
            for k in ("stat", "chart"):
                if k in sl and not isinstance(sl[k], dict):
                    sl.pop(k)
            fixed.append(sl)
        deck["slides"] = fixed
    for k in ("card", "chart"):
        if k in deck and not isinstance(deck[k], dict):
            deck.pop(k)
    return deck


def sanitize(deck):
    """Drop fake-data charts, cap bullets, so a weak draft can't publish junk visuals."""
    deck = normalize(deck)
    fmt = deck.get("format")
    notes = []
    if fmt == "chart" and not _chart_ok(deck.get("chart")):
        deck["format"] = "text"; deck.pop("chart", None)
        notes.append("chart dropped (no real source or too few data points) -> posted as text")
    if fmt == "stat-card":
        card = deck.get("card", {})
        if not _real_source(card.get("source")):
            deck["format"] = "text"; deck.pop("card", None)
            notes.append("stat-card dropped (no real source) -> posted as text")
    if fmt == "carousel":
        kept = []
        for sl in deck.get("slides", []):
            if sl.get("type") == "chart" and not _chart_ok(sl.get("chart")):
                notes.append(f"chart slide '{sl.get('header','')}' dropped (no real source)")
                continue
            if sl.get("type") == "content":
                for b in sl.get("bullets", []) or []:   # a source name is not a detail
                    if isinstance(b, dict) and re.fullmatch(r"[A-Z][\w .&'-]{1,40}\s(19|20)\d\d", str(b.get("detail", "")).strip()):
                        b["detail"] = ""
                cap = 2 if sl.get("stat") else (5 if "framework" in str(sl.get("header", "")).lower() else 3)
                if len(sl.get("bullets", [])) > cap:
                    sl["bullets"] = sl["bullets"][:cap]
            kept.append(sl)
        deck["slides"] = kept
    if notes:
        deck["_quality_notes"] = notes
    return deck

# --- Unicode 'bold' emphasis: model marks **like this**, we convert deterministically ---
def _bold_char(ch):
    o = ord(ch)
    if "A" <= ch <= "Z": return chr(0x1D5D4 + o - 65)   # sans-serif bold A-Z
    if "a" <= ch <= "z": return chr(0x1D5EE + o - 97)   # sans-serif bold a-z
    if "0" <= ch <= "9": return chr(0x1D7EC + o - 48)   # sans-serif bold 0-9
    return ch

def apply_emphasis(text):
    if not isinstance(text, str):
        return text
    text = re.sub(r"\*\*(.+?)\*\*", lambda m: "".join(_bold_char(c) for c in m.group(1)), text)
    return text.replace("**", "")   # drop any stray/unbalanced markers so none leak to LinkedIn

HOOK_PATTERNS = """Proven hook patterns (pick the best fit; max 12 words; everyday words; no question; no jargon):
- curiosity gap: hint at a hidden reason without giving it away ('GTA 6 made $3.8B. The real winner isn't Rockstar.')
- surprising contrast: two facts that shouldn't sit together ('A ₹10 soda is beating Coke in towns Coke built.')
- odd precise number: a specific, unexpected number ('It took 4,745 days to make $3.8 billion.')
- nobody-is-talking-about: point at the ignored part ('Everyone saw GTA 6's sales. Nobody saw the wait.')
- before/after: then vs now in one breath ('In 2013 it took 3 days. In 2026, 24 hours.')
- the reframe: 'X isn't a Y story. It's a Z story.'"""


def _hook_subject_rule(brief):
    if not brief or not brief.get("keywords"):
        return ""
    return ("EVERY hook must name the subject in plain words, using one of: "
            + ", ".join(brief["keywords"]) + f". Catchy is good, but a reader must know it is about "
            f"{brief['topic']} from line 1 alone.")


def _best_hook(deck, angle, brief=None):
    """Write 6 hooks with different proven patterns, pick the one a mindless scroller
    would stop for, and put it on line 1 (and on the cover/card)."""
    cap = deck.get("caption", "")
    if not cap:
        return deck
    from src.simplify import mom_test
    user = f"""Post (caption): {cap[:1500]}
Tanya's angle: {angle.get('my_read','')}

{HOOK_PATTERNS}

Write 6 first lines for this post, each using a DIFFERENT pattern. Imagine someone
scrolling LinkedIn on autopilot: which line makes them stop and tap 'see more'?
It must be true to the post (no new numbers beyond those in the caption) and pass the
mom test (a non-business reader gets it instantly). Then pick the best one.
{_hook_subject_rule(brief)}
Return JSON: {{"hooks":[{{"text":"...","pattern":"..."}}],"best":0,"why":"one line"}}"""
    try:
        out = chat_json(system_write(), user, temperature=0.9, role="creative")
        hooks = [h for h in out.get("hooks", []) if isinstance(h, dict) and h.get("text")]
        best = hooks[int(out.get("best", 0))] if hooks else None
    except Exception as ex:
        print(f"  WARN hook pass failed: {ex}")
        return deck
    if brief and brief.get("keywords"):
        from src.context import _has
        named = [h for h in hooks if _has(h["text"], brief["keywords"])]
        if best not in named:
            best = named[0] if named else None   # a hook that hides the subject is never used
    if not best or len(best["text"]) > 95:
        return deck
    # reject hooks that bring jargon back
    if any("jargon" in i or "short form" in i for i in mom_test({"caption": best["text"]})["issues"]):
        return deck
    lines = cap.split("\n")
    lines[0] = best["text"]
    deck["caption"] = "\n".join(lines)
    if deck.get("card"):
        deck["card"]["headline"] = best["text"]
    for sl in deck.get("slides", []) or []:
        if sl.get("type") == "cover":
            sl["title"] = best["text"]
            break
    deck["hook"] = {"text": best["text"], "pattern": best.get("pattern", ""), "why": out.get("why", "")}
    return deck


LABELS = re.compile(r"^\s*(?:\*\*)?(my read|my take|in simple words|takeaway|bottom line|the takeaway|"
                    r"tl;dr|here's the thing)\s*:\s*(?:\*\*)?\s*", re.I)
QUIZ_END = re.compile(r"^\s*(which|who|what)\b[^?]*\b(will|would|should|could)\b[^?]*\?\s*$", re.I)


def tidy_caption(deck):
    """Code-only clean-up so every caption talks like a person (Nov 2026 creator teardown):
    no arrow/bullet lines, no 'My read:'-style labels, at most one hashtag. Never fails."""
    cap = str(deck.get("caption") or "")
    if not cap:
        return deck
    out, tags = [], []
    for line in cap.split("\n"):
        t = re.sub(r"^\s*(?:→|->|•|▪|◦|-\s)\s*", "", line)
        t = LABELS.sub("", t)
        if t[:1].islower() and t != line.strip():
            t = t[:1].upper() + t[1:]
        words = t.split()
        if words and all(w.startswith("#") for w in words):      # a hashtag-only line
            tags += words
            continue
        out.append(t.rstrip())
    while out and not out[-1].strip():
        out.pop()
    if tags:
        out += ["", tags[0]]                                      # keep only the first hashtag
    deck["caption"] = "\n".join(out)
    return deck


def end_on_question(deck):
    """21 Dec RCA: a later pass put an unrelated line after the closing question. The question
    is the last thing people read, so any non-hashtag line after it moves above it."""
    cap = deck.get("caption")
    if not isinstance(cap, str) or "?" not in cap:
        return deck
    lines = cap.split("\n")
    qi = max(i for i, l in enumerate(lines) if "?" in l)
    after = [l for l in lines[qi + 1:] if l.strip()]
    stray = [l for l in after if not l.strip().startswith("#")]
    if not stray:
        return deck
    tags = [l for l in after if l.strip().startswith("#")]
    deck["caption"] = "\n".join(lines[:qi] + stray + [lines[qi]] + tags)
    return deck


def style_issues(deck):
    """What still breaks the house style after tidy_caption (drives the tighten pass)."""
    cap = str(deck.get("caption") or "")
    lines = [l for l in cap.split("\n") if l.strip() and not l.strip().startswith("#")]
    found = []
    # 24 Dec: cards 700-900, text 1,000-1,400, carousels under 300 (voice rules)
    limit = {"tweet-card": 1000, "stat-card": 1000, "carousel": 350}.get(deck.get("format"), 1500)
    if len(cap) > limit:
        found.append(f"caption is {len(cap)} characters (aim for under {limit - 50})")
    if lines and QUIZ_END.match(lines[-1]):
        found.append("ends with a quiz/prediction question")
    return found


def _tighten(deck, angle):
    """One AI pass, only when needed: shorten to one spoken idea and fix a quiz ending.
    Numbers are re-checked afterwards by the number guard."""
    found = style_issues(deck)
    if not found:
        return deck
    fmt = deck.get("format")
    limit = {"tweet-card": 900, "stat-card": 900, "carousel": 300}.get(fmt, 1400)
    user = f"""Rewrite this LinkedIn caption. Problems: {'; '.join(found)}.
Rules: max {limit} characters. ONE idea. Keep line 1 (the hook) and line 2 (the context line:
who did what, where) unless they break a rule. Plain spoken sentences, each on its own line;
no arrows, bullets or labels like 'My read:'. Keep only facts and numbers already in it.
Last line: a clear stance, or a real question people answer from their own life
(e.g. 'What did your distributor tell you?'), NEVER 'Which company will…?'-style quizzes.
At most one hashtag at the end.
Return JSON: {{"caption":"..."}}

CAPTION:
{deck.get('caption','')}"""
    try:
        new = chat_json(system_write(), user, temperature=0.4, role="strict", effort="low").get("caption")
    except Exception as ex:
        print(f"  WARN tighten pass failed: {ex}")
        return deck
    if isinstance(new, str) and 80 < len(new) < len(deck["caption"]) + 100:
        deck["caption"] = new
    return tidy_caption(deck)


def _repair_unverified_numbers(deck, angle, fmt):
    """Hard guard against made-up numbers: if the draft uses numbers that are not in the
    verified fact sheet, ask the model to rewrite those parts without them. One repair pass;
    anything still unverified is reported to Telegram via _quality_notes."""
    from src.research import audit_numbers, fact_sheet
    bad = audit_numbers(deck, angle.get("research"))
    if not bad:
        return deck
    print(f"  repair: removing unverified numbers {bad}")
    keep = {k: deck[k] for k in ("format", "playbook", "sources", "written_by", "mom_test") if k in deck}
    user = f"""This LinkedIn post draft uses numbers that are NOT in the verified fact sheet:
{', '.join(bad)}

{fact_sheet(angle.get('research'))}

Rewrite the draft so that every one of those numbers is either replaced by a number from the
fact sheet (with its source) or removed and the point made in words ('more than doubled' is
also NOT allowed unless the fact sheet supports it; use qualitative phrasing like 'a sharp jump').
If a chart or stat depended on removed numbers, drop that chart/stat (for a carousel, turn
the slide into a content slide). Keep the structure, tone, hook and length otherwise.
Return the full corrected post as JSON in the same schema: {{"post": {{...}}}}

DRAFT:
{json.dumps({k: v for k, v in deck.items() if not k.startswith('_')}, ensure_ascii=False)}"""
    try:
        fixed = chat_json(system_write(), user, temperature=0.3, role="strict").get("post")
    except Exception as ex:
        print(f"  WARN repair pass failed: {ex}")
        fixed = None
    if isinstance(fixed, dict) and fixed.get("caption"):
        fixed.update(keep)
        fixed["format"] = fmt
        deck = sanitize(fixed)
    still = audit_numbers(deck, angle.get("research"))
    if still:
        deck.setdefault("_quality_notes", []).append(
            "UNVERIFIED numbers still in the draft, check or edit before approving: " + ", ".join(still[:8]))
    return deck


# What each day's format MUST deliver (19 Dec: Thursday 'debates' read like analysis, nobody argued).
FORMAT_TESTS = {
    "contrarian-take": [
        "Line 1 states a popular belief and flips it, or takes a side, about something professionals actually argue about.",
        "There is ONE clear stance, said plainly in one sentence ('I think X', 'X is wrong').",
        "It names who would disagree, or the best counter-argument, and answers it.",
        "The last line invites pushback with a question people can answer by picking a side.",
        "It reads like an opinion, not an industry analysis or a news summary."],
    "teardown": [
        "The cover slide works alone as a bold claim of max 10 words and names the company or brand.",
        "Every content slide has at most 25 words.",
        "At least two slides say what changes for employees, customers or investors.",
        "The last slide takes a stance and asks a question people answer from their own career."],
    "lateral-take": [
        "Line 1 makes the unexpected link explicit.",
        "It takes a clear position on what the link means.",
        "It ends on a stance or a question people can answer from their own experience."],
    "poll-take": [
        "There is a poll with a question that forces a side and 2-4 real options.",
        "The caption takes a clear side before the poll.",
        "The caption does not repeat the poll question."],
    "one-liner": [
        "card.text has 2-4 short lines and under 45 words.",
        "On a Number Wednesday the card is built around ONE verified number plus a comparison that makes it land.",
        "Card line 1 is the sharpest TRUE takeaway; any 'your X' consequence is real and direct, never invented.",
        "The caption names who/what/where in its first line."],
    "witty-trend": [
        "Card line 1 is playful but TRUE; any 'your X' consequence is real and direct, never invented.",
        "card.text is under 45 words.",
        "It ends with an easy question people answer from their own life."],
}


def enforce_format(deck, angle, playbook):
    """Check the draft against its format's must-haves; rewrite only what fails (facts unchanged)."""
    tests = FORMAT_TESTS.get(playbook)
    if not tests:
        return deck
    body = {k: deck.get(k) for k in ("caption", "card", "poll", "slides") if deck.get(k)}
    out = chat_json(system_write(), f"""FORMAT: {playbook}. The draft MUST pass every test:
""" + "\n".join(f"{i+1}. {t}" for i, t in enumerate(tests)) + f"""

DRAFT (JSON): {json.dumps(body, ensure_ascii=False)}

If every test passes, return {{"pass": true}}.
Otherwise return {{"pass": false, "failed": [test numbers], "post": {{same keys as the draft, fixed}}}}.
Keep every fact and number exactly; change only wording and structure; keep the caption under 900 characters.""",
                    temperature=0.3, role="strict", effort="medium", max_tokens=2500)
    if not isinstance(out, dict) or out.get("pass") or not isinstance(out.get("post"), dict):
        return deck
    fixed = dict(deck)
    for k, v in out["post"].items():
        if k in body and v:
            fixed[k] = v
    fixed.setdefault("_quality_notes", []).append(f"format check fixed tests {out.get('failed')}")
    return fixed


def write_post(angle):
    playbook, fmt = resolve_playbook(angle)

    # Build the base instructions
    user = f"""Angle: {angle['headline']} 
Domain: {angle.get('domain','?')} | Hook: {angle.get('hook_type','?')} 
Data hook: {angle.get('data_hook','?')} 
Why now (the spark, NOT the content): {angle.get('why_now','?')}
Everyone says (the obvious take to move past): {angle.get('everyone_says','?')}
My read (Tanya's deeper layer, the heart of the post): {angle.get('my_read','?')}
Anchor (the famous name/story to open on, if any): {angle.get('anchor','') or '-'}
"""

    # CACHE BUSTER: Force the model to treat this as a brand new request
    user += f"\n[Request ID: {time.time()}]\n"
    
    # ---------------------------------------------------------
    # TIME ANCHOR (Point 2)
    # ---------------------------------------------------------
    current_date = datetime.datetime.now().strftime("%B %Y")
    user += f"""
CRITICAL TIME ANCHOR: The current date is {current_date}. All statistics, market sizing, and trend references MUST reflect the 2025-2026 reality. You are strictly forbidden from citing 2023 or 2024 data to describe the 'current' state of the market. If recent data is unavailable, frame the trend contextually without faking recent numbers.
"""

    # CONTEXT: who/what/where in plain words, so a catchy hook never hides the subject
    from src import context as ctx
    brief = ctx.brief(angle, chat_json=chat_json)
    user += "\n" + ctx.RULE.format(context_line=brief["context_line"]) + \
            f"\nTopic: {brief['topic']} | Who: {', '.join(brief['who']) or '-'} | What happened: {brief['what']}\n"

    # Base format spec FIRST (the default template)...
    user += f"\n{get_format_instructions(fmt)}\n"
    user += f"\nWRITING DIRECTION (from top-performer teardown):\n{for_writing()}\n"
    try:
        from src import sheets as _sh
        learned = (_sh.get_learnings() or "").strip()
    except Exception:
        learned = ""
    try:
        from src.weekly_recap import for_writer
        recap = for_writer()
    except Exception:
        recap = ""
    if recap:
        user += "\n" + recap + "\n"
    if learned:
        user += ("\nWHAT TANYA'S OWN NUMBERS SAY (apply the DO NEXT points where they fit this post; "
                 "the playbook and facts rules still win):\n" + learned[:1200] + "\n")
    if angle.get("reader_stakes"):
        user += f"\nReader stakes to make explicit by line 3: {angle['reader_stakes']}\n"
    from src.hooks import KIT as _KIT, VOICE as _VOICE
    user += "\n" + _KIT + "\n" + _VOICE
    if angle.get("who_feels_it"):
        user += f"\nWho feels it (say it by line 3): {angle['who_feels_it']}\n"
    if angle.get("shocking_truth"):
        user += f"Shocking truth to land early: {angle['shocking_truth']}\n"
    rb = angle.get("reader_brief") or {}
    if rb:
        user += ("\nREADER PANEL BRIEF (your real audience read this topic before you write; obey it):\n"
                 f"- They will only care if the post shows: {rb.get('needs','')}\n"
                 f"- They scroll past if: {rb.get('avoid','')}\n")
    from src.research import fact_sheet
    user += f"\n{fact_sheet(angle.get('research'))}\n"
    if playbook:
        user += f"\n{PLAYBOOKS[playbook]['structure']}\nGoal of this post: {PLAYBOOKS[playbook]['goal']}.\n"
    
    # ---------------------------------------------------------
    # THE CLARIFICATION RULE (Point 1)
    # ---------------------------------------------------------
    user += """
THE CLARIFICATION RULE:
If the user's extra direction (below) is brief, vague, or fundamentally changes the angle such that you are unsure what they want, DO NOT draft the full post. Instead, set "status": "clarify", leave the post payload empty, and use the "message" field to ask 1-2 sharp questions to align on the direction or propose a quick outline.
If you understand the instructions clearly and can draft a high-quality post, set "status": "draft" and place the full output in the "post" object.

EXPECTED JSON SCHEMA:
{
  "status": "draft" | "clarify",
  "message": "Your question or outline here (used ONLY if status is clarify, otherwise empty)",
  "post": {
    // The actual post data (format, mode, caption, slides/chart, etc.) based on the format requested above.
  }
}
"""

    # ...then the user's revision feedback LAST, with explicit precedence so it
    # outranks the defaults above (including slide count, structure, and tone).
    if angle.get("extra_direction"):
        user += ("\n=== USER REVISION INSTRUCTIONS — HIGHEST PRIORITY ===\n"
                 f"{angle['extra_direction']}\n"
                 "Apply ALL of these. They OVERRIDE any conflicting default rule above, "
                 "including the number of slides, the structure, the tone, and the wording. "
                 "If a specific slide count is requested, produce EXACTLY that many "
                 "(never fewer than 3, never more than 9).\n")

    wrapper = chat_json(system_write(), user, temperature=0.7, role="creative", allow_slow=True)
    from src.llm import label as _llm_label
    written_by = _llm_label()
    
    # --- DEFENSE: Unwrap if the LLM accidentally returns a list [ {..} ] ---
    if isinstance(wrapper, list) and len(wrapper) > 0:
        wrapper = wrapper[0]
        
    # --- DEFENSE: Legacy Fallback if the LLM ignores the wrapper and returns the post directly ---
    if "status" not in wrapper and "post" not in wrapper:
        wrapper = {"status": "draft", "message": "", "post": wrapper}
        
    if wrapper.get("status") == "clarify":
        return wrapper  # Return early, let the handler prompt the user in Telegram

    # If it's a draft, process the post payload
    deck = wrapper.get("post", {})
    deck["format"] = fmt  # enforce, in case the model omits it
    deck["playbook"] = playbook
    deck["written_by"] = written_by
    res = angle.get("research") or {}
    deck["sources"] = res.get("sources", [])[:10]
    deck = sanitize(deck)
    from src.simplify import simplify
    # optional passes: each one is guarded, so a bad AI answer can't break the post
    from src.guard import guarded, autofix
    if not angle.get("safe_mode"):
        deck = guarded("plain-language rewrite",
                       lambda d: normalize(simplify(d, angle, chat_json=chat_json, system=system_write())), deck)
        deck["format"] = fmt
        deck = guarded("hook", _best_hook, deck, angle, brief)
        deck = guarded("house style", tidy_caption, deck)
        deck = guarded("tighten", _tighten, deck, angle)
    deck = guarded("number check", _repair_unverified_numbers, deck, angle, fmt)
    deck = guarded("format check", enforce_format, deck, angle, playbook)  # the day's format must-haves
    if not angle.get("safe_mode"):
        from src import panel
        deck = guarded("reader panel", panel.gate, deck, angle)           # would real readers stop and read?
    deck = guarded("context", ctx.ensure, deck, brief, chat_json)          # last word: subject must be clear
    deck = guarded("house style", tidy_caption, deck)
    deck = guarded("end on the question", end_on_question, deck)
    for issue in style_issues(deck):
        deck.setdefault("_quality_notes", []).append("Style: " + issue)
    deck = autofix(deck, fallback_caption=str(deck.get("caption") or ""))
    fmt = deck["format"]
    if isinstance(deck.get("caption"), str):
        deck["caption"] = apply_emphasis(deck["caption"])   # **marks** -> Unicode bold
        
    wrapper["post"] = deck
    return wrapper

# ---- validation reused by the test gate and later by the pipeline ------------
def validate(deck):
    if isinstance(deck, dict) and "post" in deck and "caption" not in deck:
        deck = deck["post"]          # accept the {"status","post"} wrapper too
    s = style.load()
    min_chars = int(s.get("caption_min_chars", 900))
    max_chars = int(s.get("caption_max_chars", 1300))
    
    fmt = deck.get("format")
    cap = deck.get("caption", "")
    
    assert cap.strip(), "empty caption"
    if not (min_chars - 600) <= len(cap) <= (max_chars + 600):
        print(f"  WARN caption length {len(cap)} outside preferred {min_chars}-{max_chars}")
    
    if fmt == "text":
        return True
    if fmt == "poll":
        pl = deck.get("poll") or {}
        assert 0 < len(str(pl.get("question") or "")) <= 140, "poll question missing or over 140 chars"
        assert 2 <= len(pl.get("options") or []) <= 4, "poll needs 2-4 options"
        assert all(0 < len(o) <= 30 for o in pl["options"]), "poll option over 30 chars"
        return True
    assert deck.get("mode") in ("A", "B"), "visual format needs mode A or B"
    if fmt == "tweet-card":
        assert str((deck.get("card") or {}).get("text") or "").strip(), "tweet-card missing text"
    elif fmt == "stat-card":
        assert deck["card"].get("big_stat"), "stat-card missing big_stat"
    elif fmt == "chart":
        c = deck["chart"]
        assert c.get("series") and (c.get("chart_type") or c.get("story_intent")), "chart missing series/type"
    elif fmt == "carousel":
        n = len(deck["slides"])
        # 3-9 keeps the whole range publishable: post_images() allows max 9 images
        assert 3 <= n <= 9, f"carousel slide count off (got {n}, allowed 3-9)"
        for _s in deck["slides"]:
            if _s.get("type") == "chart":
                _ch = _s.get("chart", {})
                assert _ch.get("series") and (_ch.get("chart_type") or _ch.get("story_intent")), \
                    "carousel chart slide missing series/story_intent"
    else:
        raise AssertionError(f"unknown format {fmt}")
    return True

if __name__ == "__main__":
    print("Testing dynamic style load from src.style...")
    s = style.load(force=True)
    print(f"Loaded {len(s)} style variables.")
    
    # self-test: exercise all four formats
    base = {"headline": "AI didn't kill the GenAI pilot. The CFO did.",
            "domain": "emerging-tech", "hook_type": "hot-take",
            "data_hook": "40% of GenAI pilots stall before production (McKinsey 2026)",
            "why_now": "McKinsey: 40% of GenAI pilots stall before production"}
    os.makedirs("data", exist_ok=True)
    results = {}
    for fmt in ("text", "stat-card", "chart", "carousel"):
        angle = dict(base, format=fmt)
        wrapper = write_post(angle)
        
        if wrapper.get("status") == "clarify":
            print(f"  {fmt:>10}: MODEL ASKED TO CLARIFY -> {wrapper.get('message')}")
            continue
            
        deck = wrapper["post"]
        validate(deck)
        results[fmt] = deck
        extra = (f"{len(deck.get('slides',[]))} slides" if fmt == "carousel"
                 else f"mode {deck.get('mode','-')}")
        print(f"  {fmt:>10}: caption {len(deck['caption'])} chars | {extra}  OK")
        
    if "carousel" in results:
        json.dump(results["carousel"], open("data/last_deck.json", "w"),
                  indent=2, ensure_ascii=False)
        print("\nSaved a sample carousel to data/last_deck.json")
    print("PHASE (write-style) PASS")