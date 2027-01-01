"""
Post performance: collect numbers for published posts, then turn them into learnings.

Every morning job1 calls morning_refresh() BEFORE suggesting topics:
  1. For posts 1-14 days old, try LinkedIn's official analytics API. This needs the
     r_member_postAnalytics permission (LinkedIn "Community Management API" product).
     Until LinkedIn approves that, the call is refused and we fall back to step 2.
  2. Otherwise read reactions with the Reactions API (works today), every morning, by itself.
     Never asks Tanya. Whenever she likes, she can send LinkedIn's Analytics export (.xlsx,
     optionally with typed numbers as the caption) or just type numbers; they are mapped to
     the right posts by date / topic and fill impressions, comments, reposts and saves.
  3. learn(): compare what did well vs badly (format, playbook, angle type, hook pattern,
     topic, model, day) and write plain-English insights into the sheet's Learnings cell,
     which the idea generator and the strategist already read.
"""
import sys, os, re, json, time, datetime, urllib.parse
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import requests
import config

METRICS = ["impressions", "reactions", "comments", "reposts", "saves"]
EXTRA_COLS = ["playbook", "archetype", "genre", "hook_pattern", "written_by", "mom_score",
              "panel_score", "first_line", "posted_at", "auto_approved", "metrics_source", "checked_on"]
REQ_ID = "__metrics_req__"


# ---------------------------------------------------------------- sheet helpers
def _ws():
    from src import sheets
    return sheets._book().worksheet("Published")


def _rows():
    """[(sheet_row_number, record)] with any missing performance columns added to the header."""
    from src import sheets
    ws = _ws()
    values = sheets._retry(ws.get_all_values)
    header = values[0] if values else []
    missing = [c for c in EXTRA_COLS if c not in header]
    if missing:
        header = header + missing
        sheets._retry(ws.update, "A1", [header])
    out = []
    for i, row in enumerate(values[1:], start=2):
        rec = {h: (row[j] if j < len(row) else "") for j, h in enumerate(header)}
        out.append((i, rec))
    return header, out


def _write(header, row_no, updates):
    from src import sheets
    import gspread
    ws = _ws()
    cells = []
    for k, v in updates.items():
        if k in header:
            cells.append(gspread.Cell(row_no, header.index(k) + 1, v))
    if cells:
        sheets._retry(ws.update_cells, cells, value_input_option="USER_ENTERED")


def _num(v):
    try:
        return float(str(v).replace(",", "").strip())
    except ValueError:
        return None


def engagement_rate(rec):
    """Weighted engagement: comments, reposts and saves count more than a like."""
    imp = _num(rec.get("impressions"))
    if not imp:
        return ""
    score = sum((_num(rec.get(k)) or 0) * w for k, w in
                (("reactions", 1), ("comments", 2), ("reposts", 3), ("saves", 3)))
    return round(100 * score / imp, 2)


def _age_days(rec):
    try:
        return (datetime.date.today() - datetime.date.fromisoformat(str(rec.get("date"))[:10])).days
    except ValueError:
        return 999


def _weekday(rec):
    try:
        return datetime.date.fromisoformat(str(rec.get("date"))[:10]).strftime("%A")
    except ValueError:
        return ""


def _urn(rec):
    m = re.search(r"(urn:li:(?:share|ugcPost):\d+)", str(rec.get("post_link", "")))
    return m.group(1) if m else None


# ---------------------------------------------------------------- 1. official API
_API_OK = {"checked": False, "ok": False}


def fetch_api(urn):
    """Numbers from LinkedIn's Member Post Analytics API, or None if not permitted."""
    if _API_OK["checked"] and not _API_OK["ok"]:
        return None
    tok = config.get("LINKEDIN_ACCESS_TOKEN")
    kind, pid = urn.split(":")[2], urn
    H = {"Authorization": f"Bearer {tok}", "LinkedIn-Version": __import__("src.linkedin_client", fromlist=["version"]).version(),
         "X-Restli-Protocol-Version": "2.0.0"}
    out = {}
    for qt, field in (("IMPRESSION", "impressions"), ("REACTION", "reactions"),
                      ("COMMENT", "comments"), ("RESHARE", "reposts")):
        url = ("https://api.linkedin.com/rest/memberCreatorPostAnalytics?q=entity"
               f"&entity=({kind}:{urllib.parse.quote(pid, safe='')})&queryType={qt}&aggregation=TOTAL")
        try:
            r = requests.get(url, headers=H, timeout=20)
        except requests.RequestException:
            return None
        if r.status_code in (401, 403):
            _API_OK.update(checked=True, ok=False)
            return None
        if r.ok:
            _API_OK.update(checked=True, ok=True)
            els = r.json().get("elements", [])
            out[field] = sum(int(e.get("count", 0) or 0) for e in els)
    return out or None


