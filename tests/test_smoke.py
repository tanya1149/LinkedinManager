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
