# LinkedIn Manager — Project Context

> Handoff document. Another engineer or AI agent should be able to read this and continue the build without re-deriving decisions. Read top-to-bottom: overview first, then architecture, then current status, then code-level detail.

---

## 0. READ THIS FIRST — divergence from the rest of this doc

**The CODE is the source of truth. Sections below were written earlier and are partly stale.** Before making changes, read the actual files and reconcile against them — several things have moved on since §3–§6 were written. Key divergences to expect:

### 0.1 Bot moved from POLLING → WEBHOOK architecture (biggest change)
The original plan (described in §3, §6) was a persistent **polling** Telegram bot (`telegram_bot.py` with a `while True` loop) destined for an always-on VM. This has been **refactored toward a webhook / serverless model**:
- Notification/formatting functions were extracted into a new module **`src/notify.py`** (`tg_send`, `tg_photo`, `send_gate1`, `send_gate2`, `send_gate1_set`, `parse_pick`, etc.).
- There is (or is being added) a **webhook receiver** and a **`set_webhook.py`** helper (`set_webhook.py --delete` to remove it). Telegram now (or soon) **pushes** updates to an HTTPS endpoint instead of the bot polling.
- `telegram_bot.py`'s `main()` is now a **stub** — the real polling loop is gone/deprecated. The message-handling logic (`handle_reply`, `handle_set_reply`, `_promote_and_draft`, `handle_confirm_reply`, `interpret_reply`) still lives there and is architecture-neutral; it must be **called by the webhook handler**, not a loop.
- **Consequence for "proactively notify me a gate is ready":** with no polling loop watching the Sheet, the jobs themselves must send the Telegram gate messages at the end of their run. New stages **`proposed_notified`** and **`drafted_notified`** exist to track "gate has been sent, awaiting reply" (see `handle_reply` which accepts both `proposed`/`proposed_notified` and `drafted`/`drafted_notified`).

> If you are an agent picking this up: confirm whether the webhook receiver is fully wired. As of handoff it was **in progress** — `notify.py` exists, `main()` is a stub, but whether Telegram is actually delivering to a live endpoint needs verification (`getWebhookInfo`). If not live yet, the interim way to drive it is still manual/local.

### 0.2 Trend sources reworked to be Sheet-driven & multi-source (DONE + tested locally)
§6's `trends.py` description is superseded. Current `trends.py`:
- Reads a new **`Sources` tab** (`type | query_or_url | enabled`) — queries/sources are edited from the Sheet, no code push. `sheets.get_sources()` added.
- Source types: `news` (Google News RSS search), `news_section` (Google News Business/Technology sections), `hackernews` (HN Algolia API), `reddit` (via `reddit_auth.py` app-only OAuth — **currently DISABLED** in the Sheet; anonymous Reddit is 403-blocked and the API key was not set up), `rss` (any feed URL).
- **SSL fix:** all feed fetches go through a `_fetch_feed(url)` helper that uses `requests` (real UA + certifi CA bundle) then hands the text to `feedparser`. This is required because macOS Python's feedparser fetch fails `CERTIFICATE_VERIFY_FAILED`. Do NOT revert to `feedparser.parse(url)` directly.
- **Fail-loud floor** is across ALL sources combined (`MIN_TRENDS=10`), and every source soft-fails with a WARN (no more silent single-source runs). A per-source count line prints each run.
- Local test currently yields ~50+ trends across news / news:business / news:technology / hn / rss. `reddit_auth.py` exists but is dormant (no `REDDIT_CLIENT_ID/SECRET` set).

