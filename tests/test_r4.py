"""Task R4: no weight question; a week nobody planned still gets sessions (made-up data)."""

import json
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest

from fakes import FakeClaude
from gym_coach.llm import Claude
from gym_coach.planner import PlanError, propose
from gym_coach.router import PENDING_CHANGE, Router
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


def full_week():  # week of Mon 30 Nov 2026
    sessions = [{"date": d, "kind": "strength", "exercises": [ex()]}
                for d in ("2026-12-01", "2026-12-03", "2026-12-06")]
    return json.dumps({"message": "Your week.", "sessions": sessions})


def rest_of_week():  # Fri 4 to Sun 6 Dec: Friday's jog is added by code
    return json.dumps({"message": "Your week.", "sessions": [
        {"date": "2026-12-06", "kind": "strength", "exercises": [ex()]}]})


class Clock:
    def __init__(self, *args):
        self.t = datetime(*args, tzinfo=HK)

    def __call__(self):
        return self.t


def router(store, replies, clock):
    fake = FakeClaude(list(replies))
    r = Router(store, Claude(fake, store, 5.0, now=clock), "claude-haiku-5-5", MODEL,
               now=clock, profile_path=PROFILE, equipment_path=EQ)
    return r, fake


def scheduler(store, clock, plan_week=None):
    sent = []
    return Scheduler(store, sent.append, now=clock, plan_week=plan_week), sent


def test_no_weight_question_on_monday(store):
    clock = Clock(2026, 11, 30, 7, 0)  # Monday, the old body-question day
    sch, sent = scheduler(store, clock)
    for hour in (7, 12, 21):
        clock.t = clock.t.replace(hour=hour)
        sch.tick()
    assert not any("weight" in m.lower() for m in sent)
    assert store.get("sent:body:2026-11-30") is None


# a weight he sends is still saved: tests/test_body.py (test_weight_alone_stores_one_row)


def test_unplanned_week_gets_sessions_and_a_seven_oclock_message(store):
    """30 Nov: last week's Sunday was skipped, nobody asked for a plan and he never answered
    anything. At 07:00 Monday the week is planned and the jog goes out."""
    clock = Clock(2026, 11, 30, 6, 59)
    r, fake = router(store, [full_week()], clock)
    sch, sent = scheduler(store, clock, r.plan_rest_of_week)
    sch.tick()
    assert sent == [] and fake.calls == []  # nothing before 07:00
    clock.t = clock.t.replace(hour=7, minute=0)
    sch.tick()
    rows = store.plan_sessions("2026-11-30", "2026-12-06")
    assert [(x["date"], x["kind"]) for x in rows] == [
        ("2026-11-30", "cardio"), ("2026-12-01", "strength"), ("2026-12-02", "cardio"),
        ("2026-12-03", "strength"), ("2026-12-04", "cardio"), ("2026-12-06", "strength")]
    assert len(sent) == 1 and "Mon 30 Nov" in sent[0]  # Monday's jog
    clock.t = clock.t.replace(hour=7, minute=1)
    sch.tick()
    assert len(fake.calls) == 1 and len(sent) == 1  # planned and sent once


def test_tuesday_strength_message_needs_no_answer(store):
    clock = Clock(2026, 12, 1, 7, 0)  # planned from Tuesday on
    r, _ = router(store, [json.dumps({"message": "x", "sessions": [
        {"date": d, "kind": "strength", "exercises": [ex()]}
        for d in ("2026-12-01", "2026-12-03", "2026-12-06")]})], clock)
    sch, sent = scheduler(store, clock, r.plan_rest_of_week)
    sch.tick()
    assert sent[0].splitlines()[0] == "Home gym, Tue 1 Dec"
    assert sent[1].startswith("Warm-up")
    assert store.plan_sessions("2026-11-30", "2026-11-30") == []  # Monday is past


def test_planned_week_is_left_alone(store):
    store.add_plan_session("2026-12-04", "home", "cardio", "proposed", [])
    clock = Clock(2026, 12, 3, 7, 0)
    r, fake = router(store, [], clock)
    sch, sent = scheduler(store, clock, r.plan_rest_of_week)
    sch.tick()
    assert fake.calls == [] and sent == []  # Thursday unplanned, but the week has a plan


def test_failed_plan_is_tried_once_a_day(store):
    clock = Clock(2026, 11, 30, 7, 0)
    calls = []

    def boom(day):
        calls.append(day)
        raise PlanError("model down")

    sch, sent = scheduler(store, clock, boom)
    sch.tick()
    sch.tick()
    assert calls == [date(2026, 11, 30)] and sent == []
    clock.t = datetime(2026, 12, 1, 7, 0, tzinfo=HK)
    sch.tick()
    assert calls[-1] == date(2026, 12, 1)


def test_kept_note_goes_into_the_auto_plan_and_is_cleared(store):
    store.set(PENDING_CHANGE, "no squats")
    clock = Clock(2026, 11, 30, 7, 0)
    r, fake = router(store, [full_week()], clock)
    assert r.plan_rest_of_week(date(2026, 11, 30))
    text = fake.calls[0]["messages"][0]["content"][0]["text"]
    assert "no squats" in text
    assert store.get(PENDING_CHANGE) == ""


def test_rest_of_week_from_friday(store):
    fake = FakeClaude([rest_of_week()])
    claude = Claude(fake, store, 5.0)
    propose(claude, store, MODEL, date(2026, 11, 30), profile_path=PROFILE,
            equipment_path=EQ, start=date(2026, 12, 4))
    rows = store.plan_sessions("2026-11-30", "2026-12-06")
    assert [(x["date"], x["kind"]) for x in rows] == [
        ("2026-12-04", "cardio"), ("2026-12-06", "strength")]
    text = fake.calls[0]["messages"][0]["content"][0]["text"]
    assert "2026-12-04, 2026-12-05, 2026-12-06" in text and "1 strength session" in text


def test_rest_of_week_rejects_extra_strength(store):
    fake = FakeClaude([full_week(), full_week()])
    claude = Claude(fake, store, 5.0)
    with pytest.raises(PlanError):
        propose(claude, store, MODEL, date(2026, 11, 30), profile_path=PROFILE,
                equipment_path=EQ, start=date(2026, 12, 4))
