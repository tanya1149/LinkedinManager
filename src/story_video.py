"""
src/story_video.py — Saturday story videos: an animated infographic that TELLS a story,
beat by beat, with a camera that zooms into the key part and draws an outline round it.

    render_story(story, "data/output/story.mp4", durations=None, audio_wav=None)

story = {
  "topic": "Mutual fund flows", "source": "AMFI via Economic Times, Nov 2026", "mode": "A",
  "beats": [
    {"visual": {"type": "text", "text": "Everyone says index funds are winning.", "highlight": "index funds"},
     "focus": {"action": "outline"}, "vo": "..."},
    {"visual": {"type": "bars", "unit": "₹ cr", "items": [{"label": "Active", "value": 14200},
                {"label": "Passive", "value": 3200}], "highlight": "Passive"},
     "focus": {"action": "both"}, "vo": "..."},
    ...]}

Visual types: text, title, stat, bars, line, compare, steps.
focus.action: "zoom" (camera moves in), "outline" (a line is drawn round it), "both", "none".
Each beat lasts durations[i] seconds (from the voice-over alignment); every animation inside a
beat is timed as a share of that beat, so a slower or faster read never feels rushed or stuck.
"""
import json, os, re, shutil, subprocess, tempfile

_FF = None


def ffmpeg_bin():
    """ffmpeg path. GitHub's ubuntu-24.04 image no longer ships ffmpeg (28 Nov), so install it
    on first use: apt (full build) first, then the pip-packaged static build as a fallback."""
    global _FF
    if _FF:
        return _FF
    _FF = shutil.which("ffmpeg")
    if not _FF:
        try:
            subprocess.run("sudo apt-get update -qq && sudo apt-get install -y -qq ffmpeg", shell=True,
                           check=True, capture_output=True, timeout=300)
            _FF = shutil.which("ffmpeg")
        except Exception as ex:
            print(f"  apt ffmpeg failed: {ex}")
    if not _FF:
        subprocess.run(["pip", "install", "-q", "imageio-ffmpeg"], check=True)
        import imageio_ffmpeg
        _FF = imageio_ffmpeg.get_ffmpeg_exe()
    return _FF


FPS = 24
W, H = 1080, 1350
MODES = {
    "A": {"bg": "#0D0D0D", "card": "#1A1A2E", "accent": "#7B61FF", "text": "#FFFFFF",
          "sub": "#A0A0B0", "muted": "#55556A"},
    "B": {"bg": "#F5F0E8", "card": "#FFFFFF", "accent": "#E76F51", "text": "#1A1A1A",
          "sub": "#4A4A4A", "muted": "#B5B0A8"},
}


def plain(vo):
    """Script line -> words as spoken (no ** or pause marks)."""
    t = re.sub(r"[⏸|]", " ", str(vo or "").replace("**", ""))
    return re.sub(r"\s+", " ", re.sub(r"\s+([.,!?;:])", r"\1", t)).strip()


def estimate_durations(story, wps=2.5):
    """Before a voice exists: about 2.5 words a second, plus room for the animation."""
    out = []
    for b in story["beats"]:
        words = len(plain(b.get("vo", "")).split())
        out.append(max(3.2, words / wps + 1.4))
    return out


