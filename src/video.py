"""
src/video.py — short infographic videos for LinkedIn (EXPERIMENT, not wired into the pipeline).

One post's story becomes a 15-second, silent, 4:5 (1080x1350) MP4 that autoplays muted in the
feed: topic + hook types in, the big number counts up, two bars grow to show the comparison,
one 'why' line, then the stance. All text is burned in, because LinkedIn autoplays without sound.

Audio (optional): a voice-over read by an open-source, offline voice (Piper; the 'cori' and
'kristin' voices were trained on public-domain LibriVox recordings, so they are safe to use in a
product) over a soft background track that this file composes itself (no licensed music).
Each scene lasts as long as its voice line needs. Text stays burned in for muted viewers.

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
from src.story_video import ffmpeg_bin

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


VOICES = {   # name -> (model file, Hugging Face path); all public-domain training data
    "cori": ("en_GB-cori-high", "en/en_GB/cori/high"),
    "kristin": ("en_US-kristin-medium", "en/en_US/kristin/medium"),
}
VOICE_DIR = os.environ.get("VOICE_DIR", "data/voices")
SR = 22050


KOKORO_FILES = {   # Kokoro-82M (Apache-2.0), ONNX build; hf_alpha / hf_beta are Indian female voices
    "kokoro.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx",
    "voices.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
}


def _kokoro():
    import urllib.request
    from kokoro_onnx import Kokoro
    os.makedirs(VOICE_DIR, exist_ok=True)
    for name, url in KOKORO_FILES.items():
        path = os.path.join(VOICE_DIR, name)
        if not os.path.exists(path):
            urllib.request.urlretrieve(url, path)
    return Kokoro(os.path.join(VOICE_DIR, "kokoro.onnx"), os.path.join(VOICE_DIR, "voices.bin"))


def _voice_model(voice):
    if voice.startswith("kokoro:"):
        return voice
    import urllib.request
    fname, hf = VOICES[voice]
    os.makedirs(VOICE_DIR, exist_ok=True)
    path = os.path.join(VOICE_DIR, fname + ".onnx")
    for ext in (".onnx", ".onnx.json"):
        if not os.path.exists(path.replace(".onnx", ext)):
            urllib.request.urlretrieve(
                f"https://huggingface.co/rhasspy/piper-voices/resolve/main/{hf}/{fname}{ext}",
                path.replace(".onnx", ext))
    return path


def spoken(spec):
    """The line read aloud in each scene. Money and short forms are written out so the voice
    reads them naturally ('₹14,200 cr' -> '14,200 crore rupees')."""
    say = dict(spec.get("say") or {})
    st = spec.get("stat") or {}
    def money(v):
        unit = str(st.get("suffix", "")).strip().lower()
        unit = {"cr": "crore", "l": "lakh", "k": "thousand", "m": "million", "bn": "billion", "%": "percent"}.get(unit, unit)
        cur = " rupees" if "₹" in str(st.get("prefix", "")) else (" dollars" if "$" in str(st.get("prefix", "")) else "")
        return f"{int(v):,} {unit}{cur}".replace("  ", " ").strip()
    if "stat" not in say and st:
        cmp = spec.get("compare") or []
        say["stat"] = f"{money(st['value'])}. {st.get('label', '')}."
        if len(cmp) > 1:
            say["stat"] = f"{cmp[0]['label']}: {money(cmp[0]['value'])}. {cmp[1]['label']}: just {money(cmp[1]['value'])}."
    for k in ("hook", "why", "stance"):
        say.setdefault(k, spec.get(k, ""))
    return say


def _tts(text, model, out_wav, speed=1.0):
    import wave
    if model.startswith("kokoro:"):
        import numpy as np
        k = _kokoro()
        a, sr = k.create(text, voice=model.split(":", 1)[1], speed=speed, lang="en-us")
        pcm = (np.clip(a, -1, 1) * 32767).astype(np.int16)
        if sr != SR:
            import scipy.signal as ss
            pcm = (ss.resample_poly(pcm.astype(float), SR, sr)).astype(np.int16)
        with wave.open(out_wav, "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes(pcm.tobytes())
        return len(pcm) / SR
    from piper import PiperVoice
    v = PiperVoice.load(model)
    with wave.open(out_wav, "wb") as w:
        v.synthesize_wav(text, w)
    with wave.open(out_wav) as w:
        return w.getnframes() / w.getframerate()


def _music(duration, sr=SR):
    """A quiet ambient bed composed in code: four soft chords and a gentle pulse."""
    import numpy as np
    t = np.arange(int(duration * sr)) / sr
    chords = [(220.00, 261.63, 329.63), (174.61, 220.00, 261.63),
              (130.81, 164.81, 196.00), (196.00, 246.94, 293.66)]       # Am F C G
    bar = 4.0
    out = np.zeros_like(t)
    for i, ch in enumerate(chords * int(duration // (bar * 4) + 1)):
        a, b = i * bar, (i + 1) * bar + 0.6
        if a >= duration:
            break
        m = (t >= a) & (t < b)
        tt = t[m] - a
        env = np.minimum(tt / 0.8, 1) * np.minimum((b - a - tt) / 0.8, 1)
        for f in ch:
            out[m] += env * (np.sin(2 * np.pi * f * tt) + 0.3 * np.sin(4 * np.pi * f * tt)) / 3
        pulse = (np.sin(2 * np.pi * 2.0 * tt) > 0.95) * np.exp(-((tt * 2) % 1) * 8)
        out[m] += 0.15 * pulse * np.sin(2 * np.pi * ch[0] * 2 * tt)
    out *= np.minimum(t / 1.5, 1) * np.minimum((duration - t) / 1.5, 1)
    return out / (np.abs(out).max() or 1)


def _mix(scenes, clips, duration, music, out_wav, sr=SR):
    import numpy as np, wave
    total = np.zeros(int(duration * sr) + sr)
    voice_mask = np.zeros_like(total)
    for (name, a, b), path in zip(scenes, clips):
        if not path:
            continue
        with wave.open(path) as w:
            x = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(float) / 32768
        i = int((a + 0.35) * sr)
        total[i:i + len(x)] += x[:len(total) - i]
        voice_mask[i:i + len(x)] = 1
    if music:
        m = _music(duration, sr)
        duck = np.convolve(voice_mask[:len(m)], np.ones(sr // 4) / (sr // 4), mode="same")
        level = 0.16 if any(clips) else 0.35                          # a bed under a voice, or the only sound
        total[:len(m)] += m * (level - 0.10 * np.clip(duck, 0, 1))     # quieter still while the voice speaks
    total = total[:int(duration * sr)]
    total = total / max(1.0, np.abs(total).max() / 0.9)
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
        w.writeframes((total * 32767).astype(np.int16).tobytes())


def render_video(spec, outpath="data/output/post.mp4", mode="A", name="Tanya Gupta", fps=FPS,
                 voice=None, music=False):
    """voice: None (silent), 'cori' / 'kristin' (Piper), or 'kokoro:hf_alpha' / 'kokoro:hf_beta'
    (Indian female, Kokoro). music: add the soft background bed."""
    global SCENES, DURATION
    base = [(n, a, b) for n, a, b in SCENES]
    tmp_audio = tempfile.mkdtemp()
    clips = [None] * len(base)
    if voice:
        model = _voice_model(voice)
        say = spoken(spec)
        lens = []
        for i, (n, a, b) in enumerate(base):
            text = str(say.get(n, "")).strip()
            if text:
                clips[i] = os.path.join(tmp_audio, f"{n}.wav")
                lens.append(_tts(text, model, clips[i]))
            else:
                lens.append(0)
        t, timed = 0.0, []
        for (n, a, b), L in zip(base, lens):        # each scene lasts as long as its line needs
            d = max(b - a, L + 0.9)
            timed.append((n, round(t, 2), round(t + d, 2)))
            t += d
        scenes = timed
    else:
        scenes = base
    SCENES, DURATION = scenes, scenes[-1][2]
    try:
        silent = _render_frames(spec, outpath if not (voice or music) else outpath + ".silent.mp4",
                                mode, name, fps)
        if voice or music:
            wav = os.path.join(tmp_audio, "mix.wav")
            _mix(scenes, clips, DURATION, music, wav)
            subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-i", silent, "-i", wav,
                            "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest",
                            "-movflags", "+faststart", outpath], check=True)
            os.remove(silent)
    finally:
        SCENES, DURATION = base, base[-1][2]
        shutil.rmtree(tmp_audio, ignore_errors=True)
    return outpath


def _render_frames(spec, outpath, mode, name, fps):
    """Render the spec to an MP4. Needs ffmpeg and Playwright's Chromium (both on GitHub's
    ubuntu-24.04 runner once 'playwright install chromium' has run, as job2 already does)."""
    from playwright.sync_api import sync_playwright
    ffmpeg_bin()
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
    subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-framerate", str(fps),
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
