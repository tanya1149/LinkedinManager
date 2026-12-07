"""
Data race video (Wednesday, every second week): bars race over time, ranks swap, values tick.

render_race(spec, outpath) builds a 1080x1350, 60 fps MP4 with a music bed. spec:
  tag, title_lead (red), title_rest, subtitle, unit ("%" or ""), highlight (entity followed in the side panel),
  series: {name: [[t, value], ...]}  (t = decimal year; a 0 marks a start or an end)
  colors: {name: [r,g,b]}, codes: {name: "6E"}   (optional short badge text instead of logos)
  dead: {name: [t, "Oct 2012"]}, merged: {name: t}, merged_label, rename: {name: [t, "New name"]}
  events: [[t, "text", slow_bool]], final_card, outro: [line1, line2, line3], graveyard_label, sources
Only values that were verified go into `series`; between reported points the bars glide (stated on screen).
"""
import math, os, subprocess, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1350, 60
FONT_DIRS = ["/usr/share/fonts/opentype/inter/", "/usr/share/fonts/truetype/inter/"]
FILES = {"B": "Inter-Bold", "S": "Inter-SemiBold", "M": "Inter-Medium", "R": "Inter-Regular", "X": "Inter-ExtraBold"}
_fc = {}


def _font(n, s):
    k = (n, s)
    if k not in _fc:
        f = None
        for d in FONT_DIRS:
            for ext in (".otf", ".ttf"):
                p = d + FILES[n] + ext
                if os.path.exists(p):
                    f = ImageFont.truetype(p, s); break
            if f: break
        if f is None:
            f = ImageFont.truetype("DejaVuSans-Bold.ttf" if n in "BXS" else "DejaVuSans.ttf", s)
        _fc[k] = f
    return _fc[k]


TN = ["tnum"]
BG = (10, 12, 19); PANEL = (19, 22, 33); GRID = (32, 36, 52); FG = (240, 242, 248)
MUTED = (135, 142, 162); ACC = (255, 59, 48); GREY = (85, 90, 108)
PALETTE = [(80, 96, 255), (245, 190, 60), (60, 170, 230), (236, 110, 70), (160, 100, 215),
           (235, 70, 130), (255, 150, 50), (70, 200, 140), (220, 50, 60), (150, 160, 180)]


def mix(a, b, t): return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
def ease(t): t = max(0, min(1, t)); return t * t * (3 - 2 * t)
def back(t): t = max(0, min(1, t)); c = 1.7; return 1 + (c + 1) * (t - 1) ** 3 + c * (t - 1) ** 2