PAGE = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{margin:0;box-sizing:border-box}
body{width:1080px;height:1350px;background:__BG__;color:__TEXT__;font-family:Inter,"DejaVu Sans",sans-serif;overflow:hidden}
#prog{position:absolute;left:0;top:0;height:10px;background:__ACCENT__;z-index:5}
.head{position:absolute;left:90px;top:70px;display:flex;align-items:center;gap:20px;z-index:4}
.av{width:76px;height:76px;border-radius:50%;background:__ACCENT__;color:__BG__;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:30px}
.name{font-weight:700;font-size:30px}.topic{color:__ACCENT__;font-weight:700;font-size:20px;letter-spacing:.12em;text-transform:uppercase;margin-top:4px}
#view{position:absolute;left:0;top:190px;width:1080px;height:860px;overflow:hidden}
.scene{position:absolute;left:0;top:0;width:1080px;height:860px;transform-origin:0 0;display:none}
.inner{position:absolute;left:90px;right:90px;top:0;bottom:0;display:flex;flex-direction:column;justify-content:center}
.big{font-size:84px;font-weight:800;line-height:1.08}
.mid{font-size:64px;font-weight:800;line-height:1.12}
.kick{color:__ACCENT__;font-size:26px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;margin-bottom:22px}
.hl{color:__ACCENT__;background-image:linear-gradient(__ACCENT__55,__ACCENT__55);background-repeat:no-repeat;background-position:0 88%;background-size:0% 30%}
.num{font-size:170px;font-weight:800;color:__ACCENT__;line-height:1;white-space:nowrap}
.lbl{font-size:40px;font-weight:600;margin-top:18px}.note{font-size:30px;color:__SUB__;margin-top:22px;line-height:1.3}
.row{margin:18px 0}.rl{font-size:30px;color:__SUB__;margin-bottom:10px;display:flex;justify-content:space-between}
.track{height:64px;background:__CARD__;border-radius:12px;overflow:hidden}.fill{height:100%;border-radius:12px;width:0}
.cmp{display:flex;gap:40px;align-items:stretch}.side{flex:1;background:__CARD__;border-radius:24px;padding:40px 34px}
.side .v{font-size:84px;font-weight:800;line-height:1;white-space:nowrap}.side .l{font-size:30px;color:__SUB__;margin-top:16px;line-height:1.25}
.verdict{font-size:44px;font-weight:700;margin-top:40px;line-height:1.2}
.steps{display:flex;flex-direction:column;gap:26px}.step{background:__CARD__;border-radius:20px;padding:28px 34px;font-size:40px;font-weight:700;display:flex;gap:26px;align-items:center}
.step b{color:__ACCENT__;font-size:44px}
svg text{font-family:Inter,"DejaVu Sans",sans-serif}
#ring{position:absolute;left:0;top:0;width:1080px;height:860px;pointer-events:none;overflow:visible}
#sub{position:absolute;left:70px;right:70px;top:1080px;height:150px;display:flex;align-items:center;justify-content:center;text-align:center;font-size:36px;line-height:1.3;font-weight:600;color:__TEXT__}
#sub span.dim{opacity:.35}
.foot{position:absolute;left:90px;right:90px;bottom:50px;display:flex;justify-content:space-between;font-size:21px;color:__SUB__}
</style></head><body><div id="prog"></div>
<div class="head"><div class="av">__INITIALS__</div><div><div class="name">__NAME__</div><div class="topic" id="topic"></div></div></div>
<div id="view"></div>
<div id="sub"></div>
<div class="foot"><span id="src"></span><span>__SIGN__</span></div>
<script>
const ST = __STORY__, DUR = __DURS__, LEAD = __LEAD__, ACC = '__ACCENT__', MUT = '__MUTED__', TXT = '__TEXT__', SUB = '__SUB__';
const total = LEAD + DUR.reduce((a, b) => a + b, 0) + __TAIL__;
const starts = []; { let t = LEAD; for (const d of DUR) { starts.push(t); t += d; } }
const ease = x => { x = Math.min(Math.max(x, 0), 1); return 1 - Math.pow(1 - x, 3); };
const inout = x => { x = Math.min(Math.max(x, 0), 1); return x < .5 ? 4*x*x*x : 1 - Math.pow(-2*x + 2, 3)/2; };
const span = (p, a, b) => (p - a) / (b - a);
const fmt = (v, d) => (d ? v.toFixed(d) : Math.round(v).toLocaleString('en-IN'));
const esc = s => String(s ?? '').replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const plain = s => String(s || '').replace(/\*\*/g, '').replace(/⏸|\|/g, ' ').replace(/\s+([.,!?;:])/g, '$1').replace(/\s+/g, ' ').trim();
document.getElementById('topic').textContent = ST.topic || '';
document.getElementById('src').textContent = ST.source ? 'Source: ' + ST.source : '';
const view = document.getElementById('view');
const ring = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); ring.id = 'ring';
ring.innerHTML = `<rect id="rr" rx="22" fill="none" stroke="${ACC}" stroke-width="7"/>`; view.appendChild(ring);
const rr = document.getElementById('rr');

function hl(text, phrase){ const t = esc(text); if (!phrase) return t; const i = t.toLowerCase().indexOf(String(phrase).toLowerCase());
  return i < 0 ? t : t.slice(0, i) + `<span class="hl" data-focus>${t.slice(i, i + phrase.length)}</span>` + t.slice(i + phrase.length); }
function decimals(v){ const s = String(v); return s.includes('.') ? Math.min(2, s.split('.')[1].length) : 0; }

