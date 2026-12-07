"""
src/video_day.py — Video Saturday, end to end (no human steps except Tanya's voice note).

  1. write_story(angle)      AI writes a 5-7 beat story: one visual per beat (from verified facts
                             only), what the camera zooms into, and the voice-over line with
                             **bold** for stress and ⏸ / ⏸⏸ for short / long pauses.
  2. send_script(item)       Telegram: silent preview video + the formatted script + how to record.
  3. finish(item)            after her voice note arrives: download -> clean (noise, level) ->
                             grade (speech-to-text against the script, loudness, noise, pace,
                             pauses) -> 'please redo' if it's poor -> align every beat to where she
                             actually says it -> render the final video with her voice -> send it
                             for approval; it auto-posts 30 minutes later unless she replies.

Speech-to-text is faster-whisper (open source, runs on the GitHub runner, no API cost).
"""
import difflib, json, os, re, shutil, subprocess, tempfile, time
from src.story_video import ffmpeg_bin

TYPES = {"title", "text", "stat", "bars", "line", "compare", "steps"}
AUTO_POST_MIN = 30
REDO_BELOW = 60          # grade under this -> ask for a new recording
NUM = re.compile(r"\d")


# ------------------------------------------------------------------ 1. the story
STORY_RULES = """You are directing a 30-45 second animated infographic video for LinkedIn that TELLS A
STORY, voiced by Tanya herself. Not a list of numbers: a mini teardown with a turn.

Arc (5-7 beats): 1 the hook (a belief or a famous name people know) -> 2 the context (who did
what, plain words) -> 3-4 the twist, SHOWN with data -> 5 why it happens -> 6 what it means for
the viewer -> 7 the stance (one line people remember).

How good data videos look (follow this):
- ONE idea per beat, 3-6 seconds. Only the key element changes colour; everything else stays neutral.
- On-screen text is short (max 8 words) and states the finding, not a label ('Passive got 4x less', not 'Fund flows').
- Highlight (accent colour) ONLY a number, a named company/person/place, or the one contrast word of a
  'not X but Y' line. Never highlight ordinary verbs or adjectives ('paused', 'big', 'new'). Most text beats
  need NO highlight at all; use at most 3 highlights in the whole video.
- Prefer a picture of the data over a sentence: a percentage -> stat (it becomes a 100-dot grid), two
  numbers -> compare, 3+ numbers -> bars or line, a cause chain -> steps. Aim for 3+ data beats.
- callout (optional, max 5 words): the annotation that points at the key value ('4x less', '1 in 4').

Each beat = one visual + one voice-over line.
- visual.type, one of:
  text    {"text": "max 8 words", "highlight": "a number / name / contrast word from the text, or ''"}
  title   {"text": "max 10 words", "highlight": "...", "kicker": "2-4 words"}
  stat    {"value": 14200, "prefix": "₹", "suffix": " cr", "label": "max 6 words", "note": "max 10 words"}
  bars    {"title": "...", "prefix": "", "suffix": "", "items": [{"label": "...", "value": 0}], "highlight": "<a label>"}   (2-5 items)
  line    {"title": "...", "prefix": "", "suffix": "", "points": [{"x": "2022", "y": 0}], "highlight": "<an x>"}   (3-8 points)
  compare {"title": "...", "left": {"label": "...", "value": 0, "prefix": "", "suffix": ""}, "right": {...}, "highlight": "left|right", "verdict": "max 8 words"}
  steps   {"title": "...", "items": ["max 6 words", "..."], "highlight": 0}   (3-4 items; highlight = index)
- focus.action: "zoom" | "outline" | "both" | "none": where the camera moves in on the key part
  ('highlight'). Use zoom/both on the beats where the story turns.
- vo: what Tanya SAYS on this beat, max 22 words, warm and spoken. Mark at most ONE word or number
  per beat to stress with **bold**, and only if it carries the point (a number, a name, 'not'). Mark a short pause with ⏸ and a longer, dramatic pause with ⏸⏸. Write numbers
  the way she would say them ('14,200 crore', '3 times').
- Every number in a visual or a line MUST come from the fact sheet (same value). No other numbers.
- Total voice-over 60-110 words. Never two data beats in a row without a 'why' in between.
- The first beat must name the subject (who/what) in plain words."""