def _pchip(xs, ys):
    """Monotone cubic (Fritsch-Carlson): smooth, never overshoots the reported values."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    n = len(xs)
    if n == 1:
        return lambda x: float(ys[0])
    h = np.diff(xs); d = np.diff(ys) / h
    m = np.zeros(n); m[0], m[-1] = d[0], d[-1]
    for i in range(1, n - 1):
        if d[i - 1] * d[i] <= 0: m[i] = 0
        else:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    def f(x):
        i = int(np.clip(np.searchsorted(xs, x) - 1, 0, n - 2))
        t = (x - xs[i]) / h[i]
        h00, h10, h01, h11 = 2*t**3 - 3*t**2 + 1, t**3 - 2*t**2 + t, -2*t**3 + 3*t**2, t**3 - t**2
        return float(h00 * ys[i] + h10 * h[i] * m[i] + h01 * ys[i + 1] + h11 * h[i] * m[i])
    return f


class Race:
    MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]

    def __init__(self, spec, race_seconds=28.0, intro=1.2, outro=5.0):
        self.s = spec
        ser = {n: sorted([tuple(p) for p in pts]) for n, pts in spec["series"].items() if pts}
        self.names = list(ser)
        self.T0 = min(p[0][0] for p in ser.values()); self.T1 = max(p[-1][0] for p in ser.values())
        self.F = {n: (_pchip([p[0] for p in pts], [p[1] for p in pts]), pts[0], pts[-1]) for n, pts in ser.items()}
        cols = spec.get("colors") or {}
        self.col = {n: tuple(cols.get(n) or PALETTE[i % len(PALETTE)]) for i, n in enumerate(self.names)}
        self.codes = spec.get("codes") or {}
        self.dead = {n: v[0] for n, v in (spec.get("dead") or {}).items()}
        self.dead_lab = {n: v[1] for n, v in (spec.get("dead") or {}).items()}
        self.merged = spec.get("merged") or {}
        self.rename = spec.get("rename") or {}
        self.unit = spec.get("unit", "%")
        self.hl = spec.get("highlight")
        self.INTRO, self.RACE, self.OUTRO = intro, race_seconds, outro
        slow = [e[0] for e in spec.get("events", []) if len(e) > 2 and e[2]]
        ys = np.linspace(self.T0, self.T1, 20001)
        sp = lambda y: 1 - 0.72 * max([math.exp(-((y - e) / 0.11) ** 2) for e in slow] + [0])
        inv = np.array([1 / sp(v) for v in ys])
        cum = np.concatenate([[0], np.cumsum((inv[1:] + inv[:-1]) / 2 * np.diff(ys))])
        self.ys, self.cum = ys, cum / cum[-1] * race_seconds
        self.END = intro + race_seconds + outro
        self.EV = [(self.t_of(e[0]), e[1], e[0]) for e in spec.get("events", [])]
        self.TOMBS = [(self.t_of(t), n, self.dead_lab[n]) for n, t in sorted(self.dead.items(), key=lambda x: x[1])]
        self.pos, self.scale = {}, [None]
        allv = [p[1] for pts in ser.values() for p in pts]
        self.vmax_all = max(allv) if allv else 1

    def t_of(self, y): return self.INTRO + float(np.interp(y, self.ys, self.cum))
    def year_at(self, t): return self.T0 if t < self.INTRO else float(np.interp(t - self.INTRO, self.cum, self.ys))

    def val(self, n, y):
        f, a, b = self.F[n]
        if y < a[0]: return a[1] if a[0] <= self.T0 + 1e-6 else 0.0
        if y > b[0]: return b[1]
        return max(0.0, f(y))

    def label(self, n, y):
        r = self.rename.get(n)
        return r[1] if r and y >= r[0] else n

    def fmt(self, v):
        if self.unit == "%": return f"{v:.1f}%"
        if v >= 100: return f"{v:,.0f}{self.unit}"
        return f"{v:.1f}{self.unit}"

    def tomb(self, d, x, y, name, sub, a, q=False):
        c = mix(BG, (62, 66, 84), a); tc = mix(BG, ACC if q else FG, a); sc = mix(BG, MUTED, a)
        d.rounded_rectangle([x, y, x + 148, y + 96], 26, fill=c); d.rectangle([x, y + 44, x + 148, y + 96], fill=c)
        d.text((x + 74, y + 30), "?" if q else "RIP", font=_font("X", 22), fill=tc, anchor="mm")
        d.text((x + 74, y + 57), name[:14], font=_font("S", 18), fill=tc, anchor="mm")
        d.text((x + 74, y + 80), sub, font=_font("R", 15), fill=sc, anchor="mm")

    def frame(self, t):
        s = self.s; f = _font
        im = Image.new("RGB", (W, H), BG); d = ImageDraw.Draw(im)
        endrace = self.INTRO + self.RACE
        y = self.year_at(min(t, endrace)); grow = ease(t / self.INTRO) if t < self.INTRO else 1.0
        X0, NX, BXG, BX, BW, TOPY, ROW, NROWS = 60, (168 if self.codes else 108), 104, 390, 560, 262, 72, 8
        tag = s.get("tag", "")
        if tag:
            tw = d.textlength(tag, font=f("B", 17))
            d.rounded_rectangle([X0, 42, X0 + tw + 28, 76], 8, fill=(48, 18, 22))
            d.text((X0 + 14, 59), tag, font=f("B", 17), fill=ACC, anchor="lm")
        lead = s.get("title_lead", "")
        d.text((X0, 92), lead, font=f("X", 62), fill=ACC)
        w = d.textlength(lead + " ", font=f("X", 62)) if lead else 0
        d.text((X0 + w, 92), s.get("title_rest", ""), font=f("X", 62), fill=FG)
        d.text((X0, 170), s.get("subtitle", ""), font=f("M", 25), fill=MUTED)
        V = {n: self.val(n, y) * grow for n in self.names}
        vis = [n for n in self.names if V[n] > 0.12 * self.vmax_all / 70 or
               (n in self.dead and 0 < y - self.dead[n] < 0.45) or (n in self.merged and 0 < y - self.merged[n] < 0.45)]
        order = sorted(vis, key=lambda n: -V[n])
        for i, n in enumerate(order):
            if n not in self.pos: self.pos[n] = float(min(i + 1.5, NROWS))
            self.pos[n] += (i - self.pos[n]) * 0.16
        for n in list(self.pos):
            if n not in vis: del self.pos[n]
        top = max(V.values()) if V else 1
        floor = 0.45 * self.vmax_all
        tgt = max(floor, top * 1.12)
        if self.scale[0] is None: self.scale[0] = tgt
        self.scale[0] += (tgt - self.scale[0]) * 0.06; sc = self.scale[0]
        raw = sc / 6; mag = 10 ** math.floor(math.log10(raw)); step = min([k * mag for k in (1, 2, 2.5, 5, 10) if k * mag >= raw])
        g = 0.0
        while g <= sc + 1e-9:
            x = BX + BW * g / sc
            d.line([x, TOPY - 12, x, TOPY + NROWS * ROW - 10], fill=GRID, width=1)
            lab = f"{g:g}{'%' if self.unit == '%' else ''}"
            d.text((x, TOPY - 24), lab, font=f("M", 17), fill=MUTED, anchor="mm")
            g += step
        for n in sorted(self.pos, key=lambda k: k == self.hl):
            p = self.pos[n]
            if p > NROWS - 0.3: continue
            yy = TOPY + p * ROW
            dead = n in self.dead and y >= self.dead[n] - 0.02
            merged = n in self.merged and y >= self.merged[n] - 0.02
            col = GREY if (dead or merged) else self.col[n]
            hi = n == self.hl
            if hi: d.rounded_rectangle([X0 - 16, yy - 6, W - X0 + 16, yy + ROW - 12], 12, fill=(42, 16, 20), outline=(130, 34, 34), width=2)
            rank = order.index(n) + 1 if n in order else 0
            d.text((X0, yy + ROW / 2 - 9), f"{rank:02d}", font=f("B", 22), fill=ACC if hi else MUTED, anchor="lm", features=TN)
            if self.codes:
                bc = col
                d.rounded_rectangle([BXG, yy + ROW / 2 - 31, BXG + 50, yy + ROW / 2 + 13], 10, fill=bc)
                lum = 0.299 * bc[0] + 0.587 * bc[1] + 0.114 * bc[2]
                d.text((BXG + 25, yy + ROW / 2 - 9), self.codes.get(n, n[:2].upper()), font=f("X", 20),
                       fill=(20, 20, 28) if lum > 165 else (255, 255, 255), anchor="mm")
            d.text((NX, yy + ROW / 2 - 9), self.label(n, y)[:20], font=f("B" if hi else "S", 25),
                   fill=(255, 125, 115) if hi else FG, anchor="lm")
            bw = BW * V[n] / sc
            if bw > 1: d.rounded_rectangle([BX, yy + 8, BX + max(6, bw), yy + ROW - 26], 7, fill=col)
            if dead or merged:
                d.text((BX + max(6, bw) + 14, yy + ROW / 2 - 9), "STOPPED" if dead else s.get("merged_label", "MERGED"),
                       font=f("B", 18), fill=MUTED, anchor="lm")
            else:
                d.text((BX + bw + 14, yy + ROW / 2 - 9), self.fmt(V[n]), font=f("B", 25), fill=FG, anchor="lm", features=TN)
        yr = int(y + 1e-9); mo = min(11, int((y - yr) * 12 + 1e-6))
        d.text((X0, 878), self.MON[mo], font=f("X", 32), fill=ACC)
        d.text((X0 - 5, 912), str(yr), font=f("X", 124), fill=FG, features=TN)
        if self.hl in self.F:
            PX0, PY0, PX1, PY1 = 470, 878, W - X0, 1040
            d.rounded_rectangle([PX0, PY0, PX1, PY1], 16, fill=PANEL)
            d.text((PX0 + 22, PY0 + 22), self.hl.upper()[:16], font=f("B", 17), fill=MUTED)
            sv = V[self.hl]; srank = (order.index(self.hl) + 1) if self.hl in order else 0
            d.text((PX0 + 22, PY0 + 44), self.fmt(sv), font=f("X", 54), fill=ACC, features=TN)
            d.text((PX0 + 22, PY0 + 118), f"Rank #{srank}" if srank else "", font=f("B", 22), fill=FG)
            gx0, gx1, gy0, gy1 = PX0 + 210, PX1 - 20, PY0 + 26, PY1 - 24
            d.line([gx0, gy1, gx1, gy1], fill=GRID)
            hmax = max(p[1] for p in self.s["series"][self.hl]) * 1.1 or 1
            pts = [(gx0 + (gx1 - gx0) * (q - self.T0) / (self.T1 - self.T0), gy1 - (gy1 - gy0) * min(hmax, self.val(self.hl, q)) / hmax)
                   for q in np.linspace(self.T0, max(self.T0 + 0.01, y), 160)]
            if len(pts) > 1:
                d.line(pts, fill=ACC, width=3)
                d.ellipse([pts[-1][0] - 6, pts[-1][1] - 6, pts[-1][0] + 6, pts[-1][1] + 6], fill=ACC)
            d.text((gx1, gy1 + 4), f"{int(self.T0)} → {int(self.T1)}", font=f("R", 13), fill=MUTED, anchor="ra")
        cy = 1062; txt = None; a = 0; dx = 0
        for k, (te, tx, ey) in enumerate(self.EV):
            nxt = self.EV[k + 1][0] if k + 1 < len(self.EV) else 1e9
            end = min(te + 2.6, nxt, self.t_of(ey + 0.55) if ey + 0.55 < self.T1 else 1e9)
            if te <= t < end:
                txt = tx; age = t - te; a = ease(age / 0.25) * (1 - ease((t - (end - 0.3)) / 0.3)); dx = (1 - back(age / 0.45)) * 80
        if s.get("final_card") and t >= endrace + 0.3:
            txt = s["final_card"]; age = t - (endrace + 0.3); a = ease(age / 0.25); dx = (1 - back(age / 0.45)) * 80
        d.rounded_rectangle([X0, cy, W - X0, cy + 70], 14, fill=mix(BG, (34, 18, 24), max(a, 0.35)),
                            outline=mix(BG, (90, 34, 38), max(a, 0.35)), width=2)
        if txt and a > 0:
            d.ellipse([X0 + 22 + dx, cy + 28, X0 + 36 + dx, cy + 42], fill=mix((34, 18, 24), ACC, a))
            d.text((X0 + 52 + dx, cy + 35), txt[:62], font=f("S", 24), fill=mix((34, 18, 24), FG, a), anchor="lm")
        if self.dead or s.get("graveyard_label"):
            d.text((X0, 1154), s.get("graveyard_label", "THE GRAVEYARD"), font=f("B", 17), fill=MUTED)
            gx = X0
            for tt, n, lab in self.TOMBS:
                if t >= tt:
                    age = t - tt
                    self.tomb(d, gx, 1180 + (1 - back(age / 0.5)) * -60, n, lab, ease(age / 0.3))
                gx += 166
            if s.get("final_tomb") and t >= endrace + 1.0:
                age = t - (endrace + 1.0)
                self.tomb(d, gx, 1180 + (1 - back(age / 0.5)) * -60, s["final_tomb"][0], s["final_tomb"][1], ease(age / 0.3), q=True)
        py = 1296; d.line([X0, py, W - X0, py], fill=GRID, width=3)
        px = X0 + (W - 2 * X0) * (y - self.T0) / (self.T1 - self.T0)
        d.line([X0, py, px, py], fill=ACC, width=3); d.ellipse([px - 6, py - 6, px + 6, py + 6], fill=ACC)
        span = int(self.T1) - int(self.T0) + 1; stp = max(1, round(span / 8))
        for yy3 in range(int(self.T0) + 1, int(self.T1) + 1, stp):
            xx = X0 + (W - 2 * X0) * (yy3 - self.T0) / (self.T1 - self.T0)
            d.text((xx, py + 14), str(yy3), font=f("M", 13), fill=MUTED, anchor="mm")
        d.text((W / 2, H - 12), (s.get("sources", "") + " Values between reported points are smoothed.")[:170],
               font=f("R", 12), fill=(92, 97, 116), anchor="ms")
        to = t - (endrace + 2.2)
        if to > 0 and s.get("outro"):
            a = ease(to / 0.6); ta = int(255 * ease((to - 0.35) / 0.5))
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0)); od = ImageDraw.Draw(ov)
            od.rectangle([0, TOPY - 44, W, TOPY + NROWS * ROW], fill=(10, 12, 19, int(245 * a)))
            cyo = TOPY + NROWS * ROW / 2 - 60
            l = list(s["outro"]) + ["", "", ""]
            od.text((W / 2, cyo), l[0], font=f("X", 50), fill=(240, 242, 248, ta), anchor="mm")
            od.text((W / 2, cyo + 72), l[1], font=f("X", 50), fill=(255, 59, 48, ta), anchor="mm")
            od.text((W / 2, cyo + 150), l[2], font=f("M", 34), fill=(150, 156, 175, ta), anchor="mm")
            im = Image.alpha_composite(im.convert("RGBA"), ov).convert("RGB")
        return im


def _music(path, T, hits):
    sr = 44100; t = np.arange(int(sr * T)) / sr; beat = 60 / 112
    out = np.zeros_like(t)
    ph = t % beat; out += 0.55 * np.sin(2 * np.pi * (55 + 60 * np.exp(-ph * 30)) * ph) * np.exp(-ph * 9)
    noise = np.random.default_rng(1).standard_normal(len(t)); ph2 = (t + beat / 2) % beat
    out += 0.06 * noise * np.exp(-ph2 * 60)
    ch = [[220, 261.63, 329.63], [174.61, 220, 261.63], [196, 246.94, 293.66], [164.81, 196, 246.94]]
    bar = 4 * beat
    for k in range(int(T / bar) + 1):
        a = k * bar; m = (t >= a) & (t < a + bar + 0.3)
        env = np.clip((t - a) / 0.2, 0, 1) * np.clip((a + bar + 0.3 - t) / 0.3, 0, 1)
        for fr in ch[k % 4]: out += m * env * 0.10 * np.sin(2 * np.pi * fr * t)
    for te in hits:
        dt = t - te; out += (t >= te) * 0.5 * np.sin(2 * np.pi * (45 + 40 * np.exp(-dt * 8)) * dt) * np.exp(-dt * 3.5)
    out *= np.clip(t / 1.0, 0, 1) * np.clip((T - t) / 2.0, 0, 1)
    out = out / (np.max(np.abs(out)) or 1) * 0.4
    w = wave.open(path, "w"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
    w.writeframes((out * 32767).astype(np.int16).tobytes()); w.close()


def render_race(spec, outpath, race_seconds=28.0):
    try:
        from src.story_video import ffmpeg_bin
        ff = ffmpeg_bin()
    except Exception:
        ff = "ffmpeg"
    r = Race(spec, race_seconds=race_seconds)
    silent = outpath + ".silent.mp4"; wav = outpath + ".wav"
    p = subprocess.Popen([ff, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                          "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "19", "-preset", "medium", "-movflags", "+faststart", silent],
                         stdin=subprocess.PIPE)
    for i in range(int(r.END * FPS)):
        p.stdin.write(r.frame(i / FPS).tobytes())
    p.stdin.close(); p.wait()
    _music(wav, r.END, [e[0] for e in r.EV])
    subprocess.run([ff, "-v", "error", "-y", "-i", silent, "-i", wav, "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-shortest", outpath], check=True)
    for x in (silent, wav):
        try: os.remove(x)
        except OSError: pass
    return outpath
