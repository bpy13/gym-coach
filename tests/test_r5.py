"""Task R5: every plan is stored approved; a break week gets no message and no new plan
(made-up data)."""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from fakes import FakeClaude
from gym_coach.coach import TOOLS
from gym_coach.llm import Claude
from gym_coach.router import Router
from gym_coach.scheduler import Scheduler
from gym_coach.store import Store

HK = ZoneInfo("Asia/Hong_Kong")
EQ = "examples/equipment.md"
PROFILE = "examples/profile.md"
MODEL = "claude-opus-5-5"


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    yield s
    s.close()


def ex():
    return {"name": "Press", "equipment": "Chest press", "sets": 3,
            "rep_low": 8, "rep_high": 12, "weight_kg": 20}


def week_of(monday: str):
    first = datetime.fromisoformat(monday)
    days = [(first + timedelta(days=n)).date().isoformat() for n in (1, 3, 6)]
    return json.dumps({"message": "Your week.", "sessions": [
        {"date": d, "kind": "strength", "exercises": [ex()]} for d in days]})


class Clock:
    def __init__(self, *args):
        self.t = datetime(*args, tzinfo=HK)

    def __call__(self):
        return self.t


def setup(store, replies, clock):
    fake = FakeClaude(list(replies))
    r = Router(store, Claude(fake, store, 5.0, now=clock), "claude-haiku-5-5", MODEL,
               now=clock, profile_path=PROFILE, equipment_path=EQ)
    sent = []
    return r, fake, Scheduler(store, sent.append, now=clock, plan_week=r.plan_rest_of_week), sent


def statuses(store, start, end):
    return {r["status"] for r in store.plan_sessions(start, end)}


# (1) plans are approved at once

def test_the_seven_oclock_plan_is_stored_approved(store):
    clock = Clock(2026, 12, 7, 7, 0)  # Monday, nothing planned
    _, fake, sch, sent = setup(store, [week_of("2026-12-07")], clock)
    sch.tick()
    assert statuses(store, "2026-12-07", "2026-12-13") == {"approved"}
    assert len(fake.calls) == 1 and len(sent) == 1  # Monday's jog went out


def test_propose_stores_approved_and_asks_nothing(store):
    clock = Clock(2026, 12, 3, 12, 0)
    r, _, _, _ = setup(store, [week_of("2026-12-07")], clock)
    reply = r.handle("/propose")
    assert statuses(store, "2026-12-07", "2026-12-13") == {"approved"}
    assert "approv" not in reply.lower().replace("no need to approve", "")


def test_no_approval_tool_for_the_coach(store):
    assert not any("approv" in t["name"] for t in TOOLS)


def test_a_future_approved_week_can_still_be_revised(store):
    clock = Clock(2026, 12, 3, 12, 0)
    r, fake, _, _ = setup(store, [week_of("2026-12-07"), week_of("2026-12-07")], clock)
    r.handle("/propose")
    r.handle("/propose")
    assert len(fake.calls) == 2
    assert len(store.plan_sessions("2026-12-07", "2026-12-13")) == 6  # replaced, not added


def test_a_started_week_is_kept_and_next_week_is_planned(store):
    store.add_plan_session("2026-12-08", "home", "strength", "approved", [ex()])
    store.add_plan_session("2026-12-10", "home", "strength", "approved", [ex()])
    clock = Clock(2026, 12, 8, 12, 0)  # Tuesday: this week's session is today
    r, _, _, _ = setup(store, [week_of("2026-12-14")], clock)
    r.handle("/propose")
    assert store.plan_session("2026-12-10")["exercises"][0]["weight_kg"] == 20
    assert statuses(store, "2026-12-14", "2026-12-20") == {"approved"}


# (2) a break week: rows skipped, no message, not planned again

def test_break_week_sends_nothing_and_is_not_replanned(store):
    store.add_plan_session("2026-12-04", "home", "cardio", "skipped", [])
    store.add_plan_session("2026-12-06", "parents", "strength", "skipped", [ex()])
    clock = Clock(2026, 12, 3, 7, 0)
    _, fake, sch, sent = setup(store, [week_of("2026-12-07")], clock)
    for day in (3, 4, 5, 6):  # Thu (no row) to Sun
        for hm in ((7, 0), (12, 0), (21, 0)):
            clock.t = datetime(2026, 12, day, *hm, tzinfo=HK)
            sch.tick()
    assert sent == [] and fake.calls == []
    assert statuses(store, "2026-12-03", "2026-12-06") == {"skipped"}
    clock.t = datetime(2026, 12, 7, 7, 0, tzinfo=HK)  # Monday: planning resumes
    sch.tick()
    assert len(fake.calls) == 1 and len(sent) == 1 and "Mon 7 Dec" in sent[0]


def test_propose_during_a_break_plans_next_week(store):
    store.add_plan_session("2026-12-04", "home", "cardio", "skipped", [])
    store.add_plan_session("2026-12-06", "parents", "strength", "skipped", [ex()])
    clock = Clock(2026, 12, 3, 12, 0)
    r, _, _, _ = setup(store, [week_of("2026-12-07")], clock)
    r.handle("/propose")
    assert statuses(store, "2026-12-03", "2026-12-06") == {"skipped"}
    assert statuses(store, "2026-12-07", "2026-12-13") == {"approved"}