def fetch_reactions(urn):
    """Total reactions on one post from LinkedIn's Reactions API (allowed with w_member_social)."""
    tok = config.get("LINKEDIN_ACCESS_TOKEN")
    H = {"Authorization": f"Bearer {tok}", "LinkedIn-Version": __import__("src.linkedin_client", fromlist=["version"]).version(),
         "X-Restli-Protocol-Version": "2.0.0"}
    base = f"https://api.linkedin.com/rest/reactions/(entity:{urllib.parse.quote(urn, safe='')})?q=entity&count=100"
    total = 0
    try:
        for start in range(0, 2000, 100):           # 'total' only counts the page, so page through
            r = requests.get(f"{base}&start={start}", headers=H, timeout=20)
            if not r.ok:
                return None if start == 0 else total
            got = len(r.json().get("elements") or [])
            total += got
            if got < 100:
                return total
    except (requests.RequestException, ValueError):
        return None if total == 0 else total
    return total


def fetch_auto(urn, rec):
    """Everything the bot can read by itself: full analytics if LinkedIn ever grants it,
    otherwise reactions. Never lowers a number someone already gave (counts only grow)."""
    nums = fetch_api(urn) or {}
    if "reactions" not in nums:
        n = fetch_reactions(urn)
        if n is not None:
            nums["reactions"] = n
    return {k: v for k, v in nums.items() if v is not None and v >= (_num(rec.get(k)) or 0)}


# ---------------------------------------------------------------- 2. Telegram check-in
def ask_on_telegram(pending):
    from src.notify import tg_send
    from src import state
    if not pending:
        return
    lines = ["📊 Quick check-in: how did these posts do?\n"
             "Easiest: on LinkedIn open Analytics → Content → Export (Past 28 days) and send me the "
             ".xlsx file. I'll fill the sheet for every post in one go.\n"]
    req = []
    for k, (row_no, rec) in enumerate(pending[:5], 1):
        key = f"P{k}"
        req.append({"key": key, "row": row_no, "link": rec.get("post_link", ""),
                    "note": rec.get("note", "")[:70]})
        lines.append(f"{key} · {rec.get('date','')} · {rec.get('note','')[:70]}\n   {rec.get('post_link','')}")
    lines.append("\nOr reply in any format, e.g. 'P1: 4.2k impressions, 85 reactions, 12 comments, "
                 "3 reposts, 9 saves'. Skip what you don't know. Reply 'skip metrics' to ignore.")
    tg_send("\n".join(lines))
    state.save_raw({"id": REQ_ID, "stage": "meta", "posts": req, "asked": time.time()})


def pending_request():
    from src import state
    req = state.load_raw(REQ_ID) or {}
    return req if req.get("posts") else None


def record_from_text(text):
    """Parse a free-form Telegram reply into numbers and save them. Returns a summary line."""
    from src.llm import chat_json
    from src import state
    req = pending_request()
    if not req:                     # no open check-in: map to the bot's posts of the last 3 weeks
        _, rows = _rows()
        recent = [(n, r) for n, r in rows if _urn(r) and "DRYRUN" not in _urn(r) and _age_days(r) <= 21]
        req = {"posts": [{"key": f"P{k}", "row": n, "note": f"{r.get('date','')[:10]} "
                          f"({_weekday(r)}) · {r.get('note','')[:70]}"}
                         for k, (n, r) in enumerate(reversed(recent), 1)]}
        if not req["posts"]:
            return "There are no recent bot posts to attach those numbers to."
    if text.strip().lower() in ("skip metrics", "skip", "no metrics"):
        state.save_raw({"id": REQ_ID, "stage": "meta", "posts": []})
        return "OK, skipped this round."
    listing = "\n".join(f"{p['key']}: {p['note']}" for p in req["posts"])
    out = chat_json("You turn messages into numbers. Reply only JSON.", f"""Posts awaiting numbers:
{listing}

Message: \"\"\"{text}\"\"\"
Extract numbers per post key. '4.2k' = 4200, '1.1M' = 1100000. Match a post by its key, its
date, its weekday ('yesterday', 'Saturday's video') or its topic. If no post is named, it is P1
(the newest). Leave out anything not mentioned.
Return JSON: {{"P1": {{"impressions": 0, "reactions": 0, "comments": 0, "reposts": 0, "saves": 0}}}}""",
                   temperature=0, role="strict", effort="low", max_tokens=800)
    header, rows = _rows()
    by_row = dict(rows)
    saved, left = [], []
    for p in req["posts"]:
        nums = out.get(p["key"]) if isinstance(out, dict) else None
        if not isinstance(nums, dict) or not any(nums.get(m) not in (None, "") for m in METRICS):
            left.append(p); continue
        upd = {m: int(float(nums[m])) for m in METRICS if nums.get(m) not in (None, "")}
        rec = dict(by_row.get(p["row"], {}), **upd)
        upd.update(engagement_rate=engagement_rate(rec), metrics_source="telegram",
                   checked_on=datetime.date.today().isoformat())
        _write(header, p["row"], upd)
        saved.append(f"{p['key']} ({upd.get('impressions','?')} impressions, {upd.get('engagement_rate','?')}% engagement)")
    if req.get("asked"):
        state.save_raw({"id": REQ_ID, "stage": "meta", "posts": left, "asked": req.get("asked")})
    msg = "📊 Saved: " + "; ".join(saved) if saved else "I couldn't find numbers in that."
    if saved:
        msg += _relearn()
    if left:
        msg += "\nStill missing: " + ", ".join(p["key"] for p in left)
    return msg


