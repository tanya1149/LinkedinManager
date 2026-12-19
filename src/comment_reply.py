"""
Auto-reply to comments on Tanya's posts (safe replies only).

LinkedIn gives personal accounts no way to READ comments, but it emails every new comment.
A tiny Google Apps Script in the inbox that gets those emails (see tools/comment_watcher.gs)
forwards each one to the bot (Render /?comment=1) within ~1 minute. Here we:

  1. pull the comment id, the post, the commenter and the comment text out of the email,
  2. sort it: SAFE (praise, agreement, own experience, simple opinion/question) -> auto-reply;
     SKIP (spam, links, promo, #cfbr / tags-only, one word); ASK (disagreement, criticism,
     anger, politics, religion, personal hardship, requests for facts/advice, unsure) -> Telegram,
  3. write ONE warm sentence (max 20 words) that responds to what they actually said: no new
     facts, numbers, links, promises or advice, no other names,
  4. respect limits (15 per post, 30 a day, first 48 h, once per person per post) and the
     /autoreply on|off switch, post it via LinkedIn's API, and tell Tanya on Telegram (with undo).
"""
import re, html, json, time, urllib.parse, datetime
import requests
import config

MAX_PER_POST, MAX_PER_DAY, MAX_AGE_H, MAX_WORDS = 15, 30, 48, 20
META = "__autoreply__"


# ---------------------------------------------------------------- 1. read the email
def parse_email(subject, body, html_body=""):
    """-> {comment_urn, post_urn, name, text} or None."""
    raw = urllib.parse.unquote(urllib.parse.unquote(html_body or "")) + "\n" + urllib.parse.unquote(body or "")
    m = re.search(r"urn:li:comment:\((urn:li:(?:activity|ugcPost|share):\d+|activity:\d+|ugcPost:\d+),(\d+)\)", raw)
    if not m:
        return None
    parent = m.group(1) if m.group(1).startswith("urn:") else "urn:li:" + m.group(1)
    comment_urn = f"urn:li:comment:({parent},{m.group(2)})"
    name = ""
    nm = re.match(r"\s*(.+?)\s+(?:commented|replied|mentioned)", subject or "")
    if nm:
        name = nm.group(1).strip()
    text = _comment_text(body or html.unescape(re.sub(r"<[^>]+>", " ", html_body or "")), name)
    return {"comment_urn": comment_urn, "post_urn": parent, "name": name, "text": text}


def _comment_text(body, name):
    """The comment sits between the commenter line and the 'Reply'/'View' links in LinkedIn's email."""
    t = re.sub(r"[ \t]+", " ", body)
    lines = [l.strip() for l in t.splitlines() if l.strip()]
    stop = re.compile(r"^(reply|view|see|like|unsubscribe|this email|you are receiving|help|linkedin)", re.I)
    start = 0
    for i, l in enumerate(lines):
        if name and name.split()[0].lower() in l.lower() and ("comment" in l.lower() or "replied" in l.lower()):
            start = i + 1
            break
    out = []
    for l in lines[start:start + 12]:
        if stop.match(l) or l.startswith("http"):
            break
        out.append(l)
    return " ".join(out)[:1200]


# ---------------------------------------------------------------- 2+3. sort and write
RULES = """You reply to comments on Tanya Gupta's LinkedIn posts, as Tanya. Decide first:
SAFE = praise, agreement, a personal experience, a simple opinion, a simple question answerable from the post.
ACK  = a civil disagreement, a counter-point, mild criticism or a different view (no insults).
SKIP = spam, links, promotion, sales pitch, job ask, only tags/emoji/'#cfbr'/'interesting', one or two words.
ASK  = only these: insults, abuse, threats or hate; politics, religion, caste or gender debates; personal hardship
       (layoff, health, money trouble); a request for facts, numbers, advice or predictions; claims about a named person.
For SAFE: ONE warm, specific sentence (max 20 words) that responds to what they actually said.
For ACK: ONE gracious sentence (max 20 words) that thanks them for the perspective and names the idea they raised,
  WITHOUT agreeing or disagreeing on facts and WITHOUT a counter-argument (e.g. 'Fair challenge, Ravi, the export-control
  angle is a real limit I should have called out.' is NOT allowed (it concedes); 'Appreciate you pushing on this, Ravi,
  the AI angle deserves its own post.' IS allowed).
Never add a fact, number, link, promise, advice, opinion beyond the post, or any name except the commenter's first name.
No hashtags, no 'Thanks for sharing', no emojis except at most one. Sound like a person, not a brand."""


