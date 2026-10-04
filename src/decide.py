from src.voice import system_decide, get_genres, get_treatments
from src import sheets, ledger
from src.trends import get_trends
from src.llm import chat_json
import difflib, json as _json
from src import style

from src import sheets

# 1. Pull recently published items to build a strict exclusion list
published_rows = sheets.get_published() # or your equivalent sheet function for published items
recent_titles = [row.get("title") or row.get("headline") or row.get("topic") for row in published_rows[-15:]] # look at the last 15 published posts

exclusion_block = ""
if recent_titles:
    exclusion_block = f"""
    CRITICAL EXCLUSION LIST:
    The following topics/headlines have ALREADY been published recently. You are strictly FORBIDDEN from proposing any angles, themes, or headlines related to them:
    - """ + "\n    - ".join([t for t in recent_titles if t])

RULES = f"""You are Tanya's content strategist. Take ANY genuinely trending news/topic and
look at it through a senior strategist's lens — explain the "why" behind the move, what it
signals, how it shifts the board. Not generic career platitudes; sharp business analysis.

Rules:
- Each angle MUST cite a REAL trend headline OR a backlog idea in 'why_now'. Never invent news.
- PRIORITIZE backlog ideas that fit a current trend; fill the rest from trends.
- Optimize for ENGAGEMENT RATE: contrarian/relatable angles that spark strategic debate + saves.
- Spread the 3 angles across DIFFERENT genres and DIFFERENT treatments — variety is the point.
- genre: one of {get_genres()}
- treatment: one of {get_treatments()} (the editorial approach)
- format: text | stat-card | chart | carousel (the output medium; not everything is a carousel)
- theme_signature: 6-8 words capturing the CORE CLAIM (used for dedup).
- {exclusion_block}"""

def build_prompt(trends, recent_themes, learnings, backlog, n=3):
    trend_block = "\n".join(f"- {t['title']} [{t['source']}]" for t in trends[:25])
    theme_block = "\n".join(f"- {t}" for t in recent_themes) or "(none yet)"
    backlog_block = "\n".join(
        f"- {b.get('idea','')} ({b.get('domain','')})" for b in backlog) or "(none)"
    return f"""{RULES}{style.format_bias()}

USER BACKLOG IDEAS (prioritize any that fit a trend):
{backlog_block}

REAL TRENDS THIS WEEK (use for why_now):
{trend_block}

DO NOT REPEAT these recent post themes (reject overlapping core claims):
{theme_block}

WHAT WORKED RECENTLY (bias toward this): {learnings or "(no data yet)"}

Return JSON with EXACTLY {n} distinct angles:
{{"angles":[{{"headline":"...","genre":"<one>","treatment":"<one>",
"hook_type":"hot-take|math-chain|equation-bust|numbers-first",
"theme_signature":"6-8 words","why_now":"cites a real headline/backlog above",
"data_hook":"specific public stat/claim","format":"text|stat-card|chart|carousel",
"source_type":"backlog|trend"}}]}}
Make the {n} angles genuinely different from each other."""

def _guard_pass(a, recent_themes, last_genre):
    if a.get("genre") == last_genre:            # rotation now on genre
        return False, "genre-rotation"
    sig = a.get("theme_signature", "")
    if any(difflib.SequenceMatcher(None, sig.lower(), r.lower()).ratio() > 0.6
           for r in recent_themes):
        return False, "theme-repeat"
    if not a.get("why_now", "").strip():
        return False, "no-why-now"
    return True, "ok"

def decide(trends=None, recent_themes=None, last_genre=None,
           learnings=None, backlog=None, use_sheet=True, n=3):
    if use_sheet:
        try:
            sheets.sync_to_ledger()
            if learnings is None: learnings = sheets.get_learnings()
            if backlog is None:   backlog = sheets.get_backlog(open_only=True)
        except Exception as ex:
            print(f"  WARN sheet unavailable, trend-only: {ex}")
    learnings = learnings or ""
    backlog = backlog or []
    trends = trends if trends is not None else get_trends()
    recent_themes = recent_themes if recent_themes is not None else ledger.recent_themes()
    last_genre = last_genre if last_genre is not None else ledger.last_pillar()  # last genre

    # ask for extra so guards can cull and still leave n
    raw = chat_json(system_decide(), build_prompt(trends, recent_themes, learnings, backlog, n=n+3))
    angles = raw.get("angles", [])
    kept, dropped = [], []
    for a in angles:
        ok, why = _guard_pass(a, recent_themes, last_genre)
        (kept if ok else dropped).append(a if ok else (a, why))
    return kept[:n], dropped

def revise_angle(angle, feedback_log):
    history = "\n".join(f"- {f}" for f in feedback_log)
    user = f"""Current angle: {_json.dumps(angle, ensure_ascii=False)}

Apply ALL of this feedback, in order (later notes refine earlier ones):
{history}

Return a REVISED single angle, same JSON fields, satisfying every point.
Fix any field overlap (why_now and data_hook must say DIFFERENT things).
Return {{"angle": {{...}}}}."""
    return chat_json(system_decide(), user).get("angle", angle)