def write_story(angle, chat_json=None):
    from src.research import fact_sheet
    if chat_json is None:
        from src.llm import chat_json
    from src.voice import system_write
    user = f"""{STORY_RULES}

Angle: {angle.get('headline')}
Anchor: {angle.get('anchor', '') or '-'}
Why now: {angle.get('why_now', '')}
Everyone says: {angle.get('everyone_says', '')}
Tanya's read: {angle.get('my_read', '')}
{fact_sheet(angle.get('research'))}
{('Her feedback on the last version (apply it): ' + angle['extra_direction']) if angle.get('extra_direction') else ''}

Also write the LinkedIn caption that goes with the video: 300-600 characters, spoken, line 1
names the subject, line 2 says who did what, ends on a stance or a real question, max 1 hashtag.
Return JSON: {{"topic": "2-5 words", "source": "publisher(s) + year", "mode": "A",
"caption": "...", "beats": [{{"visual": {{...}}, "focus": {{"action": "zoom"}}, "vo": "..."}}]}}"""
    story, avoid = {}, None
    for attempt in range(3):                     # a different provider answers each retry
        raw = chat_json(system_write(), user, temperature=0.6, role="creative", allow_slow=True, max_tokens=4000,
                        avoid=avoid)
        try:
            from src.llm import label
            avoid = label()
        except Exception:
            pass
        story = normalize_story(raw)
        if len(story["beats"]) >= 4:
            break
        print(f"  story attempt {attempt + 1}: {len(story['beats'])} beats (keys: {list(raw)[:6] if isinstance(raw, dict) else type(raw)})")
    story = _repair_numbers(story, angle, chat_json, system_write())
    return polish_story(story)


def normalize_story(s):
    """Make whatever the AI returned safe to render (never raises)."""
    s = s if isinstance(s, dict) else {}
    if not s.get("beats"):                       # unwrap {"story": {...}} / {"video": {...}} / list shapes
        inner = next((v for v in s.values() if isinstance(v, dict) and (v.get("beats") or v.get("scenes"))), None)
        if inner:
            s = dict(s, **inner)
        s["beats"] = s.get("beats") or s.get("scenes") or s.get("shots") or []
    beats = []
    for b in s.get("beats") or []:
        if not isinstance(b, dict):
            continue
        b = dict(b, vo=b.get("vo") or b.get("voiceover") or b.get("voice_over") or b.get("narration")
                 or b.get("script") or b.get("line") or b.get("text") or "")
        if not isinstance(b.get("visual"), dict) and isinstance(b.get("type"), str):
            b["visual"] = {k: v for k, v in b.items() if k not in ("vo", "focus")}
        v = b.get("visual") if isinstance(b.get("visual"), dict) else {}
        t = v.get("type") if v.get("type") in TYPES else "text"
        v["type"] = t
        num = lambda x: float(re.sub(r"[^\d.\-]", "", str(x)) or 0)
        try:
            if t == "stat":
                v["value"] = num(v.get("value"))
            elif t == "bars":
                v["items"] = [{"label": str(i.get("label", "")), "value": num(i.get("value"))}
                              for i in (v.get("items") or []) if isinstance(i, dict)][:5]
                assert len(v["items"]) >= 2
            elif t == "line":
                v["points"] = [{"x": str(p.get("x", "")), "y": num(p.get("y"))}
                               for p in (v.get("points") or []) if isinstance(p, dict)][:8]
                assert len(v["points"]) >= 3
            elif t == "compare":
                for k in ("left", "right"):
                    side = v.get(k) if isinstance(v.get(k), dict) else {}
                    side["value"] = num(side.get("value"))
                    side["label"] = str(side.get("label", ""))
                    v[k] = side
            elif t == "steps":
                v["items"] = [str(x) for x in (v.get("items") or [])][:4]
                assert len(v["items"]) >= 2
                v["highlight"] = int(v.get("highlight") or 0)
        except (AssertionError, ValueError, TypeError):
            v = {"type": "text", "text": re.sub(r"\*\*|⏸", "", str(b.get("vo", "")))[:90]}
        if v["type"] in ("text", "title") and not str(v.get("text", "")).strip():
            v["text"] = re.sub(r"\*\*|⏸", "", str(b.get("vo", "")))[:90]
        act = (b.get("focus") or {}).get("action") if isinstance(b.get("focus"), dict) else None
        beats.append({"visual": v, "focus": {"action": act if act in ("zoom", "outline", "both", "none") else "both"},
                      "vo": str(b.get("vo", "")).strip()})
    s["beats"] = [b for b in beats if b["vo"]][:8]
    s.setdefault("mode", "A")
    return s


