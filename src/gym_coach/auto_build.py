"""Auto-build requests for a two-way Telegram bot (telegram-bot skill, rule 21).

Copy this file into the bot's package unchanged, then wire three calls:

1. Extend the bot's understanding call (rule 2) with UNDERSTAND_ADDENDUM, so its JSON answer may be
   {"kind": "build", "build": "<one line: what to build>", "reading": "<what he wants>"}
   or {"kind": "refuse", "reason": "<why not>"} besides the app's own kinds.
2. Where the bot would otherwise give up (today's "could not tell" or clarifying question), call
   handle_unhandled(...) with that answer and send the text it returns as the one reply.
3. In the poll loop, after handling updates, call deliver_outbox(project, send), where send(text)
   sends one message to the owner chat and returns True once Telegram accepted it.

The orchestrator side (orchestrator/bot-requests.ps1) turns each request file into a task in the
project's docs/plans/requests.md, and after the worker ends it writes the result to the outbox.
Files only: the bot never runs git and never writes the project's docs. Standard library only.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import uuid
from pathlib import Path

DAILY_CAP = 3  # auto-build tasks a day per bot; more wait for the orchestrator (Brian's request, 2026-12-04)

UNDERSTAND_ADDENDUM = """
If the owner asks for something this bot cannot do yet (a new kind of record, a change to several
past days, a new report), do not guess and do not save anything. Answer
{"kind": "build", "build": "<one short line naming the feature, no health or personal details>", "reading": "<what he wants, in one line>"}.
If building it would message other people, spend money, delete data, publish anything, share his
private data or handle passwords or keys, answer {"kind": "refuse", "reason": "<one short line>"}.
A typo, a greeting, chit-chat or a message you only half understand is not a build request: ask
your one clarifying question as usual.
""".strip()


def root_dir() -> Path:
    """%USERPROFILE%\\.orchestrator\\bot-requests (tests pass their own root)."""
    return Path(os.environ.get("USERPROFILE", str(Path.home()))) / ".orchestrator" / "bot-requests"


def _today_count(proj_dir: Path, today: str) -> int:
    # Request files are named <yyyyMMdd>-<HHmmss>-<id>.json; the orchestrator moves them from new\ to
    # done\ with the same name, so both folders together count today's requests.
    return sum(1 for sub in ("new", "done") for _ in (proj_dir / sub).glob(f"{today}-*.json"))


def handle_unhandled(
    project: str,
    chat_id: int | str,
    owner_chat_id: int | str,
    message: str,
    answer: dict,
    recent: list[str] | None = None,
    now: _dt.datetime | None = None,
    root: Path | None = None,
) -> str | None:
    """Decide what to do with a message no existing action handled; return the reply text.

    answer is the understanding call's JSON. kind "build" writes a request file and returns the
    notice; "refuse" returns the refusal and writes nothing; any other kind returns None, so the
    bot sends its usual clarifying question. A chat other than the owner's never gets a build.
    """
    kind = answer.get("kind")
    if str(chat_id) != str(owner_chat_id):
        return None
    if kind == "refuse":
        reason = (answer.get("reason") or "it is outside what this bot may do").strip().rstrip(".")
        return f"I won't build that because {reason}. I saved nothing."
    if kind != "build" or not (answer.get("build") or "").strip():
        return None

    now = now or _dt.datetime.now()
    proj_dir = (root or root_dir()) / project
    new_dir = proj_dir / "new"
    new_dir.mkdir(parents=True, exist_ok=True)
    held = _today_count(proj_dir, now.strftime("%Y%m%d")) >= DAILY_CAP
    build = answer["build"].strip().rstrip(".")
    req_id = uuid.uuid4().hex[:8]
    record = {
        "id": req_id,
        "project": project,
        "created": now.isoformat(timespec="seconds"),
        "message": message,
        "reading": (answer.get("reading") or "").strip(),
        "build": build,
        "recent": list(recent or [])[-5:],
        "held": held,
    }
    name = f"{now:%Y%m%d-%H%M%S}-{req_id}.json"
    tmp = new_dir / (name + ".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(new_dir / name)  # whole file or nothing: the orchestrator never reads half a request
    if held:
        return (
            f"I can't do that yet. I'd build: {build}. "
            f"I've already started {DAILY_CAP} builds today, so this one waits until the orchestrator approves it. I saved nothing."
        )
    return (
        f"I can't do that yet. I'll build: {build}. "
        "It may take a while; I'll message you when it's ready. I saved nothing for now."
    )


def deliver_outbox(project: str, send, root: Path | None = None) -> int:
    """Send the orchestrator's result messages; return how many went out.

    Each message goes out once. A file is claimed by renaming it to <name>.sending before the send,
    and its name is appended to sent.log as soon as send() returned True; only then is the file
    removed. If the removal fails, the log stops a resend. A .sending file left by a crash is
    resent only when its name is not in the log (the send never completed). A failed send puts the
    file back for the next poll.
    """
    out_dir = (root or root_dir()) / project / "outbox"
    log = out_dir / "sent.log"
    try:
        done = set(log.read_text(encoding="utf-8").split())
    except OSError:
        done = set()
    sent = 0
    for f in sorted(out_dir.glob("*.sending")) + sorted(out_dir.glob("*.json")):
        claimed = f if f.suffix == ".sending" else f.with_suffix(".sending")
        name = claimed.stem
        if name not in done:
            try:
                if claimed != f:
                    f.replace(claimed)
                text = json.loads(claimed.read_text(encoding="utf-8"))["text"]
            except (OSError, ValueError, KeyError):
                if claimed != f and claimed.exists() and not f.exists():
                    claimed.replace(f)  # being written, or broken: leave it for the orchestrator to see
                continue
            if not send(text):
                if claimed != f:
                    claimed.replace(f)
                break  # Telegram unreachable: keep the order, try again next poll
            with log.open("a", encoding="utf-8") as fh:
                fh.write(name + "\n")
            done.add(name)
            sent += 1
        try:
            claimed.unlink()
        except OSError:
            pass  # already logged as sent: the next poll tries the removal again, never the send
    return sent
