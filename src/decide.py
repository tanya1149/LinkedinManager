from src.voice import system_decide, get_genres, get_treatments
from src import sheets, ledger
from src.trends import get_trends
from src.llm import chat_json, available, label
from src import llm as _llm
from src import style
from src.write import playbook_menu
from src.direction import for_angles
import difflib, time, json as _json

ARCHETYPES = ["real-reason", "reversal", "follow-the-money", "second-order",
              "buried-number", "india-vs-world", "myth-vs-data", "decision-framework",
              "business-behind-the-buzz", "teardown", "same-pattern-different-place"]
CRITERIA = ["specific", "arguable", "reader_stakes", "supportable", "fresh", "simple", "not_newsletter", "anchored"]
SOFT = {"anchored"}     # raises the score but never rejects an angle on its own
MIN_SCORE = 3          # any criterion below this -> angle rejected


def _exclusion_block():
    """Recently published topics the model must not repeat (read at call time, not import)."""
    try:
        rows = sheets.get_published()
    except Exception as ex:
        print(f"  WARN published list unavailable: {ex}")
        return ""
    titles = [r.get("title") or r.get("headline") or r.get("topic") or r.get("note")
              for r in rows[-15:]]
    titles = [t for t in titles if t]
    if not titles:
        return ""
    return ("ALREADY PUBLISHED RECENTLY (never propose these topics or close variants):\n- "
            + "\n- ".join(titles))


def _rules():
    return f"""You are Tanya's content strategist. Your job is to find ANGLES, not topics.

{for_angles()}

Output rules:
- Each angle MUST start from a REAL headline, trending search or backlog idea below ('why_now').
  Never invent news. But the news is only the SPARK: a trending keyword can lead anywhere,
  as long as the deeper story is real and checkable.
- Mix it up: at least one angle should start from a 'Trending search' or a non-business
  headline and find the business story underneath it.
- everyone_says: the obvious take most coverage already gives (one line).
- my_read: the deeper layer Tanya pulls out that most coverage misses (one line). Must clearly
  differ from everyone_says.
- PRIORITIZE backlog ideas that fit a current trend; fill the rest from trends.
- Use DIFFERENT archetypes, genres and playbooks across the angles.
- archetype: one of {ARCHETYPES}
- genre: one of {get_genres()}
- treatment: one of {get_treatments()}
- playbook: the ONE that best fits the angle:
{playbook_menu()}
- format: the playbook's medium (teardown/data-story/framework -> carousel,
  lateral-take/contrarian-take -> text, one-chart -> chart, one-liner/witty-trend -> tweet-card),
  or stat-card for one striking number. Text-first: carousels only for the Tuesday teardown.
- reader_stakes: one line on what changes for the reader (job, money, startup, investing).
- anchor: the famous name, brand, company, film, cricketer or Indian story the post borrows
  attention from (e.g. 'Jensen Huang', 'Byju's', 'Jio's listing', 'Zomato'). Winning posts by top
  Indian creators open on a name people already know, then twist it toward the reader. Leave it
  empty only when the story truly has none; never invent a link to a famous name.
- search_terms: 2-4 SHORT keywords (1-2 words each) to find news on this angle; the FIRST must be
  the main named entity (e.g. ['Anthropic', 'IPO'], ['Rapido', 'bike taxi']).
- theme_signature: 6-8 words capturing the CORE CLAIM (used for dedup).
{_exclusion_block()}"""


def _interleave(trends, limit=40):
    """Round-robin across sources so one feed can't crowd out the others."""
    by_src = {}
    for t in trends:
        by_src.setdefault(t.get("source", "?"), []).append(t)
    out, i = [], 0
    while len(out) < limit and any(i < len(v) for v in by_src.values()):
        for v in by_src.values():
            if i < len(v) and len(out) < limit:
                out.append(v[i])
        i += 1
    return out


