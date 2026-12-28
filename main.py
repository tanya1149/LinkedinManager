"""main.py — Telegram webhook handler (GCP Cloud Functions Gen2 / Cloud Run).

Deploy target for the serverless refactor. Replaces telegram_bot.main()'s polling
loop. Telegram POSTs each reply here; we handle exactly one update and return 200.

Entry point: telegram_webhook  (gcloud --entry-point=telegram_webhook)

Runs identically on Cloud Functions, Cloud Run, or locally:
    functions-framework --target=telegram_webhook --debug
"""
import time
import functions_framework
import config
from src import state, sheets
from src.notify import tg_send, send_gate1, send_gate2, send_gate1_set, send_gate1_confirm
from src.gh_trigger import trigger
from src.telegram_bot import (interpret_reply, handle_reply, pending_item,
                              handle_set_reply, handle_confirm_reply)

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"

NEW_CMDS = ("/new", "/propose")

# every stage that counts as "in flight" (i.e. not finished), furthest-along
# first so a stuck/advanced item is found before an earlier one. Shared with
# job1_propose.py's in-flight lock — see state.INFLIGHT_STAGES.
NONTERMINAL = state.INFLIGHT_STAGES


_LAST_TICK = 0.0


def _live():
    return str(config.get("LIVE_POSTING") or "").lower() in ("1", "true", "yes", "live")


def _chat_ok(msg):
    return str(msg.get("chat", {}).get("id")) == str(config.get("TELEGRAM_CHAT_ID"))


def current_item():
    """The single in-flight item, whether waiting at a gate OR stuck mid-job
    (topic_approved/approved after a failed job). Unlike pending_item(), this
    sees the non-gate stages, which is what makes /retry and /restart possible."""
    for st in NONTERMINAL:
        items = state.list_by_stage(st)
        if items:
            return max(items, key=lambda x: x.get("updated", 0))
    return None


def _already_processed(update_id):
    """Telegram retries deliveries until it gets a 200, so the same update can
    arrive twice. Reject anything we've already seen. State lives in a reserved
    State-tab row (stage='meta' so it never shows up in proposed/drafted lists)."""
    meta = sheets.state_get("__wh_last__") or {}
    if update_id is not None and update_id <= meta.get("last_update_id", 0):
        return True
    sheets.state_put({"id": "__wh_last__", "stage": "meta",
                      "updated": time.time(), "last_update_id": update_id})
    return False


def _understand(text, cmd):
    """Free-form replies -> a simple gate command (pick / ok / no / feedback), and any
    'from now on...' preference saved as a standing rule. Returns (None, None) if fully handled."""
    from src.intent import understand, to_command
    from src import guidelines
    pending_set = state.pending_set_or_confirm()
    item = None if pending_set else pending_item()
    if pending_set:
        stage = pending_set["stage"]
        n = len(pending_set.get("candidates", []))
        ctx = "Options:\n" + "\n".join(f"{i+1}. {a.get('headline','')}"
                                        for i, a in enumerate(pending_set.get("candidates", [])))
    elif item:
        stage = "drafted" if str(item.get("stage", "")).startswith("drafted") else "await_confirm"
        n = 0
        ctx = "Current draft starts: " + str((item.get("deck") or {}).get("caption", ""))[:300]
    else:
        stage, n, ctx = "idle", 0, ""
    # quick edit at Gate 2: drop the automatic first comment without redrafting the post
    import re as _re
    if stage == "drafted" and item and _re.search(r"\b(no|skip|without|drop|remove)\b.{0,12}\bfirst comment\b", text, _re.I):
        deck = dict(item.get("deck") or {}, first_comment="")
        state.set_stage(item["id"], item["stage"], deck=deck)
        tg_send("👍 No first comment for this post. Reply 'ok' to publish.")
        return None, None
    intent = understand(text, stage, n, ctx)
    if intent.get("action") == "simple":
        return text, cmd
    if intent.get("action") == "metrics":
        from src.performance import record_from_text
        tg_send(record_from_text(text))
        return None, None
    if intent.get("guideline"):
        guidelines.add(intent["guideline"], intent.get("scope") or "all", text)
        tg_send(f"📌 Saved for all future posts ({intent.get('scope') or 'all'}):\n{intent['guideline']}")
    if intent.get("action") == "new" and stage == "idle":
        trigger("job1"); tg_send("🆕 Fetching fresh topics — back in a few minutes.")
        return None, None
    new_text = to_command(intent, stage) if stage != "idle" else None
    if new_text is None:
        if not intent.get("guideline"):
            tg_send(intent.get("reply") or ("Which number? Reply e.g. '2' or '2 but make it about X'."
                                            if stage == "proposed_set" else "Got it."))
        return None, None
    if intent.get("reply"):
        tg_send("🤖 " + intent["reply"])
    return new_text, new_text.strip().lower()