### 0.3 Decide layer reworked for genre/treatment + batch-of-3 (Phase 3 DONE, Phase 4 in progress)
§6's `decide.py` schema is superseded. Current angle schema tags:
- **`genre`** — the lane: growth | business | finance | startups | AI | VC | career | fintech-product (`GENRES` in decide.py).
- **`treatment`** — the editorial approach: exploratory | teardown | comparison | contrarian | prediction | framework (`TREATMENTS`).
- **`format`** — unchanged, the OUTPUT MEDIUM: text | stat-card | chart | carousel.
- The prompt is now "take ANY trend, apply a senior strategist's lens (the 'why')," not "pick from fixed domains."
- **`decide(..., n=3)` returns a BATCH of 3** candidate angles (asks the LLM for n+3, culls with guards down to n). Guards unchanged in spirit: **rotation now on `genre`** (was `domain`), theme-dedup via difflib >0.6, must-cite-trend.
- `revise_angle(angle, feedback_log)` takes the **full feedback list** (compounding) — this was a bug fix; do not revert to single-string feedback.
- ⚠️ **Ledger/rotation coupling:** `ledger.last_pillar()` reads `rows[-1]["domain"]`. Since angles now use `genre`, ensure genre is logged into the domain slot (or update `last_pillar()` to `rows[-1].get("genre") or rows[-1].get("domain")`). Verify this is consistent.

### 0.4 Batch-of-3 numbered Gate 1 approval (Phase 4 — IN PROGRESS at handoff)
New interaction model, partially implemented in `telegram_bot.py`:
- `job1_propose` creates ONE **proposal set** (`stage="proposed_set"`, holds `candidates` = list of 3 angles) instead of 3 separate items. Needs `state.save_raw/load_raw/pending_set` and `proposed_set`/`await_confirm` added to `state.VALID`.
- User replies at Gate 1 with: a **number** (`2` picks #2 → drafts), **number + text** (`2 sharper on fintech` → picks & revises #2, enters `await_confirm`), or **`no`** (rejects all 3 → re-runs job1).
- Functions present: `send_gate1_set`, `parse_pick`, `handle_set_reply`, `_promote_and_draft`, `handle_confirm_reply`.
- **Batch size = 3, reject-all re-runs job1** (user chose NOT the "show next 3" variant). 
- **STILL TODO:** the webhook handler must route replies to `handle_set_reply` (stage `proposed_set`), `handle_confirm_reply` (stage `await_confirm`), or `handle_reply` (stage `drafted*`). In the old polling design this was in `main()`; in the webhook design it goes in the receiver. Also **Phase 5 (anti-abuse)** not yet built: job1 must be locked out while a proposal set is open, plus a cooldown, so triggers can't stack (this also fixes an observed concurrent-job1 bug where two runs raced and one fail-loud'd on thin trends).

