"""Task R11: remove a past cardio entry he says he did not do. Made-up data; the message is
made up in the shape of the owner's request (yesterday's weekday; his words stay off the repo)."""

from datetime import date, datetime

import pytest

from fakes import tool_use
from gym_coach.coach import TOOLS, named
from gym_coach.llm import HK
from gym_coach.store import Store
from test_r10 import EQUIPMENT, HOME_EXS, Clock, make, results, send

THU = datetime(2026, 12, 17, 12, 0, tzinfo=HK)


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


def test_remove_cardio_is_a_tool():
    assert "remove_cardio" in {t["name"] for t in TOOLS}


def test_wednesday_did_not_jog_removes_the_jog_and_reopens_the_day(store, equipment, tmp_path):
    store.add_plan_session("2026-12-16", "home", "cardio", "done", [])
    store.add_plan_session("2026-12-17", "home", "strength", "approved", HOME_EXS)
    store.add_cardio("2026-12-16", "jogging", 30)
    store.add_cardio("2026-12-15", "jogging", 25)  # another day: stays
    app, _router, fake, tg = make(store, equipment, tmp_path, [
        [tool_use("remove_cardio", {"date": "2026-12-16"})],
        "Removed Wednesday's jog."], Clock(THU))
    send(app, "no jog for me on Wednesday after all")
    assert "Removed cardio on Wed 16 Dec: jogging 30 min" in results(fake.calls[-1])
    assert store.cardio_on("2026-12-16") == []
    assert len(store.cardio_on("2026-12-15")) == 1
    assert store.plan_session("2026-12-16")["status"] == "skipped"
    assert tg.sent[-1] == (5, "Removed Wednesday's jog.")


def test_remove_cardio_refuses_an_unnamed_day(store, equipment, tmp_path):
    store.add_cardio("2026-12-14", "jogging", 30)
    app, _router, fake, _tg = make(store, equipment, tmp_path, [
        [tool_use("remove_cardio", {"date": "2026-12-14"})], "Which day?"], Clock(THU))
    send(app, "no jog for me on Wednesday after all")
    assert "not named" in results(fake.calls[-1])
    assert len(store.cardio_on("2026-12-14")) == 1


def test_remove_cardio_asks_which_entry_when_a_day_has_two(store, equipment, tmp_path):
    store.add_cardio("2026-12-16", "jogging", 30)
    store.add_cardio("2026-12-16", "cycling", 20)
    app, _router, fake, _tg = make(store, equipment, tmp_path, [
        [tool_use("remove_cardio", {"date": "2026-12-16"})],
        [tool_use("remove_cardio", {"date": "2026-12-16", "entry": 1})], "Done."], Clock(THU))
    send(app, "no jog for me on Wednesday after all")
    assert "has 2 cardio entries" in results(fake.calls[1])
    assert [x["activity"] for x in store.cardio_on("2026-12-16")] == ["cycling"]


def test_named_past_days():
    sent = date(2026, 12, 17)  # Thursday
    assert named("no jog on Wednesday", date(2026, 12, 16), sent)
    assert named("did not jog yesterday", date(2026, 12, 16), sent)
    assert named("no jog on friday", date(2026, 12, 11), sent)  # six days back
    assert not named("no jog on Wednesday", date(2026, 12, 9), sent)  # eight days back
