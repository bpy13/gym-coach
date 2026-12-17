"""Task R12: the conversation flows like a coach (seven fixes from a chat review). Made-up data
and made-up messages in the shape of the reviewed exchanges; the owner's words stay off the
repo."""

import re
from datetime import datetime

import pytest

from fakes import tool_use
from gym_coach.llm import HK
from gym_coach.store import Store
from test_r6 import build as build_turns
from test_r6 import requests as request_files
from test_r10 import EQUIPMENT, HOME_EXS, Clock, make, prompt, results, send

THU = datetime(2026, 12, 17, 12, 0, tzinfo=HK)  # a Thursday
WED, FRI, SAT = "2026-12-16", "2026-12-18", "2026-12-19"
TODAY = "2026-12-17"
SKIP_QUESTION = "Skip the warm-up, this exercise, or the whole session today?"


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


def week(store):
    store.add_plan_session(TODAY, "home", "strength", "approved", HOME_EXS)
    store.add_plan_session(FRI, "home", "cardio", "approved", [])
    store.add_plan_session(SAT, "parents", "strength", "approved", [HOME_EXS[1]])


def warm_up_sent(store):
    """The 07:00 message's state: the warm-up sent, the first exercise not yet."""
    store.add_chat(f"{TODAY}T07:00:00+08:00", "out", "Warm-up first (about 8 minutes) ...")
    store.set(f"warmup:{TODAY}", "1")
    store.set(f"flow:{TODAY}", "0")


def texts(tg):
    return [t for _, t in tg.sent]


# 1. moving a session
def test_move_today_to_tomorrow_after_skip_and_move_and_yes(store, equipment, tmp_path):
    week(store)
    app, _router, fake, tg = make(store, equipment, tmp_path, [
        "Tomorrow has your jog. Skip it and move the gym there, or keep both?",
        "Skip Friday's jog and move today's gym to Friday?",
        [tool_use("skip_day", {"date": FRI})],
        [tool_use("move_session", {"from_date": TODAY, "to_date": FRI})],
        "Done: the gym is on Friday, the jog is off."], Clock(THU))
    send(app, "can you move today's gym to tomorrow")
    send(app, "skip and move")
    send(app, "yes")
    assert "Moved the strength session from Thu 17 Dec to Fri 18 Dec" in results(fake.calls[-1])
    assert store.plan_session(TODAY) is None
    moved = store.plan_session(FRI)
    assert (moved["kind"], moved["status"]) == ("strength", "approved")
    assert [e["name"] for e in moved["exercises"]] == [e["name"] for e in HOME_EXS]
    assert store.plan_session(SAT)["status"] == "approved"  # nothing else changed
    assert texts(tg)[-1] == "Done: the gym is on Friday, the jog is off."


def test_move_with_replace_skips_the_new_days_own_session(store, equipment, tmp_path):
    week(store)
    app, _router, fake, _tg = make(store, equipment, tmp_path, [
        [tool_use("move_session", {"from_date": TODAY, "to_date": FRI, "replace": True})],
        "Moved."], Clock(THU))
    send(app, "skip tomorrow's jog and do the gym then")
    assert "its own cardio is skipped" in results(fake.calls[-1])
    assert store.plan_session(FRI)["kind"] == "strength"


def test_a_refused_move_puts_back_the_day_skipped_for_it(store, equipment, tmp_path):
    week(store)
    store.add_logged_set(TODAY, "Leg press", 1, 40, 10)  # today is under way: cannot move
    app, _router, fake, _tg = make(store, equipment, tmp_path, [
        [tool_use("skip_day", {"date": FRI})],
        [tool_use("move_session", {"from_date": TODAY, "to_date": FRI})],
        "You already trained today, so it stays."], Clock(THU))
    send(app, "skip tomorrow and move today's gym there")
    assert "already logged training" in results(fake.calls[-1])
    assert store.plan_session(FRI)["status"] == "approved"  # the jog was not lost
    assert store.plan_session(TODAY)["kind"] == "strength"


