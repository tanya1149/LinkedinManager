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
from src.notify import tg_send, send_gate1, send_gate2
from src.gh_trigger import trigger
from src.telegram_bot import interpret_reply, handle_reply, pending_item

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"

NEW_CMDS = ("/new", "/propose")

# every stage that counts as "in flight" (i.e. not finished), furthest-along first
# so a stuck/advanced item is found before an earlier one.
NONTERMINAL = ("approved", "drafted", "drafted_notified", "revising",
               "topic_approved", "proposed_notified", "proposed")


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


@functions_framework.http
def telegram_webhook(request):
    print("🚨 ALERT: Webhook was triggered by a message!", flush=True)
    # 1) authenticate: only Telegram knows the secret_token we set via setWebhook
    if request.headers.get(SECRET_HEADER) != config.get("TELEGRAM_WEBHOOK_SECRET"):
        return ("forbidden", 403)

    update = request.get_json(silent=True) or {}
    update_id = update.get("update_id")
    msg = update.get("message") or update.get("edited_message") or {}
    text = msg.get("text", "")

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
            else:
                tg_send(f"Item is in '{it['stage']}' — nothing to retry.")
            return ("", 200)

        # /restart — same item id, keep the topic, WIPE the draft + feedback, re-draft clean.
        if cmd == "/restart":
            it = current_item()
            if not it:
                tg_send("Nothing in flight to restart.")
            elif it["stage"] in ("proposed", "proposed_notified"):
                tg_send("This topic hasn't been drafted yet — reply 'ok' to draft it, "
                        "send feedback to revise, or /new for a different topic.")
            else:
                state.set_stage(it["id"], "topic_approved", feedback_log=[], deck=None)
                trigger("job2", item_id=it["id"])
                tg_send("♻️ Restarting this topic with a clean draft — back shortly.")
            return ("", 200)

        # ---------------- NORMAL GATE FLOW ----------------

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