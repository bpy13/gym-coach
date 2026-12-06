"""Task R10: free text is read with the recent messages (across days) and every action the bot
can do. Made-up data; the cases follow two logged misreadings (texts not copied)."""

import itertools
import json
from datetime import date, datetime

import pytest
from tg_bot.understand import History

from fakes import FakeClaude, FakeTelegram, tool_use
from gym_coach.app import App
from gym_coach.coach import SYSTEM, TOOLS, named
from gym_coach.llm import HK, Claude
from gym_coach.router import Router
from gym_coach.store import Store
from gym_coach.telegram import Incoming

EQUIPMENT = """# Equipment (made-up)

## Home gym (weekdays)
- Chest press: seen
- Leg press: seen

## Parents' gym (weekends)
- Chest press: seen
"""
HOME_EXS = [
    {"name": "Leg press", "equipment": "leg press", "sets": 3, "rep_low": 8, "rep_high": 12,
     "weight_kg": 40},
    {"name": "Chest press", "equipment": "chest press", "sets": 3, "rep_low": 8,
     "rep_high": 12, "weight_kg": 30},
]
PARENTS_EXS = [HOME_EXS[1]]


class Clock:
    def __init__(self, when):
        self.when = when

    def __call__(self):
        return self.when


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    yield s
    s.close()


@pytest.fixture
def equipment(tmp_path):
    path = tmp_path / "equipment.md"
    path.write_text(EQUIPMENT, encoding="utf-8")
    return path


def make(store, equipment, tmp_path, replies, clock):
    fake = FakeClaude(replies)
    router = Router(store, Claude(fake, store, 5.0, now=clock), "claude-haiku-5-5",
                    "claude-opus-5-5", now=clock, profile_path="examples/profile.md",
                    equipment_path=equipment)
    router.history = History(tmp_path / "history.jsonl")
    tg = FakeTelegram()
    return App(tg, router, store, now=clock), router, fake, tg


def prompt(call) -> str:
    content = call["messages"][0]["content"]
    return content if isinstance(content, str) else json.dumps(content)


def results(call) -> str:
    last = call["messages"][-1]["content"]
    return json.dumps([b for b in last if isinstance(b, dict) and b.get("type") == "tool_result"])


UPDATE_IDS = itertools.count(100)


def send(app, text):
    app.handle(Incoming(next(UPDATE_IDS), 5, text=text))


def test_system_has_no_word_rule_and_new_tools():
    assert '"next", "done" or "skip"' not in SYSTEM
    assert "short word" in SYSTEM
    names = {t["name"] for t in TOOLS}
    assert {"skip_day", "move_session", "show_today", "month_cost", "propose_week"} <= names


def test_reason_from_day_one_reaches_day_four_and_skip_day(store, equipment, tmp_path):
    """(a) The 28 Nov case: a reason sent the evening of day 1 is in the prompt on day 4, a
    day with nothing planned; skipping marks the next planned session skipped."""
    store.add_plan_session("2026-11-29", "parents", "strength", "approved", PARENTS_EXS)
    clock = Clock(datetime(2026, 11, 25, 23, 0, tzinfo=HK))
    app, _router, fake, tg = make(store, equipment, tmp_path, [
        "Rest up, and tell me how it feels.",
        [tool_use("skip_day", {"date": "2026-11-29"})], "Skipped Sunday's session. Rest up.",
    ], clock)
    send(app, "Twisted my ankle on the run, I will rest a few days")
    clock.when = datetime(2026, 11, 28, 16, 0, tzinfo=HK)
    send(app, "Skipping, still sore")
    text = prompt(fake.calls[1])
    assert "Twisted my ankle on the run" in text  # day 1's reason, on day 4
    assert "Wed 25 Nov 23:00 Brian" in text
    assert "Sun 29 Nov (2026-11-29): strength" in text  # the coming sessions
    assert store.plan_session("2026-11-29")["status"] == "skipped"
    assert "Skipped the strength session on Sun 29 Nov" in results(fake.calls[2])
    assert tg.sent[-1] == (5, "Skipped Sunday's session. Rest up.")


def test_skip_day_refuses_an_unnamed_later_day(store, equipment, tmp_path):
    store.add_plan_session("2026-12-01", "home", "strength", "approved", HOME_EXS)
    store.add_plan_session("2026-12-03", "home", "strength", "approved", HOME_EXS)
    clock = Clock(datetime(2026, 11, 30, 9, 0, tzinfo=HK))
    app, _router, fake, _tg = make(store, equipment, tmp_path, [
        [tool_use("skip_day", {"date": "2026-12-03"})], "Which day?"], clock)
    send(app, "skip")
    assert "not named" in results(fake.calls[1])
    assert store.plan_session("2026-12-03")["status"] == "approved"
    # named by its weekday: allowed
    _, _, fake2, _ = make(store, equipment, tmp_path, [
        [tool_use("skip_day", {"date": "2026-12-03"})], "Done."], clock)
    app.router.claude = Claude(fake2, store, 5.0, now=clock)
    send(app, "skip thursday please")
    assert store.plan_session("2026-12-03")["status"] == "skipped"


