import sys, os, textwrap
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import matplotlib
matplotlib.use("Agg")  # headless — works on GitHub Actions / VM with no display
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
from src.brand import get_modes, series_palette, get_signature

# ---------------------------------------------------------------------------
# Fonts: use brand fonts if installed, else a clean fallback.
# On GitHub Actions, install them with:  sudo apt-get install -y fonts-inter
# ---------------------------------------------------------------------------
def _font(preferred):
    available = {f.name for f in font_manager.fontManager.ttflist}
    for name in preferred:
        if name in available:
            return name
    return "DejaVu Sans"

HEAD = _font(["Space Grotesk", "Inter", "DejaVu Sans"])
BODY = _font(["Inter", "DejaVu Sans"])

# Canvas sizes (inches at dpi=100)
SIZES = {
    "square": (10.8, 10.8),   # standalone chart post — takes the most feed space
    "slide":  (8.0, 6.4),     # chart embedded inside a 1080x1080 carousel slide (scaled up)
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def fmt_value(v, unit=""):
    """12.5 + '%' -> '12.5%' ; 4 + '$B' -> '$4B' ; 1200 + '' -> '1.2K'."""
    unit = (unit or "").strip()
    if isinstance(v, (int, float)) and v == 0:
        return "0"
    if isinstance(v, (int, float)):
        if abs(v) >= 1000 and not unit:
            num = f"{v/1000:.1f}K".replace(".0K", "K")
        elif float(v).is_integer():
            num = f"{int(v):,}"
        else:
            num = f"{v:,.1f}"
    else:
        num = str(v)
    if not unit:
        return num
    # currency-style units go in front: "$B" -> "$4B", "₹ Cr" -> "₹4 Cr"
    if unit[0] in "$₹€£¥":
        sym, rest = unit[0], unit[1:]
        return f"{sym}{num}{rest}"
    if unit in ("%", "x", "X"):
        return f"{num}{unit}"
    return f"{num} {unit}"


def _highlight_index(spec, x):
    """Which category to emphasise. Accepts an index or a label. Default: last."""
    h = spec.get("highlight")
    if isinstance(h, int) and 0 <= h < len(x):
        return h
    if isinstance(h, str) and h in x:
        return x.index(h)
    return len(x) - 1 if x else 0


def _wrap(text, width):
    return "\n".join(textwrap.wrap(str(text or ""), width=width)) if text else ""


def _style_axes(ax, c, spec, unit):
    """Proper axes: a labelled x axis, a y axis with unit-formatted ticks and light gridlines."""
    from matplotlib.ticker import FuncFormatter, MaxNLocator
    ax.set_facecolor(c["bg"])
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(c["muted"])
        ax.spines[side].set_linewidth(1.2)
    ax.tick_params(axis="x", colors=c["sub"], labelsize=16, length=0, pad=10)
    ax.tick_params(axis="y", colors=c["sub"], labelsize=14, length=4, color=c["muted"], pad=6)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5, min_n_ticks=4))
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: fmt_value(round(v, 2), unit)))
    ax.grid(axis="y", color=c["muted"], alpha=0.22, linewidth=1)
    ax.set_axisbelow(True)
    # axis titles: x_title / y_title from the spec, with sensible fallbacks
    y_title = spec.get("y_title") or ""
    x_title = spec.get("x_title") or ""
    if y_title:
        ax.set_ylabel(y_title, color=c["sub"], fontsize=15, fontfamily=BODY, labelpad=12)
    if x_title:
        ax.set_xlabel(x_title, color=c["sub"], fontsize=15, fontfamily=BODY, labelpad=10)
    for lab in ax.get_xticklabels() + ax.get_yticklabels():
        lab.set_fontfamily(BODY)


def _fit_left_margin(fig, ax, pad=0.02):
    """Shift the plot so long y tick labels + the y-axis title never get cut off."""
    fig.canvas.draw()
    r = fig.canvas.get_renderer()
    inv = fig.transFigure.inverted()
    boxes = [t.get_window_extent(r) for t in ax.get_yticklabels() if t.get_text()]
    if ax.yaxis.label.get_text():
        boxes.append(ax.yaxis.label.get_window_extent(r))
    if not boxes:
        return
    leftmost = min(inv.transform((b.x0, 0))[0] for b in boxes)
    pos = ax.get_position()
    shift = (0.07 + pad) - leftmost          # want the leftmost label to start at x=0.07
    new_x0 = pos.x0 + shift
    ax.set_position([new_x0, pos.y0, pos.x1 - new_x0, pos.height])


