"""
Weekly posting plan (India time). Edit DAY_PLAN to change days, times or the mix.

Why these times (studies from Nov 2026, converted to IST for an Indian professional audience):
- India-focused guides agree on Tue-Thu, roughly 9:00-12:00 IST, as the strongest window
  (WsCube 2026, Internshala 2026, RecurPost 2026).
- Buffer's global study of 4.8M posts (Sep 2026) finds Monday/Tuesday weakest and late
  afternoon (3-8pm) rising, with Wednesday 4pm the single strongest slot.
- Sprout Social: Monday 1-2pm, Tuesday 11am-5pm.
So: Monday gets a light lunch-time post, Tue/Wed/Fri get the morning window, and Thursday
tests the late-afternoon window. The learnings loop records posting time, so the plan can
be adjusted with Tanya's own numbers after a few weeks.
"""
import datetime

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))

# weekday: 0 = Monday. Keep times on :00 or :30 (the clock runs every 30 min).
DAY_PLAN = {
    0: {"time": "12:30", "label": "Witty Monday",
        "playbooks": ["witty-trend", "one-liner"],
        "brief": "a light, witty take on something trending, anchored on a name everyone knows; a tweet-style card; end with a question people answer from their own life"},
    1: {"time": "12:30", "label": "Teardown Tuesday",      # timing test from 22 Dec (was 10:30, weak every week)
        "playbooks": ["teardown"],
        "brief": "a CAREER & MONEY teardown carousel: open up one Indian company's or brand's move layer by layer and show "
                 "what it means for its employees, customers or investors (pay, jobs, prices, savings); built for saves"},
    2: {"time": "13:00", "label": "Number Wednesday",       # timing test from 23 Dec (was 11:00, weak every week)
        "playbooks": ["one-liner", "one-chart"],
        "brief": "THE NUMBER OF THE WEEK: one striking, verified number from this week's news that Indian professionals "
                 "feel (salaries, layoffs, prices, EMIs, savings, a big brand's money), put next to a comparison that makes it "
                 "land; a bold card, or a chart only when one comparison IS the story"},
    3: {"time": "16:30", "label": "Debate Thursday",
        "playbooks": ["contrarian-take", "lateral-take"],
        "brief": "a topic Indian professionals GENUINELY split on (careers, pay, promotions, work culture, money decisions, "
                 "company strategy everyone has an opinion on): take one clear side that a smart person could argue against; "
                 "not a niche industry analysis"},
    4: {"time": "10:00", "label": "Fun Friday",
        "playbooks": ["witty-trend", "one-liner"],
        "brief": "fun and relatable: a trending moment (film, cricket, viral app, festival sale) and the money or job lesson inside it, as a bold card"},
}

# 24 Dec 2026: polls and voice videos dropped (Algorithm Insights 2026 + her own numbers: videos 281-1,853
# views, poll 52). Weekends are now first-person opinion posts on the main topic.
DAY_PLAN[5] = {"time": "11:00", "label": "Story Saturday",
               "playbooks": ["contrarian-take", "lateral-take"],
               "brief": "a weekend read: one real person or group from this week's news about Indian tech careers or money "
                        "(a laid-off engineer, a fresher's offer, a founder's shutdown), told as a short story, then Tanya's "
                        "own stance on it in first person and what most people miss"}

DAY_PLAN[6] = {"time": "11:00", "label": "Money Sunday",
               "playbooks": ["one-liner", "contrarian-take"],
               "brief": "salaried people's own money: take-home pay vs CTC, hikes, appraisals, tax, severance, notice "
                        "periods, ESOPs, rent, EMIs; one sharp true takeaway with the maths shown, and Tanya's stance"}

# Every second Wednesday (from 9 Dec 2026) the one-picture slot becomes a data-race video.
RACE_ANCHOR = datetime.date(2026, 12, 9)
RACE_PLAN = {"time": "13:00", "label": "Data-race Wednesday", "playbooks": ["data-race"],
             "brief": "a story with a long public data history (market share, sales, users, prices over several years) "
                      "told as a bar-chart race video; only pick topics where official monthly or yearly numbers exist "
                      "for 3+ players over 3+ years"}


# Tuesday: the teardown carousel only every second week (from 8 Dec); the other Tuesdays are a card.
TEARDOWN_ANCHOR = datetime.date(2026, 12, 8)
CARD_TUESDAY = {"time": "12:30", "label": "Card Tuesday", "playbooks": ["one-liner", "witty-trend"],
                "brief": "one bold card on careers and money: the sharpest true takeaway of a business story for Indian "
                         "professionals (jobs, pay, prices, brands they use)"}