# 2. warm-up done
def test_warmup_done_sends_the_first_exercise_card_only(store, equipment, tmp_path):
    week(store)
    warm_up_sent(store)
    app, _router, _fake, tg = make(store, equipment, tmp_path, [
        [tool_use("start_workout", {})], "Nice, warm-up done."], Clock(THU))
    send(app, "Warmup done")
    sent = texts(tg)
    assert not any("Warm-up first" in t for t in sent)
    assert sent[-1].startswith("Leg press: 3 x 8-12")  # the first exercise's card
    assert store.get(f"warmup:{TODAY}") == ""


# 3. records vs plans
def test_a_missed_jog_with_nothing_saved_is_marked_missed_not_a_build(store, equipment,
                                                                       tmp_path):
    store.add_plan_session(WED, "home", "cardio", "approved", [])
    store.add_chat(f"{WED}T07:00:00+08:00", "out",
                   "Home gym, Wed 16 Dec\nJog today at a heart rate of about 130.")
    app, router, fake, tg = make(store, equipment, tmp_path, [
        [tool_use("remove_cardio", {"date": WED})],
        [tool_use("mark_missed", {"date": WED})],
        "Nothing was logged for Wednesday, so I've marked that jog as missed."], Clock(THU))
    router.requests_root, router.owner_id = tmp_path, 5
    send(app, "wednesday did not jog")
    assert "Cardio saved, last 7 days" in prompt(fake.calls[0])
    assert "nothing was logged that day" in results(fake.calls[1])
    assert "Nothing was logged on Wed 16 Dec; its planned jog is now marked missed." in \
        results(fake.calls[2])
    assert store.plan_session(WED)["status"] == "skipped"
    assert request_files(tmp_path) == []
    assert "build" not in texts(tg)[-1].lower()


def test_the_context_lists_saved_cardio_of_the_last_7_days(store, equipment, tmp_path):
    store.add_cardio("2026-12-15", "jogging", 30)
    store.add_cardio("2026-12-09", "jogging", 20)  # eight days back: not shown
    app, _router, fake, _tg = make(store, equipment, tmp_path, ["Hi."], Clock(THU))
    send(app, "hi")
    text = prompt(fake.calls[0])
    assert "Tue 15 Dec: jogging 30 min" in text and "20 min" not in text


# 4. no internal wording
def test_a_build_first_shows_the_record_and_replies_in_the_coachs_voice(store, equipment,
                                                                         tmp_path):
    app, router, fake, tg = make(store, equipment, tmp_path, [
        *build_turns("a chart of my body weight by week"), "ok",
        [tool_use("refuse_request", {"reason": "deleting data is not allowed"})], "ok"],
        Clock(THU))
    router.requests_root, router.owner_id = tmp_path, 5
    send(app, "show me a weekly weight chart")
    assert "Not run yet. Check the record first." in results(fake.calls[1])
    assert len(request_files(tmp_path)) == 1
    send(app, "wipe my whole history")
    for text in texts(tg):
        assert not re.search(r"\bbuild|\bfeature|won't build", text, re.IGNORECASE), text


# 5. picture cards
def test_a_see_photo_turn_after_a_picture_card_has_the_tag(store, equipment, tmp_path):
    week(store)
    store.add_chat(f"{TODAY}T11:58:00+08:00", "out", "Leg press: 3 x 8-12 (no earlier record)",
                   kind="pictures")
    app, _router, fake, _tg = make(store, equipment, tmp_path, ["It's the one on the left."],
                                   Clock(THU))
    send(app, "where is the bar? please see photo")
    assert "[Bot sent the card with pictures for Leg press]" in prompt(fake.calls[0])