def _draw_benchmark(ax, spec, c, unit):
    b = spec.get("benchmark") or {}
    if not isinstance(b, dict) or b.get("value") in (None, ""):
        return
    try:
        val = float(b["value"])
    except (TypeError, ValueError):
        return
    ax.axhline(val, color=c["sub"], linestyle=(0, (6, 4)), linewidth=1.8, zorder=1)
    label = f"{b.get('label', 'Benchmark')}: {fmt_value(val, unit)}"
    ax.annotate(label, xy=(0.0, val), xycoords=("axes fraction", "data"),
                xytext=(0, 8), textcoords="offset points", ha="left", va="bottom",
                color=c["sub"], fontsize=15, fontfamily=BODY, fontweight="semibold",
                bbox=dict(boxstyle="round,pad=0.25", fc=c["bg"], ec="none"), zorder=5)


# ---------------------------------------------------------------------------
# Pick the chart that fits the STORY, then check the data actually fits it.
#   story_intent        -> chart
#   trend               -> line (4+ periods) / bar (2-3 periods)
#   ranking             -> horizontal bar, sorted, top item highlighted
#   comparison          -> grouped bar (2+ series) / bar
#   before-after        -> slope chart (2 time points, 2+ items) / bar
#   part-of-whole       -> 100% stacked share bar
#   gap-vs-benchmark    -> bar + dashed benchmark line
# ---------------------------------------------------------------------------
_TIME_RE = r"^(19|20)\d\d|^(fy|q[1-4]|h[12])\s?'?\d|^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"

def _looks_like_time(labels):
    import re
    return bool(labels) and all(re.search(_TIME_RE, str(l).strip().lower()) for l in labels)

def choose_chart_type(spec):
    x = [str(v) for v in spec.get("x_labels", [])]
    series = [s for s in spec.get("series", []) if s.get("values")]
    n_x, n_s = len(x), len(series)
    intent = (spec.get("story_intent") or "").strip().lower()
    asked = (spec.get("chart_type") or "").strip().lower()
    timey = _looks_like_time(x)

    if intent == "trend":
        return "line" if n_x >= 4 else ("comparison" if n_s > 1 else "bar")
    if intent == "ranking":
        return "hbar" if n_s == 1 else "comparison"
    if intent == "before-after":
        return "slope" if (n_x == 2 and n_s >= 2) else ("comparison" if n_s > 1 else "bar")
    if intent == "part-of-whole":
        return "share" if (n_s == 1 and n_x >= 2) else "comparison"
    if intent in ("comparison", "gap-vs-benchmark"):
        return "comparison" if n_s > 1 else "bar"

    # no intent given: infer from the data shape, respecting a sensible explicit ask
    if asked in ("hbar", "slope", "share") or (asked == "line" and n_x >= 4):
        return asked
    if timey and n_x >= 4:
        return "line"
    if n_x == 2 and n_s >= 2:
        return "slope"
    if n_s == 1 and not timey and n_x >= 5:
        return "hbar"
    return "comparison" if n_s > 1 else "bar"


