"""
src/video.py — short infographic videos for LinkedIn (EXPERIMENT, not wired into the pipeline).

One post's story becomes a 15-second, silent, 4:5 (1080x1350) MP4 that autoplays muted in the
feed: topic + hook types in, the big number counts up, two bars grow to show the comparison,
one 'why' line, then the stance. All text is burned in, because LinkedIn autoplays without sound.

How it works: one HTML page draws the frame for any time t (no CSS animation, so every frame is
exact). Playwright screenshots it 24 times per second and ffmpeg joins the frames into H.264 MP4
(the format LinkedIn's Videos API wants: MP4, 3 s to 30 min, 75 KB to 500 MB).

    from src.video import render_video
    render_video(spec, "data/output/post.mp4", mode="A")

spec = {
  "topic": "Mutual fund flows",
  "hook": "The cheap index fund is losing the money race.",
  "stat": {"value": 14200, "prefix": "₹", "suffix": " cr", "label": "new money into active funds"},
  "compare": [{"label": "51 active funds", "value": 14200}, {"label": "87 passive funds", "value": 3200}],
  "why": "Distributors earn bigger commissions on active funds.",
  "stance": "Your SIP follows the commission, not the index.",
  "source": "AMFI data via Economic Times, Nov 2026",
}
"""
import json, os, shutil, subprocess, tempfile

FPS = 24
SCENES = [            # (start, end) seconds
    ("hook", 0.0, 3.2),
    ("stat", 3.2, 8.0),
    ("why", 8.0, 11.2),
    ("stance", 11.2, 15.0),
]
DURATION = SCENES[-1][2]

MODES = {
    "A": {"bg": "#0D0D0D", "card": "#1A1A2E", "accent": "#7B61FF", "text": "#FFFFFF",
          "sub": "#A0A0B0", "muted": "#6B6B80"},
    "B": {"bg": "#F5F0E8", "card": "#FFFFFF", "accent": "#E76F51", "text": "#1A1A1A",
          "sub": "#4A4A4A", "muted": "#8A8A8A"},
}

PAGE = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{margin:0;box-sizing:border-box}
body{width:1080px;height:1350px;background:__BG__;color:__TEXT__;font-family:Inter,"DejaVu Sans",sans-serif;overflow:hidden}
.wrap{position:absolute;inset:0;padding:110px 96px}
.top{display:flex;align-items:center;gap:22px}
.av{width:84px;height:84px;border-radius:50%;background:__ACCENT__;color:__BG__;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:34px}
.name{font-weight:700;font-size:34px}
.topic{color:__ACCENT__;font-weight:700;font-size:22px;letter-spacing:.12em;text-transform:uppercase;margin-top:4px}
.scene{position:absolute;left:96px;right:96px;top:230px;bottom:150px;flex-direction:column;justify-content:center}
.hook{font-size:80px;font-weight:800;line-height:1.1}
.big{font-size:150px;font-weight:800;color:__ACCENT__;line-height:1;white-space:nowrap}
.lbl{font-size:40px;font-weight:600;margin-top:18px}
.bars{margin-top:70px}
.row{margin-bottom:34px}
.rl{font-size:30px;color:__SUB__;margin-bottom:12px;display:flex;justify-content:space-between}
.track{height:58px;background:__CARD__;border-radius:10px;overflow:hidden}
.fill{height:100%;border-radius:10px}
.why{font-size:66px;font-weight:700;line-height:1.18}
.stance{font-size:76px;font-weight:800;line-height:1.12}
.stance em{font-style:normal;color:__ACCENT__}
.foot{position:absolute;left:96px;right:96px;bottom:70px;display:flex;justify-content:space-between;font-size:22px;color:__MUTED__}
.prog{position:absolute;left:0;top:0;height:10px;background:__ACCENT__}
</style></head><body><div class="prog" id="prog"></div><div class="wrap">
<div class="top"><div class="av">__INITIALS__</div><div><div class="name">__NAME__</div><div class="topic" id="topic"></div></div></div>
<div class="scene" id="hook"><div class="hook" id="hookText"></div></div>
<div class="scene" id="stat"><div class="big" id="big"></div><div class="lbl" id="lbl"></div><div class="bars" id="bars"></div></div>
<div class="scene" id="why"><div class="why" id="whyText"></div></div>
<div class="scene" id="stance"><div class="stance" id="stanceText"></div></div>
<div class="foot"><span id="src"></span><span>__SIGN__</span></div>
</div><script>
const S = __SPEC__, SC = __SCENES__, D = __DUR__;
const ease = x => 1 - Math.pow(1 - Math.min(Math.max(x, 0), 1), 3);
const fmt = v => Math.round(v).toLocaleString('en-IN');
document.getElementById('topic').textContent = S.topic || '';
document.getElementById('src').textContent = S.source ? 'Source: ' + S.source : '';
document.getElementById('lbl').textContent = (S.stat && S.stat.label) || '';
const maxV = Math.max(...(S.compare || []).map(c => c.value), 1);
document.getElementById('bars').innerHTML = (S.compare || []).map((c, i) =>
  `<div class="row"><div class="rl"><span>${c.label}</span><span id="v${i}"></span></div>
   <div class="track"><div class="fill" id="f${i}" style="width:0;background:${i ? '__MUTED__' : '__ACCENT__'}"></div></div></div>`).join('');
