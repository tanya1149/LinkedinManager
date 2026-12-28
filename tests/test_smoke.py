"""
Smoke tests: run the drafting pipeline end to end with a FAKE AI that returns broken,
half-broken and good answers. Nothing may crash; every result must be publishable.
Run:  python -m pytest -q tests/test_smoke.py      (no API keys, no network needed)
"""
import os, sys, json, itertools
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("LLM_API_KEY", "test")
import pytest

GOOD_SLIDES = [{"type": "cover", "title": "Hook"},
               {"type": "content", "header": "Layer 1", "bullets": [{"point": "a", "detail": "b"}]},
               {"type": "content", "header": "Layer 2", "stat": {"value": "40%", "label": "x", "compare": "y"}},
               {"type": "cta", "header": "Save this"}]
CAPTION = "Hook line here.\n\nEveryone says X.\nBut here's what's underneath.\n→ one\n→ two\nMy read: z.\nWhat would you do?"

BROKEN_POSTS = {
    "slides as strings": {"caption": CAPTION, "slides": ["Cover", "Point one", "Point two"]},
    "no slides": {"caption": CAPTION, "slides": []},
    "slides missing key": {"caption": CAPTION},
    "bullets as one string": {"caption": CAPTION, "slides": [dict(GOOD_SLIDES[1], bullets="a\nb\nc")] * 3},
    "too many slides": {"caption": CAPTION, "slides": GOOD_SLIDES[1:2] * 14},
    "stat as text": {"caption": CAPTION, "slides": [dict(GOOD_SLIDES[2], stat="40%")] * 4},
    "caption not text": {"caption": ["line"], "slides": GOOD_SLIDES},
    "good": {"caption": CAPTION, "slides": GOOD_SLIDES, "mode": "A"},
}


def fake_llm_factory(post, rewrite_mode):
    """rewrite_mode: what the optional passes return: 'same', 'empty', 'crash', 'garbage'."""
    def fake(system, user, **kw):
        if "Return JSON in the 'post' object" in user or "EXPECTED JSON SCHEMA" in user:
            return {"status": "draft", "post": json.loads(json.dumps(post))}
        if rewrite_mode == "crash":
            raise RuntimeError("provider exploded")
        if rewrite_mode == "empty":
            return {"post": {"caption": "", "slides": []}, "hooks": []}
        if rewrite_mode == "garbage":
            return {"post": "not a dict", "hooks": "nope", "best": 9}
        return {"post": json.loads(json.dumps(post)),
                "hooks": [{"text": "A short new hook", "pattern": "contrast"}], "best": 0}
    return fake


@pytest.mark.parametrize("name,mode,fmt", list(itertools.product(
    BROKEN_POSTS, ["same", "empty", "crash", "garbage"], ["carousel", "stat-card", "text"])))
def test_draft_never_crashes(name, mode, fmt, monkeypatch):
    import src.write as W
    import src.simplify as S
    post = dict(BROKEN_POSTS[name])
    if fmt == "stat-card":
        post["card"] = {"big_stat": "$3B", "label": "x", "source": "Mint 2026"}
    fake = fake_llm_factory(post, mode)
    monkeypatch.setattr(W, "chat_json", fake)
    monkeypatch.setattr(S, "PASS_SCORE", 101)          # force the rewrite pass to run
    angle = {"headline": "h", "format": fmt, "research": {"facts": [], "sources": []}}
    wrapper = W.write_post(angle)
    from src.guard import autofix, problems
    deck = autofix(wrapper.get("post", wrapper))
    assert not problems(deck), (name, mode, fmt, problems(deck))
    assert W.validate(deck)


