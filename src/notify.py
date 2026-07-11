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


# ---- telegram I/O ----
def tg_send(text):
    response = requests.post(API("sendMessage"),
                  json={"chat_id": CHAT(), "text": text}, timeout=30)
    print(f"Telegram API Response: {response.text}", flush=True)

def tg_photo(path):
    if not path or not os.path.exists(path):
        return
    with open(path, "rb") as f:
        requests.post(API("sendPhoto"), data={"chat_id": CHAT()},
                      files={"photo": f}, timeout=60)


# ---- gate messages (now called by the JOBS, not the bot loop) ----
def send_gate1(item):
    a = item["angle"]
    tg_send(
        f"📋 GATE 1 — Topic & Angle  (#{item['id']})\n\n"
        f"Headline: {a.get('headline')}\n"
        f"Domain: {a.get('domain')}  |  Format: {a.get('format')}\n"
        f"Hook: {a.get('hook_type')}\n"
        f"Why now: {a.get('why_now')}\n"
        f"Data hook: {a.get('data_hook')}\n\n"
        f"Reply: 'ok' to build it, 'no' to skip, or type changes to revise.")


def send_gate2(item):
    deck = item.get("deck") or {}
    ids = item.get("visual_ids") or []
    local = item.get("visual_paths") or []
    has_visual = bool(ids or local)
    header = f"📝 GATE 2 — Final Post  (#{item['id']})  [{deck.get('format')}]"
    tg_send(f"{header}\n\nCAPTION:\n{deck.get('caption','')}"
            + ("\n\n(visual below)" if has_visual else ""))
    if ids:                                   # portable path: fetch from repo blobstore
        for i, fid in enumerate(ids):
            tmp = f"data/output/_gate2_{item['id']}_{i}.png"
            try:
                blobstore.blob_download(fid, tmp)
                tg_photo(tmp)
            except Exception as ex:
                tg_send(f"(couldn't fetch visual {i}: {ex})")
    else:                                     # local fallback (dev on your Mac)
        for p in local:
            tg_photo(p)
    tg_send("Reply: 'ok' to publish, 'no' to discard, or type changes to revise.")