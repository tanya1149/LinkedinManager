# LinkedIn Manager

An intelligent, mostly-autonomous LinkedIn content system. It researches trends from
multiple free sources, drafts posts in a defined voice, renders carousels/charts/stat-cards,
and publishes to LinkedIn — with two human approval checkpoints over Telegram before
anything goes out.

> **Status:** project was paused mid-build. See [Open Gaps](#open-gaps) before relying on
> it to run unattended — at minimum, expect expired credentials after any long pause
> (see that section).

---

## What it does

- Pulls trending topics from Google News, Hacker News, RSS feeds, and (optionally) Reddit —
  all configured from a Google Sheet, no code changes needed to add/remove sources.
- Picks 3 candidate angles per cycle, applying a senior-strategist analytical lens, tagged
  by genre (growth/finance/AI/VC/etc.) and treatment (teardown/comparison/contrarian/etc.).
  Never repeats a recent topic (theme-level dedup + genre rotation).
- **Gate 1 (Telegram):** sends the 3 candidates; reply with a number to pick one (optionally
  + free-text feedback to revise it first), or "no" to get a fresh set.
- Drafts the full post in-voice and renders the matching visual (text / stat-card / chart /
  9-image carousel) — picked automatically based on the topic, or steerable via feedback.
- **Gate 2 (Telegram):** sends the final caption + visual for approval before it's published.
- Publishes via the free LinkedIn API (text + up to 9 images), logs the result to a Google
  Sheet for future non-repetition and (planned) performance learning.
- Runs on GitHub Actions on a cron (free), so the heavy work doesn't depend on a laptop
  being on.

## Architecture (quick version)

```
Google Sheet  ←──────────────────────────────┐  (single source of truth: state,
  tabs: Sources | Backlog | Published |       │   backlog ideas, post history,
        Learnings | State                     │   learnings, trend queries)
       ▲                                      │
       │ read/write                           │ read/write
       │                                      │
Telegram (approvals)  ────trigger via────▶  GitHub Actions (job1 / job2 / job3)
                         GitHub API           - fire-and-exit, cron-scheduled
                                               - does all the heavy lifting
                                                 (LLM calls, rendering, publishing)
```

Images render as PNGs and are committed to this repo's `visuals/` folder (a service
account has no Google Drive storage quota, so Drive wasn't usable — the repo is the
image store instead).

Full design history and decision log: see `context.md` in this repo.

---

## Setup

### 1. Clone and install
```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
playwright install chromium
```

### 2. Environment variables
Copy `.env.example` to `.env` and fill in:
```
LINKEDIN_CLIENT_ID, LINKEDIN_CLIENT_SECRET, LINKEDIN_ACCESS_TOKEN,
LINKEDIN_REFRESH_TOKEN, LINKEDIN_PERSON_URN,
LLM_API_KEY                      (Groq — console.groq.com/keys)
GOOGLE_SHEETS_ID, GOOGLE_SA_JSON (raw service-account JSON, not a file path)
TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
GH_PAT, GH_REPO                  (fine-grained PAT: Actions + Contents read/write)
REDDIT_CLIENT_ID, REDDIT_CLIENT_SECRET   (optional — Reddit source is disabled by default)
```
Same keys must be added as **GitHub repo secrets** (Settings → Secrets and variables →
Actions) for the cloud jobs to run. `jobs.yml` passes them in at job level — never put
JSON secrets into a `.env`-writing step in CI; it breaks (see Open Gaps history in
`context.md` if curious why).

### 3. LinkedIn auth (one-time, or whenever the token expires)
```bash
python src/linkedin_auth.py
```
Opens a browser, you approve, tokens get saved to `.env`. Then:
```bash
python -m src.linkedin_client     # prints your LINKEDIN_PERSON_URN — add it to .env
```
To switch which LinkedIn account posts, see **`SWITCH_LINKEDIN_ACCOUNT.md`**.

### 4. Google Sheet
Create a Sheet with tabs: `Sources`, `Backlog`, `Published`, `Learnings`, `State`.
Share it with your service account's email (from the SA JSON, `client_email` field) as
Editor. Column layouts are documented in `context.md` §6.

### 5. Telegram bot
Message **@BotFather** → `/newbot` → get the token → put in `.env`. Message your new bot
once, then run `python -m src.telegram_bot --whoami` to get your chat ID.

---

## Credential health checklist

Everything in `.env` / GitHub Secrets that can go stale, how to notice, and how to fix it.
Check this first whenever something that used to work suddenly doesn't — most failures in
this project have turned out to be one row in this table.