function typed(el, text, p){ const n = Math.floor(text.length * ease(p)); el.textContent = text.slice(0, n); }
function fade(el, t, a, b){ const fi = ease((t - a) / 0.35), fo = 1 - ease((t - (b - 0.35)) / 0.35);
  const o = Math.min(fi, b >= D ? 1 : fo); el.style.opacity = o; el.style.transform = `translateY(${(1 - fi) * 30}px)`; }
window.draw = function(t){
  document.getElementById('prog').style.width = (100 * t / D) + '%';
  for (const [id, a, b] of SC) { const el = document.getElementById(id); el.style.display = (t >= a && t < b) || (b >= D && t >= a) ? 'flex' : 'none'; fade(el, t, a, b); }
  const [ , ha, hb] = SC[0]; typed(document.getElementById('hookText'), S.hook || '', (t - ha) / 1.4);
  const [ , sa] = SC[1]; const p = ease((t - sa - 0.2) / 1.6);
  if (S.stat) document.getElementById('big').textContent = (S.stat.prefix || '') + fmt(S.stat.value * p) + (S.stat.suffix || '');
  (S.compare || []).forEach((c, i) => { const q = ease((t - sa - 1.2 - i * 0.35) / 1.3);
    document.getElementById('f' + i).style.width = (100 * c.value / maxV * q) + '%';
    document.getElementById('v' + i).textContent = q > 0.02 ? (S.stat.prefix || '') + fmt(c.value * q) + (S.stat.suffix || '') : ''; });
  typed(document.getElementById('whyText'), S.why || '', (t - SC[2][1]) / 1.2);
  const st = document.getElementById('stanceText'); const s = S.stance || '';
  st.innerHTML = s.replace(/^(.*?)(\b\w+[.!]?)$/, '$1<em>$2</em>');
};
</script></body></html>"""


def _page(spec, mode, name):
    c = MODES.get(mode, MODES["A"])
    initials = "".join(w[0] for w in name.split()[:2]).upper()
    html = PAGE
    for k, v in {"__BG__": c["bg"], "__TEXT__": c["text"], "__ACCENT__": c["accent"],
                 "__SUB__": c["sub"], "__CARD__": c["card"], "__MUTED__": c["muted"],
                 "__INITIALS__": initials, "__NAME__": name, "__SIGN__": "— " + name,
                 "__SPEC__": json.dumps(spec, ensure_ascii=False),
                 "__SCENES__": json.dumps([[s, a, b] for s, a, b in SCENES]),
                 "__DUR__": str(DURATION)}.items():
        html = html.replace(k, v)
    return html


def render_video(spec, outpath="data/output/post.mp4", mode="A", name="Tanya Gupta", fps=FPS):
    """Render the spec to an MP4. Needs ffmpeg and Playwright's Chromium (both on GitHub's
    ubuntu-24.04 runner once 'playwright install chromium' has run, as job2 already does)."""
    from playwright.sync_api import sync_playwright
    assert shutil.which("ffmpeg"), "ffmpeg not installed"
    os.makedirs(os.path.dirname(outpath) or ".", exist_ok=True)
    tmp = tempfile.mkdtemp()
    page_path = os.path.join(tmp, "v.html")
    open(page_path, "w", encoding="utf-8").write(_page(spec, mode, name))
    frames = int(DURATION * fps)
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1080, "height": 1350})
        pg.goto("file://" + page_path)
        for i in range(frames):
            pg.evaluate(f"draw({i / fps})")
            pg.screenshot(path=os.path.join(tmp, f"f{i:05d}.png"))
        b.close()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps),
                    "-i", os.path.join(tmp, "f%05d.png"),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", "-movflags", "+faststart",
                    outpath], check=True)
    shutil.rmtree(tmp, ignore_errors=True)
    return outpath


def spec_from_deck(deck, research=None):
    """Turn a drafted post into a video spec (only when it has one real number + a comparison).
    Returns None when the post has no verified number to animate."""
    card = deck.get("card") or {}
    lines = [l.strip() for l in str(deck.get("caption") or "").split("\n")
             if l.strip() and not l.strip().startswith("#")]
    if not card.get("big_stat"):
        return None
    import re
    def num(s):
        m = re.search(r"[\d,.]+", str(s or ""))
        return float(m.group(0).replace(",", "")) if m else None
    v, cv = num(card.get("big_stat")), num((card.get("compare") or {}).get("value"))
    if v is None:
        return None
    pre = re.match(r"^\D*", str(card["big_stat"])).group(0).strip()
    suf = re.sub(r"^[\D]*[\d,.]+", "", str(card["big_stat"]))
    spec = {"topic": card.get("topic", ""), "hook": card.get("headline") or (lines[0] if lines else ""),
            "stat": {"value": v, "prefix": pre, "suffix": suf, "label": card.get("label", "")},
            "compare": [{"label": card.get("label", ""), "value": v}],
            "why": lines[2] if len(lines) > 2 else card.get("context", ""),
            "stance": lines[-1] if lines else "", "source": card.get("source", "")}
    if cv:
        spec["compare"].append({"label": (card.get("compare") or {}).get("label", ""), "value": cv})
    return spec
