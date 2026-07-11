import sys, os, json, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.llm import chat_json
from src.voice import SYSTEM_WRITE

# ---- per-format instructions -------------------------------------------------
# The angle's 'format' (text | stat-card | chart | carousel) decides the shape.
# Visual formats also return a 'mode' (A=dark for AI/career/data/fintech/macro,
# B=light for personal/relatable) consumed later by brand.py-themed renderers.

CAPTION_SPEC = ("LinkedIn caption 900-1300 chars. Hook in first 12 words (sits above "
                "the 'see more' fold). Sharp/satirical/relatable voice. Lead with a real "
                "public number. Gut-punch closer + soft CTA (e.g. 'Save this if you're "
                "tracking X'). Public data only, no work-log narratives.")

FORMAT_INSTRUCTIONS = {
    "text": f"""Format = TEXT-ONLY. The caption IS the entire post — no attachment.
Return JSON: {{"format":"text","caption":"<{CAPTION_SPEC}>"}}""",

    "stat-card": f"""Format = STAT-CARD (one striking number as a single 1080x1080 image
+ caption). Pick the single most arresting public stat from the angle.
Return JSON: {{"format":"stat-card","mode":"A or B",
"caption":"<{CAPTION_SPEC}>",
"card":{{"big_stat":"e.g. $4T","label":"what it measures (<=8 words)",
"context":"the satirical/strategic one-liner under it","source":"public source"}}}}""",

    "chart": f"""Format = CHART (one data-viz image + caption). Choose the chart that makes
the point: bar | line | comparison. Use only public/illustrative-but-honest numbers and
name the source.
Return JSON: {{"format":"chart","mode":"A or B",
"caption":"<{CAPTION_SPEC}>",
"chart":{{"chart_type":"bar|line|comparison","title":"<=10 word chart title",
"x_labels":["..."],"series":[{{"name":"label","values":[1,2,3]}}],
"source":"public source","takeaway":"the gut-punch the chart proves"}}}}""",

    "carousel": f"""Format = CAROUSEL. Default 7-9 slides, but honor any slide count the
user's revision instructions request. Allowed range: 3 to 9 slides total (including the
cover and the CTA). Never exceed 9.
Slide types you may use:
  cover:   {{"type":"cover","title":"big bold hook","subtitle":"what the data/reality says"}}
  content: {{"type":"content","slide_no":N,"header":"the finding","subtitle":"the nuance/irony","bullets":["bold claim — public source/implication","..."]}}
  chart:   {{"type":"chart","slide_no":N,"header":"what the data shows","chart":{{"chart_type":"bar|line|comparison","x_labels":["..."],"series":[{{"name":"label","values":[1,2,3]}}],"source":"public source"}}}}
  cta:     {{"type":"cta","header":"closing gut-punch line","subtitle":"soft CTA"}}
Use AT MOST ONE chart slide, and ONLY when a few public numbers tell the story better than
bullets (a trend, a comparison, a before/after). Use honest public/illustrative numbers and
name the source. If there's no such data, skip the chart slide entirely.
Return JSON: {{"format":"carousel","mode":"A or B",
"caption":"<{CAPTION_SPEC}>",
"slides":[ ...cover first, then a mix of content/chart slides, cta last... ]}}
Rules: each content slide = ONE idea, 3-5 bullets max, lead with numbers,
last bullet the most contrarian. Never repeat the same point across two slides —
each slide must add something genuinely new.""",
}

def write_post(angle):
    fmt = angle.get("format", "carousel")
    if fmt not in FORMAT_INSTRUCTIONS:
        fmt = "carousel"

    # Build the base instructions
    user = f"""Angle: {angle['headline']} 
Domain: {angle.get('domain','?')} | Hook: {angle.get('hook_type','?')} 
Data hook: {angle.get('data_hook','?')} 
Why now (real trend): {angle.get('why_now','?')}
"""

    # CACHE BUSTER: Force the model to treat this as a brand new request
    user += f"\n[Request ID: {time.time()}]\n"

    # Base format spec FIRST (the default template)...
    user += f"\n{FORMAT_INSTRUCTIONS[fmt]}\n"

    # ...then the user's revision feedback LAST, with explicit precedence so it
    # outranks the defaults above (including slide count, structure, and tone).
    if angle.get("extra_direction"):
        user += ("\n=== USER REVISION INSTRUCTIONS — HIGHEST PRIORITY ===\n"
                 f"{angle['extra_direction']}\n"
                 "Apply ALL of these. They OVERRIDE any conflicting default rule above, "
                 "including the number of slides, the structure, the tone, and the wording. "
                 "If a specific slide count is requested, produce EXACTLY that many "
                 "(never fewer than 3, never more than 9).\n")

    deck = chat_json(SYSTEM_WRITE, user, temperature=0.8)
    deck["format"] = fmt  # enforce, in case the model omits it
    return deck

# ---- validation reused by the test gate and later by the pipeline ------------
def validate(deck):
    fmt = deck.get("format")
    cap = deck.get("caption", "")
    assert 300 <= len(cap) <= 1600, f"caption length {len(cap)} out of range"
    if fmt == "text":
        return True
    assert deck.get("mode") in ("A", "B"), "visual format needs mode A or B"
    if fmt == "stat-card":
        assert deck["card"].get("big_stat"), "stat-card missing big_stat"
    elif fmt == "chart":
        c = deck["chart"]
        assert c.get("series") and c.get("chart_type"), "chart missing series/type"
    elif fmt == "carousel":
        n = len(deck["slides"])
        # 3-9 keeps the whole range publishable: post_images() allows max 9 images,
        # and a carousel needs at least a cover + one content + a CTA.
        assert 3 <= n <= 9, f"carousel slide count off (got {n}, allowed 3-9)"
        for _s in deck["slides"]:
            if _s.get("type") == "chart":
                _ch = _s.get("chart", {})
                assert _ch.get("series") and _ch.get("chart_type"), \
                    "carousel chart slide missing series/chart_type"
    else:
        raise AssertionError(f"unknown format {fmt}")
    return True

if __name__ == "__main__":
    # self-test: exercise all four formats
    base = {"headline": "AI didn't kill the GenAI pilot. The CFO did.",
            "domain": "emerging-tech", "hook_type": "hot-take",
            "data_hook": "40% of GenAI pilots stall before production (McKinsey 2026)",
            "why_now": "McKinsey: 40% of GenAI pilots stall before production"}
    os.makedirs("data", exist_ok=True)
    results = {}
    for fmt in ("text", "stat-card", "chart", "carousel"):
        angle = dict(base, format=fmt)
        deck = write_post(angle)
        validate(deck)
        results[fmt] = deck
        extra = (f"{len(deck.get('slides',[]))} slides" if fmt == "carousel"
                 else f"mode {deck.get('mode','-')}")
        print(f"  {fmt:>10}: caption {len(deck['caption'])} chars | {extra}  OK")
    json.dump(results["carousel"], open("data/last_deck.json", "w"),
              indent=2, ensure_ascii=False)
    print("\nSaved a sample carousel to data/last_deck.json")
    print("PHASE (write) PASS")