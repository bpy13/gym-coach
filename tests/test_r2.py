"""Task R2: the gaps against the shared telegram-bot skill. Made-up data, fake Telegram."""

import json
import logging
import subprocess
from pathlib import Path

import httpx
import pytest

from fakes import FakeTelegram
from gym_coach import app as app_module
from gym_coach.boot import InstanceLock
from gym_coach.config import Config
from gym_coach.telegram import POLL_PAUSES_S, Incoming, TelegramClient
from test_session_fixes import DAY, FlakyTelegram, build, report, say, store, turn  # noqa: F401 - store is a fixture

TOKEN = "123:SECRET"
ME = 42
REPO = Path(__file__).resolve().parent.parent


def client(handler, **kw):
    sleeps: list[float] = []
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return TelegramClient(TOKEN, ME, client=http, sleep=sleeps.append, **kw), sleeps


def update(uid, user=ME, **message):
    return {"update_id": uid, "message": {"from": {"id": user}, "chat": {"id": user},
                                          **message}}


# Rule 12: the long-poll offset is saved after each message, so a restart never handles
# (and logs) a set twice

class OffsetTelegram(FakeTelegram):
    def __init__(self, incoming):
        super().__init__(incoming)
        self.offset = None

    def get_updates(self):
        out = super().get_updates()
        if out:
            self.offset = out[-1].update_id + 1
        return out


def test_offset_is_saved_after_each_handled_message(store):  # noqa: F811
    tg = OffsetTelegram([Incoming(10, 5, text="press 10"), Incoming(11, 5, text="press 9")])
    app, _, _ = build(store, [report("Press", 10), report("Press", 9)], tg)
    saved = []
    real = app._handle

    def spy(incoming):
        saved.append(store.get("telegram_offset"))
        real(incoming)

    app._handle = spy
    app.poll_once()
    # before the second message is handled, the first one's offset is already on disk
    assert saved == [None, "11"]
    assert store.get("telegram_offset") == "12"


def test_offset_is_saved_even_when_handling_fails(store):  # noqa: F811
    tg = OffsetTelegram([Incoming(20, 5, text="press 10")])
    app, _, _ = build(store, [], tg)

    def boom(incoming):
        raise RuntimeError("bad")

    app._handle = boom
    app.poll_once()
    assert store.get("telegram_offset") == "21"


def test_offset_skips_dropped_updates_too(store):  # noqa: F811
    tg = OffsetTelegram([])
    tg.offset = 31  # the client moved past a message from another sender
    app, _, _ = build(store, [], tg)
    app.poll_once()
    assert store.get("telegram_offset") == "31"


def test_build_starts_from_the_saved_offset(tmp_path):
    cfg = Config(telegram_bot_token=TOKEN, anthropic_api_key="x", data_dir=str(tmp_path),
                 photos_dir=str(tmp_path))
    _, _, first = app_module.build(cfg)
    first.set("telegram_offset", "777")
    first.close()
    app2, _, store2 = app_module.build(cfg)
    try:
        assert app2.telegram.offset == 777
    finally:
        store2.close()


def test_restart_does_not_log_the_same_set_twice(store):  # noqa: F811
    """Telegram re-delivers update 40 when asked from an old offset; the saved one skips it."""
    asked = []

    def handler(req):
        offset = json.loads(req.read()).get("offset")
        asked.append(offset)
        result = [] if offset and offset > 40 else [update(40, text="press 10")]
        return httpx.Response(200, json={"ok": True, "result": result})

    first, _ = client(handler)
    app, _, _ = build(store, [report("Press", 10)], first)
    app.telegram.send_message = lambda *a, **k: None
    app.telegram.send_chat_action = lambda *a, **k: None
    app.poll_once()
    # a restart: a new client from the saved offset
    second, _ = client(handler, offset=int(store.get("telegram_offset")))
    app2, _, _ = build(store, [], second)
    app2.poll_once()
    assert asked[-1] == 41
    assert len(store.logged_sets(DAY)) == 1


# Rule 11: the long poll backs off on repeated errors and resets after a good poll

def test_long_poll_backs_off_then_resets():
    state = {"fail": 7}

    def handler(req):
        if state["fail"]:
            state["fail"] -= 1
            raise httpx.ConnectError("eof", request=req)
        return httpx.Response(200, json={"ok": True, "result": []})

    tg, sleeps = client(handler)
    for _ in range(8):
        tg.get_updates()
    assert sleeps == [5, 10, 20, 40, 60, 60, 60]
    assert POLL_PAUSES_S[-1] == 60
    state["fail"] = 1
    tg.get_updates()
    assert sleeps[-1] == 5  # a good poll reset the pause


# Rule 6: a message from another sender leaves a log line (no text, no id)

def test_dropped_sender_is_logged(caplog):
    def handler(req):
        return httpx.Response(200, json={"ok": True, "result": [update(5, user=99, text="hi")]})

    tg, _ = client(handler)
    with caplog.at_level(logging.INFO, logger="gym_coach.telegram"):
        assert tg.get_updates() == []
    lines = [r.getMessage() for r in caplog.records]
    assert any("another sender" in m for m in lines)
    assert not any("hi" in m.split() or "99" in m for m in lines)