# ---------------------------------------------------------------- 2b. LinkedIn analytics export (.xlsx)
# LinkedIn gives personal accounts no analytics API, but its own export has every number.
# Tanya sends the file to the bot (Analytics -> Content -> Export, or one post's Export)
# and this fills the Published tab, matching by activity id or by publish date.
_LABELS = {"impressions": "impressions", "reactions": "reactions", "comments": "comments",
           "reposts": "reposts", "shares": "reposts", "saves": "saves"}


def _label(v):
    t = re.sub(r"[^a-z ]", "", str(v or "").lower()).strip()
    if t in ("post url", "url", "post link"):
        return "url"
    if "publish date" in t or t in ("post date", "date", "created date"):
        return "date"
    return _LABELS.get(t)


def _date(v):
    if isinstance(v, (datetime.date, datetime.datetime)):
        return (v.date() if isinstance(v, datetime.datetime) else v).isoformat()
    s = str(v or "").strip()
    for f in ("%m/%d/%Y", "%Y-%m-%d", "%d/%m/%Y", "%b %d, %Y", "%d %b %Y"):
        try:
            return datetime.datetime.strptime(s[:12].strip(), f).date().isoformat()
        except ValueError:
            pass
    return None


def _activity(url):
    m = re.search(r"(?:activity|share|ugcPost)[:-](\d{15,})", str(url or ""))
    return m.group(1) if m else None


def parse_export(path):
    """{post_key: {"url", "date", metric: n}} from a LinkedIn creator-analytics .xlsx."""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    posts = {}

    def add(url, date, metric, val):
        n = _num(val)
        if n is None or not (url or date):
            return
        key = _activity(url) or url or date
        p = posts.setdefault(key, {"url": url or "", "date": date})
        p["date"] = p.get("date") or date
        if metric:
            p[metric] = int(n)

    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        # a) single-post export: "Label | value" pairs
        kv = {}
        for r in rows:
            cells = [c for c in r if c not in (None, "")]
            if len(cells) >= 2 and _label(cells[0]):
                kv.setdefault(_label(cells[0]), cells[1])
        if kv.get("url") and any(k in kv for k in METRICS):
            for m in METRICS:
                if m in kv:
                    add(str(kv["url"]), _date(kv.get("date")), m, kv[m])
            continue
        # b) table export (e.g. TOP POSTS): header rows hold one or more "Post URL" groups
        groups = None
        for r in rows:
            labels = [_label(c) for c in r]
            if "url" in labels:
                groups = []
                for i, l in enumerate(labels):
                    if l == "url":
                        g = {"url": i}
                        for j in range(i + 1, min(i + 6, len(labels))):
                            if labels[j] in (None, "url"):
                                break
                            g[labels[j]] = j
                        groups.append(g)
                continue
            if not groups:
                continue
            for g in groups:
                url = r[g["url"]] if g["url"] < len(r) else None
                if not url or "linkedin" not in str(url):
                    continue
                d = _date(r[g["date"]]) if "date" in g and g["date"] < len(r) else None
                for m in METRICS:
                    if m in g and g[m] < len(r):
                        add(str(url), d, m, r[g[m]])
    return posts