def build_prompt(trends, recent_themes, learnings, backlog, n=3):
    trend_block = "\n".join(
        f"- {t['title']} [{t['source']}]" + (f" — {t['summary'][:180]}" if t.get("summary") else "")
        for t in _interleave(trends))
    theme_block = "\n".join(f"- {t}" for t in recent_themes) or "(none yet)"
    backlog_block = "\n".join(
        f"- {b.get('idea','')} ({b.get('domain','')})" for b in backlog) or "(none)"
    from src import schedule
    return f"""{_rules()}
{style.format_bias()}
{schedule.plan_text()}
At least 2 of the angles must fit TODAY'S SLOT playbooks and brief.

USER BACKLOG IDEAS (prioritize any that fit a trend):
{backlog_block}

REAL TRENDS THIS WEEK (headline [source] — summary):
{trend_block}

DO NOT REPEAT these recent post themes (reject overlapping core claims):
{theme_block}

WHAT WORKED RECENTLY (bias toward this): {learnings or "(no data yet)"}
{__import__('src.weekly_recap', fromlist=['for_writer']).for_writer(700)}

{__import__('src.hooks', fromlist=['KIT']).KIT}
MAIN TOPIC (about 80% of posts): {__import__('src.schedule', fromlist=['MAIN_TOPIC']).MAIN_TOPIC}.
At least 4 of the angles must be on the main topic.

Return JSON with EXACTLY {n} distinct angles:
{{"angles":[{{"headline":"the claim, max 14 words","archetype":"<one>","genre":"<one>",
"treatment":"<one>","hook_type":"hot-take|math-chain|equation-bust|numbers-first",
"theme_signature":"6-8 words","why_now":"the real headline this is anchored in",
"data_hook":"the specific public number/fact the angle rests on (with source)",
"reader_stakes":"what changes for the reader",
"who_feels_it":"the ordinary person who feels this (employee, fresher, startup hire, customer), never a company",
"shocking_truth":"the one true, specific fact that makes people go 'wait, what?'","search_terms":["entity","keyword"],
"everyone_says":"the obvious take in the coverage","my_read":"the deeper layer Tanya pulls out",
"anchor":"the famous name or story it opens on, or ''",
"playbook":"teardown|lateral-take|data-story|framework|contrarian-take|one-chart|one-liner|witty-trend|video-story|poll-take|data-race",
"format":"text|stat-card|chart|carousel|tweet-card|poll|video","source_type":"backlog|trend",
"india_centric":true|false,"on_topic":true|false}}]}}
on_topic = true only if the post is about the MAIN TOPIC above (a foreign or general business story is
on topic only when Indian tech workers' jobs or money are at its centre).
india_centric = true only if an Indian company, an Indian regulator/policy, or Indian workers or
consumers are at the CENTRE of the story (not a foreign story with an Indian angle bolted on).
Include at least 2 india_centric angles every time, even if they are not the week's top news."""


def _same_story(angle, new_headline):
    """28 Nov: the critic returned another angle's headline ('RBI card rules') for an Nvidia
    angle, so the post's headline and story no longer matched. Only accept a rewrite that still
    names the same subject."""
    import re as _re
    w = lambda s: {x for x in _re.findall(r"[a-z0-9]{3,}", str(s).lower())}
    base = w(angle.get("headline")) | w(" ".join(angle.get("search_terms") or [])) | w(angle.get("anchor"))
    key = w((angle.get("search_terms") or [""])[0])
    new = w(new_headline)
    return bool(key & new) or len(base & new) >= 2