# ---------------------------------------------------------------------------
# Main chart renderer
# ---------------------------------------------------------------------------
def render_chart(spec, mode="A", outpath="data/output/chart.png", size="square", show_title=True):
    """
    spec fields (all optional except series/x_labels):
      story_intent: trend | ranking | comparison | before-after | part-of-whole | gap-vs-benchmark
                   (decides the chart type; see choose_chart_type)
      chart_type : optional hint: bar | line | comparison | hbar | slope | share
      title      : the INSIGHT, written as a statement ("Only 1 in 4 pilots ships")
      subtitle   : what is measured + unit + scope ("% of GenAI pilots reaching production, global")
      unit       : "%", "$B", "₹ Cr", "x" ...  (used on value labels)
      x_labels   : ["2024","2025","2026"]
      series     : [{"name":"...", "values":[...]}]
      highlight  : index or label of the bar/point to emphasise (default: last)
      benchmark  : {"label":"Industry avg","value":25}   -> dashed reference line
      x_title    : x-axis title, e.g. "Financial year"
      y_title    : y-axis title, e.g. "Share of payments (%)"
      takeaway   : one-line 'so what' shown under the chart
      source     : "McKinsey State of AI, 2026"
    """
    os.makedirs(os.path.dirname(outpath) or ".", exist_ok=True)
    c = get_modes()[mode]
    palette = series_palette(mode)
    w, h = SIZES.get(size, SIZES["square"])
    fig = plt.figure(figsize=(w, h), dpi=100)
    fig.patch.set_facecolor(c["bg"])

    ctype = choose_chart_type(spec)
    x = [str(v) for v in spec.get("x_labels", [])]
    series = [s for s in spec.get("series", []) if s.get("values")]
    unit = spec.get("unit", "")
    hi = _highlight_index(spec, x)
    wrap_w = 34 if size == "square" else 38
    body_w = 72 if size == "square" else 62

    # --- header: insight title + what-is-measured subtitle --------------------
    title = (spec.get("title") or spec.get("takeaway") or "") if show_title else ""
    subtitle = spec.get("subtitle") or (series[0].get("name", "") if series else "")
    title_txt = _wrap(title, wrap_w)
    n_title_lines = title_txt.count("\n") + 1 if title_txt else 0
    top = 0.95
    title_fs = 34 if size == "square" else 28
    line = lambda fs: fs * 1.4 / 72 / h            # one text line as a fraction of fig height
    fig.text(0.07, top, title_txt, color=c["text"], fontsize=title_fs,
             fontfamily=HEAD, fontweight="bold", va="top", linespacing=1.15)
    sub_y = top - line(title_fs) * n_title_lines - (0.015 if n_title_lines else 0)
    sub_txt = _wrap(subtitle, body_w)
    if sub_txt:
        fig.text(0.07, sub_y, sub_txt, color=c["sub"], fontsize=18,
                 fontfamily=BODY, va="top")
    axes_top = sub_y - line(18) * (sub_txt.count("\n") + 1 if sub_txt else 0) - 0.07

    # --- footer: takeaway + source + signature ------------------------------
    takeaway = spec.get("takeaway", "")
    footer_h = (0.15 if takeaway and takeaway != title else 0.09) * (10.8 / h) ** 0.5
    if not show_title:
        footer_h -= 0.04
    ax = fig.add_axes([0.15, footer_h + 0.09, 0.78, axes_top - footer_h - 0.09])

    if not series or not x:
        ax.axis("off")
    elif ctype == "line":
        _style_axes(ax, c, spec, unit)
        for i, s in enumerate(series):
            col = palette[i % len(palette)] if i == 0 else c["muted"]
            vals = s["values"]
            ax.plot(x, vals, color=col, linewidth=4 if i == 0 else 2.5, zorder=3,
                    marker="o", markersize=9 if i == 0 else 6, label=s.get("name"))
            # label first and last point of each series
            for j in {0, len(vals) - 1}:
                ax.annotate(fmt_value(vals[j], unit), (j, vals[j]), xytext=(0, 14),
                            textcoords="offset points", ha="center", color=col,
                            fontsize=19 if j == len(vals) - 1 else 15, fontweight="bold",
                            fontfamily=BODY)
        ax.margins(x=0.08, y=0.25)
    elif ctype == "hbar":   # ranking: sorted, biggest on top, one bar highlighted
        from matplotlib.ticker import FuncFormatter, MaxNLocator
        vals = series[0]["values"]
        pairs = sorted(zip(x, vals), key=lambda p: p[1])          # ascending -> top is largest
        labels, vs = [p[0] for p in pairs], [p[1] for p in pairs]
        hl = spec.get("highlight")
        hi_lab = hl if isinstance(hl, str) and hl in labels else labels[-1]
        cols = [palette[0] if l == hi_lab else c["muted"] for l in labels]
        bars = ax.barh(labels, vs, color=cols, height=0.62, zorder=2)
        for l, b, v in zip(labels, bars, vs):
            ax.annotate(fmt_value(v, unit), (b.get_width(), b.get_y() + b.get_height() / 2),
                        xytext=(8, 0), textcoords="offset points", va="center",
                        color=c["text"] if l == hi_lab else c["sub"], fontsize=16,
                        fontweight="bold", fontfamily=BODY)
        ax.set_facecolor(c["bg"])
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(c["muted"])
        ax.tick_params(axis="y", colors=c["text"], labelsize=16, length=0, pad=8)
        ax.tick_params(axis="x", colors=c["sub"], labelsize=13, length=4, color=c["muted"])
        ax.xaxis.set_major_locator(MaxNLocator(nbins=5))
        ax.xaxis.set_major_formatter(FuncFormatter(lambda v, _: fmt_value(round(v, 2), unit)))
        ax.grid(axis="x", color=c["muted"], alpha=0.22); ax.set_axisbelow(True)
        if spec.get("y_title"):
            ax.set_xlabel(spec["y_title"], color=c["sub"], fontsize=15, fontfamily=BODY, labelpad=10)
        if spec.get("x_title"):
            ax.set_ylabel(spec["x_title"], color=c["sub"], fontsize=15, fontfamily=BODY, labelpad=12)
        for lab in ax.get_xticklabels() + ax.get_yticklabels():
            lab.set_fontfamily(BODY)
        ax.set_xlim(0, max(vs) * 1.18 if max(vs) > 0 else 1)
    elif ctype == "slope":  # before -> after for several items
        _style_axes(ax, c, spec, unit)
        changes = [abs(s_["values"][1] - s_["values"][0]) for s_ in series]
        hl = spec.get("highlight")
        names = [s_.get("name", "") for s_ in series]
        hi_s = names.index(hl) if isinstance(hl, str) and hl in names else changes.index(max(changes))
        def _spread(vals, gap):
            """Nudge label positions apart so close values don't overlap."""
            order = sorted(range(len(vals)), key=lambda k: vals[k])
            pos = list(vals)
            for a, b in zip(order, order[1:]):
                if pos[b] - pos[a] < gap:
                    pos[b] = pos[a] + gap
            return pos
        all_v = [v for s_ in series for v in s_["values"][:2]]
        gap = (max(all_v) - min(all_v) or 1) * 0.07
        left_pos = _spread([s_["values"][0] for s_ in series], gap)
        right_pos = _spread([s_["values"][1] for s_ in series], gap)
        for i, s_ in enumerate(series):
            v0, v1 = s_["values"][:2]
            col = palette[0] if i == hi_s else c["muted"]
            ax.plot([0, 1], [v0, v1], color=col, linewidth=4 if i == hi_s else 2.2,
                    marker="o", markersize=9, zorder=3 if i == hi_s else 2)
            ax.annotate(f"{s_.get('name','')}  {fmt_value(v0, unit)}", (0, v0),
                        xytext=(-0.05, left_pos[i]), textcoords="data", ha="right", va="center",
                        color=col, fontsize=15, fontweight="bold", fontfamily=BODY)
            ax.annotate(fmt_value(v1, unit), (1, v1), xytext=(1.05, right_pos[i]),
                        textcoords="data", ha="left", va="center", color=col, fontsize=17,
                        fontweight="bold", fontfamily=BODY)
        ax.set_xticks([0, 1]); ax.set_xticklabels(x[:2])
        ax.set_xlim(-0.6, 1.25)
        ax.yaxis.set_visible(False); ax.spines["left"].set_visible(False)
        ax.margins(y=0.15)
        series = series[:1]    # legend not needed: lines are labelled directly
    elif ctype == "share":  # part of a whole: one 100% bar
        vals = [max(0, v) for v in series[0]["values"]]
        tot = sum(vals) or 1
        shares = [v / tot * 100 for v in vals]
        hl = spec.get("highlight")
        hi_lab = hl if isinstance(hl, str) and hl in x else x[shares.index(max(shares))]
        left, small = 0, []
        for i, (lab, sh) in enumerate(zip(x, shares)):
            col = palette[0] if lab == hi_lab else [c["muted"], c["sub"], palette[1], palette[2]][i % 4]
            ax.barh([0], [sh], left=left, color=col, height=0.6, edgecolor=c["bg"], linewidth=3)
            if sh >= 15:   # big segments: label inside
                ax.text(left + sh / 2, 0.06, f"{sh:.0f}%", ha="center", va="center",
                        color="#FFFFFF", fontsize=26 if lab == hi_lab else 19,
                        fontweight="bold", fontfamily=BODY)
                ax.text(left + sh / 2, -0.14, lab, ha="center", va="center", color="#FFFFFF",
                        fontsize=15, fontfamily=BODY)
            else:          # small segments: listed in a key below the bar
                small.append((lab, sh, col))
            left += sh
        for k, (lab, sh, col) in enumerate(small):
            y = -0.62 - k * 0.2
            ax.add_patch(plt.Rectangle((0, y - 0.06), 2.2, 0.12, color=col, clip_on=False))
            ax.text(3.5, y, f"{lab}  {sh:.0f}%", va="center", color=c["sub"], fontsize=16,
                    fontfamily=BODY)
        ax.set_xlim(0, 100); ax.set_ylim(-0.7 - 0.2 * max(len(small), 1), 0.6)
        ax.axis("off")
        unit = "%"
        series = series[:1]
    elif ctype == "comparison" and len(series) > 1:
        _style_axes(ax, c, spec, unit)
        n = len(series); bw = 0.8 / n
        idx = np.arange(len(x))
        cols = [palette[0], c["muted"], palette[1], palette[2]]
        for i, s in enumerate(series):
            bars = ax.bar(idx + (i - (n - 1) / 2) * bw, s["values"], width=bw * 0.92,
                          color=cols[i % len(cols)], label=s.get("name"), zorder=2)
            for b, v in zip(bars, s["values"]):
                ax.annotate(fmt_value(v, unit), (b.get_x() + b.get_width() / 2, b.get_height()),
                            xytext=(0, 6), textcoords="offset points", ha="center",
                            color=c["text"], fontsize=15, fontweight="bold", fontfamily=BODY)
        ax.set_xticks(idx); ax.set_xticklabels(x)
        ax.margins(y=0.15)
    else:  # single-series bar: highlight one bar, mute the rest
        _style_axes(ax, c, spec, unit)
        vals = series[0]["values"]
        cols = [palette[0] if i == hi else c["muted"] for i in range(len(vals))]
        bars = ax.bar(x, vals, color=cols, width=0.62, zorder=2)
        for i, (b, v) in enumerate(zip(bars, vals)):
            ax.annotate(fmt_value(v, unit), (b.get_x() + b.get_width() / 2, b.get_height()),
                        xytext=(0, 8), textcoords="offset points", ha="center",
                        color=c["text"] if i == hi else c["sub"],
                        fontsize=24 if i == hi else 18, fontweight="bold", fontfamily=BODY)
        ax.margins(y=0.18)

    if series and x and ctype in ("bar", "comparison", "line"):
        _draw_benchmark(ax, spec, c, unit)
        if len(series) > 1:
            leg = ax.legend(loc="upper left", bbox_to_anchor=(0, 1.08), ncol=len(series),
                            frameon=False, fontsize=15, labelcolor=c["sub"],
                            handlelength=1.2, columnspacing=1.5)
            for t in leg.get_texts():
                t.set_fontfamily(BODY)
        all_vals = [v for s_ in series for v in s_["values"] if isinstance(v, (int, float))]
        if all_vals and min(all_vals) >= 0 and ctype != "slope":
            ax.set_ylim(bottom=0)

    for lab in ax.get_yticklabels():
        lab.set_fontfamily(BODY)
    if ctype not in ("share",):
        _fit_left_margin(fig, ax)
    if takeaway and takeaway != title:
        fig.text(0.07, 0.075 * (10.8 / h) ** 0.5 - (0.0 if show_title else 0.04), _wrap("→ " + takeaway, body_w - 6), color=c["accent"],
                 fontsize=18, fontfamily=BODY, fontweight="bold", va="center")
    src = spec.get("source", "") if show_title else ""   # embedded charts: slide footer shows source
    if src:
        fig.text(0.07, 0.025, f"Source: {src}", color=c["muted"], fontsize=13,
                 fontfamily=BODY, va="bottom")
    if show_title:
        fig.text(0.93, 0.025, get_signature(), color=c["accent"], fontsize=15,
                 ha="right", va="bottom", fontfamily=BODY)

    fig.savefig(outpath, facecolor=c["bg"]); plt.close(fig)
    return outpath