def test_webhook_module_imports():
    """The Telegram webhook must at least import (catches missing functions/typos)."""
    import ast
    src = open(os.path.join(os.path.dirname(__file__), "..", "main.py")).read()
    tree = ast.parse(src)
    defined = {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    imported = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    builtins = set(dir(__builtins__)) if isinstance(__builtins__, dict) is False else set(__builtins__)
    missing = called - defined - imported - builtins - {"print", "len", "str", "int", "dict", "list", "set"}
    assert not missing, f"main.py calls undefined functions: {missing}"


# ---- context guard: the subject must be clear in 2 lines and on the visual ----
def _ev_brief():
    return {"topic": "EV charging in India", "who": [],
            "what": "Drivers fight over too few public EV chargers",
            "context_line": "India has too few public EV chargers, so drivers queue and fight over them.",
            "keywords": ["EV charger", "EV charging", "electric car"]}


def test_context_flags_hook_without_subject():
    from src import context as ctx
    deck = {"format": "stat-card", "caption": "This isn't an etiquette crisis. It's a pricing failure.\nEveryone blames drivers.",
            "card": {"headline": "It's a pricing failure", "big_stat": "10.6M", "label": "needed"}}
    found = ctx.issues(deck, _ev_brief())
    assert any("topic" in f for f in found) and any("visual" in f for f in found)


def test_context_ensure_fixes_caption_and_card():
    from src import context as ctx
    deck = {"format": "stat-card", "caption": "This isn't an etiquette crisis. It's a pricing failure.\nEveryone blames drivers.",
            "card": {"headline": "It's a pricing failure", "big_stat": "10.6M", "label": "needed"}}
    out = ctx.ensure(deck, _ev_brief())
    lines = out["caption"].split("\n")
    assert lines[0].startswith("This isn't")              # hook kept
    assert "EV chargers" in lines[1]                         # context line added as line 2
    assert out["card"]["topic"] == "EV charging in India"
    assert ctx.issues(out, _ev_brief()) == []


def test_context_cover_gets_kicker():
    from src import context as ctx
    b = {"topic": "Apple lawsuit in India", "who": ["Apple"], "what": "x",
         "context_line": "Indian app makers have sued Apple in the Bombay High Court over its app-sharing rules.",
         "keywords": ["Apple", "lawsuit"]}
    deck = {"format": "carousel", "caption": "A 781-page fight isn't about privacy.\nIt's about rent.",
            "slides": [{"type": "cover", "kicker": "TEARDOWN", "title": "A 781-page fight", "subtitle": "rent"},
                       {"type": "content"}, {"type": "cta"}]}
    out = ctx.ensure(deck, b)
    assert out["slides"][0]["kicker"] == "Apple lawsuit in India"
    assert "Apple" in out["caption"].split("\n")[1]


def test_context_clear_post_untouched():
    from src import context as ctx
    cap = "India's EV chargers are a pricing problem, not bad manners.\nToo few public EV chargers means queues."
    deck = {"format": "text", "caption": cap}
    out = ctx.ensure(deck, _ev_brief())
    assert out["caption"] == cap and out["context"]["checked"] == "clear"


def test_little_text_escapes_reserved_chars():
    # 24 Nov: an unescaped '(' made LinkedIn publish only 'SEBI'
    from src.linkedin_client import little_text
    out = little_text("SEBI (Securities) *now* @x [y] a_b #IPOInsights # x")
    assert out.startswith("SEBI \\(Securities\\)")
    for esc in ("\\*now\\*", "\\@x", "\\[y\\]", "a\\_b"):
        assert esc in out
    assert "#IPOInsights" in out and "\\# x" in out


def test_first_comment_skips_off_topic_facts():
    from src.jobs.job2_draft import build_first_comment
    deck = {"caption": "SEBI bans the unofficial IPO price guide.\nMore.",
            "context": {"topic": "SEBI IPO grey market ban", "keywords": ["SEBI", "grey market", "GMP"]}}
    research = {"facts": [
        {"claim": "Snapdeal bought Unicommerce for more than $40 million", "value": "$40 million",
         "status": "verified", "surprise": 5, "sources": [{"publisher": "Wikipedia", "url": "https://w/x"}]},
        {"claim": "SEBI told brokers to stop publishing grey market premium figures", "value": "",
         "status": "verified", "surprise": 4, "sources": [{"publisher": "Economic Times", "url": "https://et/y"}]}]}
    out = build_first_comment(deck, research)
    assert "Snapdeal" not in out and "Wikipedia" not in out
    assert "Economic Times" in out


# ---- house style from the Nov 2026 teardown of top Indian creators ----
def test_tidy_caption_removes_arrows_labels_and_extra_hashtags():
    from src.write import tidy_caption
    cap = ("The cheap index fund story is wrong.\nIn simple words: most new money went to costly funds.\n"
           "→ 51 active funds collected ₹14,200 crore.\n→ Distributors earn more on them.\n"
           "My take: follow the commission.\n#MutualFunds #SIP")
    out = tidy_caption({"caption": cap})["caption"]
    assert "→" not in out and "In simple words" not in out and "My take" not in out
    assert "Most new money went to costly funds." in out and "Follow the commission." in out
    assert out.endswith("#MutualFunds") and "#SIP" not in out


def test_style_issues_flags_quiz_and_length():
    from src.write import style_issues
    long_cap = "A line.\n" * 250 + "Which Indian startup will copy this first?"
    found = style_issues({"format": "text", "caption": long_cap})
    assert any("quiz" in f for f in found) and any("characters" in f for f in found)
    assert style_issues({"format": "text", "caption": "Short claim.\nWhat did your distributor tell you?"}) == []


def test_tweet_card_shape_and_fallback():
    from src.guard import problems, autofix
    ok = {"format": "tweet-card", "caption": "x", "card": {"text": "Line one\nLine two"}}
    assert problems(ok) == []
    bad = autofix({"format": "tweet-card", "caption": "x", "card": {}})
    assert bad["format"] == "text"


def test_new_playbooks_resolve():
    from src.write import resolve_playbook
    assert resolve_playbook({"playbook": "one-liner"}) == ("one-liner", "tweet-card")
    assert resolve_playbook({"playbook": "contrarian-take"}) == ("contrarian-take", "text")
    from src.schedule import DAY_PLAN
    carousel_days = [d for d, p in DAY_PLAN.items() if "teardown" in p["playbooks"]]
    assert carousel_days == [1]                     # carousels only on Tuesday


def test_first_comment_ignores_single_topic_words():
    from src.jobs.job2_draft import build_first_comment
    deck = {"caption": "Active funds drew most new money.\nMore.",
            "context": {"topic": "Mutual fund flows", "keywords": ["active funds", "NFO"]}}
    research = {"facts": [
        {"claim": "Platinum International Fund rose 59% in the 2000-2003 tech bust", "value": "59%",
         "status": "verified", "surprise": 5, "sources": [{"publisher": "Wikipedia", "url": "https://w/k"}]}]}
    assert "Platinum" not in build_first_comment(deck, research)


# ---- the day's plan is enforced in code (26 Nov: Thursday debate slot got a carousel) ----
def test_order_for_today_moves_fitting_idea_to_top():
    import datetime
    from src import schedule
    thu = datetime.date(2026, 11, 26)
    ranked = [{"headline": "Airtel data centres", "playbook": "data-story"},
              {"headline": "Nvidia credit risk", "playbook": "contrarian-take"}]
    out = schedule.order_for_today(ranked, day=thu)
    assert out[0]["headline"] == "Nvidia credit risk"
    assert "fits today's slot" in out[0]["rotation"] and "different format" in out[1]["rotation"]


def test_fit_reshapes_angle_unless_user_chose_format():
    import datetime
    from src import schedule
    thu = datetime.date(2026, 11, 26)
    a, note = schedule.fit({"headline": "x", "playbook": "data-story", "format": "carousel"}, day=thu)
    assert a["playbook"] == "contrarian-take" and a["format"] == "text" and note
    b, note2 = schedule.fit({"headline": "x", "playbook": "data-story", "format": "carousel",
                             "extra_direction": "make it a carousel please"}, day=thu)
    assert b["playbook"] == "data-story" and note2 == ""


# ---- Video Saturday ----
def test_video_story_normalize_and_script():
    from src.video_day import normalize_story, script_html, _plain
    s = normalize_story({"beats": [
        {"visual": {"type": "bars", "items": [{"label": "A", "value": "1,200"}, {"label": "B", "value": 300}]},
         "focus": {"action": "zoom"}, "vo": "Look at **this** gap. ⏸⏸ Huge."},
        {"visual": {"type": "weird"}, "vo": "Why? ⏸ Commission."},
        {"visual": {"type": "line", "points": [{"x": "1", "y": 1}]}, "vo": "Too few points."}]})
    assert s["beats"][0]["visual"]["items"][0]["value"] == 1200.0
    assert s["beats"][1]["visual"]["type"] == "text" and s["beats"][2]["visual"]["type"] == "text"
    html = script_html(s)
    assert "<b>this</b>" in html and "⏸⏸" in html
    assert _plain("Look at **this** gap. ⏸⏸ Huge.") == "Look at this gap. Huge."


def test_video_align_follows_her_pace():
    from src.video_day import align
    story = {"beats": [{"vo": "Everyone says index funds win."}, {"vo": "But active funds got the money."},
                       {"vo": "Follow the commission."}]}
    words, t = [], 0.0
    for line, gap in (("Everyone says index funds win.", 1.0), ("But active funds got the money.", 2.0),
                      ("Follow the commission.", 0.5)):
        for w in line.split():
            words.append({"w": w, "start": t, "end": t + 0.3}); t += 0.4
        t += gap
    durs, cov, per, timing = align(story, words, t)
    assert len(timing["words"][1]) == 6 and timing["words"][1][0] < 0.5
    assert cov > 0.9 and all(p > 0.9 for p in per)
    assert abs(durs[0] - 3.0) < 0.4 and abs(durs[1] - 4.4) < 0.4      # beats follow where she starts each line


def test_saturday_is_video_day():
    import datetime
    from src import schedule
    sat = datetime.date(2026, 11, 28)
    assert schedule.plan_for(sat)["playbooks"] == ["contrarian-take", "lateral-take"]   # 24 Dec: no voice video
    a, _ = schedule.fit({"playbook": "data-story", "format": "carousel"}, day=sat)
    assert a["playbook"] in ("contrarian-take", "lateral-take") and a["format"] != "video"


def test_critic_cannot_swap_in_another_storys_headline():
    from src.decide import _same_story
    a = {"headline": "Nvidia halts chip deliveries to SE Asia", "search_terms": ["Nvidia", "chips"]}
    assert not _same_story(a, "RBI's new card rules are ending free delivery for online shops")
    assert _same_story(a, "Nvidia's chip pause leaves SE Asian clouds stranded")


def test_polish_story_strips_refs_adds_data_and_pauses():
    from src.video_day import polish_story
    st = {"beats": [
        {"visual": {"type": "text", "text": "SE Asia supplies 24% of China's AI compute (F1, TechCrunch)", "highlight": "24%"},
         "focus": {"action": "none"}, "vo": "Here is the number. It is big."},
        {"visual": {"type": "text", "text": "So what?"}, "focus": {"action": "none"}, "vo": "So what? Follow the pipe."}]}
    out = polish_story(st)
    assert out["beats"][0]["visual"]["type"] == "stat" and out["beats"][0]["visual"]["value"] == 24.0
    assert "(F1" not in out["beats"][0]["visual"]["label"]
    assert "⏸" in out["beats"][0]["vo"]



def test_polish_drops_needless_emphasis():
    from src.video_day import polish_story
    st = {"beats": [
        {"visual": {"type": "title", "text": "Nvidia just paused chip shipments", "highlight": "paused"},
         "focus": {"action": "none"}, "vo": "Nvidia just **paused** **chip** shipments."},
        {"visual": {"type": "text", "text": "Southeast Asia supplies 24% of it", "highlight": "24%"},
         "focus": {"action": "both"}, "vo": "It is **24%**."}]}
    out = polish_story(st)
    assert out["beats"][0]["visual"]["highlight"] == ""            # an ordinary verb is not emphasis
    assert "**" not in out["beats"][0]["vo"]                       # 'paused' / 'chip' carry no point
    assert out["beats"][1]["vo"].count("**") == 2                  # a number keeps its stress


def test_parse_linkedin_exports(tmp_path):
    import datetime, openpyxl
    from src.performance import parse_export
    # creator "TOP POSTS" layout: two side-by-side tables
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "TOP POSTS"
    ws.append(["Maximum of 50 posts available to include in this list"])
    ws.append([])
    ws.append(["Post URL", "Post publish date", "Engagements", None, "Post URL", "Post publish date", "Impressions"])
    u = "https://www.linkedin.com/feed/update/urn:li:activity:7399000000000000001"
    ws.append([u, "11/28/2026", 40, None, u, "11/28/2026", 2100])
    f = tmp_path / "top.xlsx"; wb.save(f)
    p = parse_export(str(f))["7399000000000000001"]
    assert p["impressions"] == 2100 and p["date"] == "2026-11-28"
    # single-post export: label | value rows
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "PERFORMANCE"
    for r in (["Post URL", u], ["Post Date", datetime.date(2026, 11, 28)], ["Impressions", "2,150"],
              ["Reactions", 31], ["Comments", 6], ["Reposts", 2], ["Saves", 4]):
        ws.append(r)
    f = tmp_path / "one.xlsx"; wb.save(f)
    p = parse_export(str(f))["7399000000000000001"]
    assert p == {"url": u, "date": "2026-11-28", "impressions": 2150, "reactions": 31,
                 "comments": 6, "reposts": 2, "saves": 4}


def test_poll_sunday_plan_and_fix():
    import datetime
    from src import schedule
    from src.write import PLAYBOOKS, validate
    from src.guard import autofix
    sun = datetime.date(2026, 11, 29)
    assert PLAYBOOKS["poll-take"]["medium"] == "poll"          # polls left the plan on 24 Dec; the format still works
    d = autofix({"format": "poll", "caption": "c" * 600, "poll": {
        "question": "Q " * 90, "options": ["Yes, the same comeback for sure, no doubt", "yes, the same comeback for sure, no doubt", "No", "Not sure", "Maybe"]}})
    assert d["format"] == "poll" and len(d["poll"]["question"]) <= 140 and d["poll"]["question"].endswith("?")
    assert 2 <= len(d["poll"]["options"]) <= 4 and all(len(o) <= 30 for o in d["poll"]["options"])
    assert validate(d)
    bad = autofix({"format": "poll", "caption": "c", "poll": {"question": "Q?", "options": ["only one"]}})
    assert bad["format"] == "text"


def test_guard_and_publish_order(monkeypatch):
    import datetime, time
    from src import scheduler, schedule, state
    sent, trig, store = [], [], {}
    monkeypatch.setattr(scheduler, "tg_send", lambda m: sent.append(m))
    monkeypatch.setattr(state, "load_raw", lambda k: store.get(k))
    monkeypatch.setattr(state, "save_raw", lambda o: store.__setitem__(o["id"], o))
    items = {"drafted": [{"id": "d1"}]}
    monkeypatch.setattr(state, "list_by_stage", lambda st: items.get(st, []))
    monkeypatch.setattr(state, "set_stage", lambda i, st, **k: None)
    mon = datetime.datetime(2026, 12, 7, 13, 30, tzinfo=schedule.IST)       # Monday slot 12:30 + 60 min
    monkeypatch.setattr(schedule, "now", lambda: mon)
    out = scheduler.guard(lambda *a, **k: trig.append((a, k)), live=True)
    assert "published the waiting draft" in out and trig and sent
    assert scheduler.guard(lambda *a, **k: trig.append(a), live=True) is None   # no repeat alarm within 25 min
    src = open("src/jobs/job3_publish.py").read()
    assert src.index('state.set_stage(item_id, "published"') < src.index("sheets.append_published")


def test_pinned_post_goes_to_gate2(monkeypatch):
    import datetime
    from src.jobs import job1_propose as j1
    from src import state, schedule, notify
    store = {"__pinned__": {"id": "__pinned__", "pins": [{"date": "2026-12-09", "angle": {"headline": "x"},
             "deck": {"format": "video", "caption": "c"}, "visual_ids": ["visuals/v.mp4"]}]}}
    made, staged, sent = {}, [], []
    monkeypatch.setattr(state, "load_raw", lambda k: store.get(k))
    monkeypatch.setattr(state, "save_raw", lambda o: store.__setitem__(o["id"], o))
    monkeypatch.setattr(state, "create", lambda a: made.setdefault("it", {"id": "p1", "angle": a}))
    monkeypatch.setattr(state, "set_stage", lambda i, st, **k: staged.append((i, st, k)))
    monkeypatch.setattr(state, "load", lambda i: {"id": i, "deck": {"format": "video"}})
    monkeypatch.setattr(notify, "send_gate2", lambda it: sent.append(it["id"]))
    monkeypatch.setattr(notify, "tg_send", lambda m: None)
    monkeypatch.setattr(schedule, "now", lambda: datetime.datetime(2026, 12, 9, 8, 0, tzinfo=schedule.IST))
    assert j1._pinned_today() is True
    assert staged[0][1] == "drafted" and staged[0][2]["visual_ids"] == ["visuals/v.mp4"] and sent == ["p1"]
    assert store["__pinned__"]["pins"][0]["used"] == "p1" and j1._pinned_today() is False


def test_fit_fixes_format_when_playbook_already_matches():
    import datetime
    from src import schedule
    from src.write import resolve_playbook
    from src.write import PLAYBOOKS
    thu = datetime.date(2026, 12, 17)
    a, note = schedule.fit({"playbook": "contrarian-take", "format": "carousel", "headline": "x"}, thu)
    assert a["format"] == PLAYBOOKS["contrarian-take"]["medium"] != "carousel"
    a, _ = schedule.fit({"playbook": "contrarian-take", "format": "text", "extra_direction": "make it a carousel"}, thu)
    assert a["format"] == "text"                     # her own format request still wins


def test_india_quota_moves_india_story_to_top(monkeypatch):
    import datetime
    from src import schedule
    monkeypatch.setattr(schedule, "india_posts_this_week", lambda day=None: 1)
    day = datetime.date(2026, 12, 17)    # Thursday
    ranked = [{"headline": "US story", "playbook": "contrarian-take", "format": "text"},
              {"headline": "Infosys story", "playbook": "one-liner", "format": "tweet-card", "india_centric": True}]
    out = schedule.india_quota(ranked, day)
    assert out[0]["headline"] == "Infosys story" and out[0]["playbook"] == "contrarian-take" and out[0]["format"] == "text"
    monkeypatch.setattr(schedule, "india_posts_this_week", lambda day=None: 2)
    assert schedule.india_quota(list(ranked), day)[0]["headline"] == "US story"


def test_enforce_format_fixes_only_failing_drafts(monkeypatch):
    from src import write
    monkeypatch.setattr(write, "chat_json", lambda *a, **k: {"pass": False, "failed": [2], "post": {"caption": "I think X is wrong. Disagree?"}})
    d = write.enforce_format({"caption": "analysis", "format": "text"}, {}, "contrarian-take")
    assert d["caption"].startswith("I think") and d["format"] == "text"
    monkeypatch.setattr(write, "chat_json", lambda *a, **k: {"pass": True})
    assert write.enforce_format({"caption": "ok"}, {}, "contrarian-take")["caption"] == "ok"
    assert write.enforce_format({"caption": "x"}, {}, "teardown")["caption"] == "x"


def test_comment_reply_parse_and_safety():
    from src import comment_reply as cr
    html_body = ('<a href="https://www.linkedin.com/feed/update/urn:li:activity:7537751077987819521?'
                 'commentUrn=urn%3Ali%3Acomment%3A%28activity%3A7537751077987819521%2C7537769448737398784%29">View</a>')
    body = "Saharsh Anand commented on your post\nSo true, India is the real innovation hub now.\nReply\nView comment"
    c = cr.parse_email("Saharsh Anand commented on your post", body, html_body)
    assert c["comment_urn"] == "urn:li:comment:(urn:li:activity:7537751077987819521,7537769448737398784)"
    assert c["post_urn"] == "urn:li:activity:7537751077987819521" and c["name"] == "Saharsh Anand"
    assert "innovation hub" in c["text"]
    ok = {"name": "Saharsh Anand"}
    assert cr.check_reply("Glad it landed, Saharsh, the shift is real and early.", ok) == ""
    assert cr.check_reply("Check https://x.com", ok)
    assert cr.check_reply("Infosys will win this, Saharsh.", ok)                # names someone else
    assert cr.check_reply("Up 40% this year.", ok)                              # numbers never
    assert cr.check_reply(" ".join(["word"] * 25), ok)                          # too long


def test_comment_reply_handle_routes(monkeypatch):
    from src import comment_reply as cr, state
    store, sent, posted = {}, [], []
    monkeypatch.setattr(state, "load_raw", lambda k: store.get(k))
    monkeypatch.setattr(state, "save_raw", lambda o: store.__setitem__(o["id"], o))
    monkeypatch.setattr(state, "list_by_stage", lambda st: [])
    import src.notify as n
    monkeypatch.setattr(n, "tg_send", lambda m, silent=False: sent.append(m))
    monkeypatch.setattr(cr, "reply_to", lambda cid, t: posted.append(t) or "urn:li:comment:(x,1)")
    email = {"subject": "Asha Rao commented on your post",
             "body": "Asha Rao commented on your post\nLoved this take!\nReply",
             "html": "commentUrn=urn%3Ali%3Acomment%3A%28activity%3A1%2C2%29"}
    monkeypatch.setattr(cr, "decide", lambda c, p="", r=(): {"category": "SAFE", "reply": "Thank you Asha, glad it resonated."})
    assert cr.handle(email) == "replied" and posted and "Auto-replied" in sent[-1]
    assert cr.handle(email) == "already handled"
    email2 = dict(email, html="commentUrn=urn%3Ali%3Acomment%3A%28activity%3A1%2C3%29", subject="Ravi K commented on your post",
                  body="Ravi K commented on your post\nThis is wrong.\nReply")
    monkeypatch.setattr(cr, "decide", lambda c, p="", r=(): {"category": "ASK", "why": "disagreement"})
    assert cr.handle(email2).startswith("ask") and "not auto-replied" in sent[-1]
    email4 = dict(email2, html="commentUrn=urn%3Ali%3Acomment%3A%28activity%3A1%2C5%29", subject="Meera J commented on your post",
                  body="Meera J commented on your post\nI see it differently, AI will cut these roles first.\nReply")
    monkeypatch.setattr(cr, "decide", lambda c, p="", r=(): {"category": "ACK", "reply": "Appreciate you pushing on this, Meera, the AI angle deserves its own post."})
    assert cr.handle(email4) == "replied"
    cr.set_enabled(False)
    email3 = dict(email2, html="commentUrn=urn%3Ali%3Acomment%3A%28activity%3A1%2C4%29")
    assert "off" in cr.handle(email3)


def test_panel_gate_and_rank(monkeypatch):
    from src import panel
    monkeypatch.setattr(panel, "anchors", lambda: "")
    calls = []
    def fake_chat(user):
        calls.append(user)
        if "TOPICS:" in user:
            hi = [i for i, l in enumerate(user.split("TOPICS:")[1].splitlines()) if "Wipro" in l or "promotion" in l]
            return {"topics": [{"i": i, "scores": {n: (8 if any(("%d." % i) in l and ("Wipro" in l or "promotion" in l)
                                for l in user.splitlines()) else 2) for n, _, _ in panel.PERSONAS}}
                               for i in range(6)]}
        good = "Wipro" in user
        v = 9 if good else 3
        return {"readers": [{"name": n, "stop": v, "finish": v, "act": v, "confused": False, "note": "x"}
                            for n, _, _ in panel.PERSONAS], "fix": "lead with the stake"}
    monkeypatch.setattr(panel, "_chat", fake_chat)
    r = panel.rank_topics([{"headline": "Pacers promo codes"}, {"headline": "Wipro hires outsiders"}])
    assert [a["headline"] for a in r] == ["Wipro hires outsiders"]
    import src.write as W
    monkeypatch.setattr(W, "chat_json", lambda *a, **k: {"post": {"caption": "Wipro's hires are a confession."}})
    d = panel.gate({"caption": "Polymarket and the Pacers.", "format": "text"})
    assert d["caption"].startswith("Wipro") and d["panel"]["passed"]
    d2 = panel.gate({"caption": "Wipro story", "format": "text"})
    assert d2["panel"]["score"] == 90 and d2["caption"] == "Wipro story"


def test_panel_sharpen_picks_people_angle(monkeypatch):
    from src import panel
    import src.write as W
    monkeypatch.setattr(panel, "anchors", lambda: "")
    def fake(system, user, **k):
        if "STORIES:" in user:
            return {"angles": [{"i": 0, "headline": "Wipro's own managers just lost the promotion race",
                                "who_feels_it": "Wipro employees waiting for promotion", "shocking_truth": "x"},
                               {"i": 1, "headline": "Promo codes are the new casino", "who_feels_it": "fans"}]}
        return {}
    monkeypatch.setattr(W, "chat_json", fake)
    monkeypatch.setattr(panel, "_chat", lambda user: {"topics": [
        {"i": i, "scores": {n: (8 if "promotion" in l else 2) for n, _, _ in panel.PERSONAS}}
        for i, l in enumerate([x for x in user.split("TOPICS:")[1].splitlines() if x.strip()])]})
    out = panel.sharpen([{"headline": "Wipro hires outsiders", "why_now": "w"}, {"headline": "Pacers promo codes"}])
    assert out[0]["headline"].startswith("Wipro's own managers") and len(out) == 1


def test_panel_opening_only_fix(monkeypatch):
    from src import panel
    import src.write as W
    monkeypatch.setattr(panel, "anchors", lambda: "")
    sizes = []
    def fake_write(system, user, **k):
        sizes.append(k.get("max_tokens"))
        return {"opening": "Wipro's own managers just lost the promotion race.\nHere is why.\nIf you're in IT, read on."}
    monkeypatch.setattr(W, "chat_json", fake_write)
    def fake_chat(user):
        v = 9 if "promotion race" in user else 3
        return {"readers": [{"name": n, "stop": v, "finish": 6, "act": v} for n, _, _ in panel.PERSONAS], "fix": "hook"}
    monkeypatch.setattr(panel, "_chat", fake_chat)
    d = panel.gate({"caption": "Wipro hired outsiders.\nRevenue fell.\nMore.\nBody line stays.", "format": "text"})
    assert d["caption"].startswith("Wipro's own managers") and d["caption"].endswith("Body line stays.")
    assert sizes == [600]


def test_gate_switches_story_and_drops_unchecked(monkeypatch):
    from src.jobs import job2_draft as J
    from src import research, schedule
    monkeypatch.setattr(schedule, "fit", lambda a, day=None: (a, ""))
    monkeypatch.setattr(research, "research", lambda a: {"facts": [], "sources": []})
    monkeypatch.setattr(research, "audit_numbers", lambda d, r: [])
    monkeypatch.setattr(J, "write_post", lambda a: {"post": {"format": "text", "caption": "Wipro story\nline two\nWhat would you do?",
                                                      "panel": {"score": 70, "passed": True}}})
    monkeypatch.setattr(J, "validate", lambda d: True)
    weak = {"format": "text", "caption": "x\ny\nz", "panel": {"score": 30, "passed": False}}
    d, a, u = J._gate(weak, {"headline": "A", "_alternates": [{"headline": "B"}]}, [])
    assert d["caption"].startswith("Wipro") and a["headline"] == "B"
    d2 = J._drop_unverified({"caption": "Ad spend is up 40%.\nEngineers are hired.\nWho's hiring?"}, ["40"])
    assert "40%" not in d2["caption"] and d2["caption"].endswith("Who's hiring?")


def test_end_on_question_moves_stray_line():
    from src.write import end_on_question
    d = end_on_question({"caption": "Hook\nWho is hiring in your network?\nIran banned GTA VI.\n#Jobs"})
    assert d["caption"] == "Hook\nIran banned GTA VI.\nWho is hiring in your network?\n#Jobs"


def test_topic_quota(monkeypatch):
    from src import schedule
    monkeypatch.setattr(schedule, "off_topic_this_week", lambda day=None: 1)
    monkeypatch.setattr(schedule, "fit", lambda a, day=None: (a, ""))
    r = schedule.topic_quota([{"headline": "Apple", "on_topic": False}, {"headline": "TCS hikes", "on_topic": True}])
    assert r[0]["headline"] == "TCS hikes"


def test_weekly_recap_build_and_writer_text(monkeypatch):
    import datetime
    from src import weekly_recap as W
    from src import state
    import src.llm as llm
    saved = {}
    monkeypatch.setattr(W, "own_posts", lambda days=7: [{"date": "2026-12-21", "first_line": "SDE hiring", "impressions": 5097}])
    mk = lambda t, l, c=0: {"content": t, "linkedinUrl": "u" + t[:5], "author": {"name": "A" if l > 50 else "B", "linkedinUrl": "a" if l > 50 else "b"},
                            "engagement": {"likes": l, "comments": c, "shares": 0}}
    items = [mk(f"Post {i}: " + ("I quit after a 6% hike. " * 10), 500 + i, 40) for i in range(6)] + \
            [mk(f"Note {i}: " + ("GCC count rises. #GCC #India #Jobs " * 8), 3 + i) for i in range(6)] + \
            [mk("We're hiring! Apply now " * 10, 900)]
    calls = []
    def fake_apify(payload, timeout=280):
        calls.append(payload)
        return items if "authorUrls" not in payload else items[:4] + items[6:8]
    monkeypatch.setattr(W, "_apify", fake_apify)
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"do_next_week": ["Lead with the reader's own pay"], "hooks_working": ["self-question"],
                                                          "her_week": "ok", "angles_working": [], "style_failing": ["hashtag walls"]})
    monkeypatch.setattr(state, "save_raw", lambda r: saved.update(r) or r)
    monkeypatch.setattr(state, "load_raw", lambda i: saved if i == W.RECAP_ID else None)
    W._cache.clear(); W._cache["allow_test"] = True
    assert W.due()
    rec = W.build()
    assert rec["market_n"] == 12 and not any("hiring" in x for x in rec["anchors_top"])     # job ads dropped
    assert calls[0]["postedLimit"] == "week" and "authorUrls" in calls[1]
    txt = W.for_writer()
    assert "Lead with the reader's own pay" in txt and "hashtag walls" in txt
    assert not W.due()                                                                       # once per week
    f = W.features("I think this is wrong.\n• point\n#a #b\nWould you?")
    assert f["first_person_per_100w"] > 0 and f["bullets"] == 1 and f["hashtags"] == 2 and f["ends_with_question"]
    W._cache.clear()