| Credential | Expires? | How to check | How to fix |
|---|---|---|---|
| `LINKEDIN_ACCESS_TOKEN` | ~60 days, **no auto-refresh** (this app was never issued a refresh token) | Any LinkedIn call returns 401 | `python src/linkedin_auth.py`, then update **both** `.env` and GitHub Secrets. See `SWITCH_LINKEDIN_ACCOUNT.md` (same steps work for "refresh the current account," not just switching). |
| `GH_PAT` (fine-grained GitHub token) | Yes — whatever expiry you set when creating it (30–90 days is typical) | `python -c "from src.gh_trigger import trigger; trigger('job1')"` fails with 401/403 | Fine-grained tokens can't be "renewed" — generate a brand new one at GitHub → Settings → Developer settings → Fine-grained tokens, with Contents + Actions read/write. Update `.env` + GitHub Secrets. |
| `LLM_API_KEY` (Groq) | No fixed expiry, but **can be revoked** (Groq auto-revokes keys it detects leaked, e.g. committed to a public repo) | `python -m src.llm` returns 401 | Regenerate at console.groq.com/keys. Confirm the repo is **private** so this doesn't recur. |
| Groq model name (`MODEL` in `src/llm.py`) | Not a credential, but Groq **deprecates models on a schedule** | LLM calls return **404** (not 401) — this is the tell that distinguishes it from a bad key | Check console.groq.com/docs/deprecations for the current recommended model and update `MODEL`. |
| `GOOGLE_SA_JSON` (service account) | Doesn't expire on a timer, but can be silently revoked/deleted in Google Cloud Console | `python -m src.sheets` throws an auth error | Google Cloud Console → IAM & Admin → Service Accounts → your account → Keys → generate a new key, replace the secret. |
| `TELEGRAM_BOT_TOKEN` | Doesn't expire unless you regenerate it | Bot stops responding entirely | Message @BotFather → `/revoke` (only if needed — rarely required) |
| `LINKEDIN_CLIENT_ID` / `LINKEDIN_CLIENT_SECRET` | Doesn't expire; breaks only if the app is deleted from the Developer Portal | The auth flow itself fails at the authorize screen | Recreate the app at linkedin.com/developers if it was deleted |
| `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET` | N/A — not currently configured (Reddit source disabled) | — | — |

**Diagnostic shortcut:** a 401 almost always means a credential is dead/revoked; a 404 on
the Groq endpoint specifically means the *model name* is dead, not the key — don't
regenerate the key for a 404, check the model first.

---

## Running it

```bash
python run.py --selftest              # sanity-check all config keys are set
python -m src.trends                  # test trend fetching
python -m src.jobs.job1_propose       # propose a batch of 3 angles (writes to the Sheet)
python -m src.telegram_bot            # run the approval bot (dry-run by default; --live to actually post)
```

To trigger a cloud job manually instead of waiting for the cron:
```bash
python -c "from src.gh_trigger import trigger; trigger('job1')"
```

The cron (`.github/workflows/jobs.yml`) fires `job1` automatically twice a week.

---

## Open Gaps

**Start here after any long pause — credentials rot first:**
- **LinkedIn access token** has no refresh token and expires in ~60 days. If it's been
  longer than that since last use, re-run `linkedin_auth.py` before anything else will
  publish. (Combine with an account switch if needed — see `SWITCH_LINKEDIN_ACCOUNT.md`.)
- **`GH_PAT`** (fine-grained GitHub token) has its own expiry (set at creation, often
  30–90 days). If job triggers or image commits start failing with 401/403, check/renew it
  first at GitHub → Settings → Developer settings → Fine-grained tokens.
- **Groq model name** — if LLM calls 404 (not 401), the hardcoded model string in
  `src/llm.py` (`MODEL = "..."`) has likely been deprecated by Groq. Check current model
  names at console.groq.com/docs/models and update.
- **Groq key** has been auto-revoked once before (suspected leak via a public repo
  history) — confirm the repo is **private**, and confirm the current `LLM_API_KEY`
  still works (`python -m src.llm`) before assuming it's a model issue.

**Incomplete features:**
- **Webhook wiring is unverified/incomplete.** The bot was mid-refactor from a polling
  loop to a Telegram webhook (`src/notify.py`, `set_webhook.py`). `telegram_bot.py`'s
  `main()` is a stub. Confirm with Telegram's `getWebhookInfo` whether a live endpoint is
  actually registered; if not, the interim path is running things manually/locally rather
  than expecting the bot to react on its own.
- **Anti-abuse lockout not built.** Nothing currently stops `job1` from being triggered
  again while a proposal set is still open, which previously caused a concurrent-run race
  (two job1s competing for the same rate-limited feeds). Needs a lock/cooldown.
- **Batch-of-3 Gate 1 flow is unverified end-to-end.** The number-reply / number+feedback /
  reject-all logic (`handle_set_reply`, `parse_pick`, etc.) exists but hasn't been
  confirmed working through a live webhook delivery.
- **No MEASURE → LEARN loop.** This is the biggest missing feature relative to the original
  goal. Metric columns exist in the `Published` tab, but nothing collects engagement
  numbers or feeds them back into topic selection. Planned: ask for the 4 native LinkedIn
  numbers via Telegram ~48h after a post, compute engagement rate, have a weekly LLM pass
  rewrite the `Learnings` cell that the Decide step reads.

**Minor / cosmetic:**
- Reddit is disabled as a trend source (hit 403s on anonymous access; a Reddit API key
  would fix it — not set up). Four other sources already clear the minimum-trends floor,
  so this is optional.
- `requirements.txt` has tightly pinned versions from a specific Python build; worth
  loosening or regenerating against Python 3.12 if installs ever break on a new runner.
- Local fallback (`data/ledger.json`) throws a cosmetic warning if the directory doesn't
  exist when the Sheet is unreachable — harmless, just noisy in logs.
- Carousel visuals are clean but plain (no hand-drawn doodle/brush-stroke accents from the
  original brand spec) — deferred as polish, not a blocker.

For full historical context on *why* each decision was made (the architecture debates,
the secret-handling saga, the source diversity investigation, etc.), see `context.md`.