function build(b, i){
  const v = b.visual || {}, el = document.createElement('div'); el.className = 'scene'; el.id = 's' + i;
  let h = '';
  if (v.type === 'title' || v.type === 'text') {
    h = (v.kicker ? `<div class="kick">${esc(v.kicker)}</div>` : '') + `<div class="${v.type === 'title' ? 'big' : 'mid'}" data-type="words">${hl(v.text, v.highlight)}</div>`;
  } else if (v.type === 'stat') {
    h = (v.kicker ? `<div class="kick">${esc(v.kicker)}</div>` : '') + `<div class="num" data-focus data-count="${v.value}" data-pre="${esc(v.prefix||'')}" data-suf="${esc(v.suffix||'')}"></div><div class="lbl">${esc(v.label||'')}</div>` + (v.note ? `<div class="note">${esc(v.note)}</div>` : '');
  } else if (v.type === 'bars') {
    const mx = Math.max(...v.items.map(x => x.value), 1);
    h = (v.title ? `<div class="kick">${esc(v.title)}</div>` : '') + v.items.map((x, k) => {
      const on = v.highlight && String(x.label).toLowerCase() === String(v.highlight).toLowerCase();
      return `<div class="row" ${on ? 'data-focus' : ''}><div class="rl"><span>${esc(x.label)}</span><span data-count="${x.value}" data-pre="${esc(v.prefix||'')}" data-suf="${esc(v.suffix||'')}" data-k="${k}"></span></div>
      <div class="track"><div class="fill" data-w="${100 * x.value / mx}" data-k="${k}" style="background:${on || !v.highlight ? ACC : MUT}"></div></div></div>`; }).join('');
  } else if (v.type === 'line') {
    const P = v.points, ys = P.map(p => p.y), lo = Math.min(0, ...ys), hi = Math.max(...ys) * 1.12, w = 880, hh = 470;
    const X = k => 40 + k * (w - 80) / Math.max(1, P.length - 1), Y = y => 40 + (hh - 90) * (1 - (y - lo) / (hi - lo || 1));
    const d = P.map((p, k) => `${k ? 'L' : 'M'}${X(k)},${Y(p.y)}`).join(' ');
    const hk = P.findIndex(p => String(p.x) === String(v.highlight));
    h = (v.title ? `<div class="kick">${esc(v.title)}</div>` : '') + `<svg width="${w}" height="${hh}" viewBox="0 0 ${w} ${hh}">
      <line x1="40" x2="${w-40}" y1="${Y(lo)}" y2="${Y(lo)}" stroke="${MUT}" stroke-width="2"/>
      <path d="${d}" fill="none" stroke="${ACC}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round" data-draw/>
      ${P.map((p, k) => `<g data-dot="${k}" opacity="0" ${k === hk ? 'data-focus' : ''}><circle cx="${X(k)}" cy="${Y(p.y)}" r="${k === hk ? 14 : 9}" fill="${k === hk ? ACC : TXT}"/>
        <text x="${X(k)}" y="${Y(p.y) - 26}" text-anchor="middle" font-size="28" font-weight="700" fill="${TXT}">${esc((v.prefix||'') + fmt(p.y, decimals(p.y)) + (v.suffix||''))}</text>
        <text x="${X(k)}" y="${hh - 14}" text-anchor="middle" font-size="26" fill="${SUB}">${esc(p.x)}</text></g>`).join('')}</svg>`;
  } else if (v.type === 'compare') {
    const side = (s, key) => `<div class="side" ${v.highlight === key ? 'data-focus' : ''}><div class="v" style="color:${v.highlight === key ? ACC : TXT}" data-count="${s.value}" data-pre="${esc(s.prefix||'')}" data-suf="${esc(s.suffix||'')}"></div><div class="l">${esc(s.label)}</div></div>`;
    h = (v.title ? `<div class="kick">${esc(v.title)}</div>` : '') + `<div class="cmp">${side(v.left, 'left')}${side(v.right, 'right')}</div>` + (v.verdict ? `<div class="verdict">${esc(v.verdict)}</div>` : '');
  } else if (v.type === 'steps') {
    h = (v.title ? `<div class="kick">${esc(v.title)}</div>` : '') + `<div class="steps">${v.items.map((s, k) => `<div class="step" data-step="${k}" ${k === v.highlight ? 'data-focus' : ''}><b>${k + 1}</b><span>${esc(s)}</span></div>`).join('')}</div>`;
  }
  el.innerHTML = `<div class="inner">${h}</div>`; view.insertBefore(el, ring); return el;
}
const scenes = ST.beats.map(build);
const focusRect = scenes.map(sc => { sc.style.display = 'block';
  sc.querySelectorAll('[data-count]').forEach(e => { const v = +e.dataset.count; e.textContent = (e.dataset.pre || '') + fmt(v, decimals(v)) + (e.dataset.suf || ''); });
  const f = sc.querySelector('[data-focus]'); let r = null;
  if (f) { const a = f.getBoundingClientRect(), v0 = view.getBoundingClientRect(); r = {x: a.left - v0.left, y: a.top - v0.top, w: a.width, h: a.height}; }
  sc.style.display = 'none'; return r; });
