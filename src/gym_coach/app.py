"""The long-running program: poll loop and scheduler in one process, one instance at a time."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from tg_bot import auto_build
from tg_bot.client import Typing
from tg_bot.understand import History

from gym_coach.albums import exercise_parts, session_parts
from gym_coach.boot import AlreadyRunning, InstanceLock, setup_logging, start  # noqa: F401
from gym_coach.coach import PROJECT
from gym_coach.config import Config
from gym_coach.illustrations import Illustrations
from gym_coach.llm import HK, Claude, LazyAnthropic
from gym_coach.messages import exercise_line
from gym_coach.router import Router, stamp
from gym_coach.scheduler import Scheduler
from gym_coach.store import Store
from gym_coach.telegram import TelegramClient, TelegramError

log = logging.getLogger(__name__)
RESTART_PAUSE_S = 30.0
LATE = "(late) "
TYPING_EVERY_S = 4.0  # "typing" is sent again this often until the reply (Task 14i)
PHOTO_FAILED ="I could not fetch that photo from Telegram. Please send it again."
OFFSET_KEY = "telegram_offset"  # next Telegram update to ask for, saved after each message
EXAMPLE = 'chest press 35 kg 10 10 8'
# A message the bot cannot read still gets a next step (telegram-bot skill, rule 2)
LISTEN = ("I can't listen to voice notes or videos yet. Please type it instead, e.g. "
          f'"{EXAMPLE}", or say "start" to begin today\'s workout.')
NOT_TEXT = {
    "voice": LISTEN, "audio": LISTEN, "video_note": LISTEN, "video": LISTEN,
    "sticker": (f'Got your sticker. To log a set, type it like "{EXAMPLE}"; say "start" to '
                "begin today's workout, or send /today to see it."),
}
NOT_TEXT["animation"] = NOT_TEXT["sticker"]
OTHER = ("I can't open that kind of message. Please type it, e.g. "
         f'"{EXAMPLE}", or send a photo (a meal, a machine, or a running app summary).')


class App:
    def __init__(self, telegram, router: Router, store: Store, chat_id: int | None = None,
                 parts_for=None, exercise_for=None, now=None):
        self.parts_for = parts_for  # session -> [(text, [jpeg bytes])], one per message
        self.exercise_for = exercise_for  # (session, index) -> (caption, [jpeg bytes])
        self.telegram = telegram
        self.router = router
        self.store = store
        self.chat_id = chat_id
        self._count = [0, 0]  # messages and pictures sent since the last reset
        self._now = now or getattr(router, "_now", None) or (lambda: datetime.now(HK))
        self._send_lock = threading.RLock()  # the poll loop and the scheduler both send
        self._typing = None  # tg_bot Typing while a message is handled, stopped at the reply

    def _stamp(self) -> str:
        return self._now().astimezone(HK).isoformat(timespec="seconds")

    def handle(self, incoming) -> None:
        """Reply to one incoming message: a photo (kept in memory only) or text.
        Logs one line on receipt (kind and length, never the text) and one when replied;
        writes one trace row (Task 14h) with what the bot understood and the seconds taken."""
        self._started = time.monotonic()
        self._count = [0, 0]
        if incoming.photo_file_id:
            log.info("received photo (caption %d chars)", len(incoming.caption or ""))
        else:
            log.info("received text (%d chars)", len((incoming.text or "").strip()))
        # "typing..." while the model reads it, repeated until the reply is sent (Telegram
        # shows it for about 5 s only); tg_bot's Typing, stopped by `_reply`
        self._typing = Typing(self.telegram, incoming.chat_id, TYPING_EVERY_S).__enter__()
        claude = getattr(self.router, "claude", None)
        self.router.understood = self.router.error = None  # nothing stale from the last one
        self._trace = {"chat_row": None, "reply_s": None, "error": None,
                       "received": self._stamp(), "calls": []}
        if claude is not None:
            claude.trace = self._trace["calls"]
        try:
            self._handle(incoming)
        except Exception as exc:
            self._trace["error"] = f"{type(exc).__name__}: {exc}"[:300]
            raise
        finally:
            self._typing.__exit__(None, None, None)
            if claude is not None:
                claude.trace = None
            log.info("replied: %d messages, %d pictures, %.1f s after receipt",
                     self._count[0], self._count[1], time.monotonic() - self._started)
            self._write_trace()

    def _write_trace(self) -> None:
        """One trace row: the chat row answered, what was understood, the model calls, the
        seconds to the reply, any error and the exercise shown after it. Never raises: a
        trace never stops a reply."""
        t = self._trace
        error = "; ".join(e for e in (self.router.error, t["error"]) if e)
        try:
            current = getattr(self.router, "current_exercise", None)
            self.store.add_trace(t["chat_row"], t["received"], self.router.understood,
                                 t["calls"], t["reply_s"], error or None,
                                 current() if current else None)
        except Exception:
            log.exception("writing the trace failed")

    def _reply(self, chat_id: int, text: str, reply_markup: dict | None = None) -> None:
        """Send the reply to his message; the trace keeps the seconds from receipt to it."""
        try:
            self._text(chat_id, text, reply_markup=reply_markup)
        except Exception as exc:
            self._trace["error"] = f"reply not delivered: {exc}"[:300]
            raise
        finally:
            self._typing.__exit__(None, None, None)  # stops "typing"
            if self._trace["reply_s"] is None:
                self._trace["reply_s"] = round(time.monotonic() - self._started, 2)

    def _text(self, chat_id: int, text: str, kind: str = "text",
              reply_markup: dict | None = None) -> None:
        """Send and record a text. A text that fails (after the client's own tries) stays
        recorded as not delivered; kind "text" is then sent first, marked (late), by the next
        send that works today (without its `reply_markup`). Raises when the send fails."""
        with self._send_lock:
            self._send_late(chat_id)
            when = self._stamp()
            row = self.store.add_chat(when, "out", text, delivered=False, kind=kind)
            if reply_markup is None:
                self.telegram.send_message(chat_id, text)
            else:  # the "Finish session" button, or its removal (Task 14j)
                self.telegram.send_message(chat_id, text, reply_markup=reply_markup)
            self.store.set_chat_delivered(row)
            self._remember("bot", when, text)
            self._count[0] += 1

    def _pictures(self, chat_id: int, images: list, caption: str) -> None:
        with self._send_lock:
            self._send_late(chat_id)
            when = self._stamp()
            row = self.store.add_chat(when, "out", caption, delivered=False, kind="pictures")
            self.telegram.send_pictures(chat_id, images, caption)
            self.store.set_chat_delivered(row)
            self._remember("bot", when, caption)
            self._count[0] += 1
            self._count[1] += len(images)

    def _send_late(self, chat_id: int) -> None:
        """Texts that never reached Telegram, from any day (so also after a restart), oldest
        first, each marked "(late)", or "(late, from Mon 16 Nov)" when from an earlier day.
        Stops at the first failure; the rest wait for the next send."""
        today = self._now().astimezone(HK).date()
        for row in self.store.undelivered_texts():
            try:
                self.telegram.send_message(chat_id, late_mark(row["timestamp"], today)
                                           + row["text"])
            except TelegramError:
                log.warning("late reply still not sent; kept for the next send")
                return
            self.store.set_chat_delivered(row["id"], late=True)
            self._remember("bot", row["timestamp"], row["text"])
            self._count[0] += 1
            log.info("sent a late reply")

    def _record_in(self, received: str, text: str) -> None:
        try:
            self._trace["chat_row"] = self.store.add_chat(received, "in", text)
        except Exception:
            log.exception("recording the message failed")
        self._remember("owner", received, text)

    def _remember(self, who: str, when: str, text: str) -> None:
        """Keep a message in the router's History (both sides, across days, Task R10), with
        its time in front (see `router.stamp`). Never raises: history never stops a reply."""
        history = getattr(self.router, "history", None)
        if history is None or not text:
            return
        try:
            history.add(who, stamp(when, text))
        except Exception:
            log.exception("keeping the message in the history failed")

    def _handle(self, incoming) -> None:
        self.store.set("chat_id", str(incoming.chat_id))
        self.chat_id = incoming.chat_id
        self.router.chat_id = incoming.chat_id  # only the owner's chat may ask for a build
        received = self._trace["received"]
        if incoming.photo_file_id:
            try:
                jpeg = self.telegram.download_file(incoming.photo_file_id)
            except Exception:
                log.exception("downloading the photo failed")
                self._record_in(received, "[photo, not fetched]")
                self._reply(incoming.chat_id, PHOTO_FAILED)
                return
            try:
                reply = self.router.handle_photo(jpeg, incoming.caption)
            finally:
                self._record_in(received, ("[photo] " + (incoming.caption or "")).strip())
            pop_keyboard = getattr(self.router, "pop_keyboard", None)
            self._reply(incoming.chat_id, reply, pop_keyboard() if pop_keyboard else None)
            return
        text = (incoming.text or "").strip()
        if not text:
            kind = getattr(incoming, "kind", "other")
            self._record_in(received, f"[{kind}]")
            self.router.understood = f"not text: {kind}"
            self._reply(incoming.chat_id, NOT_TEXT.get(kind, OTHER))
            return
        try:  # recorded after the router read it, so its chat lines end before this one
            reply = self.router.handle(text)
        finally:
            self._record_in(received, text)
        if text.split()[0].lower() == "/start" and not self._has_upcoming_plan():
            reply += "\n\n" + self.router.handle("/propose")
        session = self.router.pop_album_session()
        if session and self.parts_for:
            try:  # a preview of the first strength day, one message per exercise
                self.send_parts(incoming.chat_id, self.parts_for(session, closing=False))
            except Exception:
                log.exception("sending the proposal's pictures failed")
        shown = self.router.pop_exercise()  # taken before the send, so a failure keeps no state
        pop_keyboard = getattr(self.router, "pop_keyboard", None)
        try:
            self._reply(incoming.chat_id, reply, pop_keyboard() if pop_keyboard else None)
        except Exception:
            log.exception("sending the reply failed")  # the exercise below still goes out
        if shown is not None:
            # the exercise the router just moved to, after its short reply, so he reads it
            # while resting
            self.send_exercise(incoming.chat_id, *shown)

    def send_exercise(self, chat_id: int, session: dict, index: int) -> None:
        try:
            part = (self.exercise_for(session, index) if self.exercise_for
                    else (exercise_line(session["exercises"][index]), []))
        except Exception:
            log.exception("building the exercise message failed; sending its name")
            ex = session["exercises"][index]
            try:
                part = (exercise_line(ex), [])
            except (KeyError, TypeError, ValueError):
                part = (str(ex.get("name", "Next exercise")), [])
        self.send_parts(chat_id, [part])

    def _has_upcoming_plan(self) -> bool:
        today = self.router._today()
        return bool(self.store.plan_sessions(today.isoformat(),
                                             (today + timedelta(days=21)).isoformat()))

    def poll_once(self) -> None:
        """Handle each new message, then save the next offset, so a restart never handles a
        message twice (telegram-bot skill, rule 12). A message that failed is not retried."""
        for incoming in self.telegram.get_updates():
            try:
                self.handle(incoming)
            except Exception:
                log.exception("handling a message failed")
            self._save_offset(incoming.update_id + 1)
        offset = getattr(self.telegram, "offset", None)
        if offset is not None:  # also past messages the client dropped
            self._save_offset(offset)
        self.deliver_outbox()

    def deliver_outbox(self) -> int:
        """Send the orchestrator's build results (telegram-bot skill, rule 21) to the owner,
        through the usual send with its retries and chat record. A file is removed only once
        Telegram took it; a failed one is tried after the next poll. Never raises."""
        chat = self.chat_id or int(self.store.get("chat_id") or 0)
        if not chat:
            return 0

        def send(text: str) -> bool:
            try:  # kind "scheduled": the outbox file itself is the retry, never sent late
                self._text(chat, text, kind="scheduled")
                return True
            except TelegramError as exc:
                log.warning("build result not sent; kept for the next poll: %s", exc)
                return False

        try:
            sent = auto_build.deliver_outbox(PROJECT, send,
                                             root=getattr(self.router, "requests_root", None))
        except Exception:
            log.exception("reading the build outbox failed")
            return 0
        if sent:
            log.info("sent %d build result message(s)", sent)
        return sent

    def _save_offset(self, offset: int) -> None:
        saved = self.store.get(OFFSET_KEY)
        if saved is None or int(saved) < offset:
            self.store.set(OFFSET_KEY, str(offset))

    def send_parts(self, chat_id: int, parts) -> None:
        """Each part is (text, images): pictures with the text as their one caption, or the
        text alone. A picture that fails to send falls back to its caption as text; a part
        that cannot be sent at all is logged and skipped, so later parts still go out."""
        for text, images in parts:
            try:
                if images:
                    try:
                        self._pictures(chat_id, images, text)
                        continue
                    except Exception:
                        log.exception("sending pictures failed; sending the text")
                self._text(chat_id, text)
                if images:
                    log.info("sent the text in place of the pictures")
            except Exception:
                log.exception("sending a message part failed; going on")

    def send_to_owner(self, text: str, reply_markup: dict | None = None) -> None:
        chat = self.chat_id or int(self.store.get("chat_id") or 0)
        if chat:  # the scheduler retries a failed one itself, so it is not sent late
            self._text(chat, text, kind="scheduled", reply_markup=reply_markup)
        else:
            log.warning("no chat known yet; message not sent")


def late_mark(timestamp: str, today) -> str:
    """ "(late) " for a text from today, "(late, from Mon 16 Nov) " for an earlier one."""
    try:
        day = datetime.fromisoformat(timestamp).astimezone(HK)
    except (TypeError, ValueError):
        return LATE
    if day.date() >= today:
        return LATE
    return f"(late, from {day:%a} {day.day} {day:%b}) "


def seed_history(history: History, store: Store) -> History:
    """A history file that does not exist yet starts with the last delivered chat rows, both
    sides (the chat table holds them from before Task R10). Returns `history`."""
    if history.path.exists():
        return history
    rows = store.chat_after(max(0, store.last_chat_id() - 2 * history.keep))
    for r in [r for r in rows if r["direction"] == "in" or r["delivered"]][-history.keep:]:
        history.add("owner" if r["direction"] == "in" else "bot",
                    stamp(r["timestamp"], r["text"]))
    return history


def run_forever(app: App, scheduler: Scheduler, should_stop=lambda: False,
                sleep=time.sleep) -> None:
    """Scheduler in a thread; poll loop here. An unexpected error pauses 30 s, then retries."""
    threading.Thread(target=scheduler.run, args=(should_stop,), daemon=True).start()
    while not should_stop():
        try:
            app.poll_once()
        except Exception:
            log.exception("poll loop failed; restarting in %s s", RESTART_PAUSE_S)
            sleep(RESTART_PAUSE_S)


def build(config: Config) -> tuple[App, Scheduler, Store]:
    data = Path(config.data_dir)
    store = Store(data / "gym.db")

    def make_client():
        import anthropic  # ~2,800 modules: minutes on a busy PC, so never on the start path
        return anthropic.Anthropic(api_key=config.anthropic_api_key)

    claude = Claude(LazyAnthropic(make_client), store, config.monthly_ceiling_usd)
    illustrations = Illustrations(data / "illustrations")
    router = Router(store, claude, config.model_fast, config.model_coach,
                    illustrations=illustrations)
    router.owner_id = config.telegram_allowed_user_id  # else the paired owner (rule 21)
    router.history = seed_history(History(data / "history.jsonl"), store)  # R10
    owner = config.telegram_allowed_user_id
    if owner is None and store.get("owner_id"):
        owner = int(store.get("owner_id"))
    saved = store.get(OFFSET_KEY)
    telegram = TelegramClient(config.telegram_bot_token, owner,
                              on_pair=lambda uid: store.set("owner_id", str(uid)),
                              offset=int(saved) if saved else None)
    def parts_for(session, closing=True):
        return session_parts(session, photos_dir=Path(config.photos_dir),
                             illustrations=illustrations, closing=closing,
                             show_tip=config.show_form_tip)

    def exercise_for(session, index):
        return exercise_parts(session, index, photos_dir=Path(config.photos_dir),
                              illustrations=illustrations, show_tip=config.show_form_tip)

    app = App(telegram, router, store, parts_for=parts_for, exercise_for=exercise_for)
    scheduler = Scheduler(store, app.send_to_owner, config.session_time, config.timezone,
                          send_button=app.send_to_owner, plan_week=router.plan_rest_of_week)
    return app, scheduler, store


def warm_up(client) -> threading.Thread:
    """Load the Claude client in the background, so the first meal photo does not wait."""
    def load():
        try:
            client.load()
            log.info("claude client ready")
        except Exception:
            log.exception("loading the claude client failed; it retries on first use")

    thread = threading.Thread(target=load, name="claude-warm-up", daemon=True)
    thread.start()
    return thread


def main(config: Config, lock: InstanceLock | None = None) -> None:
    """`lock` comes from `boot.start` when `__main__` already wrote the "starting" line."""
    lock = lock or start(config)  # raises AlreadyRunning
    app, scheduler, store = build(config)
    log.info("bot started")
    warm_up(app.router.claude.client)
    try:
        run_forever(app, scheduler)
    finally:
        store.close()
        lock.release()
