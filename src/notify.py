"""src/notify.py — Telegram I/O + gate renderers.

Extracted from telegram_bot.py so BOTH the webhook handler and the cloud jobs
can send messages without importing the (now optional) polling loop.

This is a leaf module: it imports only config + blobstore, never the conductor
or the webhook, so there are no import cycles.
"""
import os
import requests
import config
from src import blobstore

API = lambda m: f"https://api.telegram.org/bot{config.get('TELEGRAM_BOT_TOKEN')}/{m}"
CHAT = lambda: config.get("TELEGRAM_CHAT_ID")

REJECT = {"no", "n", "reject", "skip", "kill", "drop"}


# ---- telegram I/O ----
def tg_send(text, silent=False):
    response = requests.post(API("sendMessage"),
                  json={"chat_id": CHAT(), "text": text, "disable_notification": bool(silent)}, timeout=30)
    print(f"Telegram API Response: {response.text}", flush=True)

def tg_html(text):
    """Message with <b>bold</b>/<i>italics</i> (used for the voice-over script)."""
    r = requests.post(API("sendMessage"), json={"chat_id": CHAT(), "text": text, "parse_mode": "HTML"}, timeout=30)
    if not r.ok:                                    # bad markup must never lose the message
        import re as _re
        tg_send(_re.sub(r"</?[bi]>", "", text))


def tg_video(path, caption=""):
    if not path or not os.path.exists(path):
        return
    with open(path, "rb") as f:
        requests.post(API("sendVideo"), data={"chat_id": CHAT(), "caption": caption[:1000],
                                              "supports_streaming": "true"},
                      files={"video": f}, timeout=180)


def tg_photo(path):
    if not path or not os.path.exists(path):
        return
    with open(path, "rb") as f:
        requests.post(API("sendPhoto"), data={"chat_id": CHAT()},
                      files={"photo": f}, timeout=60)


# ---- gate messages (now called by the JOBS, not the bot loop) ----
def send_gate1(item):
    """Single-angle Gate 1 — the legacy path for a bare 'proposed'/'proposed_notified'
    item (job1 now proposes a batch of 3 via send_gate1_set instead, but /retry and
    the resend escape hatch still need this for any item created outside that flow,
    e.g. state.create() called directly)."""
    a = item["angle"]
    tg_send(f"📋 GATE 1 — Topic Approval  (#{item['id']})\n\n"
            f"{a.get('headline','')}\n"
            f"{a.get('genre')} · {a.get('treatment')} · {a.get('playbook') or a.get('format')}\n"
            f"why: {a.get('why_now','')}\n"
            f"data: {a.get('data_hook','')}\n\n"
            "Reply: 'ok' to approve, 'no' to reject, or type changes to revise.")


def send_gate1_set(s):
    lines = [f"📋 GATE 1 — Strategist's top {len(s['candidates'])}, in priority order  (set #{s['id']})\n"]
    for i, a in enumerate(s["candidates"], 1):
        lines.append(
            f"{i}. {a['headline']}\n"
            f"   {a.get('playbook') or a.get('format')} · {a.get('genre')}\n"
            + (f"   🧠 why for you: {a['why_for_you']}\n" if a.get("why_for_you") else "")
            + (f"   🔄 {a['rotation']}\n" if a.get("rotation") else "")
            + (f"   my read: {a.get('my_read','')[:110]}\n" if a.get("my_read") else "")
            + f"   spark: {a.get('why_now','')[:70]}\n")
    try:
        from src import schedule
        p = schedule.plan_for()
        if p:
            if "video-story" in p["playbooks"]:
                lines.append(f"📅 Today: {p['label']} · you'll get a script to record as a voice note; the video posts "
                             "30 min after I send you the final cut. No reply in 30 min = I take #1.")
            else:
                lines.append(f"📅 Today: {p['label']} · goes live at {p['time']} IST. No reply in 30 min = I take #1.")
    except Exception:
        pass
    lines.append("Reply: a number (e.g. 2) to pick · '2 <changes>' to pick & revise · "
                 "'no' to reject all.")
    tg_send("\n".join(lines))

def parse_pick(text, n):
    """Return (index0, feedback) or ('reject', None) or (None, None) if unparseable."""
    t = text.strip().lower()
    if t in REJECT or t in ("no", "skip", "skip all", "none"):
        return "reject", None
    # leading number, optional trailing feedback
    import re
    m = re.match(r"^\s*([1-9])\b(.*)$", text.strip())
    if not m:
        return None, None
    idx = int(m.group(1)) - 1
    if idx >= n:
        return None, None
    feedback = m.group(2).strip(" ,.-:")
    return idx, (feedback or None)


