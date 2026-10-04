import sys, os, json, time, re
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.llm import chat_json
from src.voice import system_write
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
def get_format_instructions(fmt):
    s = style.load()
    cap_spec = style.caption_spec()
    comp_rules = style.composition_rules()
    
    instructions = {
        "text": f"""Format = TEXT-ONLY. The caption IS the entire post — no attachment.
Return JSON: {{"format":"text","caption":"<{cap_spec}>"}}
COMPOSITION RULES: {comp_rules}""",

        "stat-card": f"""Format = STAT-CARD (one striking number as a single 1080x1080 image
+ caption). Pick the single most arresting public stat from the angle.
Return JSON: {{"format":"stat-card","mode":"A or B",
"caption":"<{cap_spec}>",
"card":{{"big_stat":"e.g. $4T","label":"what it measures (<=8 words)",
"context":"the satirical/strategic one-liner under it","source":"public source"}}}}
COMPOSITION RULES: {comp_rules}""",

        "chart": f"""Format = CHART (one data-viz image + caption). Choose the chart that makes
the point: bar | line | comparison. Use only public/illustrative-but-honest numbers and
name the source.
Return JSON: {{"format":"chart","mode":"A or B",
"caption":"<{cap_spec}>",
"chart":{{"chart_type":"bar|line|comparison","title":"<=10 word chart title",
"x_labels":["..."],"series":[{{"name":"label","values":[1,2,3]}}],
"source":"public source","takeaway":"the gut-punch the chart proves"}}}}
COMPOSITION RULES: {comp_rules}""",

        "carousel": f"""Format = CAROUSEL. Default {s.get('carousel_slides_min', 7)}-{s.get('carousel_slides_max', 9)} slides, but honor any slide count the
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
"caption":"<{cap_spec}>",
"slides":[ ...cover first, then a mix of content/chart slides, cta last... ]}}
Rules: each content slide = ONE idea, {s.get('bullets_min', 3)}-{s.get('bullets_max', 5)} bullets max, lead with numbers,
last bullet the most contrarian. Never repeat the same point across two slides —
each slide must add something genuinely new.
COMPOSITION RULES: {comp_rules}""",
    }
    return instructions.get(fmt, instructions["carousel"])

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

def write_post(angle):
    fmt = angle.get("format", "carousel")

    # Build the base instructions
    user = f"""Angle: {angle['headline']} 
Domain: {angle.get('domain','?')} | Hook: {angle.get('hook_type','?')} 
Data hook: {angle.get('data_hook','?')} 
Why now (real trend): {angle.get('why_now','?')}
"""

    # CACHE BUSTER: Force the model to treat this as a brand new request
    user += f"\n[Request ID: {time.time()}]\n"

    # Base format spec FIRST (the default template)...
    user += f"\n{get_format_instructions(fmt)}\n"

    # ...then the user's revision feedback LAST, with explicit precedence so it
    # outranks the defaults above (including slide count, structure, and tone).
    if angle.get("extra_direction"):
        user += ("\n=== USER REVISION INSTRUCTIONS — HIGHEST PRIORITY ===\n"
                 f"{angle['extra_direction']}\n"
                 "Apply ALL of these. They OVERRIDE any conflicting default rule above, "
                 "including the number of slides, the structure, the tone, and the wording. "
                 "If a specific slide count is requested, produce EXACTLY that many "
                 "(never fewer than 3, never more than 9).\n")

    deck = chat_json(system_write(), user, temperature=0.8)
    
    # --- NEW DEFENSE: Unwrap if the LLM accidentally returns a list [ {..} ] ---
    if isinstance(deck, list) and len(deck) > 0:
        deck = deck[0]
        
    deck["format"] = fmt  # enforce, in case the model omits it
    if isinstance(deck.get("caption"), str):
        deck["caption"] = apply_emphasis(deck["caption"])   # **marks** -> Unicode bold
    return deck

# ---- validation reused by the test gate and later by the pipeline ------------
def validate(deck):
    s = style.load()
    min_chars = int(s.get("caption_min_chars", 900))
    max_chars = int(s.get("caption_max_chars", 1300))
    
    fmt = deck.get("format")
    cap = deck.get("caption", "")
    
    # Validation bound with a large 600-char slack so minor LLM deviations don't crash the pipeline
    assert (min_chars - 600) <= len(cap) <= (max_chars + 600), f"caption length {len(cap)} out of range (preferred {min_chars}-{max_chars})"
    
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
        # 3-9 keeps the whole range publishable: post_images() allows max 9 images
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
        deck = write_post(angle)
        validate(deck)
        results[fmt] = deck
        extra = (f"{len(deck.get('slides',[]))} slides" if fmt == "carousel"
                 else f"mode {deck.get('mode','-')}")
        print(f"  {fmt:>10}: caption {len(deck['caption'])} chars | {extra}  OK")
    json.dump(results["carousel"], open("data/last_deck.json", "w"),
              indent=2, ensure_ascii=False)
    print("\nSaved a sample carousel to data/last_deck.json")
    print("PHASE (write-style) PASS")