# Rule 2: no dead ends. Stickers, voice notes and the rest get a clear next step.

@pytest.mark.parametrize("kind, body", [
    ("voice", {"voice": {"file_id": "v"}}),
    ("sticker", {"sticker": {"file_id": "s"}}),
    ("video_note", {"video_note": {"file_id": "n"}}),
    ("document", {"document": {"file_id": "d"}}),
])
def test_client_names_the_message_kind(kind, body):
    def handler(req):
        return httpx.Response(200, json={"ok": True, "result": [update(1, **body)]})

    tg, _ = client(handler)
    (got,) = tg.get_updates()
    assert got.kind == kind and got.text is None


@pytest.mark.parametrize("kind, words", [
    ("voice", "voice notes"),
    ("audio", "voice notes"),
    ("video_note", "voice notes"),
    ("sticker", "start"),
    ("document", "photo"),
    ("location", "photo"),
])
def test_non_text_gets_a_next_step(store, kind, words):  # noqa: F811
    tg = FakeTelegram()
    app, _, _ = build(store, [], tg)
    app.handle(Incoming(1, 5, kind=kind))
    (_, reply), = tg.sent
    assert words in reply
    assert "chest press 35 kg 10 10 8" in reply or "start" in reply
    assert reply != "I can only read text for now."


def test_empty_model_reply_after_a_save_says_what_was_saved(store):  # noqa: F811
    tg = FakeTelegram()
    app, _, _ = build(store, [report("Press", 10)], tg)
    say(app, "press 10")
    reply = tg.sent[0][1]
    assert reply.startswith("Press: 20 kg x 10")  # the saved line, as before


def test_empty_model_reply_with_nothing_saved_asks_a_question(store):  # noqa: F811
    tg = FakeTelegram()
    app, _, _ = build(store, [turn(text="")], tg)
    say(app, "hmm")
    reply = tg.sent[0][1]
    assert "no answer" not in reply
    assert reply.rstrip().endswith("?")


def test_empty_model_reply_after_a_lookup_never_shows_the_raw_result(store):  # noqa: F811
    from fakes import tool_use
    tg = FakeTelegram()
    app, _, _ = build(store, [turn(tool_use("past_sets", {"exercise": "Press"}), text="")], tg)
    say(app, "what did I do last time?")
    reply = tg.sent[0][1]
    assert reply.rstrip().endswith("?")


def test_model_unreachable_says_nothing_saved_and_what_to_do(store):  # noqa: F811
    tg = FakeTelegram()
    app, _, fake = build(store, [], tg)

    def down(**kw):
        raise ConnectionError("down")

    fake.messages.create = down
    say(app, "press 10")
    reply = tg.sent[0][1]
    assert "nothing is saved" in reply.lower()
    assert "send it again" in reply and "/today" in reply


# Rule 12: the outbox resends unsent replies after a restart, whatever the day

def test_unsent_reply_from_an_earlier_day_goes_out_marked_late(store):  # noqa: F811
    store.add_chat("2026-11-16T17:00:00+08:00", "out", "Saved: Press 20 kg x 10",
                   delivered=False)
    tg = FakeTelegram()
    app, _, _ = build(store, ["fine"], tg)
    say(app, "hello")
    assert tg.sent[0][1] == "(late, from Mon 16 Nov) Saved: Press 20 kg x 10"
    assert tg.sent[1][1] == "fine"
    old = [r for r in store.chat_lines("2026-11-16") if r["direction"] == "out"]
    assert old[0]["delivered"] == 1 and old[0]["late"] == 1


def test_unsent_reply_from_today_keeps_the_short_mark(store):  # noqa: F811
    tg = FlakyTelegram(fail=1)
    app, _, _ = build(store, [report("Press", 10), report("Press", 9)], tg)
    say(app, "press 10", 1)
    say(app, "press 9", 2)
    assert tg.sent[0][1].startswith("(late) Press: 20 kg x 10")


# Rule 16: a restart script that ends the process in the lock, starts the task, and reads
# the log

def test_lock_writes_the_pid_file(tmp_path):
    import os
    lock = InstanceLock(tmp_path / "bot.lock")
    lock.acquire()
    try:
        assert (tmp_path / "bot.pid").read_text().strip() == str(os.getpid())
    finally:
        lock.release()


def test_restart_script_exists_and_parses():
    script = REPO / "tools" / "restart-gym-coach.ps1"
    assert script.exists()
    text = script.read_text(encoding="utf-8")
    for needed in ("gym-coach-bot", "bot.pid", "bot started", "Traceback", "Start-ScheduledTask"):
        assert needed in text
    check = ("$e=$null; [System.Management.Automation.Language.Parser]::ParseFile("
             f"'{script}', [ref]$null, [ref]$e) | Out-Null; $e.Count")
    out = subprocess.run(["powershell", "-NoProfile", "-Command", check],
                         check=False, capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "0", out.stdout + out.stderr


# The mangled log path in CLAUDE.md

def test_claude_md_names_the_log_path():
    text = (REPO / "CLAUDE.md").read_text(encoding="utf-8")
    assert "\b" not in text and "dataot.log" not in text
    assert "data\\bot.log" in text
