"""The bot's Telegram client over tg_bot (Task R8). Fake transport only: no real call."""

import httpx
import pytest

from fakes import FakeApi
from gym_coach.telegram import TelegramClient, TelegramError, pick_photo

TOKEN = "123:SECRET"
ME = 42


def make(reply=None, downloader=None, **kw):
    sleeps: list[float] = []
    api = FakeApi(reply)
    tg = TelegramClient(TOKEN, ME, transport=api, downloader=downloader,
                        sleep=sleeps.append, **kw)
    return tg, api, sleeps


def msg(uid, user, text=None, **extra):
    m = {"from": {"id": user}, "chat": {"id": user}, **extra}
    if text is not None:
        m["text"] = text
    return {"update_id": uid, "message": m}


def updates(*result):
    return lambda method, params: {"ok": True, "result": list(result)
                                   if method == "getUpdates" else {}}


def test_other_users_are_dropped_and_offset_advances():
    tg, api, _ = make(updates(msg(5, 99, "hi"), msg(6, ME, "yo")))
    got = tg.get_updates()
    assert [u.text for u in got] == ["yo"]
    assert tg.offset == 7
    tg.get_updates()
    assert api.calls[1] == ("getUpdates", {"timeout": 50, "offset": 7,
                                           "allowed_updates": ["message"]})


def test_network_error_pauses_and_does_not_crash():
    def down(method, params):
        raise TelegramError("getUpdates failed: could not connect", network=True)

    tg, _, sleeps = make(down)
    assert tg.get_updates() == []
    assert len(sleeps) == 1 and sleeps[0] > 0


def test_photo_picks_largest_within_1280():
    sizes = [
        {"file_id": "s", "width": 90, "height": 90},
        {"file_id": "m", "width": 800, "height": 600},
        {"file_id": "l", "width": 1280, "height": 960},
        {"file_id": "xl", "width": 2560, "height": 1920},
    ]
    assert pick_photo(sizes) == "l"
    assert pick_photo([{"file_id": "x", "width": 3000, "height": 2000}]) == "x"
    assert pick_photo([]) is None


def test_photo_update_yields_file_id():
    photo = [
        {"file_id": "a", "width": 100, "height": 100},
        {"file_id": "b", "width": 1000, "height": 700},
    ]
    tg, _, _ = make(updates(msg(1, ME, photo=photo, caption="lunch")))
    (u,) = tg.get_updates()
    assert u.photo_file_id == "b" and u.caption == "lunch" and u.kind == "photo"


def test_long_text_is_sent_in_chunks_telegram_accepts():
    tg, api, _ = make()
    tg.send_message(ME, "a" * 8500)
    texts = [p["text"] for m, p in api.calls if m == "sendMessage"]
    assert len(texts) == 3 and all(len(t) <= 4096 for t in texts)
    assert "".join(texts) == "a" * 8500


def test_reply_markup_goes_with_the_last_chunk_only():
    tg, api, _ = make()
    keyboard = {"keyboard": [[{"text": "Finish session"}]]}
    tg.send_message(ME, "a" * 5000, reply_markup=keyboard)
    tg.send_message(ME, "plain")
    sent = [p for _, p in api.calls]
    assert "reply_markup" not in sent[0] and sent[1]["reply_markup"] == keyboard
    assert sent[2] == {"chat_id": ME, "text": "plain"}


def test_download_file_returns_bytes():
    def reply(method, params):
        return {"ok": True, "result": {"file_path": "p/1.jpg"}}

    paths = []
    tg, _, _ = make(reply, downloader=lambda p: paths.append(p) or b"JPEGDATA")
    assert tg.download_file("f") == b"JPEGDATA" and paths == ["p/1.jpg"]


def _private(uid, user, text="t"):
    return {"update_id": uid, "message": {
        "from": {"id": user}, "chat": {"id": user, "type": "private"}, "text": text}}


def _pairing(result, owner, paired):
    api = FakeApi(updates(*result))
    return TelegramClient(TOKEN, owner, transport=api, on_pair=paired.append), api


def test_pairing_first_private_sender_then_others_ignored():
    grp = {"update_id": 1, "message": {"from": {"id": 7}, "chat": {"id": -5, "type": "group"},
                                       "text": "g"}}
    paired = []
    tg, api = _pairing([grp, _private(2, 11), _private(3, 12)], None, paired)
    got = tg.get_updates()
    assert paired == [11]
    assert [u.update_id for u in got] == [2]
    assert [p["text"] for m, p in api.calls if m == "sendMessage"] == [
        "Paired with this account. I will answer only you."]


def test_group_message_never_pairs():
    m = {"update_id": 1, "message": {"from": {"id": 7}, "chat": {"id": -5, "type": "group"},
                                     "text": "g"}}
    paired = []
    tg, _ = _pairing([m], None, paired)
    assert tg.get_updates() == [] and paired == []


