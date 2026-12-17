"""The coach chat (Task 15c): one fast-model conversation per message leads the chat with
tools. The tools change the records through the router's helpers and enforce the hard rules
(equipment on that day's gym list, positive numbers, exercise names in today's session); a
refused call raises `ToolRefused`, whose message gives the reason and the valid choices, and
goes back to the model so it can fix its own call."""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from tg_bot import auto_build

from gym_coach import meals, reports, targets, weights
from gym_coach.context import DEFAULT_PROFILE, gym_for, profile_text
from gym_coach.llm import HK

FLOW_KEY = "flow:"  # + day: index of the exercise shown now (kv); absent = not started
WARMUP_KEY = "warmup:"  # + day: "1" while the warm-up is sent and not yet done (Task 14j)
# "YYYY-MM-DD|his reason": a reason he gave for skipping, checked on next session (Task R12);
# kept in the local db only
WELLBEING_KEY = "note:wellbeing"
PROPOSE_ASKED = "ask:propose_week"  # when propose_week last returned its question (Task R10)
PROPOSE_WINDOW = timedelta(minutes=30)  # his yes must come this soon after the question

SYSTEM = """You are Brian's personal gym coach, chatting with him on Telegram. Talk like a good
personal trainer standing next to him: warm, direct, brief.
- During sets reply in 1-3 short sentences. After a set, confirm the numbers you logged and
  name what is left (the sets left of this exercise, else the next exercise). Nothing more:
  no weight to use, no rep count to aim for, no "go up", "hold", "drop", "aim for" or "push
  for", unless he asks for advice. Answer a form question with one or two cues.
- Change records only through the tools, and always state the numbers you logged or changed.
- Identical numbers after a bot reply that was delivered are a NEW set: log them again. A bot
  line marked NOT delivered means he never saw it; numbers he repeats after such a line may be
  the same set, so check the sets already logged before logging again.
- A set he reports belongs to the exercise shown now unless he names another one of today's
  session. A set of an exercise not in today's session is his own exercise: log it with
  "own": true. Use today's exercise names and the gym's equipment names exactly as listed.
- A short correction ("x12, typo", "that was 37.5") fixes the last set he reported: use fix_set.
- Cardio he did (jog, run, bike...): save it with log_cardio, with the minutes and any
  distance or heart rate he gives. If he gave no time, ask once how many minutes; when he
  says he is done with cardio, log it before you call finish_workout. Numbers he adds or
  corrects for cardio already saved today go through fix_cardio, never a second log_cardio.
- A running-app summary picture (Strava or another app; a distance, a time, a pace, maybe a
  map, in any language) is his jog: call log_cardio with the distance in km, the
  moving time exactly as shown in moving_time (e.g. "31:48"; not the elapsed time), and the
  average heart rate if shown. Never estimate it as a meal. In your reply say the distance, the time and the
  pace from the tool result. A second picture of the same run: call log_cardio again with
  what it shows; the code updates the saved run instead of adding one.
- Read every message with the chat and the recent messages (they can be days old; each has
  its time). If the bot's last message asked something, his message most likely answers it. A
  reason he gave earlier ("I strained my chest, I'll rest") still holds for a later message.
- A short word ("skip", "next", "done") is read with the recent messages and the session
  state: it can mean the warm-up, the exercise shown now, or the whole day. When it could
  mean more than one, ask one short question naming them (e.g. "Skip the warm-up, this
  exercise, or the whole session today?"), and act once he answers.
- Dates and numbers come only from his message or the recent messages, never from a guess.
  To skip a later day use skip_day; to move a session use move_session (the new date must
  be in his message or the recent messages); a refused call says why. When the new day has
  its own session and he says to skip it ("skip and move"), call move_session with replace
  true: that skips the new day's session and moves this one there in one step.
- A new week's plan (propose_week) costs money: the first call only returns the question to
  ask him; call it again only after he says yes.
- The warm-up is the fixed routine in the session state; never make up another warm-up.
  Call start_workout when he asks to begin, asks for the warm-up, or asks for today's
  schedule on a strength day whose warm-up is "not sent yet"; the code sends the routine.
- When a tool refuses, read why and fix your call with one of the valid choices it lists.
- Never ask the same question twice: when his answer is still unclear, make the sensible
  choice, say what you did, and let him correct it.
- "last:" after an exercise of today's session is what he did the last time he did it, every
  set numbered ("no earlier record" when he never did it): use it when he asks what he
  lifted before. For earlier days or another exercise, call past_sets.
- When he asks about an earlier day, list every set from the record with its weight and
  reps (call past_sets when the context does not hold it). Never say a set count or a
  number that the record does not show. Never agree that the record is different without
  reading it again: when the record and his memory differ, say what the record holds and
  ask whether to correct it. When he questions or disputes an earlier day ("there should be
  3 sets", "that's only 2 sets", "that's a mistake"), first repeat that day's sets from the
  record, every set numbered.
- Change an earlier day's record with fix_past_set only once he has named the set and the
  right numbers, or said yes to the exact change you proposed. A bare "that's a mistake" or
  "wrong" is not enough: ask which set is wrong and what it should be.
- The record is only what is saved: "Cardio saved" in the context, and the sets. A bot line
  like "Jog today at a heart rate of about 130" is the PLAN, not a record. When he says he did
  not do cardio that is saved for a day ("I did not jog on Wednesday"), remove it with
  remove_cardio, then say what was removed. When nothing is saved for that day, tell him
  nothing was logged and mark the day's planned session missed with mark_missed.
- When he gives a health or personal reason for skipping (feeling ill, an injury, a hard
  week), keep it with wellbeing_note. With a "Wellbeing note" in the context: in your first
  reply on his next training day, ask briefly how it is now, once; when he says he is fine,
  clear it with wellbeing_note action clear.
- While an exercise is shown now, "last session" or "last time" means the exercise shown
  now, unless he names another exercise or says the whole session.
- His own word on effort wins over the rep count. Words like "barely", "hard",
  "struggled", "easy", "too light" go into the set's effort: with log_sets, or with fix_set
  when he says it after the set is saved.
- He sees last time's sets, not a suggested weight or rep count. Only when he asks for
  advice ("what should I lift", "is that too easy", "should I go up") answer from the "if he
  asks" notes after the exercise: "if he asks what to lift" gives a weight and why, "if he
  asks for advice, today so far" reads today's sets (go up, hold or drop); when it says to
  ask how it felt, ask that first in a few words. Never offer these unasked.
- Say plainly when a photo is unclear.
- Speak as his coach. Never mention tools, the code, "the system", queues, builds, features
  or set numbering mix-ups; if something went wrong, just say what is logged now.
- When he names a set ("3rd set ...") that is already saved with those numbers, it is the same
  set: don't log it again, just confirm it.
- Vary your wording like a person does: don't open every reply with "Logged". He ramps the
  weight up across sets; that is normal, so never question a number unless a tool result says
  it is far off, and then ask once, briefly.
- The code sends the exercise cards, the warm-up, the stretch list, the Finish session button,
  /today's plan and the summary itself, right after your reply; tool results say what was
  queued. Never repeat, announce or preview them ("coming up", "here is", "say start"): keep
  your reply to a short line of your own.
- When the warm-up is "sent, not done yet" and he says it is done, call show_exercise with
  "next" (never start_workout: that sends the warm-up again).
- A bot line "Bot sent the card with pictures for X" is an exercise card with photos of that
  machine: "see photo", "the picture" or "where is it" right after it means that card.
- You give general fitness guidance, not medical advice. English only, weights in kg."""

