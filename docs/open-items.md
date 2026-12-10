# Open items

As of 2026-11-26. Tick off, or move to `decisions.md` when settled. A bug that will be fixed goes
here; a limit or trap we live with goes in `known-issues.md`. Each item in one place only.

## Blockers

## Waiting on the user
- Check the dumbbell weights at both gyms (the coach assumes 2 kg steps until then).
- Three items in `data\equipment.md` are marked "unsure".
- Back up `photos/` somewhere else if wanted: it is the only copy of the machine photos
  (Brian was told on 2026-11-17 and may delete the identical Downloads copy).

## Pending work
- Nothing restarts a dead bot (telegram-bot skill, rule 17): only the logon trigger starts
  `gym-coach-bot`; no repeat trigger or watcher checks it every 15 minutes. Found in Task R2
  (2026-11-28); `tools\restart-gym-coach.ps1` exists for a watcher to call. Task R3 wrote the watcher
  (`tools\watch-gym-coach.ps1`); the scheduled task still has to be registered (inbox).
- Weekly review (milestone 3) must read the `cardio` table (jogs: minutes, distance, pace,
  heart rate) as well as sets and body numbers; today only the daily summary and the coach read
  it (said to Brian on 2026-11-23: "the weekly review isn't built yet").
- Brian's Strava ask of 2026-11-23 (Telegram "start"/"done" as the triggers, Strava numbers
  merged with typed ones by the model, no automatic pick-up) was not built; he moved to sharing
  Strava's summary picture (Task 14q). Confirm with him only if he raises it again.
- Coach chat (Task 15): a workout question that calls no tool does not open the workout, so
  the next model call sees only today's last chat lines, not the whole workout.
- Coach chat (Task 15): two identical sets after a bot reply that was not delivered are told
  apart only by the model (the prompt marks the undelivered line); no code check yet.

- For the framework's `tg-bot` package (Task R8 moved this bot onto 0.1.0, the second bot after
  reading-companion), what was hard or missing (R17b reads these):
  - `Bot` handles one plain-text reply per message. This bot sends several per message (the
    reply, then the next exercise with its pictures), reply keyboards (the "Finish session"
    button) and messages from its scheduler thread (07:00 session, reminders), and it records
    every line in its `chat` table. So it keeps its own poll loop and does not use `Bot`.
  - No reply outbox the app can own: the `chat` table is this bot's outbox (an undelivered text
    goes out later marked "(late)" or "(late, from Mon 16 Nov)", also after a restart). A
    `Bot` hook to send and record through the app, or a `late_prefix(record)` callback, would
    let it move.
  - No photo upload (`sendPhoto`, `sendMediaGroup`, multipart): the bot keeps a small httpx
    client for pictures (`telegram.py` `_upload`), with its own retry only while not connected.
  - One `KeptConnection` serves every call under one lock, so a send from another thread waits
    up to 50 s behind the long poll. The bot makes two `Telegram` objects, one for the poll and
    one for sends; a second connection inside the package would remove that.
  - `download_file` is one try; the bot wraps it in the 4-try loop (getFile and the download
    only read, so a repeat is safe).
  - `parse_update` names fewer kinds than the bot answers (audio, video, video note,
    animation, contact, poll) and `Incoming` has no pairing; the bot keeps its own parsing and
    first-sender pairing.
  - `setup_logging` writes one file that never rotates; the bot keeps its rotating `bot.log`
    and adds `RedactFilter` and the `NOISY` levels to it. A `max_bytes` option would cover it.
  - The offset lives in `gym.db` (`telegram_offset`); `OffsetStore` is a JSON file, so it is
    not used.
  - Sends now retry after any network error, also when Telegram may already have the message
    (a possible duplicate), where the old client retried only before the request left this PC.

## Later
- `scripts/replay_day.py` cannot judge answers to photos: photos are not kept, so a photo
  message is replayed as its stored text.

## Shares from research-inbox

- Share 24 (2026-12-01, the owner): "30-Day At-Home Knee Exercises for Skiing (No Gym)": Nordic curls 3x5, Copenhagen planks 20 s a side, slow stair step-downs 10 a side, drop-and-stick landings 3x6; 3 days a week for 30 days, aimed at knee stability and ACL risk before skiing. Idea: offer it as an optional pre-ski block in the plan generator.
