import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import matplotlib
matplotlib.use("Agg")  # headless — works on GitHub Actions / VM with no display
import matplotlib.pyplot as plt
from matplotlib import font_manager
from src.brand import get_modes, series_palette, get_fonts, MPL_HEADING_FALLBACK, MPL_MONO_FALLBACK, get_signature

# Use brand fonts if installed on the machine; else fall back cleanly (colors still exact).
def _font(preferred):
    available = {f.name for f in font_manager.fontManager.ttflist}
    for name in preferred:
        if name in available:
            return name
    return "DejaVu Sans"

HEAD = _font(MPL_HEADING_FALLBACK)
MONO = _font(MPL_MONO_FALLBACK)

def _style_axes(ax, c):
    ax.set_facecolor(c["bg"])
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    for spine in ("left", "bottom"):
        ax.spines[spine].set_color(c["muted"])
    ax.tick_params(colors=c["sub"], labelsize=18)
    ax.grid(axis="y", color=c["accent"], alpha=0.12, linewidth=1)

def render_chart(spec, mode="A", outpath="data/output/chart.png"):
    os.makedirs(os.path.dirname(outpath), exist_ok=True)
    c = get_modes()[mode]
    palette = series_palette(mode)
    fig, ax = plt.subplots(figsize=(12, 6.75), dpi=100)  # 1200x675 landscape
    fig.patch.set_facecolor(c["bg"])

    ctype = spec.get("chart_type", "bar")
    x = spec.get("x_labels", [])
    series = spec.get("series", [])

    if ctype == "line":
        for i, s in enumerate(series):
            ax.plot(x, s["values"], color=palette[i % len(palette)], linewidth=3.5,
                    marker="o", markersize=8, label=s.get("name", f"s{i}"))
    elif ctype == "comparison":
        import numpy as np
        n = len(series); w = 0.8 / max(n, 1)
        idx = np.arange(len(x))
        for i, s in enumerate(series):
            ax.bar(idx + i * w, s["values"], width=w, color=palette[i % len(palette)],
                   label=s.get("name", f"s{i}"))
        ax.set_xticks(idx + w * (n - 1) / 2); ax.set_xticklabels(x)
    else:  # bar
        s = series[0]
        ax.bar(x, s["values"], color=palette[0], width=0.6)

    _style_axes(ax, c)
    ax.set_title(spec.get("title", ""), color=c["text"], fontsize=30,
                 fontfamily=HEAD, fontweight="bold", loc="left", pad=20)
    if len(series) > 1:
        leg = ax.legend(facecolor=c["card"], edgecolor="none", fontsize=16, labelcolor=c["sub"])
    # takeaway + source footer
    fig.text(0.12, 0.02, spec.get("takeaway", ""), color=c["accent"],
             fontsize=18, fontfamily=HEAD, fontweight="bold")
    fig.text(0.88, 0.02, f"Source: {spec.get('source','')}", color=c["muted"],
             fontsize=13, ha="right", fontfamily=MONO)
    fig.text(0.88, 0.95, get_signature(), color=c["accent"], fontsize=16, ha="right")
    fig.subplots_adjust(left=0.10, right=0.95, top=0.86, bottom=0.12)
    fig.savefig(outpath, facecolor=c["bg"]); plt.close(fig)
    return outpath

def render_stat_card(card, mode="A", outpath="data/output/stat_card.png"):
    os.makedirs(os.path.dirname(outpath), exist_ok=True)
    c = get_modes()[mode]
    fig = plt.figure(figsize=(10.8, 10.8), dpi=100)  # 1080x1080 square
    fig.patch.set_facecolor(c["bg"])
    fig.text(0.5, 0.60, card.get("big_stat", ""), color=c["accent"], fontsize=150,
             ha="center", va="center", fontfamily=MONO, fontweight="bold")
    fig.text(0.5, 0.45, card.get("label", "").upper(), color=c["text"], fontsize=34,
             ha="center", va="center", fontfamily=HEAD, fontweight="bold")
    fig.text(0.5, 0.34, card.get("context", ""), color=c["sub"], fontsize=24,
             ha="center", va="center", wrap=True)
    fig.text(0.5, 0.08, f"Source: {card.get('source','')}", color=c["muted"],
             fontsize=15, ha="center", fontfamily=MONO)
    fig.text(0.85, 0.05, get_signature(), color=c["accent"], fontsize=18, ha="right")
    fig.savefig(outpath, facecolor=c["bg"]); plt.close(fig)
    return outpath

# Dispatcher: hand it any write.py deck, get back image path(s)
def render_visual(deck, outdir="data/output"):
    fmt, mode = deck.get("format"), deck.get("mode", "A")
    if fmt == "chart":
        return [render_chart(deck["chart"], mode, f"{outdir}/chart.png")]
    if fmt == "stat-card":
        return [render_stat_card(deck["card"], mode, f"{outdir}/stat_card.png")]
    if fmt == "carousel":
        from src.render import render
        return render(deck, outdir)
    return []  # text → no attachment

if __name__ == "__main__":
    chart_spec = {"chart_type": "comparison", "title": "GenAI pilots: started vs shipped",
        "x_labels": ["2024", "2025", "2026"],
        "series": [{"name": "Started", "values": [100, 180, 260]},
                   {"name": "Reached production", "values": [22, 40, 60]}],
        "source": "McKinsey 2026", "takeaway": "Starting a pilot != shipping one."}
    print("chart  ->", render_chart(chart_spec, "A"))

    card = {"big_stat": "$4T", "label": "Nvidia market cap",
            "context": "Bigger than every listed Indian company combined.",
            "source": "Public market data, 2026"}
    print("card   ->", render_stat_card(card, "A"))

    # full-deck dispatch test (uses the chart format end to end)
    deck = {"format": "chart", "mode": "A", "caption": "x"*900, "chart": chart_spec}
    out = render_visual(deck)
    assert out and os.path.exists(out[0]), "FAIL: dispatcher didn't produce an image"
    print("PHASE (charts) PASS")