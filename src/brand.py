import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEFAULTS = {
    "mode_a_bg": "#0D0D0D", "mode_a_card": "#1A1A2E", "mode_a_accent": "#7B61FF",
    "mode_a_coral": "#E85D5D", "mode_a_green": "#4ECDC4", "mode_a_blue": "#45B7D1",
    "mode_a_text": "#FFFFFF", "mode_a_sub": "#A0A0B0", "mode_a_muted": "#6B6B80",
    "mode_b_bg": "#F5F0E8", "mode_b_card": "#FFFFFF", "mode_b_accent": "#E76F51",
    "mode_b_coral": "#F4A261", "mode_b_text": "#1A1A1A", "mode_b_sub": "#4A4A4A",
    "mode_b_muted": "#8A8A8A",
    "font_heading": "Space Grotesk", "font_body": "Inter",
    "font_hand": "Caveat", "font_mono": "JetBrains Mono",
    "signature": "— Tanya Gupta",
}

_cache = {}

def _load(force=False):
    if _cache and not force: 
        return _cache
    merged = dict(DEFAULTS)
    try:
        from src import sheets
        d = sheets.get_design()
        for k, v in d.items():
            if v and v.strip(): 
                merged[k] = v.strip()
    except Exception as ex:
        print(f"  WARN design sheet unavailable, using defaults: {ex}")
    _cache.clear()
    _cache.update(merged)
    return _cache

def get_modes():
    b = _load()
    return {
        "A": {
            "bg": b["mode_a_bg"], "card": b["mode_a_card"], "accent": b["mode_a_accent"],
            "coral": b["mode_a_coral"], "green": b["mode_a_green"], "blue": b["mode_a_blue"],
            "text": b["mode_a_text"], "sub": b["mode_a_sub"], "muted": b["mode_a_muted"],
            "grid": "rgba(123,97,255,.08)"
        },
        "B": {
            "bg": b["mode_b_bg"], "card": b["mode_b_card"], "accent": b["mode_b_accent"],
            "coral": b["mode_b_coral"], "text": b["mode_b_text"], "sub": b["mode_b_sub"],
            "muted": b["mode_b_muted"], "green": b.get("mode_a_green", "#4ECDC4"),
            "blue": b.get("mode_a_blue", "#45B7D1"), "grid": "rgba(231,111,81,.10)"
        },
    }

def series_palette(mode):
    m = get_modes()[mode]
    return [m["accent"], m["coral"], m.get("green", "#4ECDC4"), m.get("blue", "#45B7D1"), m["muted"]]

def get_fonts():
    b = _load()
    return {
        "heading": b["font_heading"], "body": b["font_body"],
        "hand": b["font_hand"], "mono": b["font_mono"]
    }

def get_signature():
    return _load()["signature"]

GOOGLE_FONTS_URL = ("https://fonts.googleapis.com/css2?"
                    "family=Space+Grotesk:wght@500;700&family=Inter:wght@400;600"
                    "&family=Caveat:wght@600&family=JetBrains+Mono&display=swap")

MPL_HEADING_FALLBACK = ["Space Grotesk", "DejaVu Sans"]
MPL_MONO_FALLBACK = ["JetBrains Mono", "DejaVu Sans Mono"]
CANVAS = {"square": (1080, 1080), "landscape": (1200, 675)}

def mode_for(domain):
    return "B" if domain in {"personal", "life", "relatable"} else "A"

if __name__ == "__main__":
    print("Modes:", list(get_modes().keys()))
    print("A accent:", get_modes()["A"]["accent"])
    print("Fonts:", get_fonts())
    print("Signature:", get_signature())
    print("PHASE (design-sheet) PASS")