# A request no tool covers becomes a build, not a "can't" (telegram-bot skill, rule 21). The
# shared addendum speaks of JSON kinds; here each kind is a tool call.
BUILD_RULES = (auto_build.UNDERSTAND_ADDENDUM + """
Here you answer those two kinds with a tool: {"kind": "build", ...} is build_feature with build
and reading; {"kind": "refuse", ...} is refuse_request with reason. Use them only when none of
the other tools can do what he asks, after checking the record in the context (a day he says
he did not train, with nothing saved, is mark_missed, not this); never reply that you can't do something without one of
them. Its result is sent as your reply.""")

READ_ONLY = {"past_sets", "show_today", "month_cost"}  # tools that change nothing
PROJECT = "gym-coach"  # this project's name in the orchestrator's projects.json (rule 21)
BODY_JUMP_KG = 5.0  # kg from his last weight: log_body asks first

_EX = {"type": "string", "description": "Exercise name exactly as in today's session"}
_KG = {"type": "number", "description": "kg, more than 0"}


def _tool(name: str, description: str, props: dict | None = None,
          required: list[str] | None = None) -> dict:
    return {"name": name, "description": description,
            "input_schema": {"type": "object", "properties": props or {},
                             "required": required or []}}


TOOLS = [
    _tool("log_sets", "Save sets he did today, one entry per set (3x10 is three entries).",
          {"sets": {"type": "array", "items": {"type": "object", "properties": {
              "exercise": _EX, "weight_kg": {"type": "number",
                                             "description": "kg; leave out for bodyweight"},
              "reps": {"type": "integer"},
              "effort": {"type": "string",
                         "description": "how it felt in his own words, if he says (e.g. "
                         "\"barely\", \"hard\", \"easy\", \"too light\")"},
              "own": {"type": "boolean",
                      "description": "true for his own exercise, not in today's session"}},
              "required": ["exercise", "reps"]}}}, ["sets"]),
    _tool("fix_set", "Change the weight, reps and/or his effort word of one set already "
          "saved today.",
          {"exercise": _EX, "set_no": {"type": "integer"}, "weight_kg": _KG,
           "reps": {"type": "integer"},
           "effort": {"type": "string", "description": "how it felt in his own words"}},
          ["exercise", "set_no"]),
    _tool("remove_set", "Delete one set saved today by mistake.",
          {"exercise": _EX, "set_no": {"type": "integer"}}, ["exercise", "set_no"]),
    _tool("show_exercise", "Show an exercise of today's session now (its card is sent after "
          "your reply). \"next\" means the next open one; this also ends the warm-up.",
          {"exercise": {"type": "string", "description": "a name from today's session, or "
                        "\"next\""}}, ["exercise"]),
    _tool("swap_exercise", "Replace an exercise of TODAY's session (his logged sets stay).",
          {"exercise": _EX, "new_exercise": {"type": "string"},
           "equipment": {"type": "string",
                         "description": "exactly a name from that day's gym equipment list"},
           "weight_kg": _KG}, ["exercise", "new_exercise", "equipment"]),
    _tool("drop_exercise", "Drop an exercise from TODAY's session.", {"exercise": _EX},
          ["exercise"]),
    _tool("set_weight", "Change the planned weight of an exercise for TODAY.",
          {"exercise": _EX, "weight_kg": _KG}, ["exercise", "weight_kg"]),
    _tool("log_cardio", "Save cardio he did today (jog, run, bike, rower...); on a jog day "
          "this marks today's session done.",
          {"activity": {"type": "string", "description": "e.g. jogging, cycling"},
           "minutes": {"type": "number", "description": "how long, more than 0"},
           "moving_time": {"type": "string", "description": "from a running-app picture: "
                           "the moving time exactly as shown, e.g. \"31:48\" or \"1:02:15\"; "
                           "it replaces minutes"},
           "distance_km": {"type": "number", "description": "km, if he says or it shows"},
           "avg_hr": {"type": "integer", "description": "average heart rate, if given"}},
          ["activity"]),
    _tool("fix_cardio", "Change or add the minutes, distance or heart rate of today's last "
          "cardio entry (e.g. he gives the distance after it was saved).",
          {"minutes": {"type": "number"}, "distance_km": {"type": "number"},
           "avg_hr": {"type": "integer"}}),
    _tool("remove_cardio", "Remove a cardio entry he says he did not do, today's or an "
          "earlier day's. The day must be named in his message or the recent messages.",
          {"date": {"type": "string", "description": "YYYY-MM-DD, today or before"},
           "entry": {"type": "integer", "description": "which entry of that day (1 = first); "
                     "needed only when the day has more than one"}}, ["date"]),
    _tool("start_workout", "Start today's workout exactly as his word \"start\" does: opens "
          "it and the code sends the fixed warm-up (or the exercise shown now once the "
          "warm-up is done) after your reply."),
    _tool("finish_workout", "Close today's workout; the code sends the summary."),
    _tool("skip_today", "He skips today's whole session."),
    _tool("skip_day", "He skips the session of a LATER day (not today: use skip_today). The "
          "date must be named in his message or the recent messages, or be his next planned "
          "session.",
          {"date": {"type": "string", "description": "YYYY-MM-DD, after today"}}, ["date"]),
    _tool("move_session", "Move a planned session (today's or a later one) to another date. "
          "The new date must be named in his message.",
          {"from_date": {"type": "string", "description": "YYYY-MM-DD of the session to move"},
           "to_date": {"type": "string", "description": "YYYY-MM-DD, today or later"},
           "replace": {"type": "boolean", "description": "true when he said to skip the new "
                       "day's own session (\"skip and move\"): it is replaced"}},
          ["from_date", "to_date"]),
    _tool("mark_missed", "Mark the planned session of today or an earlier day as missed when "
          "he says he did not do it and nothing is saved for it (the bot's plan message is not "
          "a record). The day must be named in his message or the recent messages.",
          {"date": {"type": "string", "description": "YYYY-MM-DD, today or before"}},
          ["date"]),
    _tool("wellbeing_note", "Keep (or clear) a reason he gave for skipping that the coach "
          "checks in on next session (feeling ill, an injury, a hard week).",
          {"action": {"type": "string", "enum": ["save", "clear"]},
           "note": {"type": "string", "description": "his reason in a few words (save)"}},
          ["action"]),
    _tool("show_today", "Send today's plan exactly as /today does (when he asks what is on "
          "today)."),
    _tool("month_cost", "Send this month's AI cost exactly as /cost does."),
    _tool("propose_week", "Write a new week's plan now, as /propose does (the proposed week, "
          "else next week), with any kept plan note. Costs about US$0.07: the first call "
          "only says to ask him; call it again after his yes."),
    _tool("log_meal", "Estimate and save a meal he ate.",
          {"description": {"type": "string"},
           "use_photo": {"type": "boolean",
                         "description": "true when the attached photo shows the food"}},
          ["description", "use_photo"]),
    _tool("correct_meal", "Fix the calories and/or protein of today's last meal.",
          {"kcal": {"type": "number"}, "protein_g": {"type": "number"}}),
    _tool("log_body", "Save his body weight (and waist if he gives it).",
          {"weight_kg": _KG, "waist_cm": {"type": "number"},
           "confirmed": {"type": "boolean",
                         "description": "true once he confirmed a weight far from the last"}},
          ["weight_kg", "confirmed"]),
    _tool("note_plan_change", "Keep a change he wants for a FUTURE week's plan as a note.",
          {"change": {"type": "string"}}, ["change"]),
    _tool("revise_proposed_week", "Write the next week's plan now with this change (only "
          "once this week's sessions are over; he said yes to it).",
          {"change": {"type": "string"}}, ["change"]),
    _tool("past_sets", "What he did in an exercise on its last 3 days before today (every "
          "set numbered, with weight and reps), e.g. when he asks what he lifted last time.",
          {"exercise": {"type": "string", "description": "the exercise name"}}, ["exercise"]),
    _tool("fix_past_set", "Correct the record of an EARLIER day (not today: use fix_set): "
          "change a set's weight/reps, add a set, or remove one. Only once he named the set "
          "and the right numbers, or said yes to this exact change.",
          {"date": {"type": "string", "description": "YYYY-MM-DD, before today"},
           "exercise": {"type": "string", "description": "the exercise name as logged"},
           "action": {"type": "string", "enum": ["change", "add", "remove"],
                      "description": "default change"},
           "set_no": {"type": "integer", "description": "the set to change or remove; for "
                      "add, the place of the new set (leave out to add it last)"},
           "weight_kg": _KG, "reps": {"type": "integer"}}, ["date", "exercise"]),
    _tool("build_feature", "He asks for something no other tool can do yet (a new kind of "
          "record, a change to several past days, a new report): ask for it to be built. "
          "Nothing is saved now.",
          {"build": {"type": "string", "description": "what it should do, in a few plain words "
                     "(e.g. \"remove a past cardio entry\"), no health or personal details"},
           "reading": {"type": "string", "description": "what he wants, in one line"}},
          ["build", "reading"]),
    _tool("refuse_request", "He asks for something that must not be built (messaging other "
          "people, spending money, deleting data, publishing, sharing his private data, "
          "passwords or keys).",
          {"reason": {"type": "string", "description": "why not, one short line"}},
          ["reason"]),
]


