"""The daily clock: auto-pick at 08:30, auto-publish at the slot, never twice, weekends off."""
import os, sys, time, datetime
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import pytest


class FakeState:
    def __init__(self): self.items = {}
    def list_by_stage(self, st): return [dict(v) for v in self.items.values() if v["stage"] == st]
    def set_stage(self, iid, st, **kw): self.items[iid].update(stage=st, updated=time.time(), **kw)
    def load_raw(self, iid): return self.items.get(iid)
    def save_raw(self, obj): self.items[obj["id"]] = dict(obj)


@pytest.fixture
def env(monkeypatch):
    import src.scheduler as S, src.schedule as SC, src.telegram_bot as TB
    st = FakeState(); sent, trig = [], []
    monkeypatch.setattr(S, "state", st); monkeypatch.setattr(S, "tg_send", sent.append)
    def promote(s, idx, trigger_fn):
        st.items[s["id"]]["stage"] = "rejected"
        st.items["item1"] = {"id": "item1", "stage": "topic_approved", "created": time.time(), "updated": time.time()}
        trigger_fn("job2", item_id="item1")
    monkeypatch.setattr(TB, "_promote_and_draft", promote)
    def at(y, mo, d, h, mi):
        monkeypatch.setattr(SC, "now", lambda: datetime.datetime(y, mo, d, h, mi, tzinfo=SC.IST))
    return S, st, sent, trig, at


def T(trig): return lambda job, **kw: trig.append((job, kw.get("item_id")))


def test_day_flow(env):
    S, st, sent, trig, at = env
    at(2026, 11, 24, 8, 0)                        # Tuesday 08:00
    S.tick(T(trig)); assert trig[-1][0] == "job1"
    S.tick(T(trig)); assert sum(1 for j, _ in trig if j == "job1") == 1      # not twice
    st.items["set1"] = {"id": "set1", "stage": "proposed_set", "created": time.time() - 26 * 60,
                        "candidates": [{"headline": "A"}, {"headline": "B"}]}
    at(2026, 11, 24, 8, 15); S.tick(T(trig)); assert trig[-1][0] == "job1"   # too early to auto-pick
    at(2026, 11, 24, 8, 30); S.tick(T(trig)); assert trig[-1] == ("job2", "item1")
    st.items["item1"]["stage"] = "drafted"
    at(2026, 11, 24, 10, 0); S.tick(T(trig)); assert trig[-1][0] == "job2"   # before 10:30 slot
    at(2026, 11, 24, 10, 31); S.tick(T(trig)); assert trig[-1] == ("job3", "item1")
    n = len(trig); S.tick(T(trig)); assert len(trig) == n                    # never double-post


def test_weekend_off(env):
    S, st, sent, trig, at = env
    at(2026, 11, 28, 9, 0)                        # Saturday
    assert S.tick(T(trig)) == "weekend" and not trig