def render_stat_card(card, mode="A", outpath="data/output/stat_card.png"):
    """
    Portrait 1080x1350 "hook card" (4:5 takes the most room in the LinkedIn feed).
    Editorial layout: hook headline -> one huge number -> what it is -> 'vs' reference -> so-what.
    card fields: topic, headline, big_stat, label, compare {value, label}, context, source
    """
    os.makedirs(os.path.dirname(outpath) or ".", exist_ok=True)
    c = get_modes()[mode]
    W, H = 10.8, 13.5
    fig = plt.figure(figsize=(W, H), dpi=100)
    fig.patch.set_facecolor(c["bg"])
    x0 = 0.08
    # accent bar + hook headline
    fig.add_artist(plt.Rectangle((0, 0.985), 1, 0.015, color=c["accent"], transform=fig.transFigure))
    if card.get("topic"):     # what this is about, so the card makes sense on its own
        fig.text(x0, 0.955, str(card["topic"]).upper()[:48], color=c["accent"], fontsize=22,
                 fontfamily=BODY, fontweight="bold", va="top")
    head = _wrap(card.get("headline", ""), 22)
    fig.text(x0, 0.92, head, color=c["text"], fontsize=50, fontfamily=HEAD, fontweight="bold",
             va="top", linespacing=1.1)
    n_head = head.count("\n") + 1 if head else 0
    y = 0.92 - n_head * 0.058 - 0.07
    # the big number
    fig.text(x0, y, card.get("big_stat", ""), color=c["accent"], fontsize=170, fontfamily=HEAD,
             fontweight="bold", va="top")
    y -= 0.19
    fig.text(x0, y, _wrap(card.get("label", ""), 30), color=c["text"], fontsize=34, fontfamily=BODY,
             fontweight="bold", va="top", linespacing=1.2)
    y -= 0.10
    cmp = card.get("compare") if isinstance(card.get("compare"), dict) else None
    if cmp and cmp.get("value"):
        fig.add_artist(plt.Rectangle((x0, y - 0.075), 0.84, 0.085, color=c["card"],
                                     transform=fig.transFigure))
        fig.text(x0 + 0.03, y - 0.032, f"vs  {cmp['value']}", color=c["text"], fontsize=30,
                 fontfamily=HEAD, fontweight="bold", va="center")
        fig.text(x0 + 0.36, y - 0.032, _wrap(cmp.get("label", ""), 26), color=c["sub"], fontsize=22,
                 fontfamily=BODY, va="center")
        y -= 0.13
    if card.get("context"):
        fig.text(x0, y, _wrap(card["context"], 40), color=c["sub"], fontsize=26, fontfamily=BODY,
                 va="top", linespacing=1.35)
    if card.get("source"):
        fig.text(x0, 0.035, f"Source: {card['source']}", color=c["muted"], fontsize=15, fontfamily=BODY)
    fig.text(0.92, 0.035, get_signature(), color=c["accent"], fontsize=18, ha="right", fontfamily=BODY)
    fig.savefig(outpath, facecolor=c["bg"]); plt.close(fig)
    return outpath


