"""
src/story_video.py — Saturday story videos: an animated infographic that TELLS a story.

Built on how good data videos work (The Economist / data-journalism practice, Superside's
motion rules, perceptual research on animated charts):
  - motion has a hierarchy: one thing moves at a time, everything else stays still
  - focus by contrast: the key element turns accent, the rest dims (no boxes round things)
  - charts build in the order they are spoken: bars grow one by one, lines draw left to right
  - one short annotation points at the key value (auto: '4.4x more', '24 of every 100')
  - text comes in word by word from the left at reading pace (5-10 words a second)
  - the focus lands when Tanya SAYS the key word (timed from her recording)
  - burned-in subtitles follow her actual words, because most people watch muted

    render_story(story, out_path, timing=None, audio_wav=None)

timing = {"durs": [...seconds per beat], "focus": [...fraction of the beat when the focus lands],
          "words": [[t0, t1, ...] per beat: when each script word is said, seconds from beat start]}
Without timing (the silent preview) everything is estimated from the script.
Visual types: text, title, stat (percentages become a 10x10 dot grid), bars, line, compare, steps.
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
          "sub": "#A0A0B0", "muted": "#3A3A4E", "grey": "#8A8AA0"},
    "B": {"bg": "#F5F0E8", "card": "#FFFFFF", "accent": "#E76F51", "text": "#1A1A1A",
          "sub": "#4A4A4A", "muted": "#D8D2C8", "grey": "#9A948A"},
}


def plain(vo):
    """Script line -> words as spoken (no ** or pause marks)."""
    t = re.sub(r"[⏸|]", " ", str(vo or "").replace("**", ""))
    return re.sub(r"\s+", " ", re.sub(r"\s+([.,!?;:])", r"\1", t)).strip()


def estimate_timing(story, wps=2.5):
    """Before a voice exists: about 2.5 spoken words a second, plus room for the visual."""
    durs, words = [], []
    for b in story["beats"]:
        n = len(plain(b.get("vo", "")).split())
        d = max(3.2, n / wps + 1.4)
        durs.append(d)
        words.append([0.2 + k / wps for k in range(n)])
    return {"durs": durs, "focus": [0.5] * len(durs), "words": words}


def estimate_durations(story, wps=2.5):          # kept for older callers
    return estimate_timing(story, wps)["durs"]


PAGE = r"""<!DOCTYPE html><html><head><meta charset="utf-8"><style>
*{margin:0;box-sizing:border-box}
body{width:1080px;height:1350px;background:__BG__;color:__TEXT__;font-family:Inter,"DejaVu Sans",sans-serif;overflow:hidden}
#prog{position:absolute;left:0;top:0;height:8px;background:__ACCENT__;z-index:5}
.head{position:absolute;left:90px;top:66px;display:flex;align-items:center;gap:20px;z-index:4}
.av{width:72px;height:72px;border-radius:50%;background:__ACCENT__;color:__BG__;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:28px}
.name{font-weight:700;font-size:28px}.topic{color:__ACCENT__;font-weight:700;font-size:19px;letter-spacing:.12em;text-transform:uppercase;margin-top:4px}
#view{position:absolute;left:0;top:180px;width:1080px;height:880px;overflow:hidden}
.scene{position:absolute;inset:0;transform-origin:50% 50%;display:none}
.inner{position:absolute;left:110px;right:110px;top:0;bottom:0;display:flex;flex-direction:column;justify-content:center}
.w{display:inline-block;white-space:pre;opacity:0}
.big{font-size:80px;font-weight:800;line-height:1.1}.mid{font-size:62px;font-weight:800;line-height:1.14}
.kick{color:__GREY__;font-size:30px;font-weight:600;margin-bottom:26px;line-height:1.3}
.num{font-size:180px;font-weight:800;line-height:1;white-space:nowrap}
.lbl{font-size:38px;font-weight:600;margin-top:18px;line-height:1.25}
.waffle{display:grid;grid-template-columns:repeat(10,44px);gap:10px;margin-top:40px}
.dot{width:44px;height:44px;border-radius:50%;background:__MUTED__}
.row{margin:16px 0}.rl{font-size:30px;margin-bottom:10px;display:flex;justify-content:space-between}
.track{height:62px;border-radius:12px;overflow:visible;position:relative}.fill{height:100%;border-radius:12px;width:0;background:__GREY__}
.cmp{display:flex;gap:36px}.side{flex:1;background:__CARD__;border-radius:24px;padding:40px 32px;opacity:0}
.side .v{font-size:62px;font-weight:800;line-height:1;white-space:nowrap}.side .l{font-size:30px;color:__SUB__;margin-top:16px;line-height:1.25}
.verdict{font-size:44px;font-weight:700;margin-top:40px;line-height:1.2}
.steps{display:flex;flex-direction:column;gap:24px}.step{background:__CARD__;border-radius:20px;padding:26px 32px;font-size:38px;font-weight:700;display:flex;gap:24px;align-items:center;opacity:0;border:4px solid transparent}
.step b{color:__GREY__;font-size:42px}
svg text{font-family:Inter,"DejaVu Sans",sans-serif}
#ann{position:absolute;left:0;top:0;width:1080px;height:880px;pointer-events:none;overflow:visible;z-index:3}
#sub{position:absolute;left:70px;right:70px;top:1090px;height:140px;display:flex;align-items:center;justify-content:center;text-align:center;font-size:35px;line-height:1.3;font-weight:600}
#sub .d{opacity:.3}
.foot{position:absolute;left:90px;right:90px;bottom:48px;display:flex;justify-content:space-between;font-size:21px;color:__SUB__}
</style></head><body><div id="prog"></div>
<div class="head"><div class="av">__INITIALS__</div><div><div class="name">__NAME__</div><div class="topic" id="topic"></div></div></div>
<div id="view"></div><div id="sub"></div>
<div class="foot"><span id="src"></span><span>__SIGN__</span></div>
<script>
const ST = __STORY__, TM = __TIMING__, LEAD = __LEAD__, ACC = '__ACCENT__', GREY = '__GREY__', TXT = '__TEXT__', SUB = '__SUB__', MUT = '__MUTED__';
const DUR = TM.durs, FOC = TM.focus, WT = TM.words;
const total = LEAD + DUR.reduce((a, b) => a + b, 0) + __TAIL__;
const starts = []; { let t = LEAD; for (const d of DUR) { starts.push(t); t += d; } }
const cl = x => Math.min(Math.max(x, 0), 1), ease = x => 1 - Math.pow(1 - cl(x), 3);
const span = (x, a, b) => (x - a) / (b - a);
const dec = v => { const s = String(v); return s.includes('.') ? Math.min(2, s.split('.')[1].length) : 0; };
const fmt = (v, d) => (d ? Number(v).toFixed(d) : Math.round(v).toLocaleString('en-IN'));
const esc = s => String(s ?? '').replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const plain = s => String(s || '').replace(/\*\*/g, '').replace(/⏸|\|/g, ' ').replace(/\s+([.,!?;:])/g, '$1').replace(/\s+/g, ' ').trim();
document.getElementById('topic').textContent = ST.topic || '';
document.getElementById('src').textContent = ST.source ? 'Source: ' + ST.source : '';
const view = document.getElementById('view');
const ann = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); ann.id = 'ann';
ann.innerHTML = `<line id="al" stroke="${ACC}" stroke-width="4"/><circle id="ad" r="7" fill="${ACC}"/><text id="at" font-size="34" font-weight="800" fill="${ACC}"></text>`;
view.appendChild(ann);

