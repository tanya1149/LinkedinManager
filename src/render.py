import sys, os, re, json, html as _html
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from playwright.sync_api import sync_playwright

from src.brand import get_modes, get_signature, GOOGLE_FONTS_URL

MAX_BULLETS = 3          # hard cap per slide, whatever the model returns
MAX_BULLET_WORDS = 14    # longer bullets get trimmed with an ellipsis


def _e(text):
    """HTML-escape model text so stray < & > can't break the layout."""
    return _html.escape(str(text or ""))


def _short(text, max_words=MAX_BULLET_WORDS):
    words = str(text or "").split()
    return " ".join(words[:max_words]) + ("…" if len(words) > max_words else "")


def _looks_like_source(text):
    """'Mint', 'WSJ', 'TechCrunch 2024', 'Business Standard' -> True. Real details have
    lowercase words, e.g. 'Under 12 months, or it waits' -> False."""
    words = str(text or "").replace("(", "").replace(")", "").split()
    if not words or len(words) > 4:
        return False
    return all(w[0].isupper() or re.fullmatch(r"(19|20)\d\d|&|of", w) for w in words)


def _bullet_html(b):
    """Bullets may be plain strings or {"point": "...", "detail": "..."}.
    'point' renders bold, 'detail' renders as a short muted line under it."""
    if isinstance(b, dict):
        point, detail = b.get("point", ""), b.get("detail", "")
    else:
        # legacy "Claim — detail" strings: split on the first dash
        parts = str(b).split(" — ", 1) if " — " in str(b) else str(b).split(" - ", 1)
        point, detail = (parts[0], parts[1]) if len(parts) == 2 else (str(b), "")
    out = f'<div class="pt">{_e(_short(point, 9))}</div>'
    if _looks_like_source(detail):
        detail = ""            # the source goes in the slide footer, not under a bullet
    if detail:
        out += f'<div class="dt">{_e(_short(detail, 12))}</div>'
    return f"<li>{out}</li>"


def _footer(s, signature, idx, total):
    src = s.get("source") or (s.get("chart") or {}).get("source") or ""
    src_html = f'<div class="src">Source: {_e(src)}</div>' if src else '<div class="src"></div>'
    return (f'<div class="foot">{src_html}'
            f'<div class="pg">{idx + 1}/{total}</div></div>')


def slide_html(s, c, mode="A", idx=0, outdir="data/output", total=1):
    signature = _e(get_signature())
    t = s.get("type", "content")
    if t == "cover":
        inner = f"""<div class="kicker">{_e(s.get('kicker', ''))}</div>
        <div class="cover-title">{_e(s.get('title', ''))}</div>
        <div class="cover-sub">{_e(s.get('subtitle', ''))}</div>
        <div class="row"><div class="sig">{signature}</div><div class="swipe">Swipe →</div></div>"""
        return f'<div class="slide cover">{inner}</div>'

    if t == "cta":
        inner = f"""<div class="cover-title small">{_e(s.get('header', ''))}</div>
        <div class="cover-sub">{_e(s.get('subtitle', ''))}</div>
        <div class="row"><div class="sig">{signature}</div></div>"""
        return f'<div class="slide cover">{inner}</div>'

    if t == "chart":
        import base64
        from src.charts import render_chart
        _png = render_chart(s.get("chart", {}), mode, f"{outdir}/_chartslide_{idx}.png",
                            size="slide", show_title=False)
        _b64 = base64.b64encode(open(_png, "rb").read()).decode("ascii")
        inner = f"""<div class="hdr">{_e(s.get('header', ''))}</div>
        <div class="chartwrap"><img class="chartimg" src="data:image/png;base64,{_b64}"/></div>"""
        return f'<div class="slide chart">{inner}{_footer(s, signature, idx, total)}</div>'

    # content slide: header + optional big stat + max 3 short bullets
    stat = s.get("stat") or {}
    stat_html = ""
    if isinstance(stat, dict) and stat.get("value"):
        cmp = stat.get("compare")
        cmp = re.sub(r"^\s*(vs\.?|versus)\s+", "", str(cmp or ""), flags=re.I)
        cmp_html = f'<div class="stat-cmp">vs {_e(cmp)}</div>' if cmp else ""
        stat_html = (f'<div class="stat"><div class="stat-val">{_e(stat["value"])}</div>'
                     f'<div class="stat-side"><div class="stat-lbl">{_e(stat.get("label", ""))}</div>'
                     f'{cmp_html}</div></div>')
    cap = 2 if stat_html else (5 if "framework" in str(s.get("header", "")).lower() else MAX_BULLETS)
    bullets = s.get("bullets", [])[:cap]
    bl = "".join(_bullet_html(b) for b in bullets)
    sub = f'<div class="sub">{_e(s.get("subtitle", ""))}</div>' if s.get("subtitle") else ""
    inner = f"""<div class="hdr">{_e(s.get('header', ''))}</div>{sub}
        {stat_html}<ul>{bl}</ul>"""
    return f'<div class="slide">{inner}{_footer(s, signature, idx, total)}</div>'