def render_tweet_card(card, mode="A", outpath="data/output/tweet_card.png"):
    """Square 1080x1080 'bold tweet' card: name line, then 2-4 big plain lines.
    The format top Indian creators win with (Aviral Bhatnagar, Harsh Goenka, Nov 2026 teardown).
    card fields: topic (small label), text (lines separated by \\n)"""
    os.makedirs(os.path.dirname(outpath) or ".", exist_ok=True)
    c = get_modes()[mode]
    W = H = 10.8
    fig = plt.figure(figsize=(W, H), dpi=100)
    fig.patch.set_facecolor(c["bg"])
    x0 = 0.09
    name = get_signature().lstrip("—- ").strip() or "Tanya Gupta"
    initials = "".join(w[0] for w in name.split()[:2]).upper()
    fig.add_artist(plt.Circle((x0 + 0.045, 0.885), 0.045, color=c["accent"], transform=fig.transFigure))
    fig.text(x0 + 0.045, 0.885, initials, color=c["bg"], fontsize=30, fontfamily=HEAD,
             fontweight="bold", ha="center", va="center")
    fig.text(x0 + 0.115, 0.900, name, color=c["text"], fontsize=30, fontfamily=HEAD,
             fontweight="bold", va="center")
    if card.get("topic"):
        fig.text(x0 + 0.115, 0.860, str(card["topic"]).upper()[:48], color=c["accent"],
                 fontsize=18, fontfamily=BODY, fontweight="bold", va="center")
    paras = [l.strip() for l in str(card.get("text", "")).replace("\\n", "\n").split("\n") if l.strip()]
    words = sum(len(p.split()) for p in paras)
    size, width = (44, 26) if words <= 30 else (38, 30) if words <= 45 else (32, 36)
    # measure, then shrink until the text fits inside the card (30 Nov: a 55-word card
    # ran off the bottom and LinkedIn showed it cropped)
    renderer = fig.canvas.get_renderer()
    t = None
    for _ in range(14):
        body = "\n\n".join(_wrap(p, width) for p in paras)
        if t is not None:
            t.remove()
        t = fig.text(x0, 0.78, body, color=c["text"], fontsize=size, fontfamily=BODY,
                     va="top", linespacing=1.25)
        bb = t.get_window_extent(renderer=renderer).transformed(fig.transFigure.inverted())
        if bb.y0 >= 0.05 and bb.x1 <= 0.95:
            break
        size = max(18, size - 2)
        width = int(width * 1.07) + 1 if bb.x1 <= 0.95 else max(16, width - 2)
    fig.savefig(outpath, facecolor=c["bg"]); plt.close(fig)
    return outpath