### 0.5 Other confirmed-working since §5 was written
- **Cloud secrets fixed permanently:** all secrets now passed via **job-level `env:`** in `jobs.yml`; the `.env`-writing step was DELETED. `GOOGLE_SA_JSON` is raw JSON carried by env, never through dotenv (dotenv can't hold multi-line/JSON — that caused a long string of failures). Do not reintroduce a `.env`-writing step for JSON.
- **Groq key was auto-revoked once** (likely leaked / rotated) causing 401s — regenerated. Keep keys ONLY in GitHub secrets + local `.env` (gitignored). Consider making the repo private.
- **Cloud Sheet access works** now (was the root of earlier "no item" job2 failures — same `GOOGLE_SA_JSON` root cause).
- **Error alerting partially works:** failed cloud jobs already ping Telegram with the reason (good; keep/extend this pattern).

---

## 1. Goal (one paragraph)

Build an **intelligent, mostly-autonomous LinkedIn content system** for Tanya Gupta that posts ~2x/week, in her voice, based on real trends + her own idea backlog + what has performed well before. It must **never repeat topics**, must let her **approve twice via chat before anything is published** (once on the topic/angle, once on the final post), and must **run on free tooling with the laptop off**. The larger goal is to grow her online presence and authority in her interest areas so she can leverage that community for future projects.

---

## 2. Specific requirements (the contract)

- **Cadence:** 2 posts/week.
- **Optimize for:** engagement rate (with a soft reach guard so it doesn't over-favor tiny high-ratio posts).
- **Non-repetition:** theme-level dedup **+** pillar/domain rotation (no same domain two posts running).
- **Two human-in-the-loop gates, conversational:**
  - Gate 1 = topic & angle approval (before expensive generation — saves LLM credits).
  - Gate 2 = final post approval (caption + visual, before publishing).
  - Both support free-text feedback that is **incorporated and re-sent** (revise loop), and feedback must **compound** across rounds.
- **Formats:** not everything is a carousel. Engine chooses text / stat-card / chart / carousel per topic; user can override.
- **Voice/brand (blended):** senior Growth/Strategy *analysis* (the "why" behind market moves) delivered in a **satirical, relatable, gut-punch** voice for young Indian professionals (22–35, can rotate senior for pure-macro topics). Personal stories allowed **only as observational illustration**, never as work-log / "how I did it at my job" narratives. Public data only (no employer-internal data).
- **Approval channel:** Telegram (chosen over WhatsApp Business — WA's 24h template rules fight bot-initiated approval threads).
- **Cost:** free / free-tier only, sustainable long-term.
- **Must run laptop-off.**

### Content strategy notes
- **Six strategic domains** (folded into prompts as *guidance*, engine picks freely per trend — not a rigid checklist): macro & sovereign bets; VC & market theses; corporate strategy (M&A, pivots, build-vs-buy); advanced GTM & industry breakdowns; emerging tech as business-model driver; remarkable innovations. Career + fintech-product angles for young professionals remain fair game.
- **Carousel decision:** LinkedIn's free API can auto-post **multi-image posts (up to 9 images)** but **NOT** PDF/document carousels (those are partner-gated). So "carousels" are rendered as 9-image posts, which ARE auto-postable for free. PDF-document carousels, if ever wanted, stay a manual flagship drop.

---

## 3. Birds-eye architecture & logic

### The core insight that shaped everything
The free LinkedIn API can auto-post text + images to a personal profile (`w_member_social`), but **cannot** read post analytics (needs partner-gated `r_member_social`) and **cannot** post PDF carousels. There's also no native scheduling and no web-browsing LLM. So: publishing is free/auto for text+images; analytics must come from LinkedIn's native in-app creator stats (manual entry); scheduling is a cron we build; trends are fetched separately and injected into prompts (LLM has no live web).

### The pipeline (5 logical layers)
```
DECIDE  → CREATE → PUBLISH → MEASURE → LEARN
```
- **Decide:** pick next topic/angle from trends + backlog + history + learnings, apply guards (rotation, theme-dedup, must-cite-real-trend).
- **Create:** write copy in voice + render visual (carousel PNGs / chart / stat-card) or text-only.
- **Publish:** post caption + images to LinkedIn.
- **Measure:** (NOT built yet) capture engagement via manual Telegram entry into the Sheet.
- **Learn:** (NOT built yet) weekly analyst LLM rewrites a "what's working" cell that feeds Decide.

### Deployment topology (the key structural decision)
Because approvals pause for hours/days, the work is split so nothing waits idle:

```
                 ┌─────────────────────────────────────────────┐
                 │  GOOGLE SHEET  (single source of truth)      │
                 │  Tabs: Published | Backlog | Learnings |     │
                 │        State                                 │
                 └─────────────────────────────────────────────┘
                        ▲                        ▲
        reads/writes    │                        │  reads/writes
                        │                        │
   ┌────────────────────┴───────┐      ┌─────────┴──────────────────────┐
   │  TELEGRAM BOT (conductor)  │      │  GITHUB ACTIONS (heavy work)   │
   │  - always-on               │      │  - 3 short jobs, fire & exit   │
   │  - polls Sheet for gates   │─────▶│  job1_propose                  │
   │  - sends Gate 1 / Gate 2   │ trig │  job2_draft                    │
   │  - takes your replies      │ ger  │  job3_publish                  │
   │  - triggers jobs via GH API│      │  - cron: Mon & Thu             │
   └────────────────────────────┘      └────────────────────────────────┘
        runs on: VM (planned)                runs on: GitHub's runners
        currently: local Mac                 (cloud, laptop-independent)

   Images: stored in the REPO's visuals/ folder (blobstore), because
   service accounts have no Drive storage quota. Bot & jobs fetch via GitHub API.
```

**Why this shape:**
- Cloud jobs don't share memory → **state lives in the Sheet**, each job reads `item_id` and loads the item fresh.
- Conductor must be always-on to receive replies → needs a VM (or a webhook refactor — see open decision).
- Heavy work (research, LLM, rendering) is fire-and-exit → GitHub Actions, free, laptop-independent.
- The revise-loop means the flow can't be one long job → it's **three short jobs** chained by the bot: job1 proposes → (Gate 1) → job2 drafts → (Gate 2) → job3 publishes.

### State machine (per content item)
```
proposed ──approve G1──▶ topic_approved ──job2──▶ drafted ──approve G2──▶ approved ──job3──▶ published
   │                                                  │
 revise (G1): edit angle, re-send            revise (G2): +feedback, back to
   loops on proposed                          topic_approved, re-run job2
   │                                                  │
 reject ──▶ rejected                          reject ──▶ rejected
```

---

## 4. Tech stack (all free tier)

- **Language:** Python 3.12 (pin in CI; 3.14 default caused brittle C-build pins).
- **LLM:** Groq, `llama-3.3-70b-versatile`, JSON mode. Key = `LLM_API_KEY`.
- **Orchestration/cron:** GitHub Actions (`workflow_dispatch` + schedule `30 4 * * 1,4` = Mon/Thu 10:00 IST).
- **State + memory:** Google Sheet via `gspread` + service account.
- **Trends:** Google News RSS (keyless) + Reddit JSON (rate-limited, soft-fails).
- **Visuals:** Playwright (headless chromium) renders brand HTML → carousel PNGs; matplotlib for charts/stat-cards; all themed from one `brand.py`.
- **Image storage:** committed to the repo's `visuals/` folder via GitHub Contents API (`blobstore.py`). (Google Drive was tried and abandoned — service accounts have no storage quota.)
- **Approvals:** Telegram bot (polling loop).
- **LinkedIn:** free Consumer tier, `w_member_social`, `/rest/posts` + `/rest/images`. Posts as a **person** (author = `urn:li:person:...`).

---

## 5. Current status vs. plan

### ✅ DONE and tested (works end-to-end locally; jobs work in cloud)
- **Phase 0** Skeleton, config loader, `--selftest`.
- **Phase 1** LinkedIn auth + real post + delete. Confirmed posts as person.
- **Phase 2** Trend ingestion (News + Reddit), fail-loud if <10 trends.
- **Phase 3** Decide engine: trends + backlog + history + learnings → 5 angles, guards (domain rotation, theme-dedup via difflib, must-cite-trend). Blended voice via `voice.py`. Backlog ideas prioritized; `--backlog="substr"` forces a specific idea.
- **Phase 4** Create: `write.py` (format-aware: text/stat-card/chart/carousel), `render.py` (carousel PNGs), `brand.py` (single source of colors/fonts), `charts.py` (matplotlib charts + stat cards).
- **Sheet memory** `sheets.py`: Published/Backlog/Learnings read/write + `sync_to_ledger`.
- **State machine** `state.py` — now backed by the Sheet's `State` tab (cross-process safe).
- **3-job split** `jobs/job1_propose`, `job2_draft`, `job3_publish` — each reads/writes state, independently runnable.
- **Telegram conductor** `telegram_bot.py` — sends gates, revise-loop, triggers cloud jobs, stuck-item watchdog.
- **Image publishing** `linkedin_client.post_images` — register/upload/multi-image post. Real image post confirmed live.
- **Blob storage** `blobstore.py` — images committed to repo `visuals/`, fetched by bot & jobs. Works.
- **3C GitHub triggers** `gh_trigger.py` — bot triggers jobs via `workflow_dispatch`. Works (Actions:write on `GH_PAT`; Contents:write for blobstore).

### 🟡 IN PROGRESS / JUST FIXED
> See §0 for the authoritative current state — the items below are older notes, several now resolved.
- **Cloud secret handling** — RESOLVED (§0.5): job-level `env:`, no `.env` JSON. ✅
- **Compounding feedback fix** — DONE in `revise_angle(angle, feedback_log)` (§0.3). Verify end-to-end once webhook is live.
- **Multi-source Sheet-driven trends** — DONE + tested locally (§0.2). ✅
- **Decide genre/treatment + batch-of-3** — Phase 3 DONE (§0.3). ✅
- **Webhook refactor + batch-of-3 numbered Gate 1** — IN PROGRESS (§0.1, §0.4). This is the active work.

### ❌ NOT STARTED / REMAINING (updated)
1. **Finish the webhook wiring** — confirm Telegram delivers to a live endpoint (`getWebhookInfo`); ensure the receiver routes replies to `handle_set_reply` / `handle_confirm_reply` / `handle_reply` by stage; ensure jobs send gate messages at end-of-run (since nothing polls). (§0.1, §0.4)
2. **Phase 5 anti-abuse** — lock job1 out while a `proposed_set` is open + cooldown; fixes concurrent-job1 race. (§0.4)
3. **Verify batch-of-3 flow end-to-end** — number picks, number+text picks & revises, `no` re-runs job1.
4. **Serverless host decision for the webhook** — Cloudflare Workers vs GCP Functions (both free, event-driven, no sleep problem). This replaces the old "VM vs Oracle" decision now that webhooks were chosen.
5. **Token expiry handling** — LinkedIn refresh token was **NOT issued**; access token dies ~60 days. `token_expiry.py` reminder (Telegram at <5 days); call `mark_issued()` on each re-auth. No auto-refresh (no refresh token).
6. **Robustness:** loosen `requirements.txt` pins, LLM JSON-parse retry, extend error alerting.
7. **MEASURE → LEARN loop (biggest missing FEATURE):** the "self-maturing" loop from the brief. Metrics columns exist in Published tab but nothing fills them. Plan: 48h after publish, ask for 4 native numbers via Telegram, parse to Sheet, compute engagement rate; weekly analyst LLM rewrites the Learnings cell that Decide reads.
8. **Cosmetic:** carousel doodles/brush-strokes (deferred).

### Recommended sequence
Finish webhook wiring (1) → Phase 5 anti-abuse (2) → verify batch flow (3) → pick serverless host & deploy (4) → then MEASURE→LEARN (7) → hardening (5,6) → cosmetics (8). Rationale: get the new approval UX working and deployed unattended first; the learning loop is a clean standalone addition after.

---

## 6. Code map & key details

Repo: `github.com/tanya1149/LinkedinManager`, branch `main`. Local dev on Mac; **cloud jobs run committed code — always `git push` after editing jobs/workflow.** Bot runs local files (restart to apply).

```
config.py               os.getenv wrapper + CONFIG_KEYS (tracks every secret) + --selftest via run.py
run.py                  entrypoint, logging, --selftest, --dry-run
src/
  linkedin_auth.py      one-time OAuth (localhost:8000 callback), saves tokens to .env
  linkedin_client.py    _headers (LinkedIn-Version="202506"), post_text, delete_post,
                        get_person_urn, upload_image (register+PUT), post_images (multiImage)
  trends.py             get_trends(): Google News RSS (4 pillar queries) + Reddit JSON;
                        dedup; RAISES if <10 (fail-loud). Reddit 429s are soft-warned.
  voice.py              PERSONA, VOICE, STRATEGIC_LENS (6 domains as guidance), GUARDRAILS,
                        AUDIENCE → SYSTEM_DECIDE, SYSTEM_WRITE. Single source of brand voice.
  decide.py             decide(trends,recent_themes,last_pillar,learnings,backlog,use_sheet):
                        builds prompt → 5 angles JSON → guards:
                          - drop if domain == last domain (rotation)
                          - drop if theme_signature ~matches recent (difflib > 0.6)
                          - drop if no why_now
                        revise_angle(angle, feedback_log)  # MUST take the LIST (compounding)
  ledger.py             local JSON fallback; last_pillar() reads rows[-1]["domain"]
  sheets.py             gspread client (service account). get_published/get_backlog/get_learnings,
                        append_published, update_learnings, sync_to_ledger.
                        STATE: state_get/state_put/state_list_by_stage (State tab, JSON in col D).
                        _client() should fail-loud with a clear message if SA JSON bad.
  state.py              create/load/save/set_stage/add_feedback/list_by_stage — backed by sheets.*
                        VALID stages: proposed, topic_approved, revising, drafted, approved,
                        published, rejected.
  brand.py              MODES A(dark)/B(light) palettes, series_palette, FONTS,
                        GOOGLE_FONTS_URL, SIGNATURE, CANVAS, mode_for(domain).
                        SINGLE SOURCE for all visuals.
  render.py             carousel: brand HTML → Playwright screenshots each .slide → 9 PNGs.
  charts.py             matplotlib chart + stat-card, themed from brand.py; render_visual(deck)
                        dispatcher: chart|stat-card|carousel→images, text→[].
  write.py              write_post(angle): format-aware prompt → deck JSON
                        (text: caption only; stat-card/chart/carousel: caption + spec + mode).
                        validate(deck) reused as a hard gate.
  blobstore.py          blob_upload(local, name)→ commits to visuals/ via GH Contents API,
                        returns repo path. blob_download(path, dest). Needs GH_PAT Contents:write.
  gh_trigger.py         trigger(job,item_id,live) → workflow_dispatch (returns on 204).
                        latest_run_status(). Needs GH_PAT Actions:write.
  telegram_bot.py       conductor loop: send_gate1/send_gate2 (fetches image via blobstore),
                        interpret_reply (approve/reject/revise sets), handle_reply
                        (revise must reload+pass full log; approve triggers cloud job),
                        pending_item, check_stuck (watchdog), main(live).
                        --whoami prints chat_id. Local pointer files:
                        data/state/bot_current.txt, tg_offset.txt.
  token_expiry.py       time-based reminder (no refresh token). mark_issued()/days_left()/needs_warning().
  jobs/
    job1_propose.py     decide() → create proposed item(s). --backlog="substr" forces an idea.
    job2_draft.py       load item (topic_approved) → fold feedback → write_post → render_visual
                        → blob_upload → set drafted with visual_ids (+visual_paths local).
    job3_publish.py     load item (approved) → materialize images from visual_ids →
                        post_text or post_images → append_published (Sheet) → set published.
                        --live to really post; dry-run default.
.github/workflows/jobs.yml
                        workflow_dispatch(inputs: job,item_id,live) + schedule Mon/Thu.
                        ALL secrets via JOB-LEVEL env: (no .env-writing step). checkout,
                        setup-python 3.12, pip install, playwright install, case→run job.
```

### Secrets / config keys (in `.env` locally, GitHub repo secrets in cloud)
```
LINKEDIN_CLIENT_ID, LINKEDIN_CLIENT_SECRET, LINKEDIN_ACCESS_TOKEN,
LINKEDIN_REFRESH_TOKEN (EMPTY — not issued), LINKEDIN_PERSON_URN,
LLM_API_KEY (Groq), GOOGLE_SHEETS_ID, GOOGLE_SA_JSON (RAW JSON, not a path),
TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, GH_PAT (Actions:write + Contents:write),
GH_REPO=tanya1149/LinkedinManager
```
Note: secret names cannot start with `GITHUB_` (reserved) — hence `GH_PAT`/`GH_REPO`.

### Google Sheet tabs
- **Published:** post_link | date | domain | theme_signature | format | note | impressions | reactions | comments | reposts | saves | engagement_rate
- **Backlog:** idea | domain | notes | status  (blank status = open, engine considers it)
- **Learnings:** A1 holds the auto-written "what's working" paragraph
- **State:** id | stage | updated | data(JSON)

---

## 7. Open decisions / gotchas for the next agent

1. **Bot host (Checkpoint 4) — UNRESOLVED.** Choose: Google `e2-micro` always-free VM (recommended, reliable, bot runs almost as-is), Oracle always-free (capacity friction), or **webhook + serverless** (Cloudflare Workers / GCP Functions — no always-on server, but requires refactoring the bot from a polling loop to a stateless handler AND moving "notify me a draft is ready" logic OUT of the bot loop and INTO the end of job1/job2, since nothing polls anymore). Webhook = more work now, least maintenance forever.
2. **No LinkedIn refresh token** → access token expires ~60 days → use `token_expiry.py` Telegram reminder; re-auth manually and call `mark_issued()`. Long-term: apply for LinkedIn standard-tier API to get real refresh tokens, then build `token_mgr.py` auto-refresh + secret write-back.
3. **`.env` must never carry multi-line values** (this caused repeated cloud failures). Secrets → job-level `env:` in CI. Keep JSON out of dotenv.
4. **Cloud writes to `main`:** `blobstore` commits images to the repo, so local falls behind — `git pull --no-rebase` before pushing. Long-term cleaner: commit visuals to a separate branch so the code branch isn't moved by the bot.
5. **One item in flight at a time** — state is last-write-wins; fine at 2/week, don't parallelize approvals without adding locking.
6. **Gate 1 shows planning metadata** (why_now/data_hook), not the final post — these can look redundant for text posts but don't appear in output. Consider showing a sample first line at Gate 1 (UX improvement, not a bug).
7. **Tests share the State tab** — test scripts have leaked rows into live state before, causing false "stuck" warnings. Clean the State tab between tests, or point tests at a separate tab.
8. **LinkedIn API version** `202506` in `linkedin_client.py` — bump `YYYYMM` if you get a version/426 error.
9. **`send_gate2` image bug** was intermittent (relative path/timing); blobstore fetch fixes it deterministically — ensure Gate 2 fetches via `visual_ids` (blob), not `visual_paths` (local).

---

## 8. How to run / test (quick reference)

```bash
# local dev
source venv/bin/activate
python run.py --selftest                          # config sanity
python -m src.trends                              # trends fetch
python -m src.decide                              # offline decide self-test
python -m src.jobs.job1_propose                   # propose a real item
python -m src.jobs.job1_propose --backlog="AI Pulsee"   # force a backlog idea
python -m src.jobs.job2_draft <id>                # draft (uploads visual to repo)
python -m src.telegram_bot                        # conductor (dry-run; --live to post)

# trigger cloud jobs
python -c "from src.gh_trigger import trigger; trigger('job2', item_id='<id>')"

# after editing jobs/workflow: git pull --no-rebase && git push  (cloud runs committed code)
```

Success signals: each module prints `PHASE (x) PASS`; cloud job2 goes green and moves item to `drafted`; Gate 2 arrives on Telegram with the image; feedback round 2 preserves round 1.

---

## 9. Voice reference (so regenerated content stays on-brand)

Persona: senior Growth/Strategy operator decoding the "why" behind market moves. Delivery: satirical, relatable, sharp — signature moves are the popular-wrong-take-then-flip, math/logic chains (X→Y→Z), equation busts (A≠B), lead with a real public number, gut-punch closer harder than the hook. Audience: young Indian professionals 22–35 (rotate senior for pure macro). Guardrails: public data only; no work-log/"how I did it at my job" narratives; personal touches only as observational illustration. Formats vary — text is common and valid; not everything is a carousel. Brand visuals: Mode A dark (#0D0D0D bg, #7B61FF purple accent) default; Mode B light (cream/#E76F51) for personal; Space Grotesk headings, Inter body, Caveat signature, JetBrains Mono for numbers; 1080×1080.