def is_card_tuesday(day):
    return day.weekday() == 1 and day >= TEARDOWN_ANCHOR and ((day - TEARDOWN_ANCHOR).days // 7) % 2 == 1


def is_race_day(day):
    return day.weekday() == 2 and day >= RACE_ANCHOR and ((day - RACE_ANCHOR).days // 7) % 2 == 0


AUTO_PICK_AFTER_MIN = 30      # no reply at Gate 1 for 30 min (08:00 -> 08:30): pick #1
JOB1_AT = "08:00"


def now():
    return datetime.datetime.now(IST)


def plan_for(day=None):
    day = day or now().date()
    if is_race_day(day):
        return RACE_PLAN
    if is_card_tuesday(day):
        return CARD_TUESDAY
    if day.weekday() == 5 and day < datetime.date(2026, 12, 26):     # timing test starts after this Saturday
        return dict(DAY_PLAN[5], time="18:00")
    return DAY_PLAN.get(day.weekday())


def slot(day=None):
    """Today's publish time as an aware datetime, or None on weekends."""
    day = day or now().date()
    p = plan_for(day)
    if not p:
        return None
    h, m = map(int, p["time"].split(":"))
    return datetime.datetime(day.year, day.month, day.day, h, m, tzinfo=IST)


def plan_text(day=None):
    p = plan_for(day)
    return (f"TODAY'S SLOT: {p['label']} — publish at {p['time']} IST. Prefer playbooks "
            f"{', '.join(p['playbooks'])}: {p['brief']}.") if p else ""


FORMAT_WORDS = ("carousel", "slides", "text only", "text post", "card", "chart", "image", "picture", "pdf")


def fit(angle, day=None):
    """Make an angle match the day's plan (26 Nov: a Thursday 'debate' slot published a
    data-story carousel because the plan was only a hint in the prompt).
    Returns (angle, note). The topic is kept; only the playbook and format change.
    If Tanya asked for a format herself in her feedback, her choice wins."""
    p = plan_for(day)
    if not p:
        return angle, ""
    fb = str(angle.get("extra_direction") or "").lower()
    if any(w in fb for w in FORMAT_WORDS):
        return angle, ""
    from src.write import PLAYBOOKS
    if angle.get("playbook") in p["playbooks"]:      # right playbook: make sure the format matches it too
        medium = PLAYBOOKS[angle["playbook"]]["medium"]
        if angle.get("format") != medium:
            return dict(angle, format=medium), f"format set to {medium} for {p['label']}"
        return angle, ""
    new = p["playbooks"][0]
    angle = dict(angle, playbook=new, format=PLAYBOOKS[new]["medium"],
                 original_playbook=angle.get("playbook"))
    return angle, f"written as a {new} ({PLAYBOOKS[new]['medium']}) to fit {p['label']}"


INDIA_PER_WEEK = 2


MAIN_TOPIC = ("Indian tech careers and money: jobs, pay, hikes, layoffs, hiring, promotions, work culture, "
              "take-home pay, tax, ESOPs, and Indian tech companies and startups as places to work")
OFF_TOPIC_PER_WEEK = 1     # ~80% of posts on the main topic (Algorithm Insights 2026)


def off_topic_this_week(day=None):
    from src import state
    day = day or now().date()
    monday = day - datetime.timedelta(days=day.weekday())
    n = 0
    for it in state.list_by_stage("published"):
        ts = float(it.get("updated") or 0)
        d = datetime.datetime.fromtimestamp(ts, IST).date() if ts else None
        if d and monday <= d <= day and (it.get("angle") or {}).get("on_topic") is False:
            n += 1
    return n


def topic_quota(ranked, day=None):
    """Keep ~80% on the main topic: once this week's off-topic allowance is used, #1 must be on topic."""
    if not ranked or ranked[0].get("on_topic") is not False:
        return ranked
    try:
        if off_topic_this_week(day) < OFF_TOPIC_PER_WEEK:
            return ranked
    except Exception as ex:
        print(f"  topic quota check skipped: {ex}")
        return ranked
    idx = next((i for i, a in enumerate(ranked) if a.get("on_topic") is not False), None)
    if idx is None:
        return ranked
    pick, _ = fit(ranked.pop(idx), day)
    pick["rotation"] = (pick.get("rotation") or "") + " · main topic"
    return [pick] + ranked


def india_posts_this_week(day=None):
    from src import state
    day = day or now().date()
    monday = day - datetime.timedelta(days=day.weekday())
    n = 0
    for it in state.list_by_stage("published"):
        ts = float(it.get("updated") or 0)
        d = datetime.datetime.fromtimestamp(ts, IST).date() if ts else None
        if d and monday <= d <= day and (it.get("angle") or {}).get("india_centric"):
            n += 1
    return n


def india_quota(ranked, day=None):
    """At least INDIA_PER_WEEK India-centric posts a week (Indian company, policy or workers at
    the centre), even when they are not the top news. Until the quota is met, #1 is India-centric."""
    if not ranked or ranked[0].get("india_centric"):
        return ranked
    try:
        if india_posts_this_week(day) >= INDIA_PER_WEEK:
            return ranked
    except Exception as ex:
        print(f"  india quota check skipped: {ex}")
        return ranked
    idx = next((i for i, a in enumerate(ranked) if a.get("india_centric")), None)
    if idx is None:
        return ranked
    pick, _ = fit(ranked.pop(idx), day)
    pick["rotation"] = (pick.get("rotation") or "") + " · India story (2 a week)"
    return [pick] + ranked


def order_for_today(ranked, day=None):
    """#1 is auto-published, so it must fit today's plan: move the best fitting idea to the
    top, or reshape #1 if none fits. Also writes a true 'rotation' line for Gate 1."""
    p = plan_for(day)
    if not p or not ranked:
        return ranked
    idx = next((i for i, a in enumerate(ranked) if a.get("playbook") in p["playbooks"]), None)
    if idx is None:
        ranked[0], _ = fit(ranked[0], day)
    elif idx > 0:
        ranked.insert(0, ranked.pop(idx))
    for a in ranked:
        a["rotation"] = (f"fits today's slot: {p['label']}, {p['time']} IST"
                         if a.get("playbook") in p["playbooks"] else
                         f"different format; if picked it is written as a {p['playbooks'][0]} for {p['label']}")
    return ranked