def test_short_skip_after_morning_message_reaches_model_with_history(store, equipment,
                                                                    tmp_path):
    """(b) The 29 Nov case: "skip" hours after the 07:00 message goes to the model with the
    earlier days' lines and no word rule; skip_today skips the day and sends no card."""
    day = "2026-11-29"
    store.add_plan_session(day, "parents", "strength", "approved", PARENTS_EXS)
    clock = Clock(datetime(2026, 11, 27, 20, 0, tzinfo=HK))
    app, _router, fake, tg = make(store, equipment, tmp_path, [
        "Noted, take it easy.",
        [tool_use("skip_today", {})], "Today's session is skipped.",
    ], clock)
    send(app, "My shoulder hurts, I may skip this weekend")
    clock.when = datetime(2026, 11, 29, 7, 0, tzinfo=HK)
    store.set(f"flow:{day}", "0")
    store.set(f"warmup:{day}", "1")
    app.send_to_owner("Parents' gym, Sun 29 Nov\nChest press: 3 x 8-12")
    clock.when = datetime(2026, 11, 29, 13, 38, tzinfo=HK)
    send(app, "skip")
    call = fake.calls[1]
    assert "My shoulder hurts" in prompt(call)
    assert '"next", "done" or "skip"' not in call["system"]
    assert store.plan_session(day)["status"] == "skipped"
    assert tg.pictures == []
    assert tg.sent[-1] == (5, "Today's session is skipped.")
    assert not any("Chest press: 3 x" in t for _, t in tg.sent[2:])


def test_move_session_to_a_named_day(store, equipment, tmp_path):
    """(c) "move today's session to tomorrow" moves the row; a date not in the message is
    refused."""
    store.add_plan_session("2026-12-01", "home", "strength", "approved", HOME_EXS)
    clock = Clock(datetime(2026, 12, 1, 8, 0, tzinfo=HK))
    app, _router, fake, _tg = make(store, equipment, tmp_path, [
        [tool_use("move_session", {"from_date": "2026-12-01", "to_date": "2026-12-03"})],
        [tool_use("move_session", {"from_date": "2026-12-01", "to_date": "2026-12-02"})],
        "Moved to tomorrow.",
    ], clock)
    send(app, "move today's session to tomorrow")
    assert "not named in his message" in results(fake.calls[1])
    assert "Moved the strength session from Tue 1 Dec to Wed 2 Dec" in results(fake.calls[2])
    assert store.plan_session("2026-12-01") is None
    moved = store.plan_session("2026-12-02")
    assert moved["gym"] == "home" and moved["exercises"] == HOME_EXS


def test_move_session_refuses_a_gym_without_the_equipment(store, equipment, tmp_path):
    store.add_plan_session("2026-12-04", "home", "strength", "approved", HOME_EXS)
    clock = Clock(datetime(2026, 12, 3, 8, 0, tzinfo=HK))
    app, _router, fake, _tg = make(store, equipment, tmp_path, [
        [tool_use("move_session", {"from_date": "2026-12-04", "to_date": "2026-12-05"})],
        "Saturday is at your parents' gym, which has no leg press.",
    ], clock)
    send(app, "move Friday's session to Saturday")
    assert "lacks the equipment for: Leg press" in results(fake.calls[1])
    assert store.plan_session("2026-12-04") is not None
    assert store.plan_session("2026-12-05") is None


def test_propose_week_asks_first_and_runs_after_yes(store, equipment, tmp_path):
    """(d) "plan next week now": the first call only returns the question; the planner runs
    after his "yes"."""
    clock = Clock(datetime(2026, 12, 2, 20, 0, tzinfo=HK))
    app, router, fake, tg = make(store, equipment, tmp_path, [
        [tool_use("propose_week", {}), tool_use("propose_week", {})],
        "That costs about US$0.07. Shall I plan it now?",
        [tool_use("propose_week", {})], "Here is next week.",
    ], clock)
    ran = []
    router._propose = lambda change=None: ran.append(change) or "Next week: Tue chest."
    store.set("pending:plan_change", "no legs")
    send(app, "plan next week now")
    assert ran == []  # asked only, even when called twice in one message
    assert "Not run yet" in results(fake.calls[1])
    clock.when = datetime(2026, 12, 2, 20, 2, tzinfo=HK)
    send(app, "yes")
    assert ran == ["no legs"]
    assert "Next week: Tue chest." in tg.sent[-1][1]
    assert store.get("pending:plan_change") == ""