const paths = scenes.map(sc => { const p = sc.querySelector('[data-draw]'); return p ? [p, p.getTotalLength()] : null; });

function setCounts(sc, p){ sc.querySelectorAll('[data-count]').forEach(e => { const v = +e.dataset.count, k = +(e.dataset.k || 0);
  const q = ease(span(p, 0.08 + k * 0.08, 0.45 + k * 0.08)); e.textContent = q > 0.01 ? (e.dataset.pre || '') + fmt(v * q, decimals(v)) + (e.dataset.suf || '') : ''; }); }

window.draw = function(t){
  document.getElementById('prog').style.width = (100 * t / total) + '%';
  let i = starts.findIndex((s, k) => t >= s && t < s + DUR[k]); if (i < 0) i = t < LEAD ? 0 : DUR.length - 1;
  const p = Math.min(1, Math.max(0, (t - starts[i]) / DUR[i])), lead = t < LEAD ? span(t, 0, LEAD) : 1;
  scenes.forEach((sc, k) => sc.style.display = k === i ? 'block' : 'none');
  const sc = scenes[i], b = ST.beats[i], act = ((b.focus || {}).action) || 'both', fr = focusRect[i];
  // enter / exit
  const vin = Math.min(lead, ease(span(p, 0, 0.12))), vout = i === DUR.length - 1 ? 1 : 1 - ease(span(p, 0.94, 1));
  sc.style.opacity = Math.min(vin, vout);
  // builds
  sc.querySelectorAll('[data-type=words]').forEach(e => { e.style.clipPath = `inset(0 ${100 - 100 * ease(span(p, 0.02, 0.3))}% 0 0)`; });
  setCounts(sc, p);
  sc.querySelectorAll('.fill').forEach(e => { const k = +e.dataset.k; e.style.width = (+e.dataset.w * ease(span(p, 0.1 + k * 0.08, 0.45 + k * 0.08))) + '%'; });
  sc.querySelectorAll('[data-step]').forEach(e => { const k = +e.dataset.step; const q = ease(span(p, 0.05 + k * 0.1, 0.25 + k * 0.1)); e.style.opacity = q; e.style.transform = `translateX(${(1 - q) * 60}px)`; });
  if (paths[i]) { const [pa, L] = paths[i]; pa.style.strokeDasharray = L; pa.style.strokeDashoffset = L * (1 - ease(span(p, 0.08, 0.5))); }
  sc.querySelectorAll('[data-dot]').forEach(e => { const k = +e.dataset.dot, n = sc.querySelectorAll('[data-dot]').length; e.setAttribute('opacity', ease(span(p, 0.08 + 0.42 * k / Math.max(1, n - 1), 0.14 + 0.42 * k / Math.max(1, n - 1)))); });
  // camera: zoom towards the focus, then back out before the cut
  let z = 1, tx = 0, ty = 0;
  if (fr && (act === 'zoom' || act === 'both')) {
    const zin = inout(span(p, 0.5, 0.68)), zout = i === DUR.length - 1 ? 0 : inout(span(p, 0.88, 0.97));
    const amt = zin * (1 - zout), Z = Math.min(1.5, Math.max(1.15, 700 / Math.max(fr.w, 1)));
    z = 1 + (Z - 1) * amt; const cx = fr.x + fr.w / 2, cy = fr.y + fr.h / 2;
    tx = (540 - cx * z) * amt; ty = (430 - cy * z) * amt;
    tx = Math.min(0, Math.max(1080 - 1080 * z, tx)); ty = Math.min(0, Math.max(860 - 860 * z, ty));
  }
  sc.style.transform = `translate(${tx}px,${ty}px) scale(${z})`;
  // outline drawn round the focus (in view coordinates, following the camera)
  const inl = sc.querySelector('.hl[data-focus]');
  if (inl) { inl.style.backgroundSize = `${100 * ease(span(p, 0.45, 0.7))}% 30%`; }
  if (fr && !inl && (act === 'outline' || act === 'both')) {
    const q = ease(span(p, 0.6, 0.78)) * (i === DUR.length - 1 ? 1 : 1 - ease(span(p, 0.88, 0.95)));
    const pad = 16, x = fr.x * z + tx - pad, y = fr.y * z + ty - pad, w = fr.w * z + 2 * pad, hh = fr.h * z + 2 * pad, L = 2 * (w + hh);
    rr.setAttribute('x', x); rr.setAttribute('y', y); rr.setAttribute('width', w); rr.setAttribute('height', hh);
    rr.style.strokeDasharray = L; rr.style.strokeDashoffset = L * (1 - q); rr.style.opacity = q > 0 ? 1 : 0;
  } else { rr.style.opacity = 0; }
  // subtitles: the spoken line, words lighting up as they are said
  const words = plain(b.vo).split(' '), lit = Math.ceil(words.length * Math.min(1, span(p, 0.03, 0.9)));
  document.getElementById('sub').innerHTML = t < LEAD ? '' : '<div>' + words.map((w, k) => `<span class="${k < lit ? '' : 'dim'}">${esc(w)}</span>`).join(' ') + '</div>';
};
</script></body></html>"""


def _page(story, durations, lead, tail, mode, name):
    c = MODES.get(mode, MODES["A"])
    html = PAGE
    for k, v in {"__BG__": c["bg"], "__TEXT__": c["text"], "__ACCENT__": c["accent"], "__SUB__": c["sub"],
                 "__CARD__": c["card"], "__MUTED__": c["muted"],
                 "__INITIALS__": "".join(w[0] for w in name.split()[:2]).upper(), "__NAME__": name,
                 "__SIGN__": "— " + name, "__STORY__": json.dumps(story, ensure_ascii=False),
                 "__DURS__": json.dumps([round(d, 3) for d in durations]),
                 "__LEAD__": str(lead), "__TAIL__": str(tail)}.items():
        html = html.replace(k, v)
    return html


def render_story(story, outpath, durations=None, audio_wav=None, mode=None, name="Tanya Gupta",
                 lead=0.6, tail=1.2, fps=FPS, music=True):
    """Silent preview when audio_wav is None; final video with the voice (+ a soft music bed,
    ducked under the voice) when it is given."""
    from playwright.sync_api import sync_playwright
    mode = mode or story.get("mode") or "A"
    durations = durations or estimate_durations(story)
    total = lead + sum(durations) + tail
    os.makedirs(os.path.dirname(outpath) or ".", exist_ok=True)
    tmp = tempfile.mkdtemp()
    page = os.path.join(tmp, "s.html")
    open(page, "w", encoding="utf-8").write(_page(story, durations, lead, tail, mode, name))
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": W, "height": H})
        pg.goto("file://" + page)
        pg.wait_for_timeout(300)
        for i in range(int(total * fps)):
            pg.evaluate(f"draw({i / fps})")
            pg.screenshot(path=os.path.join(tmp, f"f{i:05d}.png"))
        b.close()
    silent = os.path.join(tmp, "silent.mp4")
    subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-framerate", str(fps), "-i",
                    os.path.join(tmp, "f%05d.png"), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-crf", "20", "-movflags", "+faststart", silent], check=True)
    if audio_wav:
        mix = os.path.join(tmp, "mix.wav")
        _mix_voice(audio_wav, total, mix, music=music, delay=lead)
        subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-i", silent, "-i", mix, "-c:v", "copy",
                        "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", outpath], check=True)
    else:
        shutil.copy(silent, outpath)
    shutil.rmtree(tmp, ignore_errors=True)
    return outpath


def _mix_voice(voice_wav, total, out_wav, music=True, delay=0.6, sr=44100):
    """Voice placed `delay` s in, a quiet self-composed music bed that dips under the voice."""
    import numpy as np, wave
    raw = subprocess.run([ffmpeg_bin(), "-loglevel", "error", "-i", voice_wav, "-ac", "1", "-ar", str(sr),
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    v = np.frombuffer(raw, dtype=np.int16).astype(float) / 32768
    n = int(total * sr)
    out = np.zeros(n)
    i = int(delay * sr)
    out[i:i + len(v)] += v[:max(0, n - i)]
    if music:
        from src.video import _music        # the same ambient bed as the earlier video experiment
        m = _music(total, sr)
        env = np.abs(out)
        k = sr // 5
        env = np.convolve(env, np.ones(k) / k, mode="same")
        duck = np.clip(env / (env.max() or 1) * 4, 0, 1)
        out += m[:n] * (0.12 - 0.08 * duck)
    out = out / max(1.0, np.abs(out).max() / 0.95)
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((out * 32767).astype(np.int16).tobytes())