@functions_framework.http
def telegram_webhook(request):
    # cron-job.org clock: GET /?tick=1 at fixed times. It needs no secret because a tick can
    # only do what is already due by the schedule (and nothing twice); it is throttled so a
    # flood of calls can't burn the Google Sheets quota.
    if request.args.get("tick") is not None or request.headers.get("X-Tick-Secret"):
        global _LAST_TICK
        if time.time() - _LAST_TICK < 120:
            return ("tick: throttled", 200)
        _LAST_TICK = time.time()
        out = ""
        try:
            from src.scheduler import tick
            out = f"tick: {tick(trigger, live=_live())}"
        except Exception as ex:
            print(f"tick failed: {ex}", flush=True)
            out = f"tick error: {ex}"
        try:                                  # alarm that works even when GitHub runs nothing
            from src.health import check
            out += f" | health: {check()}"
        except Exception as ex:
            print(f"health failed: {ex}", flush=True)
        return (out, 200)
    # LinkedIn comment emails, forwarded by the Apps Script watcher in Tanya's inbox
    if request.args.get("comment") is not None:
        secret = config.get("COMMENT_HOOK_SECRET")
        if not secret or request.headers.get("X-Comment-Secret") != secret:
            return ("forbidden", 403)
        try:
            from src.comment_reply import handle
            return (handle(request.get_json(silent=True) or {}), 200)
        except Exception as ex:
            print(f"comment hook failed: {ex}", flush=True)
            try:
                tg_send(f"⚠️ Auto-reply failed on a new comment: {str(ex)[:150]}")
            except Exception:
                pass
            return ("error", 200)
    print("webhook: Telegram message received", flush=True)
    # 1) authenticate: only Telegram knows the secret_token we set via setWebhook
    if request.headers.get(SECRET_HEADER) != config.get("TELEGRAM_WEBHOOK_SECRET"):
        return ("forbidden", 403)

    update = request.get_json(silent=True) or {}
    update_id = update.get("update_id")
    msg = update.get("message") or update.get("edited_message") or {}
    text = msg.get("text", "")

    # 1b) Video Saturday: a voice note (or audio file) is Tanya's voice-over
    voice = msg.get("voice") or msg.get("audio") or (
        msg.get("document") if str((msg.get("document") or {}).get("mime_type", "")).startswith("audio") else None)
    if voice and _chat_ok(msg):
        if _already_processed(update_id):
            return ("", 200)
        try:
            waiting = state.list_by_stage("video_script") + state.list_by_stage("video_ready")
            if waiting:
                it = waiting[0]
                state.set_stage(it["id"], "voice_received", voice_file_id=voice["file_id"], publish_at=None)
                trigger("job2", item_id=it["id"])
                tg_send("🎙 Got your voice note. Cleaning it up, grading it and syncing the animation (~4 min)…")
            else:
                tg_send("Thanks! But no video is waiting for a voice-over right now.")
        except Exception as ex:
            tg_send(f"⚠️ Couldn't take the voice note: {ex}")
        return ("", 200)

    # 1c) LinkedIn analytics export (.xlsx) -> numbers into the Published tab
    doc = msg.get("document") or {}
    if str(doc.get("file_name", "")).lower().endswith(".xlsx") and _chat_ok(msg):
        if _already_processed(update_id):
            return ("", 200)
        try:
            from src import performance
            path = performance.download_tg_file(doc["file_id"], "/tmp/linkedin_export.xlsx")
            tg_send(performance.record_from_export(path))
            if any(ch.isdigit() for ch in msg.get("caption", "")):   # typed numbers with the file
                tg_send(performance.record_from_text(msg["caption"]))
        except Exception as ex:
            tg_send(f"⚠️ Couldn't read that export: {ex}")
        return ("", 200)

    # 2) ignore non-text updates and anything not from the owner's chat
    if not text or not _chat_ok(msg):
        return ("", 200)

    # 3) drop duplicate deliveries
    if _already_processed(update_id):
        return ("", 200)

    # 4) do the work. Always 200 afterwards so Telegram doesn't retry-storm;
    #    surface failures to the chat instead.
    try:
        cmd = text.strip().lower()

        # ---------------- MANUAL COMMANDS (work regardless of gate state) ----------------

        # /new — reject whatever is in flight, then propose a brand-new topic.
        if cmd in NEW_CMDS:
            it = current_item()
            if it:
                state.set_stage(it["id"], "rejected")
                trigger("job1")
                tg_send("🆕 Rejected the current thread — proposing a fresh topic, back in ~1 min.")
            else:
                trigger("job1")
                tg_send("🆕 Proposing a fresh topic — back in ~1 min.")
            return ("", 200)

        # /autoreply on|off, and 'undo' for the last automatic comment reply
        if cmd.startswith("/autoreply"):
            from src.comment_reply import set_enabled
            tg_send(set_enabled("off" not in cmd))
            return ("", 200)
        if cmd in ("undo", "/undo"):
            from src.comment_reply import undo_last
            tg_send(undo_last())
            return ("", 200)

        # /metrics — post numbers whenever Tanya feels like it (nothing ever waits for this).
        #   "/metrics"                       -> how to
        #   "/metrics Nvidia poll 3k impressions, 40 comments" -> mapped to the right post
        #   attach LinkedIn's .xlsx export (any caption)        -> handled above as a document
        if cmd.startswith(("/metrics", "/stats")):
            rest = text.split(None, 1)[1] if len(text.split(None, 1)) > 1 else ""
            if any(ch.isdigit() for ch in rest):
                from src.performance import record_from_text
                tg_send(record_from_text(rest))
            else:
                from src.performance import summary
                tg_send(summary())
            return ("", 200)

        # /retry — resume the step that broke, keeping the item, its angle, and its feedback.
        if cmd == "/retry":
            it = current_item()
            if not it:
                tg_send("Nothing in flight to retry.")
            elif it["stage"] == "topic_approved":
                trigger("job2", item_id=it["id"])
                tg_send("🔁 Retrying the draft (job2) — back shortly.")
            elif it["stage"] == "approved":
                trigger("job3", item_id=it["id"], live=_live())
                tg_send("🔁 Retrying publish (job3) — back shortly.")
            elif it["stage"] in ("proposed", "proposed_notified"):
                send_gate1(it)     # nothing failed — just re-show the gate
            elif it["stage"] in ("drafted", "drafted_notified"):
                send_gate2(it)
            elif it["stage"] == "proposed_set":
                send_gate1_set(it)
            elif it["stage"] == "await_confirm":
                send_gate1_confirm(it)
            else:
                tg_send(f"Item is in '{it['stage']}' — nothing to retry.")
            return ("", 200)

        # /restart — same item id, keep the topic, WIPE the draft + feedback, re-draft clean.
        if cmd == "/restart":
            it = current_item()
            if not it:
                tg_send("Nothing in flight to restart.")
            elif it["stage"] in ("proposed", "proposed_notified", "proposed_set", "await_confirm"):
                tg_send("You haven't picked a topic yet — reply with a number to pick one, "
                        "send feedback to revise, or /new for a different set.")
            else:
                state.set_stage(it["id"], "topic_approved", feedback_log=[], deck=None)
                trigger("job2", item_id=it["id"])
                tg_send("♻️ Restarting this topic with a clean draft — back shortly.")
            return ("", 200)

        # reply helper: "reply to: <someone's comment>" -> 2 short replies in Tanya's voice
        if cmd.startswith(("reply to:", "reply:", "comment:")):
            from src.llm import chat_json
            comment = text.split(":", 1)[1].strip()
            out = chat_json("You write LinkedIn comment replies for Tanya, a sharp, warm growth strategist. Reply only JSON.",
                            f"Someone commented on her post:\n\"{comment}\"\n\nWrite 2 different replies (max 35 words each): "
                            "warm, specific to what they said, adds one small insight or asks a follow-up question so the "
                            "conversation continues. No hashtags, no 'Great point!'. Return JSON: {\"replies\":[\"...\",\"...\"]}",
                            temperature=0.8, role="creative", effort="low", max_tokens=800)
            reps = out.get("replies", [])[:2]
            tg_send("💬 Reply options (copy one):\n\n" + "\n\n".join(f"{i+1}. {r}" for i, r in enumerate(reps)))
            return ("", 200)

        # "post now" while a post is scheduled for later today
        if cmd in ("post now", "publish now", "post it now"):
            sched = state.list_by_stage("scheduled") + state.list_by_stage("video_ready")
            if sched:
                state.set_stage(sched[0]["id"], "approved")
                trigger("job3", item_id=sched[0]["id"], live=_live())
                tg_send("🚀 Publishing now.")
                return ("", 200)

        # ---------------- PLAIN-ENGLISH UNDERSTANDING ----------------
        # Free-form replies go through the AI: it works out the action (pick / approve /
        # revise / reject / new), and saves any "from now on..." preference as a standing rule.
        try:
            text, cmd = _understand(text, cmd)
        except Exception as ex:
            print(f"WARN understanding failed, using simple parser: {ex}", flush=True)
        if text is None:
            return ("", 200)

        # ---------------- NORMAL GATE FLOW ----------------

        # Batch-of-3 sets take priority — checked before the single-item gates.
        pending_set = state.pending_set_or_confirm()
        if pending_set:
            if cmd in ("resend", "?"):
                (send_gate1_confirm if pending_set["stage"] == "await_confirm"
                 else send_gate1_set)(pending_set)
                return ("", 200)
            if pending_set["stage"] == "proposed_set":
                handle_set_reply(pending_set, text, live=_live())
            else:
                handle_confirm_reply(pending_set, text)
            return ("", 200)

        item = pending_item()               # the single item waiting at a gate
        if not item:
            print("LOG: No item found, sending 'Nothing is waiting' message")
            tg_send("Nothing is waiting for approval right now. Send /new to propose one.")
            return ("", 200)

        # Escape hatch: "resend" or "?" re-sends the current gate as-is.
        if cmd in ("resend", "?"):
            cur = state.load(item["id"])
            (send_gate1 if cur["stage"] in ("proposed", "proposed_notified") else send_gate2)(cur)
            return ("", 200)

        result = handle_reply(item, interpret_reply(text), text, live=_live())

        # Gate 1 revise loops synchronously (stays 'proposed') -> show it now.
        if result == "resend":
            cur = state.load(item["id"])
            (send_gate1 if cur["stage"] in ("proposed", "proposed_notified") else send_gate2)(cur)

    except Exception as ex:
        tg_send(f"⚠️ Webhook error handling your reply: {ex}")

    return ("", 200)