import sys, os, json, difflib
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.llm import chat_json
from src import ledger
from src.trends import get_trends
from src.voice import SYSTEM_DECIDE
from src import sheets

RULES = """Rules:
- Each angle MUST cite a REAL trend headline OR a backlog idea, in 'why_now'. Never invent news.
- PRIORITIZE the user's backlog ideas: if a backlog idea fits a current trend, build an angle on it first. Fill remaining slots from trends.
- Optimize for ENGAGEMENT RATE: contrarian/relatable angles that spark strategic debate + saves.
- Spread angles across DIFFERENT domains; let the trends/ideas decide which.
- domain: label it (macro | vc | corp-strategy | gtm | emerging-tech | innovation | career | fintech-product)
- theme_signature: 6-8 words capturing the CORE CLAIM (used for dedup).
- source_type: "backlog" if built from a user idea, else "trend"."""

def build_prompt(trends, recent_themes, learnings, backlog):
    trend_block = "\n".join(f"- {t['title']}" for t in trends[:20])
    theme_block = "\n".join(f"- {t}" for t in recent_themes) or "(none yet)"
    backlog_block = "\n".join(
        f"- {b.get('idea','')} ({b.get('domain','')})" for b in backlog) or "(none)"
    
    return f"""{RULES}

USER BACKLOG IDEAS (prioritize these — build angles on the ones that fit a trend):
{backlog_block}

REAL TRENDS THIS WEEK (use for why_now):
{trend_block}

DO NOT REPEAT these recent post themes (reject overlapping core claims):
{theme_block}

WHAT WORKED RECENTLY (bias toward this): {learnings or "(no data yet)"}

Return JSON: {{"angles":[{{"headline":"...","domain":"<label>","hook_type":"hot-take|math-chain|equation-bust|numbers-first","theme_signature":"6-8 words","why_now":"cites a real headline or backlog idea above","data_hook":"specific public stat/claim","format":"text|stat-card|chart|carousel","source_type":"backlog|trend"}}]}}
Return exactly 5 angles."""

def theme_is_repeat(sig, recent, threshold=0.6):
    return any(difflib.SequenceMatcher(None, sig.lower(), r.lower()).ratio() > threshold
               for r in recent)

def decide(trends=None, recent_themes=None, last_pillar=None, learnings=None, backlog=None, use_sheet=True):
    if use_sheet:
        try:
            sheets.sync_to_ledger()                       # hydrate from real history
            if learnings is None: learnings = sheets.get_learnings()
            if backlog   is None: backlog   = sheets.get_backlog(open_only=True)
        except Exception as ex:
            print(f"  WARN sheet unavailable, running trend-only: {ex}")
            
    learnings = learnings or ""
    backlog   = backlog or []
    trends        = trends        if trends        is not None else get_trends()
    recent_themes = recent_themes if recent_themes is not None else ledger.recent_themes()
    last_pillar   = last_pillar   if last_pillar   is not None else ledger.last_pillar()

    raw = chat_json(SYSTEM_DECIDE, build_prompt(trends, recent_themes, learnings, backlog))
    angles = raw.get("angles", [])

    kept, dropped = [], []
    for a in angles:
        # Check against domain instead of pillar based on the new schema
        if a.get("domain") == last_pillar:
            dropped.append((a, "pillar-rotation")); continue
        if theme_is_repeat(a.get("theme_signature", ""), recent_themes):
            dropped.append((a, "theme-repeat")); continue
        if not a.get("why_now", "").strip():
            dropped.append((a, "no-why-now")); continue
        kept.append(a)
    return kept, dropped

import json as _json

def revise_angle(angle, feedback_log):
    """feedback_log: list of all feedback strings so far (compounding)."""
    history = "\n".join(f"- {f}" for f in feedback_log)
    user = f"""Current angle: {_json.dumps(angle, ensure_ascii=False)}

The user has given this feedback (apply ALL of it, in order — later notes refine earlier ones):
{history}

Return a REVISED single angle, same JSON fields, that satisfies every point of feedback.
Fix overlap between fields (e.g. why_now and data_hook must say DIFFERENT things).
Return {{"angle": {{...}}}}."""
    out = chat_json(SYSTEM_DECIDE, user)
    return out.get("angle", angle)

if __name__ == "__main__":
    # SELF-TEST with a seeded ledger (no live calls except LLM)
    seeded_themes = [
        "AI will replace all entry level jobs",
        "600 applications to land 5 offers",
        "Fintech UPI killed the debit card",
        "Startups in India overpay junior PMs",
    ]
    # Updated to match one of the new valid domains
    seeded_last_pillar = "fintech-product" 
    
    fake_trends = [{"title": "WEF Future of Jobs 2026 report released", "source": "news", "url": ""},
                   {"title": "India startup funding rebounds Q2 2026", "source": "news", "url": ""},
                   {"title": "LinkedIn: AI skills now in 40% of job posts", "source": "news", "url": ""}]

    # Note: use_sheet=False is critical here so it doesn't crash the offline test
    kept, dropped = decide(trends=fake_trends, recent_themes=seeded_themes,
                           last_pillar=seeded_last_pillar, use_sheet=False)

    print(f"\nKept {len(kept)} angles, dropped {len(dropped)}:")
    for a in kept:
        print(f"  + [{a.get('domain', '?')}] {a.get('headline')}")
    for a, why in dropped:
        print(f"  - DROPPED ({why}): {a.get('headline','?')}")

    # gates
    assert all(a.get("domain") != seeded_last_pillar for a in kept), "FAIL: pillar rotation leaked"
    assert all(not theme_is_repeat(a["theme_signature"], seeded_themes) for a in kept), "FAIL: theme repeat leaked"
    assert all(a.get("why_now", "").strip() for a in kept), "FAIL: angle without why_now"
    assert len(kept) >= 1, "FAIL: every angle dropped — check prompt/model"
    print("\nPHASE 3 PASS")