# Dispatcher: hand it any write.py deck, get back image path(s)
def render_visual(deck, outdir="data/output"):
    fmt, mode = deck.get("format"), deck.get("mode", "A")
    if fmt == "chart":
        return [render_chart(deck["chart"], mode, f"{outdir}/chart.png", size="square")]
    if fmt == "stat-card":
        return [render_stat_card(deck["card"], mode, f"{outdir}/stat_card.png")]
    if fmt == "tweet-card":
        return [render_tweet_card(deck["card"], mode, f"{outdir}/tweet_card.png")]
    if fmt == "carousel":
        from src.render import render
        return render(deck, outdir)
    return []  # text → no attachment


if __name__ == "__main__":
    chart_spec = {"chart_type": "bar",
        "title": "Only 1 in 4 GenAI pilots reaches production",
        "subtitle": "% of enterprise GenAI pilots that went live, by year started",
        "unit": "%", "x_labels": ["2024", "2025", "2026"],
        "x_title": "Year pilot started", "y_title": "Pilots reaching production (%)",
        "series": [{"name": "Reached production", "values": [22, 22, 23]}],
        "benchmark": {"label": "Traditional software pilots", "value": 45},
        "takeaway": "The bottleneck isn't the model. It's the business case.",
        "source": "Illustrative test data"}
    print("chart  ->", render_chart(chart_spec, "A"))

    card = {"headline": "GTA 6 made $3.8B in a day. The wait cost more.", "big_stat": "$4T", "label": "Nvidia market cap",
            "compare": {"value": "$3.5T", "label": "All listed Indian companies"},
            "context": "One chipmaker is now worth more than a whole stock market.",
            "source": "Illustrative test data"}
    print("card   ->", render_stat_card(card, "A"))

    deck = {"format": "chart", "mode": "B", "caption": "x" * 900, "chart": chart_spec}
    out = render_visual(deck, "data/output/b")
    assert out and os.path.exists(out[0]), "FAIL: dispatcher didn't produce an image"
    print("PHASE (charts) PASS")
