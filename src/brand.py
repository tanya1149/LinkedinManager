import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ── Single source of truth for Tanya's visual identity ──
# Mode A = dark/edgy (AI, career, data, fintech, macro — the default)
# Mode B = light/playful (personal, Mumbai, relatable life)

MODES = {
    "A": {
        "bg":     "#0D0D0D",  # near-black background
        "card":   "#1A1A2E",  # dark navy card
        "accent": "#7B61FF",  # primary purple
        "coral":  "#E85D5D",  # data / warning stat
        "green":  "#4ECDC4",  # positive stat
        "blue":   "#45B7D1",  # neutral stat
        "text":   "#FFFFFF",
        "sub":    "#A0A0B0",
        "muted":  "#6B6B80",
        "grid":   "rgba(123,97,255,.08)",
    },
    "B": {
        "bg":     "#F5F0E8",  # cream / off-white
        "card":   "#FFFFFF",
        "accent": "#E76F51",  # deep peach
        "coral":  "#F4A261",  # warm orange
        "green":  "#4ECDC4",
        "blue":   "#45B7D1",
        "yellow": "#F4D03F",
        "text":   "#1A1A1A",
        "sub":    "#4A4A4A",
        "muted":  "#8A8A8A",
        "grid":   "rgba(231,111,81,.10)",
    },
}

# Ordered palette for multi-series charts (accent first, then supporting stat colors)
def series_palette(mode):
    c = MODES[mode]
    return [c["accent"], c["coral"], c["green"], c["blue"], c.get("yellow", c["muted"])]

# ── Typography ──
FONTS = {
    "heading": "Space Grotesk",   # bold headlines
    "body":    "Inter",
    "hand":    "Caveat",          # signature / handwritten labels
    "mono":    "JetBrains Mono",  # stats / numbers
}

GOOGLE_FONTS_URL = ("https://fonts.googleapis.com/css2?"
                    "family=Space+Grotesk:wght@500;700&family=Inter:wght@400;600"
                    "&family=Caveat:wght@600&family=JetBrains+Mono&display=swap")

# Matplotlib needs font files, not Google's web CSS. charts.py will fall back to a
# clean sans (DejaVu) if these specific fonts aren't installed on the runner — the
# COLORS stay exact either way, which is what carries the brand.
MPL_HEADING_FALLBACK = ["Space Grotesk", "DejaVu Sans"]
MPL_MONO_FALLBACK    = ["JetBrains Mono", "DejaVu Sans Mono"]

SIGNATURE = "— Tanya Gupta"
CANVAS = {"square": (1080, 1080), "landscape": (1200, 675)}  # LinkedIn-friendly sizes

def mode_for(domain):
    """Default Mode A; only personal/relatable domains go light (Mode B)."""
    light = {"personal", "life", "relatable"}
    return "B" if domain in light else "A"