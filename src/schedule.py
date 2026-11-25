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
    1: {"time": "10:30", "label": "Teardown Tuesday",
        "playbooks": ["teardown"],
        "brief": "a carousel that opens up one company, deal or product layer by layer (built for saves)"},
    2: {"time": "11:00", "label": "One-picture Wednesday",
        "playbooks": ["one-liner", "one-chart"],
        "brief": "ONE picture that tells the whole story at a glance: a bold tweet-style card, or a chart only when one comparison IS the story"},
    3: {"time": "16:30", "label": "Debate Thursday",
        "playbooks": ["contrarian-take", "lateral-take"],
        "brief": "a clear, arguable position that invites people to disagree in the comments"},
    4: {"time": "10:00", "label": "Fun Friday",
        "playbooks": ["witty-trend", "lateral-take"],
        "brief": "fun and relatable: a trending moment (film, cricket, viral app, festival sale) and the business lesson inside it, ending with a question"},
}

AUTO_PICK_AFTER_MIN = 30      # no reply at Gate 1 for 30 min (08:00 -> 08:30): pick #1
JOB1_AT = "08:00"


def now():
    return datetime.datetime.now(IST)


def plan_for(day=None):
    day = day or now().date()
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
