"""
Understands free-form Telegram replies, e.g.
  "go with the second one but make it about kirana stores"  -> pick 2 + changes
  "looks great, ship it"                                    -> approve
  "hook is boring, open with the 13-year wait"              -> revise the draft
  "from now on never use hashtags"                          -> save a standing rule
  "love this, this is how all my posts should sound. post"  -> approve + save a rule
Simple replies ("2", "ok", "no") skip the AI entirely.
"""
import sys, os, re, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SIMPLE = re.compile(r"^\s*([1-9]|ok|okay|yes|y|no|n|go|post|publish|approve|reject|skip|resend|\?)\s*$", re.I)

GATES = {
    "proposed_set": "Tanya is looking at a numbered list of topic ideas (Gate 1).",
    "await_confirm": "Tanya picked a topic and is reviewing the revised idea before drafting.",
    "drafted": "Tanya is reviewing the finished draft post + visual (Gate 2), before publishing.",
}


def understand(text, stage, n_options=0, context=""):
    """-> {"action": pick|approve|reject|revise|new|none, "pick": int|None,
           "feedback": str, "guideline": str, "scope": str, "reply": str}"""
    if SIMPLE.match(text):
        return {"action": "simple"}
    try:
        from src.performance import pending_request
        req = pending_request()
    except Exception:
        req = None
    if req:
        context += "\nOpen metrics check-in for: " + ", ".join(f"{p['key']} ({p['note'][:40]})" for p in req["posts"])
    from src.llm import chat_json
    user = f"""You are the assistant inside Tanya's LinkedIn content bot on Telegram.
Situation: {GATES.get(stage, 'Nothing is waiting for her review.')}
{('There are ' + str(n_options) + ' options numbered 1-' + str(n_options) + '.') if n_options else ''}
{context}

Her message: \"\"\"{text}\"\"\"

Work out what she wants:
- action:
  "pick"    = choose a topic from the list (set 'pick' to its number; put any requested
              changes to that topic in 'feedback')
  "approve" = she is happy: draft it (at the confirm step) or publish it (at Gate 2)
  "reject"  = drop it / none of these / start over with new ideas
  "revise"  = change this specific post or idea (put clear, actionable instructions in 'feedback')
  "new"     = she wants a fresh set of topics
  "metrics" = she is reporting post numbers (impressions, reactions, comments, reposts, saves)
              for the posts in the open metrics check-in, or says 'skip metrics'
  "none"    = only a general comment or standing rule, no action on the current item
- guideline: ONLY if she states a lasting preference for ALL future posts ("from now on",
  "always", "never", "this is how I like my posts", "in general", "going forward").
  Rewrite it as one clear standing instruction in plain words. Otherwise "".
  Feedback about only this post is NOT a guideline.
- scope of the guideline: "angles" (topic choice), "writing" (words, hooks, tone, length),
  "visuals" (images, slides, charts, colours) or "all".
- reply: one short, friendly confirmation of what you'll do (max 15 words).
Return JSON: {{"action":"...","pick":null,"feedback":"","guideline":"","scope":"all","reply":"..."}}"""
    try:
        out = chat_json("You map chat messages to bot actions. Reply only JSON.", user,
                        temperature=0, role="strict", max_tokens=1200, effort="low")
    except Exception as ex:
        print(f"  WARN intent parsing failed: {ex}")
        return {"action": "revise", "feedback": text, "guideline": "", "reply": ""}
    if out.get("action") == "pick":
        try:
            out["pick"] = int(out.get("pick"))
        except (TypeError, ValueError):
            out["action"] = "none"
    return out


def to_command(intent, stage):
    """Turn an intent into the simple text the existing gate handlers already understand."""
    a, fb = intent.get("action"), (intent.get("feedback") or "").strip()
    if a == "approve" and stage == "proposed_set":
        return None   # "looks good" without saying which topic: ask for the number
    if a == "pick" and stage == "proposed_set":
        return f"{intent['pick']} {fb}".strip()
    if a == "approve":
        return "ok"
    if a in ("reject", "new"):
        return "no"
    if a == "revise" and fb:
        return fb
    return None   # nothing to do on the current item