// words that come in from the left, one by one; the focus phrase is tagged so it can turn accent
function words(text, focus, cls){
  const t = String(text || ''), f = String(focus || '').toLowerCase(), i = f ? t.toLowerCase().indexOf(f) : -1;
  return `<div class="${cls}">` + t.split(' ').map((w, k, arr) => {
    const pos = arr.slice(0, k).join(' ').length + (k ? 1 : 0), on = i >= 0 && pos >= i && pos < i + f.length;
    return `<span class="w${on ? ' f' : ''}">${esc(w)}${k < arr.length - 1 ? ' ' : ''}</span>`; }).join('') + '</div>';
}
function build(b, i){
  const v = b.visual || {}, el = document.createElement('div'); el.className = 'scene'; el.id = 's' + i;
  let h = '';
  const kick = v.kicker || v.title ? words(v.kicker || v.title, '', 'kick') : '';
  if (v.type === 'title' || v.type === 'text') {
    h = kick + words(v.text, v.highlight, v.type === 'title' ? 'big' : 'mid');
  } else if (v.type === 'stat') {
    const pct = String(v.suffix || '').trim() === '%' && v.value > 0 && v.value <= 100;
    h = kick + `<div class="num" data-count="${v.value}" data-pre="${esc(v.prefix||'')}" data-suf="${esc(v.suffix||'')}" data-focus></div>` + words(v.label, '', 'lbl')
      + (pct ? `<div class="waffle" data-waffle="${Math.round(v.value)}">${'<div class="dot"></div>'.repeat(100)}</div>` : '');
  } else if (v.type === 'bars') {
    const mx = Math.max(...v.items.map(x => x.value), 1);
    h = kick + v.items.map((x, k) => {
      const on = v.highlight && String(x.label).toLowerCase() === String(v.highlight).toLowerCase();
      return `<div class="row" data-bar="${k}" ${on ? 'data-focus' : ''}><div class="rl"><span>${esc(x.label)}</span><span class="bv" data-count="${x.value}" data-pre="${esc(v.prefix||'')}" data-suf="${esc(v.suffix||'')}" data-k="${k}"></span></div>
      <div class="track"><div class="fill" data-w="${100 * x.value / mx}" data-k="${k}"></div></div></div>`; }).join('');
  } else if (v.type === 'line') {
    const P = v.points, ys = P.map(p => p.y), lo = Math.min(0, ...ys), hi = Math.max(...ys) * 1.15, w = 900, hh = 500;
    const X = k => 40 + k * (w - 80) / Math.max(1, P.length - 1), Y = y => 40 + (hh - 100) * (1 - (y - lo) / (hi - lo || 1));
    const hk = Math.max(0, P.findIndex(p => String(p.x) === String(v.highlight)));
    h = kick + `<svg width="${w}" height="${hh}" viewBox="0 0 ${w} ${hh}"><line x1="40" x2="${w-40}" y1="${Y(lo)}" y2="${Y(lo)}" stroke="${MUT}" stroke-width="2"/>
      <path d="${P.map((p, k) => `${k ? 'L' : 'M'}${X(k)},${Y(p.y)}`).join(' ')}" fill="none" stroke="${GREY}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round" data-draw/>
      ${P.map((p, k) => `<g data-dot="${k}" opacity="0" ${k === hk ? 'data-focus' : ''}><circle cx="${X(k)}" cy="${Y(p.y)}" r="10" fill="${TXT}"/>
        <text x="${X(k)}" y="${Y(p.y) - 26}" text-anchor="middle" font-size="27" font-weight="700" fill="${TXT}">${esc((v.prefix||'') + fmt(p.y, dec(p.y)) + (v.suffix||''))}</text>
        <text x="${X(k)}" y="${hh - 18}" text-anchor="middle" font-size="25" fill="${SUB}">${esc(p.x)}</text></g>`).join('')}</svg>`;
  } else if (v.type === 'compare') {
    const side = (s, key) => `<div class="side" data-side="${key}" ${v.highlight === key ? 'data-focus' : ''}><div class="v" data-count="${s.value}" data-pre="${esc(s.prefix||'')}" data-suf="${esc(s.suffix||'')}"></div><div class="l">${esc(s.label)}</div></div>`;
    h = kick + `<div class="cmp">${side(v.left, 'left')}${side(v.right, 'right')}</div>` + (v.verdict ? words(v.verdict, '', 'verdict') : '');
  } else if (v.type === 'steps') {
    h = kick + `<div class="steps">${v.items.map((s, k) => `<div class="step" data-step="${k}" ${k === v.highlight ? 'data-focus' : ''}><b>${k + 1}</b><span>${esc(s)}</span></div>`).join('')}</div>`;
  }
  el.innerHTML = `<div class="inner">${h}</div>`; view.insertBefore(el, ann); return el;
}
const scenes = ST.beats.map(build);
// measure every scene in its final state once (numbers filled in), for the camera and the annotation
const geo = scenes.map(sc => { sc.style.display = 'block';
  sc.querySelectorAll('[data-count]').forEach(e => { const v = +e.dataset.count; e.textContent = (e.dataset.pre || '') + fmt(v, dec(v)) + (e.dataset.suf || ''); });
  sc.querySelectorAll('.fill').forEach(e => e.style.width = e.dataset.w + '%');
  const vr = view.getBoundingClientRect(), r = e => { if (!e) return null; const a = e.getBoundingClientRect(); return {x: a.left - vr.left, y: a.top - vr.top, w: a.width, h: a.height}; };
  const f = sc.querySelector('[data-focus] .fill') || sc.querySelector('[data-focus] circle') || sc.querySelector('[data-focus]') || sc.querySelector('.w.f');
  const out = {f: r(f)};
  sc.querySelectorAll('.fill').forEach(e => e.style.width = '0');
  sc.style.display = 'none'; return out; });
