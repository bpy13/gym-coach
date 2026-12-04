"""Task R6: a request the coach has no tool for becomes a build request (telegram-bot skill,
rule 21), with fake Telegram, fake Claude and the request folder in a temp folder (made-up
data)."""

import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from fakes import FakeClaude, FakeTelegram, tool_use
from gym_coach import auto_build
from gym_coach.app import App
from gym_coach.coach import PROJECT, TOOLS
from gym_coach.llm import Claude
from gym_coach.router import NO_REPLY, Router
from gym_coach.store import Store
from gym_coach.telegram import Incoming, TelegramError

HK = ZoneInfo("Asia/Hong_Kong")
OWNER = 5
STRANGER = 9


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path / "t.db")
    yield s
    s.close()


def clock():
    return datetime(2026, 12, 4, 10, 0, tzinfo=HK)


def setup(store, root, replies, owner=OWNER):
    fake = FakeClaude(list(replies))
    router = Router(store, Claude(fake, store, 5.0, now=clock), "claude-haiku-5-5",
                    "claude-opus-5-5", now=clock, profile_path="examples/profile.md",
                    equipment_path="examples/equipment.md")
    router.owner_id = owner
    router.requests_root = root
    tg = FakeTelegram()
    return App(tg, router, store, now=clock), tg, fake


def build(feature="a chart of my body weight by week"):
    return [tool_use("build_feature", {"build": feature, "reading": "he wants a weight chart"})]


def requests(root):
    return sorted((root / PROJECT / "new").glob("*.json"))


def test_the_coach_is_offered_build_and_refuse(store, tmp_path):
    app, _, fake = setup(store, tmp_path, ["Morning!"])
    app.handle(Incoming(1, OWNER, text="hi"))
    call = fake.calls[0]
    assert auto_build.UNDERSTAND_ADDENDUM in call["system"]
    names = {t["name"] for t in call["tools"]}
    assert {"build_feature", "refuse_request"} <= names and names == {t["name"] for t in TOOLS}


def test_an_unsupported_request_gets_the_notice_and_one_request_file(store, tmp_path):
    app, tg, _ = setup(store, tmp_path, [build(), "Sure, I will get that built."])
    app.handle(Incoming(1, OWNER, text="show me a chart of my weight each week"))
    assert tg.sent == [(OWNER, ("I can't do that yet. I'll build: a chart of my body weight by "
                        "week. It may take a while; I'll message you when it's ready. I saved "
                        "nothing for now."))]
    files = requests(tmp_path)
    assert len(files) == 1
    record = json.loads(files[0].read_text(encoding="utf-8"))
    assert record["project"] == "gym-coach" and record["held"] is False
    assert record["message"] == "show me a chart of my weight each week"
    assert record["build"] == "a chart of my body weight by week"
    assert files[0].name.startswith("20261204-100000-")


def test_the_request_file_carries_the_last_chat_lines(store, tmp_path):
    app, _, _ = setup(store, tmp_path, ["Hello.", build(), "ok"])
    app.handle(Incoming(1, OWNER, text="morning"))
    app.handle(Incoming(2, OWNER, text="a weekly weight chart please"))
    recent = json.loads(requests(tmp_path)[0].read_text(encoding="utf-8"))["recent"]
    assert recent == ["10:00 Brian: morning", "10:00 Bot: Hello."]


def test_an_unclear_message_gets_the_clarifying_question_and_no_file(store, tmp_path):
    app, tg, _ = setup(store, tmp_path, [""])  # the model saves nothing and writes nothing
    app.handle(Incoming(1, OWNER, text="hmm the thing"))
    assert tg.sent == [(OWNER, NO_REPLY)]
    assert not (tmp_path / PROJECT).exists()


def test_a_forbidden_request_is_refused_with_no_file(store, tmp_path):
    app, tg, _ = setup(store, tmp_path, [
        [tool_use("refuse_request", {"reason": "it would message other people"})], "No."])
    app.handle(Incoming(1, OWNER, text="text my trainer my sets every night"))
    assert tg.sent == [(OWNER, ("I won't build that because it would message other people. "
                        "I saved nothing."))]
    assert requests(tmp_path) == []


def test_the_fourth_build_in_a_day_is_held(store, tmp_path):
    replies = []
    for n in range(4):
        replies += [build(f"feature {n}"), "ok"]
    app, tg, _ = setup(store, tmp_path, replies)
    for n in range(4):
        app.handle(Incoming(n, OWNER, text=f"please add feature {n}"))
    held = [json.loads(f.read_text(encoding="utf-8"))["held"] for f in requests(tmp_path)]
    assert sorted(held) == [False, False, False, True]
    assert "waits until the orchestrator approves it" in tg.sent[-1][1]
    assert all("I'll build" in text for _, text in tg.sent[:3])


def test_another_chat_never_builds(store, tmp_path):
    app, tg, _ = setup(store, tmp_path, [build(), "Is that a set to log or a question?"])
    app.handle(Incoming(1, STRANGER, text="add a weight chart"))
    assert tg.sent == [(STRANGER, "Is that a set to log or a question?")]
    assert requests(tmp_path) == []


def test_the_paired_owner_counts_when_no_owner_is_set(store, tmp_path):
    app, _, _ = setup(store, tmp_path, [build(), "ok"], owner=None)
    store.set("owner_id", str(OWNER))
    app.handle(Incoming(1, OWNER, text="add a weight chart"))
    assert len(requests(tmp_path)) == 1


def outbox(root, name, text):
    folder = root / PROJECT / "outbox"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(json.dumps({"text": text}), encoding="utf-8")
    return folder


def test_an_outbox_file_is_sent_once_to_the_owner_and_removed(store, tmp_path):
    app, tg, _ = setup(store, tmp_path, [])
    store.set("chat_id", str(OWNER))
    folder = outbox(tmp_path, "20261204-110000-ab.json", "Ready: the weekly weight chart.")
    app.poll_once()
    app.poll_once()
    assert tg.sent == [(OWNER, "Ready: the weekly weight chart.")]
    assert [p.name for p in folder.iterdir()] == ["sent.log"]
    assert store.chat_lines("2026-12-04")[-1]["text"] == "Ready: the weekly weight chart."


def test_a_failed_outbox_send_keeps_the_file_for_the_next_poll(store, tmp_path):
    app, tg, _ = setup(store, tmp_path, [])
    store.set("chat_id", str(OWNER))
    folder = outbox(tmp_path, "a.json", "Ready: x.")

    def down(chat_id, text, reply_markup=None):
        raise TelegramError("network down")

    tg.send_message = down
    app.poll_once()
    assert [f.name for f in folder.iterdir()] == ["a.json"]
    assert store.undelivered_texts() == []  # not resent "(late)" as well: the file is the retry


def test_no_owner_chat_yet_sends_nothing(store, tmp_path):
    app, tg, _ = setup(store, tmp_path, [])
    folder = outbox(tmp_path, "a.json", "Ready: x.")
    app.poll_once()
    assert tg.sent == [] and [f.name for f in folder.iterdir()] == ["a.json"]


def test_the_copied_module_is_the_skill_template_unchanged():
    from pathlib import Path

    template = Path(".claude/skills/telegram-bot/templates/auto_build.py")
    if not template.exists():
        pytest.skip("shared skill not linked in this checkout")

    def text(p):
        return p.read_bytes().replace(b"\r\n", b"\n")

    assert text(Path(auto_build.__file__)) == text(template)