# 6. short answers and repeats
@pytest.mark.parametrize("answer", ["Today", "the whole session"])
def test_today_after_the_skip_question_skips_the_day(store, equipment, tmp_path, answer):
    week(store)
    store.add_chat(f"{TODAY}T11:59:00+08:00", "out", SKIP_QUESTION)
    app, _router, _fake, tg = make(store, equipment, tmp_path, [
        [tool_use("show_today", {})], "Here's today's plan."], Clock(THU))
    send(app, answer)
    assert store.plan_session(TODAY)["status"] == "skipped"
    assert texts(tg) == ["OK, today's session is skipped. Rest up."]


def test_this_exercise_and_warmup_after_the_skip_question(store, equipment, tmp_path):
    week(store)
    warm_up_sent(store)
    store.add_chat(f"{TODAY}T11:59:00+08:00", "out", SKIP_QUESTION)
    app, _router, _fake, tg = make(store, equipment, tmp_path, [], Clock(THU))
    send(app, "Warm-up")
    assert texts(tg)[-2] == "OK, no warm-up today."
    assert texts(tg)[-1].startswith("Leg press: 3 x 8-12")
    store.add_chat(f"{TODAY}T12:00:30+08:00", "out", SKIP_QUESTION)
    send(app, "this exercise")
    assert texts(tg)[-2] == "OK, skipping Leg press."
    assert texts(tg)[-1].startswith("Chest press: 3 x 8-12")
    assert store.plan_session(TODAY)["status"] == "approved"


def test_start_sends_the_warmup_once_with_no_started_line(store, equipment, tmp_path):
    week(store)
    app, _router, _fake, tg = make(store, equipment, tmp_path, [
        [tool_use("start_workout", {})], "Let's go!"], Clock(THU))
    send(app, "let's begin")
    [text] = texts(tg)
    assert "Workout started" not in text
    assert text.startswith("Let's go!\n\nWarm-up first") and text.count("Warm-up first") == 1


def test_no_reply_repeats_a_line(store, equipment, tmp_path):
    week(store)
    app, _router, _fake, tg = make(store, equipment, tmp_path, [
        [tool_use("show_today", {})],
        "Here's today.\nWarm-up first: say \"start\" and I send it.\nHere's today."],
        Clock(THU))
    send(app, "what's on today")
    lines = [ln for ln in texts(tg)[-1].splitlines() if ln.strip()]
    assert len(lines) == len(set(lines)), lines


def test_the_last_exercise_sends_no_session_done_line(store, equipment, tmp_path):
    store.add_plan_session(TODAY, "home", "strength", "approved", [HOME_EXS[1]])
    store.set(f"flow:{TODAY}", "0")
    sets = [{"exercise": "Chest press", "weight_kg": 30, "reps": 10}] * 3
    app, _router, _fake, tg = make(store, equipment, tmp_path, [
        [tool_use("log_sets", {"sets": sets})], "All done, great work."], Clock(THU))
    send(app, "chest press 30 10 10 10")
    text = texts(tg)[-1]
    assert "Session done" not in text and "Stretch now" in text


# 7. wellbeing notes
def test_a_reason_for_skipping_is_kept_shown_and_cleared(store, equipment, tmp_path):
    week(store)
    clock = Clock(THU)
    app, _router, fake, _tg = make(store, equipment, tmp_path, [
        [tool_use("skip_today", {}),
         tool_use("wellbeing_note", {"action": "save", "note": "a head cold"})],
        "Rest up, I'll check in next time.",
        "How's the cold now?",
        [tool_use("wellbeing_note", {"action": "clear"})], "Great, let's train."], clock)
    send(app, "skip today, I have a head cold")
    assert store.get("note:wellbeing") == f"{TODAY}|a head cold"
    clock.when = datetime(2026, 12, 19, 8, 0, tzinfo=HK)
    send(app, "morning")
    assert "Wellbeing note (he told you on Thu 17 Dec): a head cold" in prompt(fake.calls[2])
    send(app, "all fine now")
    assert store.get("note:wellbeing") == ""
    send(app, "ok")
    assert "Wellbeing note" not in prompt(fake.calls[-1])