def record_from_export(path):
    """Save the numbers from an export into the Published tab. Returns a Telegram summary."""
    from src import state
    posts = parse_export(path)
    if not posts:
        return ("I couldn't find post numbers in that file. Send LinkedIn's export: "
                "Analytics → Content → Export (or a single post → View analytics → Export).")
    header, rows = _rows()
    live = [(n, r) for n, r in rows if _urn(r) and "DRYRUN" not in _urn(r)]
    saved, unmatched = [], 0
    for p in posts.values():
        act = _activity(p.get("url"))
        hit = [(n, r) for n, r in live if act and act in str(r.get("post_link", ""))]
        if not hit and p.get("date"):
            same_day = [(n, r) for n, r in live if str(r.get("date", ""))[:10] == p["date"]]
            hit = same_day if len(same_day) == 1 else []
        if not hit:
            unmatched += 1
            continue
        row_no, rec = hit[0]
        upd = {m: p[m] for m in METRICS if m in p}
        if not upd:
            continue
        upd.update(engagement_rate=engagement_rate(dict(rec, **upd)), metrics_source="export",
                   checked_on=datetime.date.today().isoformat())
        _write(header, row_no, upd)
        saved.append((row_no, f"{rec.get('date','')[:10]}: {upd.get('impressions', rec.get('impressions') or '?')} impressions"))
    # close the open check-in for anything the file just filled
    req = pending_request()
    if req and saved:
        done = {n for n, _ in saved}
        state.save_raw({"id": REQ_ID, "stage": "meta", "asked": req.get("asked"),
                        "posts": [q for q in req["posts"] if q["row"] not in done]})
    if not saved:
        return f"📊 Read {len(posts)} posts from the file, but none matched a post the bot published."
    msg = f"📊 Updated {len(saved)} posts from your LinkedIn export:\n" + "\n".join(f"• {t}" for _, t in saved[:10])
    msg += _relearn()
    if unmatched:
        msg += f"\n({unmatched} other posts in the file weren't made by the bot, so I left them out.)"
    return msg


def _relearn():
    """Refresh the learnings right away, so the very next post uses them."""
    try:
        out = learn()
    except Exception as ex:
        print(f"  WARN learn failed: {ex}")
        return ""
    if not out:
        return "\n\n(Need numbers for 3+ posts before I can draw lessons.)"
    return ("\n\n🧠 Learnings updated for the next posts:\n✅ " + "\n✅ ".join(out.get("worked", [])[:3]) +
            "\n❌ " + "\n❌ ".join(out.get("didnt", [])[:2]) +
            "\n➡️ " + "\n➡️ ".join(out.get("do_next", [])[:3]))


def summary():
    """/metrics with no numbers: what the bot has, and how to add more."""
    from src import sheets
    _, rows = _rows()
    live = [r for _, r in rows if _urn(r) and "DRYRUN" not in _urn(r)]
    full = sum(1 for r in live if _num(r.get("impressions")))
    lines = [f"📊 {len(live)} posts tracked: reactions are read automatically every morning; "
             f"{full} also have impressions.",
             "", "Add more whenever you like (nothing waits for it):",
             "• Attach LinkedIn's export: Analytics → Content → Export (.xlsx), send it here",
             "• Or type: /metrics Nvidia poll 3.2k impressions, 41 comments, 6 reposts"]
    cur = (sheets.get_learnings() or "").strip()
    if cur:
        lines += ["", "🧠 Current learnings:", cur[:900]]
    return "\n".join(lines)


def download_tg_file(file_id, out_path):
    tok = config.get("TELEGRAM_BOT_TOKEN")
    r = requests.get(f"https://api.telegram.org/bot{tok}/getFile", params={"file_id": file_id}, timeout=30).json()
    data = requests.get(f"https://api.telegram.org/file/bot{tok}/{r['result']['file_path']}", timeout=60).content
    open(out_path, "wb").write(data)
    return out_path