const paths = scenes.map(sc => { const p = sc.querySelector('[data-draw]'); return p ? [p, p.getTotalLength()] : null; });

// what the annotation says: given by the story, else worked out from the data
function callout(b){
  const v = b.visual || {}; if (v.callout) return v.callout; if ((b.focus || {}).action === 'none') return '';
  const f = n => fmt(n, dec(n));
  if (v.type === 'compare' && v.left.value && v.right.value) { const a = v.highlight === 'right' ? v.right : v.left, o = v.highlight === 'right' ? v.left : v.right;
    const r = a.value / o.value; return r >= 1.2 ? `${r.toFixed(1)}x more` : r <= 0.83 ? `${(o.value / a.value).toFixed(1)}x less` : ''; }
  if (v.type === 'bars') { const it = v.items.find(x => String(x.label).toLowerCase() === String(v.highlight || '').toLowerCase()), mx = Math.max(...v.items.map(x => x.value));
    if (it && it.value < mx) return `${(mx / it.value).toFixed(1)}x smaller`; if (it) { const sec = [...v.items].sort((a, b) => b.value - a.value)[1]; return sec ? `${(it.value / sec.value).toFixed(1)}x the next` : ''; } }
  if (v.type === 'stat') return '';        // the number (and its dot grid) already says it
  return '';
}
const CALL = ST.beats.map(callout);