def critique(angles, avoid=None):
    """Second pass: a strict editor scores each angle on the five tests and rewrites
    generic headlines into sharper claims. Returns angles with 'scores' + 'score'."""
    if not angles:
        return []
    listing = "\n".join(f"{i}. {a.get('headline')} | everyone says: {a.get('everyone_says','')} | "
                        f"my read: {a.get('my_read','')} | stakes: {a.get('reader_stakes','')} | "
                        f"data: {a.get('data_hook','')} | why_now: {a.get('why_now','')} | "
                        f"anchor: {a.get('anchor','')}"
                        for i, a in enumerate(angles))
    user = f"""You are a harsh editor of a top LinkedIn business newsletter. Score each angle
1-5 on: specific, arguable, reader_stakes, supportable, fresh, simple, not_newsletter, anchored
('anchored' = it opens on a famous name or story people already know, and the link is real; 'simple' = someone who has never worked in business understands the headline
at once; 'not_newsletter' = this take would NOT appear in a business newsletter or news summary,
and 'my read' is clearly deeper than 'everyone says').
Be strict: a news summary scores 1 on 'fresh'; 'X is the future' scores 1 on 'arguable'.
Then write 'sharper_headline': the same idea as a punchier, more specific claim (max 14 words).

{for_angles()}

ANGLES:
{listing}

Return JSON: {{"reviews":[{{"i":0,"specific":1,"arguable":1,"reader_stakes":1,
"supportable":1,"fresh":1,"simple":1,"not_newsletter":1,"anchored":1,"sharper_headline":"...","weakness":"one line"}}]}}
The sharper_headline must use everyday words (no jargon or unexplained short forms)."""
    try:
        # the critic is a different provider from the one that pitched, when possible
        t0 = time.time()
        out = chat_json(system_decide(), user, temperature=0.2, role="strict", avoid=avoid,
                        effort="low").get("reviews", [])
        print(f"  timing: critic {time.time() - t0:.0f}s", flush=True)
    except Exception as ex:
        print(f"  WARN critic pass failed, keeping unscored angles: {ex}")
        return angles
    by_i = {r.get("i"): r for r in out if isinstance(r, dict)}
    for i, a in enumerate(angles):
        r = by_i.get(i, {})
        scores = {c: int(r.get(c, 0) or 0) for c in CRITERIA}
        a["scores"] = scores
        a["score"] = sum(scores.values())
        if r.get("sharper_headline") and _same_story(a, r["sharper_headline"]):
            a["original_headline"] = a.get("headline")
            a["headline"] = r["sharper_headline"]
        elif r.get("sharper_headline"):
            print(f"  critic headline rejected (different story): {r['sharper_headline']!r} for {a.get('headline')!r}")
        a["weakness"] = r.get("weakness", "")
    return angles


def _guard_pass(a, recent_themes, last_genre):
    if a.get("genre") == last_genre:            # rotation now on genre
        return False, "genre-rotation"
    sig = a.get("theme_signature", "")
    if any(difflib.SequenceMatcher(None, sig.lower(), r.lower()).ratio() > 0.6
           for r in recent_themes):
        return False, "theme-repeat"
    if not a.get("why_now", "").strip():
        return False, "no-why-now"
    sc = a.get("scores")
    if sc and min(v for k, v in sc.items() if k not in SOFT) < MIN_SCORE:
        weakest = min(sc, key=sc.get)
        return False, f"too-weak:{weakest}={sc[weakest]}"
    return True, "ok"


def _history():
    """Recent published posts (with any performance columns) for rotation + learning."""
    try:
        rows = sheets.get_published()[-12:]
    except Exception:
        return "(no history available)"
    keep = []
    for r in rows:
        bits = {k: v for k, v in r.items() if v not in ("", None) and
                any(w in k.lower() for w in ("date", "genre", "format", "note", "title", "headline",
                                              "impression", "like", "reaction", "comment", "repost", "save", "view"))}
        keep.append(bits)
    return "\n".join(str(b) for b in keep) or "(nothing published yet)"