def send_gate1_confirm(s):
    """Re-render the single picked-and-revised angle awaiting a final 'ok'
    (stage await_confirm). Shared by the reply handlers and /retry."""
    angle = s["candidates"][s["picked_index"]]
    tg_send(f"Revised #{s['picked_index']+1}:\n{angle['headline']}\n"
            f"{angle.get('genre')} · {angle.get('treatment')} · {angle.get('playbook') or angle.get('format')}\n"
            f"why: {angle.get('why_now','')[:80]}\n\nReply 'ok' to build, or more changes.")


def send_gate2(item):
    deck = item.get("deck") or {}
    ids = item.get("visual_ids") or []
    local = item.get("visual_paths") or []
    has_visual = bool(ids or local)
    header = f"📝 GATE 2 — Final Post  (#{item['id']})  [{deck.get('format')}]"
    pl = deck.get("poll") if deck.get("format") == "poll" else None
    tg_send(f"{header}\n\nCAPTION:\n{deck.get('caption','')}"
            + ("\n\n(visual below)" if has_visual else "")
            + (f"\n\n📊 POLL (runs 7 days): {pl.get('question','')}\n"
               + "\n".join(f"  ○ {o}" for o in pl.get("options", [])) if pl else ""))
    try:
        from src import schedule
        p = schedule.plan_for()
        if p:
            tg_send(f"⏰ Auto-publishes at {p['time']} IST unless you reply. 'ok' = schedule for that slot · "
                    "'post now' = publish immediately · any feedback = redraft · 'no' = drop it.")
    except Exception:
        pass
    if deck.get("written_by"):
        tg_send(f"✍️ Drafted by {deck['written_by']} · reply with changes to redraft (the redraft may use a different AI model)")
    cx = deck.get("context") or {}
    if cx:
        ok = not str(cx.get("checked", "")).startswith("STILL")
        tg_send(f"🧭 CONTEXT CHECK {'✅' if ok else '⚠️'}: is it clear what this is about?\n"
                f"Topic: {cx.get('topic','')}\nStory: {cx.get('context_line','')}"
                + ("" if cx.get("checked") == "clear" else f"\n({cx.get('checked')})"))
    pn = deck.get("panel") or {}
    if pn:
        tg_send(f"👥 READER PANEL: {pn.get('score')}/100 {'✅ hooked' if pn.get('passed') else '⚠️ weak'}"
                + "".join(f"\n• {k}: {v}" for k, v in (pn.get("notes") or {}).items()), silent=True)
    mt = {} if pn else (deck.get("mom_test") or {})
    if mt:
        verdict = "✅ passes" if mt.get("score", 0) >= 75 else "⚠️ still hard to read"
        tg_send(f"👩 MOM TEST: {mt.get('score')}/100 {verdict}"
                + ("".join(f"\n• {i}" for i in mt.get("issues", [])[:3]) if mt.get("issues") else ""))
    if deck.get("first_comment"):
        tg_send("💬 FIRST COMMENT (posted automatically right after publishing):\n\n"
                + deck["first_comment"] + "\n\n(Reply 'no first comment' to drop it for this post.)")
    srcs = deck.get("sources") or []
    if srcs:                                  # so you can check the facts before approving
        lines = [f"• {s_.get('publisher','')}: {s_.get('title','')[:70]}\n  {s_.get('url','')}" for s_ in srcs[:8]]
        tg_send("🔎 SOURCES READ FOR THIS POST:\n" + "\n".join(lines)
                + ("\n\nTip: put the main link in the first comment, not the post." ))
    else:
        tg_send("⚠️ No verified sources were found for this post. Check every number before approving.")
    if ids:                                   # portable path: fetch from repo blobstore
        for i, fid in enumerate(ids):
            ext = ".mp4" if str(fid).endswith(".mp4") else ".png"
            tmp = f"data/output/_gate2_{item['id']}_{i}{ext}"
            try:
                blobstore.blob_download(fid, tmp)
                tg_video(tmp, "Video") if ext == ".mp4" else tg_photo(tmp)
            except Exception as ex:
                tg_send(f"(couldn't fetch visual {i}: {ex})")
    else:                                     # local fallback (dev on your Mac)
        for p in local:
            tg_photo(p)
    tg_send("Reply: 'ok' to publish, 'no' to discard, or type changes to revise.")