# ---------------------------------------------------------------- 3. learn
def learn():
    """Write 'what worked / what didn't' insights into the Learnings cell."""
    from src import sheets
    from src.llm import chat_json
    header, rows = _rows()
    data = [r for _, r in rows if _num(r.get("impressions")) or
            (_num(r.get("reactions")) is not None and _age_days(r) >= 3)]
    if len(data) < 3:
        print(f"  performance: only {len(data)} posts with numbers, need 3+ to learn")
        return None
    for r in data:
        r["engagement_rate"] = r.get("engagement_rate") or engagement_rate(r)
        try:
            r["weekday"] = datetime.date.fromisoformat(str(r["date"])[:10]).strftime("%A")
        except ValueError:
            r["weekday"] = ""
    keep = ["date", "weekday", "posted_at", "note", "first_line", "format", "playbook", "archetype", "genre",
            "hook_pattern", "written_by", "mom_score"] + METRICS + ["engagement_rate"]
    table = "\n".join(json.dumps({k: r.get(k, "") for k in keep}, ensure_ascii=False) for r in data[-30:])
    # 23 Dec: the model once called an 813-view post a winner. Rank in code, so the facts are fixed.
    ranked = sorted([r for r in data[-30:] if _num(r.get("impressions"))],
                    key=lambda r: _num(r["impressions"]), reverse=True)
    line = lambda r: f'- {int(_num(r["impressions"])):,} views | {r.get("format")} | {(r.get("first_line") or r.get("note") or "")[:110]}'
    facts = ("TOP POSTS BY VIEWS (these are the winners, no others):\n" + "\n".join(line(r) for r in ranked[:5]) +
             "\nBOTTOM POSTS BY VIEWS (these are the losers):\n" + "\n".join(line(r) for r in ranked[-6:])) if len(ranked) >= 8 else ""
    out = chat_json("You are a LinkedIn growth analyst. Reply only JSON.", f"""Tanya's published posts
with their LinkedIn numbers (engagement_rate is weighted: comments x2, reposts and saves x3).
Some posts only have reactions (read automatically); compare those on reactions:
{table}

{facts}
Only call a post a winner if it is in the TOP list; only call it a loser if it is in the BOTTOM list.
Explain the gap with the hooks lens: line 1 hook, whether ordinary people (employees, freshers, startup
staff) clearly feel it, and whether there was a real surprise.

Judge reach by IMPRESSIONS (engagement rate on a post under ~3,000 impressions is noise).
Every format stays in the weekly plan (cards, text, carousels, videos, polls), so do NOT tell her to
drop or prefer a format. Instead explain what made posts win or lose WITHIN each format: topic,
India relevance, first line, angle, specificity, day/time. Give each format practical advice on how
its next post can reach more people. Be concrete and honest; say when a format has too few posts.
Return JSON: {{"worked": ["max 4 bullets about topics, hooks and angles"],
"didnt": ["max 3 bullets about topics, hooks and angles"],
"by_format": {{"card": "1-2 lines", "text": "1-2 lines", "carousel": "1-2 lines", "video": "1-2 lines", "poll": "1-2 lines"}},
"do_next": ["max 3 specific instructions that work for any format"]}}""",
                   temperature=0.2, role="strict", effort="low", max_tokens=1500)
    text = ("WHAT WORKED: " + " | ".join(out.get("worked", [])) +
            "\nWHAT DIDN'T: " + " | ".join(out.get("didnt", [])) +
            "\nHOW EACH FORMAT WINS: " + " | ".join(f"{k}: {v}" for k, v in (out.get("by_format") or {}).items()) +
            "\nDO NEXT: " + " | ".join(out.get("do_next", [])) +
            f"\n(based on {len(data)} posts, updated {datetime.date.today().isoformat()})")
    sheets.update_learnings(text)
    return out


# ---------------------------------------------------------------- morning routine
def morning_refresh(notify=True):
    """Fetch/ask for numbers, then refresh learnings. Never raises (job1 must still run)."""
    from src.notify import tg_send
    try:
        header, rows = _rows()
        hits = 0
        for row_no, rec in rows:
            age = _age_days(rec)
            urn = _urn(rec)
            if not urn or "DRYRUN" in urn or not 1 <= age <= 14:
                continue                       # numbers settle within two weeks
            nums = fetch_auto(urn, rec)
            if nums:
                rec.update(nums)
                src = "api" if "impressions" in nums else (rec.get("metrics_source") or "auto")
                nums.update(engagement_rate=engagement_rate(rec), metrics_source=src,
                            checked_on=datetime.date.today().isoformat())
                _write(header, row_no, nums); hits += 1
        print(f"  performance: {hits} posts refreshed automatically")
        from src import sheets
        before = (sheets.get_learnings() or "").split("\n(based on")[0]
        out = learn()
        after = (sheets.get_learnings() or "").split("\n(based on")[0]
        if out and notify and after != before:     # only message when the lesson changed
            tg_send("🧠 What your posts taught me:\n✅ " + "\n✅ ".join(out.get("worked", [])[:3]) +
                    "\n❌ " + "\n❌ ".join(out.get("didnt", [])[:2]))
        return out
    except Exception as ex:
        print(f"  WARN performance refresh failed: {ex}")
        return None