def strategist(candidates, learnings="", n=5):
    """Tanya's personal-brand strategist: ranks the ideas by how well each builds HER profile
    (growth & product strategist who decodes the 'why' behind business moves), keeps topics
    rotating, learns from past performance, and explains each pick."""
    if not candidates:
        return []
    listing = "\n".join(
        f"{i}. {a.get('headline')} | type: {a.get('archetype')} / {a.get('genre')} / {a.get('playbook')} | "
        f"my read: {a.get('my_read','')} | score {a.get('score','?')}" for i, a in enumerate(candidates))
    user = f"""You are Tanya's personal-brand strategist on LinkedIn.
Tanya: a growth & product strategist who works in revenue marketing. She wants followers to
think 'she sees what others miss, I should follow her'. She is a sharp marketer, not a nerd.
Audience: young Indian professionals and founders.

Her recent posts (rotate away from what she posted recently; repeat what performed well):
{_history()}
What worked before: {learnings or '(no data yet)'}

CANDIDATE IDEAS:
{listing}

{__import__('src.schedule', fromlist=['plan_text']).plan_text()}
Pick the {n} best ideas for HER profile right now, in priority order. Your #1 pick will be
AUTO-PUBLISHED if she doesn't reply, so it MUST fit today's slot and be safe for her brand. For each, explain in
one plain line why it builds her brand, and one line on rotation/timing. Prefer ideas where
she can reveal something most people don't know. Avoid two picks on the same topic.
Return JSON: {{"picks":[{{"i":0,"why_for_you":"...","rotation":"...","priority":1}}]}}"""
    try:
        t0 = time.time()
        out = chat_json(system_decide(), user, temperature=0.3, role="strict", effort="low").get("picks", [])
        print(f"  timing: strategist {time.time() - t0:.0f}s", flush=True)
    except Exception as ex:
        print(f"  WARN strategist failed, using scores: {ex}")
        return candidates[:n]
    ranked = []
    for p in sorted(out, key=lambda x: x.get("priority", 99)):
        i = p.get("i")
        if isinstance(i, int) and 0 <= i < len(candidates) and candidates[i] not in ranked:
            a = candidates[i]
            a["why_for_you"], a["rotation"] = p.get("why_for_you", ""), p.get("rotation", "")
            ranked.append(a)
    for a in candidates:                      # top up if the strategist returned fewer
        if len(ranked) >= n:
            break
        if a not in ranked:
            ranked.append(a)
    from src import schedule
    from src import panel
    try:
        ranked = panel.sharpen(ranked[:max(n, 5)])[:n]       # best angle per story, scored by the reader panel
    except Exception as ex:
        print(f"  panel: angle sharpening skipped ({ex})")
        ranked = panel.rank_topics(ranked[:max(n, 5)])[:n]
    return schedule.topic_quota(schedule.india_quota(schedule.order_for_today(ranked)))   # the plan is enforced in code, not just asked for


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
    t0 = time.time()
    trends = trends if trends is not None else get_trends()
    print(f"  timing: news + trends {time.time() - t0:.0f}s", flush=True)
    recent_themes = recent_themes if recent_themes is not None else ledger.recent_themes()
    last_genre = last_genre if last_genre is not None else ledger.last_pillar()  # last genre

    # generate wide, then let the critic + guards cut down to the best n.
    # If too few survive, run one more round rather than padding with weak angles.
    kept, dropped, seen = [], [], set()
    for attempt in range(2):
        # ENSEMBLE: when 2+ AI providers are set up, two DIFFERENT models each pitch ideas.
        # Different models notice different stories, which is where the variety comes from.
        prompt = build_prompt(trends, recent_themes + [a.get("theme_signature", "") for a in kept],
                              learnings, backlog, n=n + 1)
        # two different models pitch AT THE SAME TIME (was one after the other)
        from concurrent.futures import ThreadPoolExecutor
        t0 = time.time()
        def _pitch(_):
            out = chat_json(system_decide(), prompt, temperature=0.8, role="creative")
            return out, label()
        pitches, writers = [], []
        k = 2 if len(available()) >= 2 else 1
        with ThreadPoolExecutor(max_workers=k) as pool:
            for fut in [pool.submit(_pitch, i) for i in range(k)]:
                try:
                    raw, who = fut.result()
                except Exception as ex:
                    print(f"  WARN angle generation failed: {ex}")
                    continue
                writers.append(who.split("/")[0])
                for a in raw.get("angles", []):
                    a["pitched_by"] = who
                    pitches.append(a)
        print(f"  timing: pitches {time.time() - t0:.0f}s ({len(pitches)} ideas)", flush=True)
        fresh = [a for a in pitches if a.get("headline") not in seen]
        seen.update(a.get("headline") for a in fresh)
        for a in sorted(critique(fresh, avoid=writers[0] if writers else None),
                        key=lambda a: a.get("score", 0), reverse=True):
            ok, why = _guard_pass(a, recent_themes, last_genre)
            (kept if ok else dropped).append(a if ok else (a, why))
        if len(kept) >= n:
            break
        if attempt == 0:
            print(f"  only {len(kept)} strong angles after round 1; generating more")
    kept.sort(key=lambda a: a.get("score", 0), reverse=True)
    return strategist(kept[:n + 4], learnings, n), dropped


def revise_angle(angle, feedback_log):
    history = "\n".join(f"- {f}" for f in feedback_log)
    user = f"""Current angle: {_json.dumps(angle, ensure_ascii=False)}

Apply ALL of this feedback, in order (later notes refine earlier ones):
{history}

Keep it an ANGLE (a specific, arguable claim), not a topic:
{for_angles()}

Return a REVISED single angle, same JSON fields, satisfying every point.
If the feedback changes the output type, update BOTH 'playbook' and 'format'.
Fix any field overlap (why_now and data_hook must say DIFFERENT things).
Return {{"angle": {{...}}}}."""
    return chat_json(system_decide(), user).get("angle", angle)
