import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from playwright.sync_api import sync_playwright

from src.brand import get_modes, get_signature, GOOGLE_FONTS_URL

def slide_html(s, c, mode="A", idx=0, outdir="data/output"):
    signature = get_signature()
    if s["type"] == "cover":
        inner = f"""<div class="hdr"><div class="band">{s['title']}</div></div>
        <div class="sub big">{s.get('subtitle','')}</div>
        <div class="sig">{signature}</div>"""
    elif s["type"] == "cta":
        inner = f"""<div class="hdr"><div class="band">{s['header']}</div></div>
        <div class="sub big">{s.get('subtitle','')}</div>
        <div class="sig">{signature}</div>"""
    elif s["type"] == "chart":
        import base64
        from src.charts import render_chart
        _png = render_chart(s.get("chart", {}), mode, f"{outdir}/_chartslide_{idx}.png")
        _b64 = base64.b64encode(open(_png, "rb").read()).decode("ascii")
        inner = f"""<div class="num">{s.get('slide_no','')}</div>
        <div class="hdr"><div class="band">{s.get('header','')}</div></div>
        <div class="chartwrap"><img class="chartimg" src="data:image/png;base64,{_b64}"/></div>"""
    else:
        bullets = "".join(f"<li>{b}</li>" for b in s.get("bullets", []))
        inner = f"""<div class="num">{s.get('slide_no','')}</div>
        <div class="hdr"><div class="band">{s.get('header','')}</div></div>
        <div class="sub">{s.get('subtitle','')}</div><ul>{bullets}</ul>"""
    return f'<div class="slide">{inner}</div>'

def build_page(deck, outdir="data/output"):
    mode = deck.get("mode", "A")
    c = get_modes()[mode]
    slides = "".join(slide_html(s, c, mode, i, outdir) for i, s in enumerate(deck["slides"]))
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<link href="{GOOGLE_FONTS_URL}" rel="stylesheet">
<style>
 *{{margin:0;box-sizing:border-box}}
 .slide{{width:1080px;height:1080px;background:{c['bg']};color:{c['text']};
   background-image:radial-gradient({c['grid']} 1.5px,transparent 1.5px);background-size:40px 40px;
   padding:90px;font-family:'Inter';position:relative;display:flex;flex-direction:column;justify-content:center;gap:34px}}
 .band{{display:inline-block;background:{c['accent']};color:#fff;font-family:'Space Grotesk';
   font-weight:700;font-size:60px;line-height:1.1;padding:24px 34px;
   clip-path:polygon(0 8%,3% 0,97% 4%,100% 0,99% 92%,96% 100%,2% 96%,0 100%)}}
 .big .band,.slide:first-child .band{{font-size:72px}}
 .sub{{font-size:40px;color:{c['sub']};font-weight:600;line-height:1.3}}
 .big{{font-size:48px;color:{c['text']}}}
 ul{{list-style:none;display:flex;flex-direction:column;gap:26px}}
 li{{font-size:36px;line-height:1.35;padding-left:40px;position:relative}}
 li:before{{content:'*';color:{c['accent']};position:absolute;left:0;font-size:44px;font-family:'Space Grotesk'}}
 .num{{position:absolute;top:60px;right:70px;font-family:'Space Grotesk';font-weight:700;
   font-size:130px;color:{c['accent']};opacity:.25;transform:rotate(-5deg)}}
 .sig{{font-family:'Caveat';font-size:54px;color:{c['accent']};margin-top:20px}}
 .chartwrap{{flex:1;display:flex;align-items:center;justify-content:center;min-height:0;width:100%}}
 .chartimg{{max-width:100%;max-height:100%;object-fit:contain;border-radius:14px}}
</style></head><body>{slides}</body></html>"""

def render(deck, outdir="data/output"):
    os.makedirs(outdir, exist_ok=True)
    html = build_page(deck, outdir)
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