def build_page(deck, outdir="data/output"):
    mode = deck.get("mode", "A")
    c = get_modes()[mode]
    total = len(deck["slides"])
    slides = "".join(slide_html(s, c, mode, i, outdir, total) for i, s in enumerate(deck["slides"]))
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<link href="{GOOGLE_FONTS_URL}" rel="stylesheet">
<style>
 *{{margin:0;padding:0;box-sizing:border-box}}
 .slide{{width:1080px;height:1080px;background:{c['bg']};color:{c['text']};
   padding:96px 90px 120px;font-family:'Inter',sans-serif;position:relative;
   display:flex;flex-direction:column;justify-content:center;gap:40px;overflow:hidden}}
 .slide.chart{{justify-content:flex-start;gap:24px}}
 .slide:before{{content:'';position:absolute;left:0;top:0;width:100%;height:10px;background:{c['accent']}}}
 /* cover + cta */
 .cover{{justify-content:center;gap:40px}}
 .kicker{{font-size:26px;letter-spacing:.14em;text-transform:uppercase;color:{c['accent']};font-weight:600}}
 .cover-title{{font-family:'Space Grotesk','Inter',sans-serif;font-weight:700;font-size:84px;line-height:1.05;letter-spacing:-.02em}}
 .cover-title.small{{font-size:68px}}
 .cover-sub{{font-size:36px;line-height:1.35;color:{c['sub']};max-width:860px}}
 .row{{display:flex;justify-content:space-between;align-items:center;margin-top:30px}}
 .sig{{font-family:'Caveat',cursive;font-size:50px;color:{c['accent']}}}
 .swipe{{font-size:28px;font-weight:600;color:{c['text']};border:2px solid {c['muted']};border-radius:40px;padding:12px 30px}}
 /* content */
 .hdr{{font-family:'Space Grotesk','Inter',sans-serif;font-weight:700;font-size:62px;line-height:1.08;letter-spacing:-.015em;
   border-left:10px solid {c['accent']};padding-left:28px}}
 .sub{{font-size:32px;color:{c['sub']};line-height:1.35}}
 .stat{{display:flex;align-items:center;gap:34px;background:{c['card']};border-radius:24px;padding:34px 40px}}
 .stat-val{{font-family:'Space Grotesk','Inter',sans-serif;font-weight:700;font-size:110px;line-height:1;color:{c['accent']};white-space:nowrap}}
 .stat-lbl{{font-size:32px;font-weight:600;line-height:1.25}}
 .stat-cmp{{font-size:26px;color:{c['sub']};margin-top:10px}}
 ul{{list-style:none;display:flex;flex-direction:column;gap:30px;margin-top:6px}}
 li{{padding-left:44px;position:relative}}
 li:before{{content:'';position:absolute;left:0;top:16px;width:18px;height:18px;border-radius:50%;background:{c['accent']}}}
 .pt{{font-size:38px;font-weight:600;line-height:1.25}}
 .dt{{font-size:28px;color:{c['sub']};line-height:1.35;margin-top:6px}}
 /* footer */
 .foot{{position:absolute;left:90px;right:90px;bottom:48px;display:flex;justify-content:space-between;align-items:flex-end;
   font-size:20px;color:{c['muted']}}}
 .src{{max-width:780px}}
 .pg{{font-weight:600}}
 .chartwrap{{flex:1;display:flex;align-items:center;justify-content:center;min-height:0;width:100%}}
 .chartimg{{max-width:100%;max-height:100%;object-fit:contain}}
</style></head><body>{slides}</body></html>"""


def render(deck, outdir="data/output"):
    os.makedirs(outdir, exist_ok=True)
    html = build_page(deck, outdir)
    os.makedirs("data", exist_ok=True)
    open("data/preview.html", "w").write(html)  # open this in a browser to eyeball
    paths = []
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1080, "height": 1080})
        pg.set_content(html, wait_until="networkidle")
        for i, el in enumerate(pg.query_selector_all(".slide"), 1):
            path = f"{outdir}/slide_{i:02d}.png"
            el.screenshot(path=path); paths.append(path)
        b.close()
    return paths


def images_to_pdf(image_paths, outpath="data/output/carousel.pdf"):
    """Stitch rendered slide PNGs into ONE multi-page PDF (one slide per page).
    This is what gets uploaded as a LinkedIn organic 'carousel' document post."""
    from PIL import Image
    if not image_paths:
        raise ValueError("images_to_pdf: no slide images to combine")
    os.makedirs(os.path.dirname(outpath) or ".", exist_ok=True)
    imgs = [Image.open(p).convert("RGB") for p in image_paths]
    imgs[0].save(outpath, save_all=True, append_images=imgs[1:], format="PDF", resolution=100.0)
    return outpath


if __name__ == "__main__":
    deck = json.load(open("data/last_deck.json"))
    paths = render(deck)
    print(f"Rendered {len(paths)} slides -> data/output/")
    print("Eyeball: open data/preview.html in your browser")
    assert len(paths) == len(deck["slides"]), "FAIL: slide count mismatch"
    print("PHASE 4B PASS")