def test_set_owner_overrides_pairing():
    paired = []
    tg, _ = _pairing([_private(1, 7)], ME, paired)
    assert tg.get_updates() == [] and paired == []


def test_default_client_polls_and_sends_on_two_kept_connections():
    """The 50 s long poll holds its connection; a send from the scheduler thread never waits
    behind it. Neither connects before its first call (no network here)."""
    from tg_bot import KeptConnection
    tg = TelegramClient(TOKEN, ME)
    assert isinstance(tg._poll._call, KeptConnection) and isinstance(tg._tg._call, KeptConnection)
    assert tg._poll._call is not tg._tg._call


# Task 14f: a send that cannot connect is tried again (pauses 1, 3, 8 s)

def _flaky(fails):
    """A reply that raises a network error `fails` times, then answers ok."""
    count = [0]

    def reply(method, params):
        count[0] += 1
        if count[0] <= fails:
            raise TelegramError("sendMessage failed: SSLEOFError (UNEXPECTED_EOF_WHILE_READING)",
                                network=True)
        return {"ok": True, "result": {}}
    return reply


def test_send_that_fails_twice_then_works_delivers_once():
    tg, api, sleeps = make(_flaky(2))
    tg.send_message(ME, "hi")
    assert len(api.calls) == 3 and sleeps == [1, 3]


def test_send_gives_up_after_four_tries_with_the_cause():
    tg, api, sleeps = make(_flaky(99))
    with pytest.raises(TelegramError) as ei:
        tg.send_message(ME, "hi")
    assert len(api.calls) == 4 and sleeps == [1, 3, 8]
    assert "UNEXPECTED_EOF" in str(ei.value) and TOKEN not in str(ei.value)


def test_send_is_not_repeated_once_telegram_refused_it():
    tg, api, sleeps = make(lambda m, p: {"ok": False, "error_code": 400,
                                         "description": "Bad Request"})
    with pytest.raises(TelegramError):
        tg.send_message(ME, "hi")
    assert len(api.calls) == 1 and sleeps == []


def test_too_many_requests_waits_as_telegram_asks():
    answers = [{"ok": False, "error_code": 429, "parameters": {"retry_after": 7}},
               {"ok": True, "result": {}}]
    tg, api, sleeps = make(lambda m, p: answers.pop(0))
    tg.send_message(ME, "hi")
    assert len(api.calls) == 2 and sleeps == [7]


def test_typing_action_is_one_call():
    tg, api, _ = make()
    tg.send_chat_action(ME)
    assert api.calls == [("sendChatAction", {"chat_id": ME, "action": "typing"})]


def test_download_is_tried_again():
    tries = []

    def get(path):
        tries.append(path)
        if len(tries) == 1:
            raise TelegramError("file download failed: timeout", network=True)
        return b"JPEGDATA"

    tg, api, sleeps = make(lambda m, p: {"ok": True, "result": {"file_path": "p/1.jpg"}},
                           downloader=get)
    assert tg.download_file("f") == b"JPEGDATA"
    assert len(tries) == 2 and api.methods() == ["getFile", "getFile"] and sleeps == [1]


def test_missing_file_is_not_tried_again():
    tg, api, sleeps = make(lambda m, p: {"ok": False, "error_code": 400})
    with pytest.raises(TelegramError):
        tg.download_file("f")
    assert len(api.calls) == 1 and sleeps == []


def test_poll_is_not_retried_inside_the_call():
    tg, api, sleeps = make(_flaky(99))
    assert tg.get_updates() == []
    assert len(api.calls) == 1 and len(sleeps) == 1


# photo uploads stay on httpx (multipart; tg_bot 0.1.0 has none)

def _photo_client(handler):
    sleeps: list[float] = []
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return TelegramClient(TOKEN, ME, transport=FakeApi(), client=http,
                          sleep=sleeps.append), sleeps


def test_album_and_single_picture_are_tried_again_only_when_not_connected():
    calls = []

    def handler(req):
        calls.append(req.url.path)
        if len(calls) == 1:
            raise httpx.ConnectError("[SSL: UNEXPECTED_EOF_WHILE_READING] EOF", request=req)
        return httpx.Response(200, json={"ok": True, "result": {}})

    tg, sleeps = _photo_client(handler)
    tg.send_pictures(ME, [b"a", b"b"], "cap")
    tg.send_pictures(ME, [b"a"], "cap")
    assert [p.rsplit("/", 1)[1] for p in calls] == ["sendMediaGroup", "sendMediaGroup",
                                                     "sendPhoto"]
    assert sleeps == [1]


def test_upload_is_not_repeated_after_a_read_timeout():
    calls = []

    def handler(req):
        calls.append(1)
        raise httpx.ReadTimeout("slow", request=req)

    tg, _ = _photo_client(handler)
    with pytest.raises(TelegramError) as ei:
        tg.send_pictures(ME, [b"a"], "cap")
    assert len(calls) == 1 and TOKEN not in str(ei.value)