def decide(comment, post_text="", recent=()):
    from src.llm import chat_json
    out = chat_json(RULES + "\nReply only JSON.", f"""POST (what Tanya wrote): {post_text[:1500]}
COMMENT by {comment.get('name') or 'someone'}: \"\"\"{comment.get('text','')}\"\"\"
Replies already used recently (do not repeat their wording): {list(recent)[-8:]}
Return JSON: {{"category": "SAFE|ACK|SKIP|ASK", "why": "short", "reply": "only if SAFE or ACK"}}""",
                    temperature=0.5, role="strict", effort="low", max_tokens=400)
    if not isinstance(out, dict):
        return {"category": "ASK", "why": "no answer from the AI"}
    cat = str(out.get("category", "ASK")).upper()
    reply = str(out.get("reply") or "").strip()
    if cat in ("SAFE", "ACK"):
        problem = check_reply(reply, comment)
        if problem:
            return {"category": "ASK", "why": f"reply failed the safety check ({problem})", "reply": reply}
    return {"category": cat if cat in ("SAFE", "ACK", "SKIP", "ASK") else "ASK", "why": out.get("why", ""), "reply": reply}


COMMON = set("""i i'm i've i'd i'll india indian absolutely agree agreed glad love loved so that that's this thank thanks
yes yeah exactly totally true well great spot couldn't could haha hi hey good nice fair right appreciate appreciated
you you're your it it's what really such the a and but well said wonderful happy honestly always same oh wow
hope means much interesting point points""".split())

BANNED = re.compile(r"(https?://|www\.|#\w|@\w|\d|thanks for sharing|dm me|guarantee|promise|invest|buy|sell)", re.I)


def check_reply(reply, comment):
    """Hard rules in code, so a bad AI answer can never go out."""
    if not reply:
        return "empty"
    if len(reply.split()) > MAX_WORDS:
        return "too long"
    if BANNED.search(reply):
        return "has a number, link, tag or banned phrase"
    if reply.count(".") + reply.count("!") + reply.count("?") > 2:
        return "more than one sentence"
    first = (comment.get("name") or "").split()[:1]
    words = re.findall(r"\b[A-Z][a-zA-Z']*\b", reply)
    for i, w in enumerate(words):
        if w in first or w.lower() in COMMON:
            continue
        return "names someone other than the commenter"
    return ""


# ---------------------------------------------------------------- 4. limits, post, tell her
def _meta():
    from src import state
    m = state.load_raw(META) or {}
    m.setdefault("id", META); m.setdefault("stage", "meta"); m.setdefault("on", True)
    m.setdefault("done", []); m.setdefault("recent", [])
    return m


def _save(m):
    from src import state
    m["done"] = m["done"][-400:]; m["recent"] = m["recent"][-30:]
    state.save_raw(m)


def set_enabled(on):
    m = _meta(); m["on"] = bool(on); _save(m)
    return "✅ Auto-replies are ON." if on else "⏸ Auto-replies are OFF. Comments will come to you here instead."


def _post_info(post_urn):
    """Published date and text of our own post, from the State tab (None if it isn't one of ours)."""
    from src import state
    pid = post_urn.split(":")[-1]
    for it in state.list_by_stage("published"):
        if pid in str(it.get("post_urn", "")) or pid in str(it.get("activity_urn", "")):
            return it
    return None


def reply_to(parent_comment_urn, text):
    actor = config.get("LINKEDIN_PERSON_URN")
    obj = parent_comment_urn.split("(")[1].split(",")[0]
    h = {"Authorization": f"Bearer {config.get('LINKEDIN_ACCESS_TOKEN')}", "X-Restli-Protocol-Version": "2.0.0",
         "Content-Type": "application/json"}
    url = f"https://api.linkedin.com/v2/socialActions/{urllib.parse.quote(parent_comment_urn, safe='')}/comments"
    r = requests.post(url, headers=h, json={"actor": actor, "object": obj, "parentComment": parent_comment_urn,
                                             "message": {"text": text}}, timeout=30)
    r.raise_for_status()
    return r.json().get("$URN") or r.headers.get("x-restli-id") or r.json().get("id")


