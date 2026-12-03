"""Time-triggered messages: a loop checks due jobs each minute; kv markers prevent repeats."""

from __future__ import annotations

import logging
import time
from datetime import date, datetime
from zoneinfo import ZoneInfo

from gym_coach import reports, weights
from gym_coach.messages import list_message, warm_up_message

log = logging.getLogger(__name__)
CLOSE_DAY_TIME = "21:00"  # a day with sets logged is marked done (orchestrator, 2026-11-17)
# under the jog reminder (Task 14q). No link opens Strava's record screen from a Telegram
# button (buttons take only http(s)/tg links, and Strava's app links have no record path);
# /dashboard is one of Strava's app links, so it opens the app, one tap from Record.
STRAVA_BUTTON = {"inline_keyboard": [[{"text": "Open Strava",
                                        "url": "https://www.strava.com/dashboard"}]]}


class Scheduler:
    """`send(text)` delivers a message to Brian; `send_button(text, reply_markup)` one with
    a button (without it the jog reminder goes out plain). `now()` returns an aware datetime.
    `plan_week(day)` plans `day` to Sunday when none of it is planned (Task R4).

    It never asks for his body weight: he sends it when he measures (Brian, 2026-12-03)."""

    def __init__(self, store, send, session_time: str = "07:00",
                 timezone: str = "Asia/Hong_Kong", now=None, send_button=None,
                 plan_week=None):
        self.plan_week = plan_week
        self.store = store
        self.send = send
        self.send_button = send_button
        self.session_time = session_time
        self._tz = ZoneInfo(timezone)
        self._now = now or (lambda: datetime.now(self._tz))

    def tick(self) -> None:
        """Run every job that is due now and has not run today."""
        now = self._now().astimezone(self._tz)
        if now.strftime("%H:%M") >= self.session_time:  # zero-padded, so text order = time order
            self._plan_week(now.date())
            self._send_session(now.date().isoformat())
        if now.strftime("%H:%M") >= CLOSE_DAY_TIME:
            self._close_day(now.date().isoformat())

    def _close_day(self, day: str) -> None:
        """Silently mark the day done when sets were logged but the flow never closed, and
        close a workout he never ended."""
        if reports.mark_done(self.store, day):
            log.info("day closed at the evening check")
        if reports.close_workout(self.store, day):
            log.info("workout closed at the evening check")

    def _plan_week(self, day: date) -> None:
        """Before the day's session: plan the rest of the week if nothing is planned (once a
        day, so a failing model call is not repeated each minute; the next day tries again).
        Nothing here waits on an answer from him."""
        marker = f"planned:{day.isoformat()}"
        if self.plan_week is None or self.store.get(marker):
            return
        self.store.set(marker, "1")  # before the call: a crash must not loop on the model
        try:
            if self.plan_week(day):
                log.info("planned the week from %s", day.isoformat())
        except Exception:
            log.exception("planning the rest of the week failed; tried again tomorrow")

    def _send_session(self, day: str) -> None:
        marker = f"sent:session:{day}"
        if self.store.get(marker):
            return
        session = weights.session(self.store, day, day)  # weights from history (Task 14l)
        # a planned session needs no approval (Task 14p, Brian 2026-11-25)
        if not session or session["status"] not in ("proposed", "approved"):
            return
        if session["kind"] == "cardio" and self.send_button is not None:
            self.send_button(list_message(session), STRAVA_BUTTON)
        else:
            self.send(list_message(session))
        if session["kind"] == "strength" and session["exercises"]:
            # the warm-up right after the list (Task 14j); the router sends the first
            # exercise when he says it is done or reports a first set
            self.send(warm_up_message())
            self.store.set(f"warmup:{day}", "1")
            self.store.set(f"flow:{day}", "0")  # the router shows the next one per reply
        # Marked after the send: a crash in between may repeat a message, never lose one.
        self.store.set(marker, "1")

    def run(self, should_stop=lambda: False, interval: float = 60.0) -> None:
        while not should_stop():
            try:
                self.tick()
            except Exception:  # keep the loop alive; the next minute retries
                log.exception("scheduler tick failed")
            time.sleep(interval)
