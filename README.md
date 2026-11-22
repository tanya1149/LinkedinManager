# LinkedIn Manager

An intelligent, mostly-autonomous LinkedIn content system. It researches trends from
multiple free sources, drafts posts in a defined voice, renders carousels/charts/stat-cards,
and publishes to LinkedIn — with two human approval checkpoints over Telegram before
anything goes out.

> **Status (Nov 2026):** running end to end: job1 (ideas) -> Gate 1 -> job2 (research +
> draft) -> Gate 2 -> job3 (publish), on GitHub Actions + a Telegram webhook on Render.
> See [Checks and self-healing](#checks-and-self-healing) and [Open Gaps](#open-gaps).

---

## What it does

1. **Find sparks (job1).** Pulls about 200 headlines from ~25 news and official feeds
   (ET, Mint, Business Standard, Moneycontrol, BusinessLine, Inc42, YourStory, BBC, RBI,
   SEBI, Hacker News) plus Google Trends searches for India and the US. All feeds are
   fetched in parallel (about 3 seconds).
2. **Pitch angles, not topics.** Two different AI models pitch ideas in parallel. Each idea
   states "everyone says" (the usual coverage) and "my read" (the deeper layer). A strict
   critic scores every idea on 7 tests (specific, arguable, reader stakes, supportable,
   fresh, simple, not-a-newsletter) and drops weak ones.
3. **Strategist picks the top 5** for Tanya's brand, using recent posts for topic rotation
   and any performance columns in the Published tab. Gate 1 on Telegram shows each pick
   with "why for you" and a rotation note.
4. **Research (job2).** Reads up to 6 related articles (max 2 per publisher) plus
   Wikipedia background, in parallel. Facts are extracted with exact quotes; code checks
   every quote really appears in the article. A number reported by 2+ publishers or an
   official source is marked VERIFIED; lesser-known facts are flagged and put first.
5. **Write.** One of 6 playbooks (teardown carousel, lateral take, data story, framework,
   contrarian take, one chart). The post may only use numbers from the fact sheet.
6. **Polish passes (each one guarded, see Checks below):** mom test (plain words, scored
   0-100 and rewritten if under 75), hook engine (6 proven hook patterns, best one goes on
   line 1), and a number check that removes any figure not in the fact sheet.
7. **Visuals.** Carousel slides, a story-matched chart (trend, ranking, before/after,
   share of total, gap vs benchmark), or a portrait 1080x1350 hook card for text posts.
8. **Gate 2 on Telegram** shows the post, visual, sources read, mom-test score and which
   AI model drafted it. **Publish (job3)** after approval.

**Performance loop (every morning, before topics):** job1 first updates the numbers of
posts from the last 1-14 days (LinkedIn API when permitted, otherwise a Telegram check-in
you can answer in any format), computes a weighted engagement rate, and rewrites the
**Learnings** cell with what worked, what didn't and what to do next. The idea generator
and the strategist read that cell. New Published columns record what made each post
(playbook, angle type, hook pattern, model, mom score, first line).

Standing feedback ("from now on…") is saved in the sheet's **Guidelines** tab and applied
to every future idea and draft. `content_direction.md` holds the editable style rules.

## Daily autopilot (Mon-Fri, IST)

cron-job.org only rings the bell; Render (`/?tick=1`, throttled to one call per 2 min)
decides what is due and starts the GitHub job. Seven small cron-job.org jobs, about 30
calls a week in total:

| Job | When (IST) | Why |
|---|---|---|
| LinkedIn clock - Wake | Mon-Fri 07:50, 07:53 | wakes Render so 08:00 is not a cold start |
| LinkedIn clock - Morning | Mon-Fri 08:00, 08:15, 08:30 | ideas at 08:00, keeps Render awake for your reply, auto-pick #1 at 08:30 |
| LinkedIn post - Mon/Tue/Wed/Thu/Fri | that day's slot, and slot + 10 min | publishes; the first call wakes Render, the second is the backup |

If you change a time in `DAY_PLAN` (`src/schedule.py`), change that day's cron job too.
Any tick after 08:30 also auto-picks, so a missed morning call still ends in a post.
Plan and slots: Mon 12:30 witty · Tue 10:30 teardown carousel · Wed 11:00 one picture · Thu 16:30 debate · Fri 10:00 fun. No reply by 08:30 -> #1 is drafted; no reply by the slot -> auto-published
with the first comment ~90s later. "ok" schedules for the slot, "post now" publishes at once.

## Talking to the bot (Telegram)

Plain English works at every step. Examples:
- "let's do the soda one but focus on kirana margins" -> picks that topic with the change
- "hook is boring, open with the 13-year wait" -> redrafts (job2)
- "love it, post it" -> publishes (job3)
- "from now on never use hashtags" -> saved as a standing rule (📌 confirmation)

Short replies ("2", "ok", "no") and commands still work: `/new`, `/retry`, `/restart`, `?`.

## AI providers (rotation + failover)

`src/llm.py` speaks one OpenAI-style API to several providers. A provider turns on when
its key is set (GitHub secret + Render env var): `LLM_API_KEY` (Groq), `GEMINI_API_KEY`,
`OPENROUTER_API_KEY`, `NVIDIA_API_KEY`, `MISTRAL_API_KEY`, `CEREBRAS_API_KEY`,
`CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID`. Creative calls rotate across models for
variety; checking calls prefer reliable ones. Busy (429/503) or retired (404/410) models
are skipped automatically. Override models with e.g. `GEMINI_MODELS=...`, and order with
the repo variable `LLM_PROVIDERS=groq,gemini`.

## Checks and self-healing

**Before code goes live**
- `tests/test_smoke.py`: 97 cases run the whole drafting pipeline with a fake AI that
  returns broken answers (slides as text, no slides, 14 slides, crashing rewrites,
  nonsense). Nothing may crash and every result must be publishable.
  Run locally: `python -m pytest -q tests/test_smoke.py` (no keys needed).
- `.github/workflows/ci.yml` runs the smoke tests and an undefined-name scan (pyflakes)
  on every push. A broken change shows a red ✗ on GitHub.
- Render auto-deploy is set to **"After CI Checks Pass"**, so a broken change never
  reaches the Telegram bot.

**While running (auto-correcting)**
- Every optional AI pass runs on a copy of the post. If it crashes or breaks the layout,
  the last good version is kept and Gate 2 says which step was skipped (`src/guard.py`).
- `autofix()` repairs layout problems (adds a missing cover or closing slide, trims to 9
  slides) or downgrades instead of failing (too few slides or no verified number -> text
  post).
- job2 retries once in safe mode if drafting fails; if the visual can't render, it retries
  and then sends a text post.
- The watchdog restarts a job stuck for 15+ minutes, up to 2 times, before asking you.
- The webhook falls back to the simple reply parser if the AI can't read a message.
- Google Sheets reads are cached and retried, staying under the 60-reads-per-minute limit.
- LLM calls fail over across providers; when all are busy, it waits once and retries.

**Quick health checks**
| Check | How |
|---|---|
| Tests pass | GitHub -> Actions -> "tests" workflow is green |
| Bot reachable | `python set_webhooks.py --info` (no `last_error_message`) |
| AI keys work | `python -m src.llm` (lists available models, makes 3 test calls) |
| Content rules load | `python src/direction.py` |
| Mom-test scorer | `python src/simplify.py` |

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

**Credentials that expire (check first after a long pause):**
- **LinkedIn access token**: expires in about 60 days. Re-run `linkedin_auth.py`
  (see `SWITCH_LINKEDIN_ACCOUNT.md` to change account).
- **`GH_PAT`**: fine-grained token with its own expiry. It does not have the "Workflows"
  permission, so changes to `.github/workflows/*` must be pushed from your own machine
  (VS Code -> Sync Changes).
- **Free AI models get retired** often. Retired models are skipped automatically; update
  defaults in `src/llm.py` or set `<PROVIDER>_MODELS`.

**Still to build:**
- **Automatic LinkedIn numbers.** `src/performance.py` already calls LinkedIn's Member Post
  Analytics API, but the app only has `w_member_social`. Add the "Community Management
  API" product (scope `r_member_postAnalytics`) in the LinkedIn developer portal and
  re-run `linkedin_auth.py` with that scope; until then numbers come via Telegram.
- **Render free tier sleeps** after 15 minutes idle (30-60s first reply). Render stays
  awake about 08:00-08:45 and around each day's slot; replies outside that wait ~1 min.
- **Groq free tier** has a low tokens-per-minute limit; adding Gemini/OpenRouter/NVIDIA
  keys spreads the load. Drafts take about 2-4 minutes end to end.