def test_weekly_recap_without_token_uses_own_posts(monkeypatch):
    from src import weekly_recap as W
    import config
    monkeypatch.setattr(config, "get", lambda k, d=None: None if k == "APIFY_TOKEN" else d)
    assert W.market_posts() is None


def test_publish_if_late_and_health(monkeypatch):
    import datetime
    from src.jobs import job2_draft as J
    from src import schedule, state, health
    import src.gh_trigger as G
    calls, sent = [], []
    monkeypatch.setattr(schedule, "slot", lambda day=None: datetime.datetime(2026, 12, 28, 12, 30, tzinfo=schedule.IST))
    monkeypatch.setattr(schedule, "now", lambda: datetime.datetime(2026, 12, 28, 19, 22, tzinfo=schedule.IST))
    monkeypatch.setattr(state, "load", lambda i: {"id": i, "stage": "drafted"})
    monkeypatch.setattr(state, "set_stage", lambda i, st, **k: calls.append(("stage", st)))
    monkeypatch.setattr(G, "trigger", lambda job, item_id="", live=False, **k: calls.append((job, item_id, live)))
    monkeypatch.setattr(J, "tg_send", lambda m, **k: sent.append(m))
    assert J._publish_if_late("x1") and ("job3", "x1", True) in calls
    monkeypatch.setattr(schedule, "now", lambda: datetime.datetime(2026, 12, 28, 9, 0, tzinfo=schedule.IST))
    assert not J._publish_if_late("x2")
    class R:
        def __init__(s, d): s.d = d
        def json(s): return s.d
    fast = {"status": "completed", "conclusion": "failure", "run_started_at": "2026-12-27T08:00:30Z", "updated_at": "2026-12-27T08:00:32Z"}
    monkeypatch.setattr(health.requests, "get", lambda *a, **k: R({"workflow_runs": [fast, fast, fast]}))
    assert "refusing" in health.github_problem()
    held = dict(fast, conclusion="action_required", html_url="u")
    monkeypatch.setattr(health.requests, "get", lambda *a, **k: R({"workflow_runs": [held, fast]}))
    assert "approval" in health.github_problem()
    ok = dict(fast, conclusion="success", updated_at="2026-12-27T08:02:30Z")
    monkeypatch.setattr(health.requests, "get", lambda *a, **k: R({"workflow_runs": [ok, ok]}))
    assert health.github_problem() is None


def test_gate_prefers_story_with_facts(monkeypatch):
    from src.jobs import job2_draft as J
    from src import research, schedule
    monkeypatch.setattr(schedule, "fit", lambda a, day=None: (a, ""))
    monkeypatch.setattr(research, "research", lambda a: {"facts": [{"claim": "c", "sources": []}], "sources": []})
    monkeypatch.setattr(research, "audit_numbers", lambda d, r: [])
    monkeypatch.setattr(J, "validate", lambda d: True)
    monkeypatch.setattr(J, "write_post", lambda a: {"post": {"format": "text", "caption": "Real story\nb\nc?", "panel": {"score": 30, "passed": False}}})
    first = {"format": "text", "caption": "Akasa 8%\nx\ny", "panel": {"score": 40, "passed": False}}
    d, a, u = J._gate(first, {"headline": "A", "research": {"facts": []}, "_alternates": [{"headline": "B"}]}, [])
    assert d["caption"].startswith("Real story")       # 40 - 40 (no facts) < 30