REF = re.compile(r"\s*\((?:F\d+[^)]*|[^)]*\b(?:per|via|source)\b[^)]*)\)", re.I)
DATA_TYPES = {"stat", "bars", "line", "compare", "steps"}
CONTRAST = {"not", "never", "only", "but", "less", "more", "half", "double", "twice", "zero", "nobody", "everyone"}


def polish_story(story):
    """Code-only fixes the AI often misses (never fails):
    - drop fact-sheet tags like '(F1, TechCrunch)' from on-screen text
    - at least two DATA visuals: a text beat whose highlight is a number becomes a stat beat
    - pause marks in the script if the AI wrote none"""
    for b in story.get("beats", []):
        v = b["visual"]
        for k in ("text", "label", "note", "title", "verdict"):
            if isinstance(v.get(k), str):
                v[k] = REF.sub("", v[k]).strip()
        # emphasis only where it means something: numbers, names, or a short contrast word
        if v["type"] in ("text", "title") and v.get("highlight"):
            hl, txt = str(v["highlight"]), str(v.get("text", ""))
            pos = txt.find(hl)
            named = any(w[:1].isupper() for w in hl.split()) and pos > 0
            if not (re.search(r"\d", hl) or named or hl.lower().strip(" .") in CONTRAST):
                v["highlight"] = ""
        # stress only what carries the point (a number, a name, a contrast word, the on-screen focus),
        # and at most one per line: 'Nvidia just **paused**' is noise
        hl_words = {w.lower() for w in str(v.get("highlight") or "").split()}
        kept = 0
        for bw in re.findall(r"\*\*(.+?)\*\*", b["vo"]):
            line = b["vo"].replace("**", "")
            at = line.find(bw)
            starts_sentence = at <= 0 or line[:at].rstrip()[-1:] in ".?!:—"
            proper = any(w[:1].isupper() for w in bw.split()) and not starts_sentence
            meaningful = (re.search(r"\d", bw) or proper or bw.lower().strip(" .") in CONTRAST
                          or bw.lower() in hl_words)
            if meaningful and kept == 0:
                kept += 1
            else:
                b["vo"] = b["vo"].replace(f"**{bw}**", bw, 1)
    lit = [b for b in story["beats"] if b["visual"].get("highlight") and b["visual"]["type"] in ("text", "title")]
    for b in lit[3:]:                                  # never more than 3 highlighted phrases per video
        b["visual"]["highlight"] = ""
    data = sum(1 for b in story["beats"] if b["visual"]["type"] in DATA_TYPES)
    for b in story["beats"]:
        if data >= 3:
            break
        v = b["visual"]
        m = re.search(r"([₹$]?)\s*([\d][\d,.]*)\s*(%|x|cr|crore|lakh|bn|billion|million|days?|years?)?",
                      str(v.get("highlight") or ""), re.I)
        if v["type"] in ("text", "title") and m:
            label = re.sub(r"\s+", " ", str(v.get("text", ""))).strip()     # the full line reads naturally under the number
            b["visual"] = {"type": "stat", "value": float(m.group(2).replace(",", "")), "prefix": m.group(1) or "",
                           "suffix": (" " if (m.group(3) or "") not in ("%", "x") else "") + (m.group(3) or "") if m.group(3) else "",
                           "label": label[:90]}
            b["focus"] = {"action": "both"}
            data += 1
    if not any("⏸" in b["vo"] for b in story["beats"]):
        for i, b in enumerate(story["beats"]):
            b["vo"] = re.sub(r"([.?!:—])\s+(?=\S)", r"\1 ⏸ ", b["vo"])
            if i == len(story["beats"]) - 2:
                b["vo"] = b["vo"].rstrip() + " ⏸⏸"
    return story


