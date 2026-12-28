"""Outside-GitHub alarm (28 Dec 2026): when GitHub refused to run the bot (minutes used up, a run
held for approval), no job started, so no job could send an alert, and two days were missed in
silence. This check runs on Render, woken every 30 minutes by the Apps Script in Tanya's Gmail,
so it still works when GitHub runs nothing."""
import datetime, time
import requests
import config

BLOCKED_SECS = 20          # a run that 'fails' this fast never got a machine


def github_problem():
    repo = config.get("GH_REPO") or "tanya1149/LinkedinManager"
    h = {"Accept": "application/vnd.github+json"}
    if config.get("GH_PAT"):
        h["Authorization"] = "Bearer " + config.get("GH_PAT")
    runs = requests.get(f"https://api.github.com/repos/{repo}/actions/runs", params={"per_page": 6},
                        headers=h, timeout=20).json().get("workflow_runs", [])
    done = [r for r in runs if r.get("status") == "completed"][:3]
    if any(r.get("conclusion") == "action_required" for r in done[:2]):
        return (f"a GitHub run is waiting for your approval: {done[0].get('html_url')} "
                "(open it and click 'Approve and run')")
    def secs(r):
        a = datetime.datetime.fromisoformat(r["run_started_at"].replace("Z", "+00:00"))
        b = datetime.datetime.fromisoformat(r["updated_at"].replace("Z", "+00:00"))
        return (b - a).total_seconds()
    quick = [r for r in done if r.get("conclusion") == "failure" and secs(r) < BLOCKED_SECS]
    if len(done) >= 2 and len(quick) >= 2:
        return ("GitHub is refusing to start the bot's runs (they fail in seconds without a machine). "
                "Usually the free Actions minutes are used up: check github.com/settings/billing")
    return None


def check():
    """Alert on Telegram (at most every 3 hours) when GitHub can't run the bot, or today's post is late."""
    from src import state, schedule
    from src.notify import tg_send
    meta = state.load_raw("__health__") or {"id": "__health__", "stage": "meta"}
    if time.time() - float(meta.get("last_alert") or 0) < 3 * 3600:
        return "quiet"
    problem = None
    try:
        problem = github_problem()
    except Exception as ex:
        print(f"  health: GitHub check failed: {ex}")
    if not problem:
        try:
            from src.scheduler import _posted_today
            slot = schedule.slot()
            now = schedule.now()
            if slot and now > slot + datetime.timedelta(minutes=90) and now.hour < 23 and not _posted_today():
                problem = f"today's post ({schedule.plan_for()['label']}) is still not live, 90 minutes after the slot"
        except Exception as ex:
            print(f"  health: post check failed: {ex}")
    if not problem:
        return "ok"
    meta.update(last_alert=time.time(), last_problem=problem)
    state.save_raw(meta)
    tg_send("🚨 Bot health: " + problem + ".\nThe post can't go out until this is fixed. Ask Claude if unsure.")
    return "alerted: " + problem