window.draw = function(t){
  document.getElementById('prog').style.width = (100 * t / total) + '%';
  let i = starts.findIndex((s, k) => t >= s && t < s + DUR[k]); if (i < 0) i = t < LEAD ? 0 : DUR.length - 1;
  const lt = Math.max(0, t - starts[i]), p = cl(lt / DUR[i]), fp = FOC[i] || 0.5, fl = DUR[i] * fp;   // fl: seconds until the focus lands
  scenes.forEach((sc, k) => sc.style.display = k === i ? 'block' : 'none');
  const sc = scenes[i], b = ST.beats[i], g = geo[i], last = i === DUR.length - 1;
  // exit: a short slide to the left and fade, so the next scene's words entering from the left feel continuous
  const out = last ? 0 : ease(span(lt, DUR[i] - 0.3, DUR[i]));
  sc.style.opacity = 1 - out;
  // camera: a slow push-in on the whole scene; a little more towards the focus once it lands
  const act = (b.focus || {}).action || 'both', zoomy = g.f && (act === 'zoom' || act === 'both');
  const zf = zoomy ? ease(span(lt, fl, fl + 0.6)) : 0;
  const z = 1 + 0.02 * p + 0.06 * zf;   // gentle: the dimming does the pointing, the camera only leans in
  let ox = 0, oy = 0; if (zoomy) { ox = (540 - (g.f.x + g.f.w / 2)) * 0.06 * zf; oy = (440 - (g.f.y + g.f.h / 2)) * 0.06 * zf; }
  ox = Math.max(-(z - 1) * 540, Math.min((z - 1) * 540, ox)); oy = Math.max(-(z - 1) * 440, Math.min((z - 1) * 440, oy));   // never show an edge
  sc.style.transform = `translate(${ox - 40 * out}px,${oy}px) scale(${z})`;
  // words in from the left, ~8 words a second, kicker first
  let k = 0; sc.querySelectorAll('.w').forEach(e => { const q = ease(span(lt, 0.05 + k * 0.12, 0.4 + k * 0.12)); k++;
    e.style.opacity = q; e.style.transform = `translateX(${-36 * (1 - q)}px)`;
    if (e.classList.contains('f')) e.style.color = ease(span(lt, fl, fl + 0.35)) > 0.5 ? ACC : TXT; });
  // counters
  sc.querySelectorAll('[data-count]').forEach(e => { const v = +e.dataset.count, kk = +(e.dataset.k || 0);
    const q = ease(span(lt, 0.15 + kk * 0.45, 1.1 + kk * 0.45)); e.textContent = q > 0.01 ? (e.dataset.pre || '') + fmt(v * q, dec(v)) + (e.dataset.suf || '') : ''; });
  // the focus: accent on the key element, everything else dims
  const fo = ease(span(lt, fl, fl + 0.4));
  sc.querySelectorAll('.num').forEach(e => e.style.color = fo > 0.5 || !zoomy ? ACC : TXT);
  sc.querySelectorAll('[data-waffle]').forEach(e => { const n = +e.dataset.waffle; [...e.children].forEach((d, j) => {
    const on = j < n && ease(span(lt, 0.6 + j * 0.02, 0.8 + j * 0.02)) > 0.5; d.style.background = on ? ACC : MUT; }); });
  sc.querySelectorAll('[data-bar]').forEach(e => { const kk = +e.dataset.bar, isF = e.hasAttribute('data-focus'), q = ease(span(lt, 0.2 + kk * 0.45, 0.9 + kk * 0.45));
    e.querySelector('.fill').style.width = (+e.querySelector('.fill').dataset.w * q) + '%';
    e.querySelector('.fill').style.background = isF && fo > 0.5 ? ACC : GREY; e.style.opacity = !isF && sc.querySelector('[data-bar][data-focus]') ? 1 - 0.6 * fo : 1; });
  if (paths[i]) { const [pa, L] = paths[i]; pa.style.strokeDasharray = L; pa.style.strokeDashoffset = L * (1 - ease(span(lt, 0.2, Math.max(1.2, fl - 0.1)))); pa.style.stroke = fo > 0.5 ? MUT : GREY; }
  const nd = sc.querySelectorAll('[data-dot]').length;
  sc.querySelectorAll('[data-dot]').forEach(e => { const kk = +e.dataset.dot, isF = e.hasAttribute('data-focus');
    const q = ease(span(lt, 0.2 + (Math.max(1.0, fl - 0.3)) * kk / Math.max(1, nd - 1), 0.35 + (Math.max(1.0, fl - 0.3)) * kk / Math.max(1, nd - 1)));
    e.setAttribute('opacity', isF ? q : q * (1 - 0.65 * fo)); if (isF) e.querySelector('circle').setAttribute('fill', fo > 0.5 ? ACC : TXT); });
  sc.querySelectorAll('[data-side]').forEach((e, kk) => { const q = ease(span(lt, 0.1 + kk * 0.35, 0.5 + kk * 0.35)), isF = e.hasAttribute('data-focus');
    e.style.opacity = q * (isF || !sc.querySelector('[data-side][data-focus]') ? 1 : 1 - 0.55 * fo); e.style.transform = `translateX(${-40 * (1 - q)}px)`;
    e.querySelector('.v').style.color = isF && fo > 0.5 ? ACC : TXT; });
  sc.querySelectorAll('[data-step]').forEach(e => { const kk = +e.dataset.step, q = ease(span(lt, 0.1 + kk * 0.4, 0.5 + kk * 0.4)), isF = e.hasAttribute('data-focus');
    e.style.opacity = q * (isF ? 1 : 1 - 0.55 * fo); e.style.transform = `translateX(${-40 * (1 - q)}px)`;
    e.style.borderColor = isF && fo > 0.5 ? ACC : 'transparent'; e.querySelector('b').style.color = isF && fo > 0.5 ? ACC : GREY; });
  // annotation: a dot on the key value, a short line, and the callout text, in the camera's frame
  const al = document.getElementById('al'), ad = document.getElementById('ad'), at = document.getElementById('at');
  const txt = CALL[i], show = txt && g.f ? ease(span(lt, fl + 0.25, fl + 0.6)) * (1 - out) : 0;
  if (show > 0) {
    const P = (x, y) => [(x - 540) * z + 540 + ox, (y - 440) * z + 440 + oy];
    const wide = g.f.w > 420 || g.f.x + g.f.w > 820;
    let X, Y, tx, ty, anchor;
    if (wide) {   // a card or a step: the note sits just above it, centred, with a short tick down
      [X, Y] = P(g.f.x + g.f.w / 2, g.f.y); tx = X; ty = Y - 34; anchor = 'middle';
      al.setAttribute('x1', X); al.setAttribute('y1', Y - 4); al.setAttribute('x2', X); al.setAttribute('y2', Y - 22);
    } else {      // the end of a bar or a point on a line: dot, short line, note to the right
      [X, Y] = P(g.f.x + g.f.w, g.f.y + g.f.h / 2); tx = X + 44; ty = Y + 12; anchor = 'start';
      al.setAttribute('x1', X + 8); al.setAttribute('y1', Y); al.setAttribute('x2', X + 34); al.setAttribute('y2', Y);
    }
    ad.setAttribute('cx', X); ad.setAttribute('cy', wide ? Y - 4 : Y); ad.setAttribute('r', wide ? 0 : 7);
    at.setAttribute('x', tx); at.setAttribute('y', ty); at.setAttribute('text-anchor', anchor); at.textContent = txt; ann.style.opacity = show;
  } else { ann.style.opacity = 0; }
  // subtitles: her words light up as she says them
  const ws = plain(b.vo).split(' '), times = WT[i] || [];
  document.getElementById('sub').innerHTML = t < LEAD ? '' : '<div>' + ws.map((w, kk) => `<span class="${(times[kk] ?? 1e9) <= lt ? '' : 'd'}">${esc(w)}</span>`).join(' ') + '</div>';
};
</script></body></html>"""


def _page(story, timing, lead, tail, mode, name):
    c = MODES.get(mode, MODES["A"])
    html = PAGE
    for k, v in {"__BG__": c["bg"], "__TEXT__": c["text"], "__ACCENT__": c["accent"], "__SUB__": c["sub"],
                 "__CARD__": c["card"], "__MUTED__": c["muted"], "__GREY__": c["grey"],
                 "__INITIALS__": "".join(w[0] for w in name.split()[:2]).upper(), "__NAME__": name,
                 "__SIGN__": "— " + name, "__STORY__": json.dumps(story, ensure_ascii=False),
                 "__TIMING__": json.dumps(timing), "__LEAD__": str(lead), "__TAIL__": str(tail)}.items():
        html = html.replace(k, v)
    return html


def render_story(story, outpath, timing=None, audio_wav=None, mode=None, name="Tanya Gupta",
                 lead=0.4, tail=1.4, fps=FPS, music=True):
    """Silent preview when audio_wav is None; final video with her voice (+ a soft music bed,
    ducked under the voice) when it is given. `timing` may also be a plain list of durations."""
    from playwright.sync_api import sync_playwright
    mode = mode or story.get("mode") or "A"
    if timing is None:
        timing = estimate_timing(story)
    elif isinstance(timing, list):
        est = estimate_timing(story)
        timing = {"durs": timing, "focus": est["focus"], "words": est["words"]}
    total = lead + sum(timing["durs"]) + tail
    os.makedirs(os.path.dirname(outpath) or ".", exist_ok=True)
    tmp = tempfile.mkdtemp()
    page = os.path.join(tmp, "s.html")
    open(page, "w", encoding="utf-8").write(_page(story, timing, lead, tail, mode, name))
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


def _mix_voice(voice_wav, total, out_wav, music=True, delay=0.4, sr=44100):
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
        env = np.convolve(np.abs(out), np.ones(sr // 5) / (sr // 5), mode="same")
        duck = np.clip(env / (env.max() or 1) * 4, 0, 1)
        out += m[:n] * (0.12 - 0.08 * duck)
    out = out / max(1.0, np.abs(out).max() / 0.95)
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((out * 32767).astype(np.int16).tobytes())
