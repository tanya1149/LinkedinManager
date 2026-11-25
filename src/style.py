import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEFAULTS = {
    "caption_min_chars": "500", "caption_max_chars": "900", "hook_word_limit": "12",
    "carousel_slides_min": "6", "carousel_slides_max": "8",
    "bullets_min": "2", "bullets_max": "3",
    "closer_style": "a landing line that takes a clear stance, or a real question people answer from their own life (never a quiz)",
    "cta_example": "What did your distributor tell you when you started your SIP?",
    "emoji_usage": "sparse — 0 to 2 per post, never in headlines",
    "text_density": "minimal — key points on separate lines, no paragraphs over 2 lines",
    "stat_min_per_post": "1",
    "hashtag_count": "0-1", "hashtag_placement": "end of caption only",
    "chart_placement": "early — key stat/chart by slide 2-3, never last",
    "slide_layout": "balanced — mix stat-forward and text slides",
    "whitespace_density": "airy", "icon_style": "none",
    "fun_factor": "medium — witty, wordplay in hooks/closers welcome; never silly or meme-y",
    "content_mix": "text-first — a sharp text post or one tweet-style card most days; a stat-card or "
                   "chart only when one number IS the story; a carousel only for the Tuesday teardown",
}
_cache = {}


def load(force=False):
    if _cache and not force:
        return _cache
    merged = dict(DEFAULTS)
    try:
        from src import sheets
        s = sheets.get_style()
        for k, v in s.items():
            if v and v.strip():
                merged[k] = v.strip()
    except Exception as ex:
        print(f"  WARN style sheet unavailable, using defaults: {ex}")
    _cache.clear(); _cache.update(merged)
    return _cache

def caption_spec():
    s = load()
    return (f"LinkedIn caption {s['caption_min_chars']}-{s['caption_max_chars']} chars. "
            f"Hook in first {s['hook_word_limit']} words: one whole claim naming the subject. "
            f"{s['closer_style']} (e.g. '{s['cta_example']}'). "
            f"Public data only, no work-log narratives.")

def composition_rules():
    s = load()
    return (f"Fun/tone dial: {s['fun_factor']}. Emoji usage: {s['emoji_usage']}. "
            f"Text density: {s['text_density']}. "
            f"Include at least {s['stat_min_per_post']} hard public stats. "
            f"Hashtags: {s['hashtag_count']}, {s['hashtag_placement']}. "
            f"For carousels: {s['chart_placement']}; slide mix: {s['slide_layout']}.")

def format_bias():
    """Injected into decide.py's prompt to steer format (text/stat-card/chart/carousel)."""
    s = load()
    return f"Format preference guidance: {s['content_mix']}."

if __name__ == "__main__":
    s = load(force=True)
    print("fun_factor:", s["fun_factor"])
    print("content_mix:", s["content_mix"])
    print(composition_rules())
    print(format_bias())
    assert all(k in s for k in DEFAULTS), "FAIL: missing a style key"
    print("PHASE (style-sheet) PASS")