def delete_reply(parent_comment_urn, reply_id):
    h = {"Authorization": f"Bearer {config.get('LINKEDIN_ACCESS_TOKEN')}", "X-Restli-Protocol-Version": "2.0.0"}
    actor = urllib.parse.quote(config.get("LINKEDIN_PERSON_URN"), safe="")
    url = (f"https://api.linkedin.com/v2/socialActions/{urllib.parse.quote(parent_comment_urn, safe='')}"
           f"/comments/{reply_id}?actor={actor}")
    return requests.delete(url, headers=h, timeout=30).status_code in (200, 204)


def handle(email):
    """Entry point from the webhook. Returns a short status string."""
    from src.notify import tg_send
    c = parse_email(email.get("subject", ""), email.get("body", ""), email.get("html", ""))
    if not c:
        return "not a comment email"
    m = _meta()
    cid = c["comment_urn"]
    if cid in [d.get("cid") for d in m["done"]]:
        return "already handled"
    name = c.get("name") or "Someone"
    me = (config.get("LINKEDIN_OWNER_NAME") or "Tanya Gupta").lower()
    if name.lower() == me:
        return "own comment"

    def ask(why):
        m["done"].append({"cid": cid, "t": time.time(), "result": "ask"}); _save(m)
        tg_send(f"💬 New comment from {name} (not auto-replied: {why}):\n\n“{c['text'][:500]}”\n\n"
                f"Reply 'draft reply' if you want me to suggest one.")
        return f"ask: {why}"

    if not m["on"]:
        return ask("auto-replies are off")
    post = _post_info(c["post_urn"])
    if post and time.time() - float(post.get("updated") or 0) > MAX_AGE_H * 3600:
        return ask(f"post is older than {MAX_AGE_H} h")
    today = datetime.date.today().isoformat()
    done_ok = [d for d in m["done"] if d.get("result") == "replied"]
    if sum(1 for d in done_ok if d.get("day") == today) >= MAX_PER_DAY:
        return ask("daily limit reached")
    if sum(1 for d in done_ok if d.get("post") == c["post_urn"]) >= MAX_PER_POST:
        return ask("limit for this post reached")
    if any(d.get("post") == c["post_urn"] and d.get("name") == name for d in done_ok):
        return ask("already replied to this person on this post")
    if not c["text"]:
        return ask("couldn't read the comment text from the email")
    post_text = ((post or {}).get("deck") or {}).get("caption", "")
    d = decide(c, post_text, m["recent"])
    if d["category"] == "SKIP":
        m["done"].append({"cid": cid, "t": time.time(), "result": "skip"}); _save(m)
        return f"skip: {d.get('why','')}"
    if d["category"] not in ("SAFE", "ACK"):
        return ask(d.get("why") or "needs your judgement")
    rid = reply_to(cid, d["reply"])
    m["done"].append({"cid": cid, "t": time.time(), "result": "replied", "day": today, "post": c["post_urn"],
                      "name": name, "reply_id": str(rid or "")})
    m["recent"].append(d["reply"]); m["last"] = {"cid": cid, "rid": str(rid or "")}
    _save(m)
    tg_send(f"↩️ Auto-replied to {name}:\n“{c['text'][:200]}”\n→ {d['reply']}\n\n(No action needed. 'undo' deletes it, "
            "'/autoreply off' stops auto-replies.)", silent=True)
    return "replied"


def undo_last():
    m = _meta(); last = m.get("last") or {}
    if not last.get("rid"):
        return "Nothing to undo."
    rid = last["rid"].split(",")[-1].strip(")") if "," in last["rid"] else last["rid"]
    ok = delete_reply(last["cid"], rid)
    m["last"] = {}; _save(m)
    return "🗑 Deleted the last auto-reply." if ok else "Couldn't delete it; please remove it on LinkedIn."
