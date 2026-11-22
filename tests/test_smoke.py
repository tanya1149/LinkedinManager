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