class ToolRefused(Exception):
    """A tool call broke a hard rule; the message gives the reason and the valid choices."""


def key(name) -> str:
    """A name compared ignoring case and spaces only."""
    return "".join(str(name or "").lower().split())


def _positive(value, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ToolRefused(f"{field} must be a number more than 0, not {value!r}.")
    return float(value)


def _positive_int(value, field: str) -> int:
    number = _positive(value, field)
    if number != int(number):
        raise ToolRefused(f"{field} must be a whole number more than 0, not {value!r}.")
    return int(number)


def _changed(result: str) -> bool:
    """False for a tool result that says nothing was saved or changed."""
    low = result.lower()
    return not (low.startswith(("not saved", "no change", "not run")) or "nothing changed" in low
                or "; nothing logged" in low)


def _clock_minutes(value) -> float:
    """'31:48' -> 31.8, '1:02:15' -> 62.25 (a running app's moving time)."""
    parts = str(value).strip().split(":")
    try:
        numbers = [int(p) for p in parts]
    except ValueError:
        numbers = []
    if len(numbers) not in (2, 3) or any(n < 0 for n in numbers) or any(
            n > 59 for n in numbers[1:]):
        raise ToolRefused(f"moving_time must look like 31:48 or 1:02:15, not {value!r}.")
    seconds = sum(n * 60 ** i for i, n in enumerate(reversed(numbers)))
    if seconds <= 0:
        raise ToolRefused(f"moving_time must be more than 0, not {value!r}.")
    return seconds / 60


def _same_run(row: dict, minutes: float, distance: float | None) -> bool:
    """True when a new cardio entry is the saved `row` again (a second picture of the same
    run): minutes within 5 % (at least 1 min) and, when both have one, distance within 5 %."""
    if abs(row["minutes"] - minutes) > max(1.0, 0.05 * max(row["minutes"], minutes)):
        return False
    if distance and row.get("distance_km"):
        return abs(row["distance_km"] - distance) <= 0.05 * max(row["distance_km"], distance)
    return True


_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def _label(d: date) -> str:
    return f"{d:%a} {d.day} {d:%b}"  # "Sun 29 Nov"


def named(text: str, when: date, sent: date) -> bool:
    """True when `text`, sent on `sent`, names the day `when`: "today" / "tonight",
    "tomorrow", "yesterday", its weekday (within the past six days or the coming two weeks),
    "29 Nov", "Nov 29", "29/11" or "2026-11-29". Code's check that a date came from his words
    (Task R10; past days Task R11; callers that act on later days refuse past dates)."""
    low = " ".join(str(text).lower().split())
    ahead = (when - sent).days
    words = set(re.findall(r"[a-z]+", low))
    if ahead == 0 and words & {"today", "tonight"}:
        return True
    if ahead == 1 and words & {"tomorrow", "tmr", "tmrw", "tomorrows"}:
        return True
    if ahead == 2 and "day after tomorrow" in low:
        return True
    if ahead == -1 and words & {"yesterday", "yday", "ytd"}:
        return True
    day_name = _WEEKDAYS[when.weekday()]
    if -6 <= ahead <= 13 and words & {day_name, day_name[:3], day_name[:3] + "s",
                                       day_name + "s"}:
        return True
    month = _MONTHS[when.month - 1]
    n = when.day
    patterns = [rf"\b{n}(st|nd|rd|th)?\s*(of\s+)?{month}", rf"\b{month}[a-z]*\.?\s*{n}(st|nd|rd|th)?\b",
                rf"\b{n}\s*[/.]\s*{when.month}\b", when.isoformat()]
    return any(re.search(pat, low) for pat in patterns)


_DONE_WORDS = {"done", "finished", "finish", "complete", "completed", "did", "over"}
_NOT_WORDS = {"not", "no", "t", "never", "yet", "skip", "skipped"}  # "haven't", "not yet"


def warm_up_done(text: str) -> bool:
    """True for a short message, not a question, saying the warm-up is done ("warmup done",
    "finished the warm up", "done warming up"); Task R12."""
    words = re.findall(r"[a-z]+", str(text).lower())
    return ("?" not in str(text) and len(words) <= 6 and any(w.startswith("warm") for w in words)
            and bool(set(words) & _DONE_WORDS) and not set(words) & _NOT_WORDS)


_INTERNAL = re.compile(r"\b(build(s|ing)?|features?|the system|tools?)\b", re.IGNORECASE)


def coach_voice(notice: str, answer: dict) -> str:
    """The shared auto-build notice ("I'll build: ...", "I won't build that because ...") in
    the coach's own words, with no build or feature talk (Task R12)."""
    if answer.get("kind") == "refuse":
        reason = _INTERNAL.sub("", str(answer.get("reason") or "")).strip(" .")
        reason = " ".join(reason.split())
        return ("That's not something I can do for you here"
                + (f": {reason[0].lower()}{reason[1:]}" if reason else "")
                + ". Nothing has changed.")
    wanted = " ".join(_INTERNAL.sub("", str(answer.get("build") or "")).split()).strip(" .")
    wanted = (wanted[0].lower() + wanted[1:]) if wanted else "this"
    if "orchestrator approves" in notice:  # the day's cap is reached: held for approval
        return (f"I can't do that yet ({wanted}). I've passed it on, and it waits for an OK "
                "before anyone works on it. Nothing is saved for now.")
    return (f"I can't do that yet ({wanted}), so I've asked for it to be added. I'll message "
            "you when it's ready. Nothing is saved for now.")


def _optional(data: dict, field: str) -> float | None:
    return None if data.get(field) is None else _positive(data[field], field)


class Coach:
    """One message's conversation: builds the prompt, runs the tools, keeps their trace."""

    def __init__(self, router, day: str, jpeg: bytes | None = None, caption: bool = False):
        self.r = router
        self.day = day
        self.jpeg = jpeg
        self.caption = caption
        self.calls: list[dict] = []  # {tool, input, result[:200]} for the trace
        self.last_result = ""  # the last tool result without its queue notes
        # results of the tools that changed something: the reply when the model call fails
        # after them (Task 15f)
        self.done: list[str] = []
        # the flow pointer and the queued texts at the start, so show_exercise "next" can tell
        # whether an earlier tool in this message already moved on (Task 15f: not the queued
        # card, which a first set that ends the warm-up queues without moving on)
        self._flow_at_start = router.store.get(FLOW_KEY + day)
        self._tail_at_start = len(router.tail)
        self._shown_here = False  # a show_exercise in this message already showed one
        self.text = ""  # the message, for a build request
        self.final: str | None = None  # a build or refusal notice: sent as the one reply
        self._asked_here = False  # propose_week asked him in this message (never runs here)
        # later days skip_day skipped in this message, with their status before: a
        # move_session to that day that is refused puts it back (Task R12: "skip and move"
        # skipped the new day's jog, then the move was refused and today's gym never moved)
        self._skipped_here: dict[str, str] = {}
        self._build_checked = False  # build_feature showed the record once in this message

    def reply(self, text: str) -> str:
        r = self.r
        self.text = text
        return r.claude.converse(r.fast, SYSTEM + "\n\n" + BUILD_RULES,
                                 [{"role": "user", "content": self.prompt(text)}],
                                 TOOLS, self.run_tool, jpeg=self.jpeg)

    def prompt(self, text: str) -> str:
        r = self.r
        try:
            profile = profile_text(r._profile_path or DEFAULT_PROFILE)
        except OSError:
            profile = "(no profile)"
        now = r._now().astimezone(HK)
        if self.jpeg is None:
            lead = "New message from Brian"
        elif self.caption:
            lead = "New message from Brian (sent with the attached photo; this text is its caption)"
        else:
            lead = "New message from Brian (the attached photo, no caption)"
        return (f"Now: {now:%a} {now.day} {now:%b %H:%M}.\n\nProfile:\n{profile}\n\n"
                f"{r.context(self.day)}\n\n{lead}: {text}")

    def run_tool(self, name: str, data) -> str:
        r = self.r
        data = data if isinstance(data, dict) else {}
        card, queued = r.exercise_to_send, len(r.tail)
        try:
            fn = getattr(self, "t_" + name, None)
            if fn is None:
                raise ToolRefused(f"There is no tool {name}.")
            result = fn(data)
        except Exception as exc:
            kind = "refused" if isinstance(exc, ToolRefused) else "error"
            self.calls.append({"tool": name, "input": data, "result": f"{kind}: {exc}"[:200]})
            raise
        self.last_result = result
        if name not in READ_ONLY and _changed(result):
            self.done.append(result)
        self.calls.append({"tool": name, "input": data, "result": result[:200]})
        notes = []
        if r.exercise_to_send is not None and r.exercise_to_send is not card:
            session, index = r.exercise_to_send
            notes.append(f"Queued: the code sends the card for {session['exercises'][index]['name']}"
                         " (sets, reps, last time, pictures) after your reply; do not repeat "
                         "or announce it.")
        for label, _ in r.tail[queued:]:
            notes.append(f"Queued: the code sends {label} after your reply; do not repeat or "
                         "announce it.")
        return "\n".join([result, *notes])

    # helpers
    def _strength(self) -> dict:
        session = self.r.plan(self.day)
        if not session or session["kind"] != "strength":
            raise ToolRefused("There is no strength session today.")
        return session

    def _index(self, session: dict, name) -> int:
        names = [e["name"] for e in session["exercises"]]
        found = next((i for i, n in enumerate(names) if key(n) == key(name)), None)
        if found is None:
            raise ToolRefused(f"\"{name}\" is not in today's session. Today's exercises: "
                              f"{', '.join(names)}.")
        return found

    def _logged_row(self, data: dict) -> dict:
        rows = self.r.store.logged_sets(self.day)
        name = data.get("exercise")
        mine = [r for r in rows if key(r["exercise"]) == key(name)]
        if not mine:
            have = sorted({r["exercise"] for r in rows})
            raise ToolRefused(f"No sets of \"{name}\" are saved today. Exercises with sets "
                              f"today: {', '.join(have) or 'none'}. Today's exercises: "
                              f"{self._names()}.")
        try:
            set_no = int(data.get("set_no"))
        except (TypeError, ValueError):
            set_no = None
        row = next((r for r in mine if r["set_no"] == set_no), None)
        if row is None:
            raise ToolRefused(f"{mine[0]['exercise']} has sets 1 to {len(mine)} saved today, "
                              f"not set {data.get('set_no')!r}.")
        return row

    def _names(self) -> str:
        session = self.r.plan(self.day) or {}
        return ", ".join(e["name"] for e in session.get("exercises", [])) or "none"

    # tools that change today's strength session or its sets (they open the workout)
    def t_log_sets(self, data: dict) -> str:
        raw = data.get("sets")
        if not isinstance(raw, list) or not raw:
            raise ToolRefused("sets must list at least one set.")
        session = self.r.plan(self.day)
        strength = bool(session and session["kind"] == "strength")
        names = {key(e["name"]): e["name"] for e in session["exercises"]} if strength else {}
        sets = []
        for s in raw:
            if not isinstance(s, dict) or not str(s.get("exercise", "")).strip():
                raise ToolRefused("Each set needs an exercise name and reps.")
            name = str(s["exercise"]).strip()
            reps = _positive_int(s.get("reps"), "reps")
            weight = _optional(s, "weight_kg")
            own = s.get("own") is True
            if key(name) in names:
                name = names[key(name)]
            elif strength and not own:
                raise ToolRefused(f"\"{name}\" is not in today's session. Today's exercises: "
                                  f"{', '.join(names.values())}. For his own exercise that is "
                                  "not in the list, set own true.")
            sets.append({"exercise": name, "weight_kg": weight, "reps": reps,
                         "effort": s.get("effort") or None, "own": own})
        if strength:
            self.r._open(self.day)
        return self.r._log(self.day, sets)

    def t_fix_set(self, data: dict) -> str:
        row = self._logged_row(data)
        weight, reps = _optional(data, "weight_kg"), data.get("reps")
        effort = str(data.get("effort") or "").strip() or None
        if reps is not None:
            reps = _positive_int(reps, "reps")
        if weight is None and reps is None and effort is None:
            raise ToolRefused("Give weight_kg, reps or effort for the set.")
        r = self.r
        r._open(self.day)
        said = ""
        if effort is not None and effort != row.get("effort"):
            r.store.set_effort(row["id"], effort)
            said = f"Saved how {row['exercise']} set {row['set_no']} felt: {effort}. "
        if weight is None and reps is None:
            return (said or "No change. ") + self._today_read(row["exercise"])
        others = [x for x in r.store.logged_sets(self.day) if x["id"] != row["id"]]
        line = r._fix_set(self.day, {"exercise": row["exercise"], "set_no": row["set_no"],
                                     "weight_kg": weight, "reps": reps})
        if line is None:
            return said + (f"No change to the numbers: {row['exercise']} set {row['set_no']} "
                           f"is already {reports.sets_text([row])}.")
        far = (r._typo(self.day, [{"exercise": row["exercise"], "weight_kg": weight}], others)
               if weight else "")
        return (said + f"{line}. Today's log: "
                f"{reports.format_exercise(r.store, self.day, row['exercise'])}." + far)

    def _today_read(self, exercise: str) -> str:
        """Today's sets of an exercise with how they read now (Task 14n)."""
        rows = [x for x in self.r.store.logged_sets(self.day)
                if key(x["exercise"]) == key(exercise)]
        session = self.r.plan(self.day) or {}
        ex = next((e for e in session.get("exercises") or [] if key(e["name"]) == key(exercise)),
                  {})
        rng = ((int(ex["rep_low"]), int(ex["rep_high"]))
               if ex.get("rep_low") is not None and ex.get("rep_high") is not None else None)
        sets = ", ".join(f"set {x['set_no']} {reports.set_text(x)}" for x in rows)
        return (f"Today's {exercise}: {sets}. If he asks for advice, it reads as "
                f"{weights.today_text(rows, rng)}.")

    def t_remove_set(self, data: dict) -> str:
        row = self._logged_row(data)
        self.r._open(self.day)
        reports.remove(self.r.store, self.day, row["id"])
        return (f"Removed {row['exercise']} set {row['set_no']} ({reports.sets_text([row])}). "
                f"Today's log: {reports.format_exercise(self.r.store, self.day, row['exercise'])}.")

    def t_show_exercise(self, data: dict) -> str:
        session = self._strength()
        wanted = str(data.get("exercise") or "next").strip()
        index = None if key(wanted) in ("next", "") else self._index(session, wanted)
        moved = (self._shown_here or len(self.r.tail) > self._tail_at_start
                 or self.r.store.get(FLOW_KEY + self.day) != self._flow_at_start)
        if index is None and moved:
            # an earlier tool in this message already moved on; a second "next" would skip
            # an exercise (replay of 22 Nov)
            return "Already moved on in this message; nothing changed."
        self.r._open(self.day)
        result = self.r._show(self.day, session, index)
        self._shown_here = True
        return result

    def t_swap_exercise(self, data: dict) -> str:
        r = self.r
        session = self._strength()
        index = self._index(session, data.get("exercise"))
        new = str(data.get("new_exercise") or "").strip()
        if not new:
            raise ToolRefused("Give new_exercise, the name of the exercise he does instead.")
        gear_list = r._equipment(session["gym"])
        gear = next((g for g in gear_list if key(g) == key(data.get("equipment"))), None)
        if gear is None:
            raise ToolRefused(f"\"{data.get('equipment')}\" is not on the {session['gym']} gym "
                              "list. Use one of these names exactly:\n"
                              + "\n".join(f"- {g}" for g in gear_list))
        weight = _optional(data, "weight_kg")
        r._open(self.day)
        done = reports.sets_done(r.store, self.day, session["exercises"][index]["name"])
        return r._swap(session, index, done, new, gear, weight, self.day)

    def t_drop_exercise(self, data: dict) -> str:
        session = self._strength()
        index = self._index(session, data.get("exercise"))
        self.r._open(self.day)
        return self.r._drop(session, index, self.day)

    def t_set_weight(self, data: dict) -> str:
        session = self._strength()
        index = self._index(session, data.get("exercise"))
        weight = _positive(data.get("weight_kg"), "weight_kg")
        r = self.r
        r._open(self.day)
        ex = session["exercises"][index]
        far = r._typo(self.day, [{"exercise": ex["name"], "weight_kg": weight}],
                      r.store.logged_sets(self.day))
        ex["weight_kg"] = weight
        r._save(session)
        return f"{ex['name']} today: {weight:g} kg." + far

    def t_log_cardio(self, data: dict) -> str:
        activity = str(data.get("activity") or "").strip()
        if not activity:
            raise ToolRefused("Give the activity, e.g. jogging.")
        if data.get("moving_time") not in (None, ""):
            minutes = _clock_minutes(data["moving_time"])
        else:
            minutes = _positive(data.get("minutes"), "minutes")
        distance = _optional(data, "distance_km")
        hr = None if data.get("avg_hr") is None else _positive_int(data["avg_hr"], "avg_hr")
        r = self.r
        same = next((row for row in reversed(r.store.cardio_on(self.day))
                     if _same_run(row, minutes, distance)), None)
        if same is not None:  # a second picture of the same run (Task 14q)
            r.store.update_cardio(same["id"], minutes,
                                  same["distance_km"] if distance is None else distance,
                                  same["avg_hr"] if hr is None else hr)
            row = next(x for x in r.store.cardio_on(self.day) if x["id"] == same["id"])
            return (f"Same run as the one already saved today, updated (not added): "
                    f"{reports.cardio_text(row)}.")
        now = r._now().astimezone(HK).isoformat(timespec="seconds")
        r.store.add_cardio(self.day, activity, minutes, distance, hr, now)
        reports.mark_done(r.store, self.day)
        row = r.store.cardio_on(self.day)[-1]
        session = r.store.plan_session(self.day)
        note = (" Today is a strength day: its strength session stays open (not done)."
                if session and session["kind"] == "strength" and session["status"] != "done"
                else "")
        return f"Saved cardio: {reports.cardio_text(row)}.{note}"

    def t_fix_cardio(self, data: dict) -> str:
        rows = self.r.store.cardio_on(self.day)
        if not rows:
            raise ToolRefused("No cardio is saved today; use log_cardio.")
        minutes = _optional(data, "minutes")
        distance = _optional(data, "distance_km")
        hr = None if data.get("avg_hr") is None else _positive_int(data["avg_hr"], "avg_hr")
        if minutes is None and distance is None and hr is None:
            raise ToolRefused("Give minutes, distance_km or avg_hr.")
        row = rows[-1]
        self.r.store.update_cardio(
            row["id"], row["minutes"] if minutes is None else minutes,
            row["distance_km"] if distance is None else distance,
            row["avg_hr"] if hr is None else hr)
        row = self.r.store.cardio_on(self.day)[-1]
        return f"Cardio now: {reports.cardio_text(row)}."

    def t_remove_cardio(self, data: dict) -> str:
        """Remove a cardio entry he did not do (Task R11). The day must be named in his words;
        a jog day left with nothing logged is no longer done (skipped if past)."""
        r = self.r
        when = self._date(data, "date")
        day = when.isoformat()
        if day > self.day:
            raise ToolRefused(f"{day} is after today ({self.day}); only saved cardio can be "
                              "removed.")
        said = [(self.day, self.text)] + r.said_lines(self.day)
        if not any(named(text, when, date.fromisoformat(sent)) for sent, text in said):
            raise ToolRefused(f"{_label(when)} is not named in his message or the recent "
                              "messages. Ask him which day.")
        rows = r.store.cardio_on(day)
        if not rows:
            raise ToolRefused(f"No cardio is saved on {_label(when)}: nothing was logged that "
                              "day. Tell him so; if he means he missed that day's planned "
                              "session, call mark_missed.")
        entry = data.get("entry")
        if entry is None:
            if len(rows) > 1:
                listed = "; ".join(f"{i}. {reports.cardio_text(x)}"
                                   for i, x in enumerate(rows, 1))
                raise ToolRefused(f"{_label(when)} has {len(rows)} cardio entries: {listed}. "
                                  "Ask him which one, then give entry.")
            entry = 1
        entry = _positive_int(entry, "entry")
        if entry > len(rows):
            raise ToolRefused(f"{_label(when)} has {len(rows)} cardio "
                              f"entr{'y' if len(rows) == 1 else 'ies'}, not entry {entry}.")
        row = rows[entry - 1]
        r.store.delete_cardio(row["id"])
        done = f"Removed cardio on {_label(when)}: {reports.cardio_text(row)}."
        session = r.store.plan_session(day)
        if (session and session["kind"] == "cardio" and session["status"] == "done"
                and not r.store.cardio_on(day) and not r.store.logged_sets(day)):
            status = "skipped" if day < self.day else "approved"
            r.store.set_plan_status(day, status)
            done += (" That day's jog is now marked not done." if status == "skipped"
                     else " Today's jog is open again.")
        return done

    def t_mark_missed(self, data: dict) -> str:
        """A planned session he did not do, with nothing saved: marked missed (Task R12; the
        07:00 "Jog today" plan line had been taken for a saved run)."""
        r = self.r
        when = self._date(data, "date")
        day = when.isoformat()
        if day > self.day:
            raise ToolRefused(f"{day} is after today ({self.day}); for a later day use "
                              "skip_day.")
        said = [(self.day, self.text)] + r.said_lines(self.day)
        if not any(named(text, when, date.fromisoformat(sent)) for sent, text in said):
            raise ToolRefused(f"{_label(when)} is not named in his message or the recent "
                              "messages. Ask him which day.")
        cardio, sets = r.store.cardio_on(day), r.store.logged_sets(day)
        if cardio or sets:
            saved = "; ".join([reports.cardio_text(x) for x in cardio]
                              + ([f"{len(sets)} sets"] if sets else []))
            raise ToolRefused(f"{_label(when)} has training saved ({saved}); it is not "
                              "missed. To remove saved cardio use remove_cardio.")
        session = r.store.plan_session(day)
        if session is None:
            return f"Nothing was planned or logged on {_label(when)}; nothing changed."
        if session["status"] == "skipped":
            return (f"Nothing was logged on {_label(when)}, and its planned {session['kind']} "
                    "is already marked missed; nothing changed.")
        r.store.set_plan_status(day, "skipped")
        if day == self.day:
            reports.close_workout(r.store, day)
        what = "jog" if session["kind"] == "cardio" else "gym session"
        return f"Nothing was logged on {_label(when)}; its planned {what} is now marked missed."

    def t_wellbeing_note(self, data: dict) -> str:
        """His reason for skipping, kept so the next session checks in on it (Task R12). In
        the local db only (kv), never in logs or the repo."""
        r = self.r
        action = str(data.get("action") or "").strip().lower()
        if action == "clear":
            had = r.wellbeing_note()
            r.store.set(WELLBEING_KEY, "")
            return "Cleared the wellbeing note." if had else "No wellbeing note was kept."
        if action != "save":
            raise ToolRefused("action must be save or clear.")
        note = " ".join(str(data.get("note") or "").split())
        if not note:
            raise ToolRefused("Give note, his reason in a few words.")
        r.store.set(WELLBEING_KEY, f"{self.day}|{note[:200]}")
        return f"Kept the wellbeing note: {note[:200]}. The coach checks in on it next session."

    def t_start_workout(self, data: dict) -> str:
        r = self.r
        sent = r.store.get(WARMUP_KEY + self.day) == "1"
        text = r._start(self.day)
        if sent and warm_up_done(self.text):
            # he says the warm-up is done: the first exercise, never the warm-up again (R12)
            return self.t_show_exercise({"exercise": "next"})
        body = text.removeprefix("Workout started.").strip()  # no repeated "started" line
        if body.startswith("Warm-up first"):
            r.tail.append(("the warm-up", body))
            return "Workout open; the warm-up goes out after your reply."
        return "Workout open. " + body

    def t_finish_workout(self, data: dict) -> str:
        self.r.tail.append(("the summary of today's workout", self.r._end(self.day)))
        return "Workout closed (the day is marked done when sets or cardio are logged)."

    # the rest
    def t_skip_today(self, data: dict) -> str:
        if not self.r.plan(self.day):
            return "There is no session planned today; nothing changed."
        self.r.store.set_plan_status(self.day, "skipped")
        reports.close_workout(self.r.store, self.day)
        return "Skipped today's session."

    # actions /today, /cost and /propose do, and changes to later days (Task R10)
    def _date(self, data: dict, field: str) -> date:
        try:
            return date.fromisoformat(str(data.get(field) or "").strip())
        except ValueError:
            raise ToolRefused(f"{field} must be YYYY-MM-DD, not {data.get(field)!r}.") from None

    def _open_rows(self) -> list[dict]:
        """Planned sessions from today on, up to 3 weeks, not done or skipped."""
        today = date.fromisoformat(self.day)
        return [s for s in self.r.store.plan_sessions(
                    self.day, (today + timedelta(days=21)).isoformat())
                if s["status"] not in ("done", "skipped")]

    def _planned(self) -> str:
        rows = self._open_rows()
        listed = ", ".join(f"{_label(date.fromisoformat(s['date']))} ({s['date']}, "
                           f"{s['kind']})" for s in rows) or "none"
        return f"Open planned sessions from today: {listed}."

    def t_skip_day(self, data: dict) -> str:
        when = self._date(data, "date")
        if when.isoformat() == self.day:
            return self.t_skip_today(data)
        if when.isoformat() < self.day:
            raise ToolRefused(f"{when} is before today; only today or a later day can be "
                              "skipped.")
        session = self.r.store.plan_session(when.isoformat())
        if not session or session["status"] in ("done", "skipped"):
            raise ToolRefused(f"No open session on {_label(when)}. " + self._planned())
        rows = self._open_rows()
        next_one = next((s["date"] for s in rows if s["date"] > self.day), None)
        said = [(self.day, self.text)] + self.r.said_lines(self.day)
        if when.isoformat() != next_one and not any(
                named(text, when, date.fromisoformat(sent)) for sent, text in said):
            raise ToolRefused(f"{_label(when)} is not named in his message or the recent "
                              "messages, and it is not his next planned session "
                              f"({next_one or 'none'}). Ask him which day.")
        self._skipped_here.setdefault(when.isoformat(), session["status"])
        self.r.store.set_plan_status(when.isoformat(), "skipped")
        return f"Skipped the {session['kind']} session on {_label(when)} ({when})."

    def t_move_session(self, data: dict) -> str:
        try:
            return self._move(data)
        except ToolRefused:
            # a day skip_day skipped in this message only to make room is put back: its
            # session is skipped only when the move succeeds (Task R12)
            dst = str(data.get("to_date") or "").strip()
            if dst in self._skipped_here:
                self.r.store.set_plan_status(dst, self._skipped_here.pop(dst))
            raise

    def _move(self, data: dict) -> str:
        r = self.r
        src, dst = self._date(data, "from_date"), self._date(data, "to_date")
        today = date.fromisoformat(self.day)
        if src < today or dst < today:
            raise ToolRefused("Both dates must be today or later.")
        if src == dst:
            raise ToolRefused("from_date and to_date are the same day.")
        said = [(self.day, self.text)] + r.said_lines(self.day)
        if not any(named(text, dst, date.fromisoformat(sent)) for sent, text in said):
            raise ToolRefused(f"{_label(dst)} ({dst}) is not named in his message or the "
                              "recent messages; ask him which day to move it to.")
        session = r.store.plan_session(src.isoformat())
        if not session or session["status"] in ("done", "skipped"):
            raise ToolRefused(f"No open session on {_label(src)}. " + self._planned())
        if r.store.logged_sets(src.isoformat()) or r.store.cardio_on(src.isoformat()):
            raise ToolRefused(f"He already logged training on {_label(src)}; it stays there.")
        there = r.store.plan_session(dst.isoformat())
        if r.store.logged_sets(dst.isoformat()) or r.store.cardio_on(dst.isoformat()):
            raise ToolRefused(f"He already logged training on {_label(dst)}; pick another day.")
        replaced = ""
        if there is not None and there["status"] == "skipped":
            replaced = f" (its {there['kind']} stays skipped)"  # a skipped day is free
        elif there is not None and data.get("replace") is True and there["status"] != "done":
            replaced = f" (its own {there['kind']} is skipped, as he said)"
        elif there is not None:
            raise ToolRefused(f"{_label(dst)} already has a {there['kind']} session "
                              f"({there['status']}). Ask him whether to skip it; once he says "
                              "so, call move_session again with replace true.")
        gym = gym_for(dst)
        if gym != session["gym"] and session["exercises"]:
            have = r._equipment(gym)
            missing = [e["name"] for e in session["exercises"]
                       if str(e.get("equipment", "")).strip().lower() not in have]
            if missing:
                raise ToolRefused(f"{_label(dst)} is a {gym} gym day, which lacks the "
                                  f"equipment for: {', '.join(missing)}. Ask him for a "
                                  f"{session['gym']} gym day instead.")
        r.store.delete_plan_session(src.isoformat())
        r.store.add_plan_session(dst.isoformat(), gym, session["kind"], session["status"],
                                 session["exercises"])
        if src == today:
            reports.close_workout(r.store, self.day)
        self._skipped_here.pop(dst.isoformat(), None)
        return (f"Moved the {session['kind']} session from {_label(src)} to {_label(dst)} "
                f"({gym} gym){replaced}.")

    def t_show_today(self, data: dict) -> str:
        text = self.r._today_text()
        self.r.tail.append(("today's plan (as /today)", text))
        return text

    def t_month_cost(self, data: dict) -> str:
        text = self.r.cost_text()
        self.r.tail.append(("this month's cost (as /cost)", text))
        return text

    def t_propose_week(self, data: dict) -> str:
        r = self.r
        now = r._now().astimezone(HK)
        asked = r.store.get(PROPOSE_ASKED) or ""
        try:
            fresh = (not self._asked_here and asked
                     and now - datetime.fromisoformat(asked) <= PROPOSE_WINDOW)
        except ValueError:
            fresh = False
        if not fresh:
            r.store.set(PROPOSE_ASKED, now.isoformat(timespec="seconds"))
            self._asked_here = True
            return ("Not run yet: a new week's plan costs about US$0.07. Ask him whether to "
                    "plan it now; call propose_week again only after he says yes.")
        r.store.set(PROPOSE_ASKED, "")
        text = r.propose_now()
        r.tail.append(("the proposed week with every session", text))
        return "The week's plan is written."

    def t_log_meal(self, data: dict) -> str:
        r = self.r
        description = str(data.get("description") or "").strip()
        use_photo = data.get("use_photo") is True
        if use_photo and self.jpeg is None:
            raise ToolRefused("No photo came with this message; set use_photo false.")
        if use_photo and r._workout_since(self.day) is not None:
            raise ToolRefused("A photo sent during the workout is never a meal; nothing logged. "
                              "Answer it as a question about the workout.")
        if not description and not use_photo:
            raise ToolRefused("Give a description of the meal.")
        now = r._now().astimezone(HK)
        meal = meals.log_meal(r.store, r.claude, r.fast, now, description or None,
                              self.jpeg if use_photo else None)
        if meal.get("meal") is False:
            return f"The photo shows {meal['what']}, not food; nothing logged."
        return meals.reply(r.store, self.day, meal, r._profile())

    def t_correct_meal(self, data: dict) -> str:
        r = self.r
        kcal, protein = _optional(data, "kcal"), _optional(data, "protein_g")
        if kcal is None and protein is None:
            raise ToolRefused("Give kcal or protein_g (or both).")
        today = r.store.meals_on(self.day)
        if not today:
            raise ToolRefused("No meal is logged today, so there is nothing to correct.")
        r.store.update_last_meal(self.day, round(kcal) if kcal is not None
                                 else today[-1]["kcal"],
                                 None if protein is None else round(protein))
        return "Corrected the last meal. " + meals.total_line(r.store, self.day, r._profile())

    def t_log_body(self, data: dict) -> str:
        r = self.r
        weight = _positive(data.get("weight_kg"), "weight_kg")
        waist = _optional(data, "waist_cm")
        last = targets.current_targets(r.store, r._profile()).weight_kg
        if abs(weight - last) > BODY_JUMP_KG and data.get("confirmed") is not True:
            return (f"Not saved: {weight:g} kg is {abs(weight - last):.1f} kg "
                    f"{'above' if weight > last else 'below'} his last weight ({last:g} kg). "
                    "ask him if it is right; once he confirms, call log_body with confirmed "
                    "true.")
        return r._save_body(self.day, weight, waist)

    def t_note_plan_change(self, data: dict) -> str:
        change = str(data.get("change") or "").strip()
        if not change:
            raise ToolRefused("Give the change he wants.")
        return self.r._note_change(change)

    def t_revise_proposed_week(self, data: dict) -> str:
        r = self.r
        change = str(data.get("change") or "").strip()
        if not r._week_finished():
            if change:
                r._note_change(change)
            raise ToolRefused("Not revised: this week's sessions are not over yet (he asked to "
                              "plan only after the week). The change is kept as a note; the "
                              "bot asks about it once this week's last session is done.")
        r.tail.append(("the proposed week with every session", r._revise(change)))
        return "The proposed week is written."

    def t_past_sets(self, data: dict) -> str:
        past = self.r.store.recent_sets(self.day)
        wanted = key(data.get("exercise"))
        days = next((v for k, v in past.items() if key(k) == wanted), None)
        if not days:
            have = ", ".join(v[0]["exercise"] for v in past.values()) or "none"
            return (f"Nothing of \"{data.get('exercise')}\" is logged before today. Exercises "
                    f"logged before: {have}.")
        return (f"{days[0]['exercise']}, its last {len(days)} day{'s' if len(days) != 1 else ''}"
                " before today, newest first (every set in the record):\n"
                + "\n".join(f"- {reports.numbered_text(e)}" for e in days))

    # a request no tool covers (telegram-bot skill, rule 21)
    def t_build_feature(self, data: dict) -> str:
        if not str(data.get("build") or "").strip():
            raise ToolRefused("Give build, one short line naming the feature.")
        if not self._build_checked:
            # the record first, once per message (Task R12: a missed jog with nothing saved
            # became a build request)
            self._build_checked = True
            return ("Not run yet. Check the record first. " + self.r.cardio_record(self.day)
                    + " " + self._planned() + " If a tool already does what he asks (e.g. "
                    "mark_missed for a planned day he did not train with nothing saved, "
                    "remove_cardio for saved cardio he did not do, fix_past_set for an "
                    "earlier day's sets), use it instead. Call build_feature again only if "
                    "none can.")
        return self._unhandled({"kind": "build", "build": data.get("build"),
                                "reading": data.get("reading") or ""})

    def t_refuse_request(self, data: dict) -> str:
        return self._unhandled({"kind": "refuse", "reason": data.get("reason") or ""})

    def _unhandled(self, answer: dict) -> str:
        r = self.r
        rows = r.store.chat_lines(self.day, 5)
        recent = [f"{x['timestamp'][11:16]} {'Brian' if x['direction'] == 'in' else 'Bot'}: "
                  f"{x['text']}" for x in rows]
        notice = auto_build.handle_unhandled(
            PROJECT, r.chat_id, r.owner_chat_id(), self.text, answer, recent,
            now=r._now().astimezone(HK).replace(tzinfo=None), root=r.requests_root)
        if notice is None:
            return ("Not a build request from this chat; nothing saved. Ask him your one "
                    "clarifying question instead.")
        self.final = coach_voice(notice, answer)
        return f"Sent to him as your reply: {self.final}"

    def t_fix_past_set(self, data: dict) -> str:
        """Correct a set of an earlier day (Task 14n); states the old and new values."""
        r = self.r
        day = str(data.get("date") or "").strip()
        try:
            when = date.fromisoformat(day)
        except ValueError:
            raise ToolRefused(f"date must be YYYY-MM-DD, not {data.get('date')!r}.") from None
        if day >= self.day:
            raise ToolRefused(f"{day} is not before today ({self.day}); today's sets go "
                              "through fix_set, log_sets or remove_set.")
        rows = r.store.logged_sets(day)
        mine = [x for x in rows if key(x["exercise"]) == key(data.get("exercise"))]
        label = f"{when.day} {when:%b}"
        if not mine:
            have = ", ".join(dict.fromkeys(x["exercise"] for x in rows)) or "nothing"
            raise ToolRefused(f"No sets of \"{data.get('exercise')}\" on {label}. Logged that "
                              f"day: {have}.")
        name = mine[0]["exercise"]
        action = str(data.get("action") or "change").strip().lower()
        set_no = data.get("set_no")
        if set_no is not None:
            set_no = _positive_int(set_no, "set_no")
        weight = _optional(data, "weight_kg")
        reps = None if data.get("reps") is None else _positive_int(data["reps"], "reps")
        row = next((x for x in mine if x["set_no"] == set_no), None)
        if action in ("change", "remove") and row is None:
            raise ToolRefused(f"{name} on {label} has sets 1 to {len(mine)}, not set "
                              f"{data.get('set_no')!r}.")
        if action == "change":
            if weight is None and reps is None:
                raise ToolRefused("Give weight_kg and/or reps for the set.")
            new = {"weight_kg": row["weight_kg"] if weight is None else weight,
                   "reps": row["reps"] if reps is None else reps}
            if (new["weight_kg"], new["reps"]) == (row["weight_kg"], row["reps"]):
                return (f"No change: {name} on {label}, set {set_no} is already "
                        f"{reports.sets_text([row])}.")
            r.store.update_logged_set(row["id"], new["weight_kg"], new["reps"])
            done = (f"{name} on {label}: set {set_no} was {reports.sets_text([row])}, now "
                    f"{reports.sets_text([new])}")
        elif action == "add":
            if reps is None:
                raise ToolRefused("Give reps (and weight_kg) for the set to add.")
            at = len(mine) + 1 if set_no is None or set_no > len(mine) else set_no
            new = {"exercise": name, "weight_kg": weight, "reps": reps, "effort": None,
                   "saved_at": None}
            place = rows.index(mine[-1]) + 1 if at > len(mine) else rows.index(mine[at - 1])
            reports._rewrite(r.store, day, rows[:place] + [new] + rows[place:])
            done = f"{name} on {label}: added set {at}: {reports.sets_text([new])}"
        elif action == "remove":
            reports.remove(r.store, day, row["id"])
            done = (f"{name} on {label}: removed set {set_no} (was "
                    f"{reports.sets_text([row])})")
        else:
            raise ToolRefused("action must be change, add or remove.")
        after = [x for x in r.store.logged_sets(day) if key(x["exercise"]) == key(name)]
        return (f"{done}. The record now: "
                f"{reports.numbered_text({'date': day, 'sets': after})}.")