def _story_text(story):
    return json.dumps(story.get("beats", []), ensure_ascii=False) + " " + str(story.get("caption", ""))


def _repair_numbers(story, angle, chat_json, system):
    from src.research import audit_numbers, fact_sheet
    pseudo = lambda s: {"caption": _story_text(s)}
    bad = audit_numbers(pseudo(story), angle.get("research"))
    if not bad:
        return story
    try:
        fixed = chat_json(system, f"""This video story uses numbers that are NOT in the fact sheet: {', '.join(bad)}.
{fact_sheet(angle.get('research'))}
Replace each with the fact-sheet number it should be, or remove it and make the point in words
(turn a data beat into a 'text' beat if needed). Keep everything else. Return the full story JSON.
STORY: {json.dumps(story, ensure_ascii=False)}""", temperature=0.2, role="strict", max_tokens=4000)
        story = normalize_story(fixed) if isinstance(fixed, dict) and fixed.get("beats") else story
    except Exception as ex:
        print(f"  WARN number repair failed: {ex}")
    still = audit_numbers(pseudo(story), angle.get("research"))
    if still:
        story.setdefault("_quality_notes", []).append("check these numbers before recording: " + ", ".join(still[:6]))
    return story


# ------------------------------------------------------------------ 2. the script message
def script_html(story):
    """The voice-over script for Telegram: bold = stress, ⏸ = short pause, ⏸⏸ = long pause."""
    def fmt(vo):
        t = re.sub(r"[&<>]", lambda m: {"&": "&amp;", "<": "&lt;", ">": "&gt;"}[m.group(0)], vo)
        t = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", t)
        t = t.replace("⏸⏸", "\x00").replace("⏸", "  ⏸  ").replace("\x00", "   ⏸⏸   ")
        return re.sub(r"[ ]{4,}", "   ", t).strip()
    lines = [f"<b>{i + 1}.</b>  {fmt(b['vo'])}" for i, b in enumerate(story["beats"])]
    words = sum(len(_plain(b["vo"]).split()) for b in story["beats"])
    return ("🎙 <b>VOICE-OVER SCRIPT</b>  (about %d seconds)\n\n" % round(words / 2.4 + 2)
            + "\n\n".join(lines)
            + "\n\n<i>Bold = stress that word · ⏸ = short pause · ⏸⏸ = longer pause.\n"
              "Read it as one take, numbers included, at a relaxed talking pace. Quiet room, phone about "
              "a hand-span from your mouth. Send it here as a voice note.\n"
              "Reply 'fix: …' to change the script, or 'no' to skip this week.</i>")


def _plain(vo):
    t = re.sub(r"[⏸|]", " ", str(vo or "").replace("**", ""))
    return re.sub(r"\s+", " ", re.sub(r"\s+([.,!?;:])", r"\1", t)).strip()


# ------------------------------------------------------------------ 3. her voice note
def download_voice(file_id, out_path):
    import requests, config
    tok = config.get("TELEGRAM_BOT_TOKEN")
    r = requests.get(f"https://api.telegram.org/bot{tok}/getFile", params={"file_id": file_id}, timeout=30).json()
    path = r["result"]["file_path"]
    data = requests.get(f"https://api.telegram.org/file/bot{tok}/{path}", timeout=120).content
    open(out_path, "wb").write(data)
    return out_path


