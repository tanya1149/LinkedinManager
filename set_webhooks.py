"""set_webhook.py — register / inspect / remove the Telegram webhook.

Run ONCE after deploying the Cloud Function.

  # register (reads TELEGRAM_WEBHOOK_SECRET from your env/config)
  python set_webhook.py https://<region>-<project>.cloudfunctions.net/telegram-webhook

  python set_webhook.py --info      # show current webhook status
  python set_webhook.py --delete    # remove it (revert to local polling for dev)

IMPORTANT: the secret_token you register here MUST equal the
TELEGRAM_WEBHOOK_SECRET env var set on the Cloud Function, or every update is
rejected with 403. Set that env var first, then run this.
"""
import sys
import secrets
import requests
import config

API = lambda m: f"https://api.telegram.org/bot{config.get('TELEGRAM_BOT_TOKEN')}/{m}"


def set_hook(url, secret):
    r = requests.post(API("setWebhook"), json={
        "url": url,
        "secret_token": secret,
        "allowed_updates": ["message"],   # we only care about messages
        "drop_pending_updates": True,     # ignore anything queued during migration
    }, timeout=30)
    print(r.json())


def delete_hook():
    print(requests.post(API("deleteWebhook"),
                        json={"drop_pending_updates": False}, timeout=30).json())


def info():
    print(requests.get(API("getWebhookInfo"), timeout=30).json())


if __name__ == "__main__":
    if "--delete" in sys.argv:
        delete_hook()
    elif "--info" in sys.argv:
        info()
    else:
        if len(sys.argv) < 2:
            sys.exit("usage: python set_webhook.py <function-url>")
        url = sys.argv[1]
        secret = config.get("TELEGRAM_WEBHOOK_SECRET")
        if not secret:
            secret = secrets.token_urlsafe(32)
            print("No TELEGRAM_WEBHOOK_SECRET set. Generated one:\n  ", secret,
                  "\nStore it as TELEGRAM_WEBHOOK_SECRET on the Cloud Function"
                  " AND in your local env, then re-run this.")
            sys.exit(1)
        set_hook(url, secret)