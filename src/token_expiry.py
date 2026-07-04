import sys, os, time, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import config

STAMP = "data/state/token_issued.txt"   # unix time the token was last created
LIFETIME = 60 * 86400                    # LinkedIn access token ~60 days
WARN_AT   = 5 * 86400                    # warn when <5 days remain

def mark_issued():
    os.makedirs(os.path.dirname(STAMP), exist_ok=True)
    open(STAMP, "w").write(str(int(time.time())))

def days_left():
    if not os.path.exists(STAMP):
        return None
    issued = int(open(STAMP).read().strip())
    return (issued + LIFETIME - time.time()) / 86400

def needs_warning():
    d = days_left()
    return d is not None and d <= (WARN_AT / 86400)

if __name__ == "__main__":
    d = days_left()
    print("days left:", round(d, 1) if d is not None else "unknown (run mark_issued first)")