def test_propose_week_question_expires(store, equipment, tmp_path):
    clock = Clock(datetime(2026, 12, 2, 20, 0, tzinfo=HK))
    app, router, _fake, _tg = make(store, equipment, tmp_path, [
        [tool_use("propose_week", {})], "Shall I?",
        [tool_use("propose_week", {})], "Shall I?",
    ], clock)
    ran = []
    router._propose = lambda change=None: ran.append(change) or "plan"
    send(app, "plan next week now")
    clock.when = datetime(2026, 12, 2, 21, 0, tzinfo=HK)  # an hour later: asks again
    send(app, "yes")
    assert ran == []


def test_month_cost_matches_cost_command(store, equipment, tmp_path):
    """(e) "how much have I spent this month" with month_cost gives /cost's figure."""
    clock = Clock(datetime(2026, 12, 2, 20, 0, tzinfo=HK))
    store.add_api_call("2026-12-01T10:00:00+08:00", "claude-haiku-5-5", 1000, 100, 1.234)
    app, router, fake, tg = make(store, equipment, tmp_path, [
        [tool_use("month_cost", {})], "Here it is."], clock)
    fake.input_tokens = fake.output_tokens = 1  # this message's calls cost next to nothing
    send(app, "how much have I spent this month")
    cost = router.handle("/cost")
    assert cost == "This month: US$1.23 of US$5."
    assert tg.sent[-1][1] == "Here it is.\n\n" + cost


def test_show_today_matches_today_command(store, equipment, tmp_path):
    store.add_plan_session("2026-12-01", "home", "strength", "approved", HOME_EXS)
    clock = Clock(datetime(2026, 12, 1, 8, 0, tzinfo=HK))
    app, router, _fake, tg = make(store, equipment, tmp_path, [
        [tool_use("show_today", {})], "Here's today."], clock)
    send(app, "what's on today?")
    assert router.handle("/today") in tg.sent[-1][1]


def test_history_keeps_both_sides_and_survives_a_restart(store, equipment, tmp_path):
    """(f) Both sides, bot-started messages included, kept on disk."""
    clock = Clock(datetime(2026, 12, 1, 7, 0, tzinfo=HK))
    app, router, _fake, _tg = make(store, equipment, tmp_path, ["Morning!"], clock)
    app.chat_id = 5
    app.send_to_owner("Home gym, Tue 1 Dec")
    clock.when = datetime(2026, 12, 1, 7, 5, tzinfo=HK)
    send(app, "good morning")
    again = History(tmp_path / "history.jsonl")
    assert [(e["who"], e["text"]) for e in again.last(10)] == [
        ("bot", "[2026-12-01 07:00] Home gym, Tue 1 Dec"),
        ("owner", "[2026-12-01 07:05] good morning"),
        ("bot", "[2026-12-01 07:05] Morning!"),
    ]
    # a new router (after a restart) shows them on the next day, not twice on the same day
    clock.when = datetime(2026, 12, 2, 9, 0, tzinfo=HK)
    router2 = Router(store, router.claude, "claude-haiku-5-5", "claude-opus-5-5", now=clock,
                     profile_path="examples/profile.md", equipment_path=equipment)
    router2.history = again
    assert "Tue 1 Dec 07:05 Brian: good morning" in router2.context("2026-12-02")
    clock.when = datetime(2026, 12, 1, 9, 0, tzinfo=HK)
    assert "Recent messages" not in router2.context("2026-12-01")  # today's chat holds them


def test_named_dates():
    sent = date(2026, 11, 30)  # a Monday
    assert named("move it to tomorrow", date(2026, 12, 1), sent)
    assert named("skip today", sent, sent)
    assert named("skip thursday", date(2026, 12, 3), sent)
    assert named("skip Thu", date(2026, 12, 3), sent)
    assert named("move it to 3 Dec", date(2026, 12, 3), sent)
    assert named("move it to Dec 3rd", date(2026, 12, 3), sent)
    assert not named("move it to Dec 30", date(2026, 12, 3), sent)
    assert named("on 3/12 please", date(2026, 12, 3), sent)
    assert not named("move it", date(2026, 12, 3), sent)
    assert not named("tomorrow", date(2026, 12, 2), sent)
    assert not named("on 13 Dec", date(2026, 12, 3), sent)


def test_seed_history_from_the_chat_table_once(store, tmp_path):
    from gym_coach.app import seed_history

    store.add_chat("2026-11-30T20:00:00+08:00", "in", "sore today")
    row = store.add_chat("2026-11-30T20:00:05+08:00", "out", "never delivered", delivered=False)
    assert row
    store.add_chat("2026-11-30T20:00:09+08:00", "out", "Rest up.")
    history = seed_history(History(tmp_path / "h.jsonl"), store)
    assert [e["text"] for e in history.last(10)] == [
        "[2026-11-30 20:00] sore today", "[2026-11-30 20:00] Rest up."]
    store.add_chat("2026-12-01T08:00:00+08:00", "in", "later")
    seed_history(history, store)  # the file exists: left as it is
    assert len(history.last(10)) == 2