def _measure(path):
    """Loudness (LUFS) and true peak of the RAW recording."""
    out = subprocess.run([ffmpeg_bin(), "-hide_banner", "-i", path, "-af", "ebur128=peak=true", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    lufs = re.findall(r"I:\s+(-?[\d.]+) LUFS", out)
    peak = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", out)
    return (float(lufs[-1]) if lufs else -70.0), (float(peak[-1]) if peak else -70.0)


def clean_voice(raw, out_wav):
    """Studio clean-up: cut rumble, reduce background hiss, even out the level to -16 LUFS
    (LinkedIn/podcast loudness), trim dead air at the start and end."""
    af = ("highpass=f=80,afftdn=nf=-28,"
          "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.15,"
          "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.3,areverse,"
          "loudnorm=I=-16:TP=-1.5:LRA=11")
    subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-i", raw, "-af", af, "-ac", "1", "-ar", "44100", out_wav],
                   check=True)
    return out_wav


def transcribe(wav):
    """Word-level timestamps with faster-whisper (installed on first use)."""
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        subprocess.run(["pip", "install", "-q", "faster-whisper"], check=True)
        from faster_whisper import WhisperModel
    import numpy as np
    raw = subprocess.run([ffmpeg_bin(), "-loglevel", "error", "-i", wav, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
    model = WhisperModel(os.environ.get("WHISPER_MODEL", "base.en"), device="cpu", compute_type="int8")
    segs, _ = model.transcribe(audio, word_timestamps=True, vad_filter=True)
    words = []
    for s in segs:
        for w in s.words or []:
            words.append({"w": w.word.strip(), "start": w.start, "end": w.end})
    return words, len(audio) / 16000


def _tok(s):
    s = re.sub(r"[^a-z0-9' ]", " ", str(s).lower())
    return [t for t in s.split() if t and not NUM.search(t)]      # numbers are said in many ways; align on words


def align(story, words, audio_len):
    """Where does she START each beat? Match the script to the transcript word by word."""
    script, owner = [], []
    for i, b in enumerate(story["beats"]):
        for t in _tok(_plain(b["vo"])):
            script.append(t); owner.append(i)
    heard, times = [], []
    for w in words:
        for t in _tok(w["w"]):
            heard.append(t); times.append(w["start"])
    sm = difflib.SequenceMatcher(a=script, b=heard, autojunk=False)
    match = {}
    for a, b, n in sm.get_matching_blocks():
        for k in range(n):
            match[a + k] = b + k
    n = len(story["beats"])
    starts = [None] * n
    for si, beat in enumerate(owner):
        if starts[beat] is None and si in match:
            starts[beat] = times[match[si]]
    starts[0] = 0.0
    for i in range(1, n):                     # a beat she skipped or slurred: share the gap evenly
        if starts[i] is None or starts[i] <= starts[i - 1]:
            j = next((k for k in range(i + 1, n) if starts[k] and starts[k] > starts[i - 1]), None)
            end = starts[j] if j else audio_len
            gap = (end - starts[i - 1]) / ((j or n) - i + 1)
            starts[i] = starts[i - 1] + gap
    starts = [max(0.0, s - 0.15) if k else 0.0 for k, s in enumerate(starts)]
    durs = [float(max(1.4, (starts[k + 1] if k + 1 < n else audio_len + 0.4) - starts[k])) for k in range(n)]
    coverage = len(match) / max(1, len(script))
    per_beat = [sum(1 for si, o in enumerate(owner) if o == i and si in match) /
                max(1, sum(1 for o in owner if o == i)) for i in range(n)]
    return durs, coverage, per_beat, _word_timing(story, words, starts, durs)


def _word_timing(story, words, starts, durs):
    """For every subtitle word: when she says it (seconds from the beat's start), and for every
    beat: when the key word/number is said, so the focus lands on her word, not on a timer."""
    heard = [(re.sub(r"[^a-z0-9]", "", w["w"].lower()), w["start"]) for w in words]
    out_words, focus = [], []
    for i, b in enumerate(story["beats"]):
        a, d = starts[i], durs[i]
        inbeat = [(t, ts - a) for t, ts in heard if a - 0.2 <= ts < a + d]
        ws = _plain(b["vo"]).split(" ")
        times, j = [], 0
        for w in ws:                                   # walk her words in order, matching each script word
            key = re.sub(r"[^a-z0-9]", "", w.lower())
            hit = next((k for k in range(j, min(len(inbeat), j + 4)) if key and inbeat[k][0] == key), None)
            if hit is not None:
                times.append(max(0.0, inbeat[hit][1])); j = hit + 1
            else:
                times.append(None)
        known = [(k, t) for k, t in enumerate(times) if t is not None]
        for k in range(len(times)):                    # fill the gaps (numbers, misheard words) by interpolation
            if times[k] is None:
                before = [(kk, t) for kk, t in known if kk < k]
                after = [(kk, t) for kk, t in known if kk > k]
                if before and after:
                    (k0, t0), (k1, t1) = before[-1], after[0]
                    times[k] = t0 + (t1 - t0) * (k - k0) / (k1 - k0)
                elif before:
                    times[k] = before[-1][1] + 0.35 * (k - before[-1][0])
                else:
                    times[k] = 0.2 + 0.4 * k
        out_words.append([round(float(min(t, d)), 2) for t in times])
        v = b.get("visual") or {}
        keys = set()
        for src in (v.get("highlight"), v.get("callout"), str(v.get("value", "")).split(".")[0]):
            keys |= {re.sub(r"[^a-z0-9]", "", x.lower()) for x in str(src or "").split()}
        for bold in re.findall(r"\*\*(.+?)\*\*", b["vo"]):     # the stressed word is the natural focus moment
            keys |= {re.sub(r"[^a-z0-9]", "", x.lower()) for x in bold.split()[:1]}
        if v.get("type") == "steps" and isinstance(v.get("highlight"), int) and v.get("items"):
            keys |= {re.sub(r"[^a-z0-9]", "", x.lower()) for x in str(v["items"][min(v["highlight"], len(v["items"]) - 1)]).split() if len(x) > 4}
        if v.get("type") == "compare":
            side = v.get(v.get("highlight")) or {}
            keys |= {re.sub(r"[^a-z0-9]", "", x.lower()) for x in str(side.get("label", "")).split()[:2]}
        keys.discard("")
        hit = next((times[k] for k, w in enumerate(ws) if re.sub(r"[^a-z0-9]", "", w.lower()) in keys), None)
        focus.append(round(float(min(0.8, max(0.25, (hit / d) if hit is not None and d else 0.5))), 3))
    return {"durs": [round(x, 3) for x in durs], "focus": focus, "words": out_words}


def grade(raw_path, clean_wav, story, words, audio_len):
    """0-100 with plain reasons. Redo under REDO_BELOW."""
    import numpy as np
    lufs, peak = _measure(raw_path)
    durs, coverage, per_beat, timing = align(story, words, audio_len)
    spoken = len(words)
    wpm = 60 * spoken / max(audio_len, 1)
    gaps = [b["start"] - a["end"] for a, b in zip(words, words[1:])]
    long_gaps = [g for g in gaps if g > 2.5]
    # noise: quietest 10% of 50 ms frames vs the speech frames, on the RAW file
    raw = subprocess.run([ffmpeg_bin(), "-loglevel", "error", "-i", raw_path, "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(float) / 32768
    fr = [np.sqrt(np.mean(x[i:i + 800] ** 2)) + 1e-9 for i in range(0, max(0, len(x) - 800), 800)]
    fr = sorted(fr) or [1e-9]
    snr = 20 * np.log10(np.mean(fr[-len(fr) // 3:]) / np.mean(fr[:max(1, len(fr) // 10)]))
    score, why = 100, []
    if coverage < 0.92:
        score -= min(40, int((0.92 - coverage) * 120))
        missing = [str(i + 1) for i, p in enumerate(per_beat) if p < 0.5]
        why.append("some lines didn't match the script" + (f" (beat {', '.join(missing)})" if missing else ""))
    if snr < 12:
        score -= 25; why.append("a lot of background noise")
    elif snr < 18:
        score -= 10; why.append("some background noise")
    if lufs < -35:
        score -= 15; why.append("recording is very quiet (hold the phone closer)")
    if peak > -0.3:
        score -= 15; why.append("it clips/distorts in places (hold the phone a little further away)")
    if wpm > 185:
        score -= 15; why.append(f"a bit fast ({int(wpm)} words a minute; aim for 140-170)")
    elif wpm < 100:
        score -= 10; why.append(f"a bit slow ({int(wpm)} words a minute)")
    if long_gaps:
        score -= 10; why.append(f"{len(long_gaps)} long silence(s) in the middle")
    return {"score": max(0, score), "reasons": why, "coverage": round(coverage, 2), "snr_db": round(float(snr), 1),
            "lufs": lufs, "peak": peak, "wpm": int(wpm), "durations": [round(d, 3) for d in durs], "timing": timing}


# ------------------------------------------------------------------ orchestration (called by job2)
def make_and_send_script(item_id, angle):
    """Saturday morning: story + silent preview + script to Telegram; waits for the voice note."""
    from src import state, blobstore
    from src.notify import tg_send, tg_html, tg_video
    from src.story_video import render_story
    story = write_story(angle)
    assert len(story["beats"]) >= 3, "story came back with fewer than 3 beats"
    story["caption"] = _tidy_caption(story.get("caption", ""), angle)
    story["first_comment"] = _first_comment(story, angle)
    preview = f"data/output/{item_id}_preview.mp4"
    render_story(story, preview)
    state.set_stage(item_id, "video_script", story=story, voice_file_id=None, script_sent=time.time())
    tg_send(f"🎬 VIDEO SATURDAY  (#{item_id})\n\nTopic: {angle.get('headline')}\n\n"
            f"CAPTION:\n{story['caption']}")
    tg_video(preview, "Silent preview of the animation (your voice sets the final timing).")
    tg_html(script_html(story))
    if story.get("_quality_notes"):
        tg_send("ℹ️ " + "; ".join(story["_quality_notes"]))


def _first_comment(story, angle):
    """Sources behind the story (+ one on-topic extra), built while the research is at hand."""
    try:
        from src.jobs.job2_draft import build_first_comment
        from src import context as ctx
        from src.llm import chat_json
        b = ctx.brief(angle, chat_json=chat_json)
        return build_first_comment({"caption": story.get("caption", ""), "context": b}, angle.get("research"))
    except Exception as ex:
        print(f"  WARN first comment failed: {ex}")
        return ""


def _tidy_caption(cap, angle):
    try:
        from src.write import tidy_caption
        from src import context as ctx
        from src.llm import chat_json
        d = {"format": "text", "caption": cap}
        d = tidy_caption(d)
        d = ctx.ensure(d, ctx.brief(angle, chat_json=chat_json), chat_json)
        return d["caption"]
    except Exception as ex:
        print(f"  WARN caption tidy failed: {ex}")
        return cap


def finish(item_id):
    """Her voice note arrived: clean, grade, sync, render, send for approval."""
    from src import state, blobstore
    from src.notify import tg_send, tg_video
    from src.story_video import render_story
    item = state.load(item_id)
    story = item["story"]
    tmp = tempfile.mkdtemp()
    if not item.get("voice_file_id"):            # no voice by the deadline: captions-only cut, never skip the day
        final = f"data/output/{item_id}_final.mp4"
        render_story(story, final, None, audio_wav=None)
        fid = blobstore.blob_upload(final, f"videos/{item_id}.mp4")
        from src import schedule
        slot = schedule.slot()
        publish_at = max(time.time() + 10 * 60, slot.timestamp() if slot else 0)
        deck = {"format": "video", "caption": story["caption"], "playbook": "video-story",
                "first_comment": story.get("first_comment", ""), "written_by": (item.get("deck") or {}).get("written_by", "")}
        state.set_stage(item_id, "video_ready", deck=deck, visual_ids=[fid], publish_at=publish_at, waiting=False)
        tg_video(final, "Captions-only video (no voice note arrived)")
        tg_send("⏰ Posts automatically at the slot unless you reply 'no'.")
        shutil.rmtree(tmp, ignore_errors=True)
        return "silent"
    raw = download_voice(item["voice_file_id"], os.path.join(tmp, "voice.oga"))
    clean = clean_voice(raw, os.path.join(tmp, "clean.wav"))
    words, audio_len = transcribe(clean)
    g = grade(raw, clean, story, words, audio_len)
    print(f"  voice grade: {g}")
    verdict = ("✅ great" if g["score"] >= 80 else "👍 good" if g["score"] >= 70
               else "🙂 usable" if g["score"] >= REDO_BELOW else "❌ please redo")
    detail = ("\n• " + "\n• ".join(g["reasons"])) if g["reasons"] else ""
    if g["score"] < REDO_BELOW:
        state.set_stage(item_id, "video_script", voice_file_id=None, voice_grade=g)
        tg_send(f"🎙 Voice grade: {g['score']}/100 {verdict}{detail}\n\nPlease record it once more and send the voice note.")
        return "redo"
    tg_send(f"🎙 Voice grade: {g['score']}/100 {verdict}{detail}\n\nCleaned it up (noise, level) and synced the "
            f"animation to your pace. Rendering the final video, ~2 min…")
    final = f"data/output/{item_id}_final.mp4"
    render_story(story, final, g["timing"], audio_wav=clean)
    fid = blobstore.blob_upload(final, f"videos/{item_id}.mp4")
    from src import schedule
    slot = schedule.slot()
    publish_at = max(time.time() + AUTO_POST_MIN * 60, slot.timestamp() if slot else 0)
    deck = {"format": "video", "caption": story["caption"], "playbook": "video-story",
            "first_comment": story.get("first_comment", ""),
            "written_by": (item.get("deck") or {}).get("written_by", "")}
    state.set_stage(item_id, "video_ready", deck=deck, visual_ids=[fid], voice_grade=g, publish_at=publish_at)
    tg_video(final, "Final video")
    when = time.strftime("%H:%M", time.gmtime(publish_at + 5.5 * 3600))
    tg_send(f"CAPTION:\n{story['caption']}\n\n"
            + (f"💬 FIRST COMMENT (posted ~90 s after the video):\n{deck['first_comment']}\n\n" if deck["first_comment"] else "")
            + f"⏰ Posts automatically at {when} IST (the best Saturday slot) unless you reply.\n"
            "'post now' = publish immediately · 'ok' = keep the slot · 'redo voice' = record again · "
            "'caption: …' = change the caption · 'no' = skip")
    shutil.rmtree(tmp, ignore_errors=True)
    if publish_at - time.time() > 35 * 60:     # a later slot: the clock (every 30 min) posts it, no runner waits for hours
        state.set_stage(item_id, "video_ready", waiting=False)
        return "scheduled"
    state.set_stage(item_id, "video_ready", waiting=True)
    # wait here for her reply, and post on the dot when the time comes
    while time.time() < publish_at:
        time.sleep(30)
        cur = state.load(item_id)
        if not cur or cur["stage"] != "video_ready" or abs(float(cur.get("publish_at") or 0) - publish_at) > 1:
            return "handled"            # she replied: posted, redo, skipped, or a new recording
    state.set_stage(item_id, "approved", auto_approved=True)
    tg_send("⏰ No reply in 30 min, posting the video now.")
    from src.jobs import job3_publish
    live = (os.environ.get("LIVE_POSTING") or "true").lower() in ("1", "true", "yes", "live")
    job3_publish.run(item_id, dry_run=not live)
    return "posted"
