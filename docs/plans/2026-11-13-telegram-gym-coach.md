# Plan: Telegram gym coach (milestones 1–3)

Approved by Brian on 2026-11-13 ("if no more question then go"). Built by the orchestrator's
workers. Phases run in order (`phaseOrder`).

## Goal
A Telegram chat bot, run by a small Python program on Brian's PC, that sends him the day's gym
session, logs what he reports back, estimates his meals from photos, and writes a weekly review
and next week's plan. His goal is to build muscle and lose fat.

## Approach
- One Python package, `gym_coach`, in a conda env. One long-running process: it long-polls
  Telegram, runs a small in-process scheduler, and calls Claude through the `anthropic` SDK.
- Records in SQLite (`data\gym.db`). Profile and equipment in `data\profile.md` and
  `data\equipment.md` (both exist on slot 1; both are git-ignored). Tests and examples use the
  made-up files in `examples\`.
- Every Claude call goes through one wrapper that records cost and enforces the monthly ceiling.
- Code never trusts the model for equipment: a validator rejects any exercise whose equipment
  is not in that day's gym list.

## Constraints (copied from `docs/decisions.md`)
- "a Telegram chat bot, run by a small program on this PC. The bot messages him the day's
  session for that day's gym. He replies in plain words with what he did and sends meal photos
  into the same chat; the bot replies with a calorie and protein estimate. The program saves
  every session and meal to a record file on this PC, which git ignores. While the PC is off
  the bot is silent and answers waiting messages when the PC starts."
- "public GitHub repo"; "all personal data is git-ignored (logs, measurements, health notes,
  photos, `.env`)". `docs/` is public: no age, weight, address or building name there.
- "the scheduled runs on this PC use the API key ... with a hard ceiling of US$5 a month. The
  runs stop calling the AI once the month's cost reaches it."
- "Haiku 5.5 (`claude-haiku-5-5`) reads meal photos and his session reports. Opus 5.5
  (`claude-opus-5-5`) writes the first plan, the weekly review and next week's plan." Prices
  per million tokens in/out: Haiku 5.5 US$0.10/US$0.50, Opus 5.5 US$4/US$20.
- "three strength sessions a week, in the late afternoon, for now. He also does cardio at a
  heart rate of about 130." Claude's unconfirmed reading: cardio falls on days between the
  strength sessions; the schedule proposal must state this so he can correct it.
- Home gym Monday–Friday, parents' gym Saturday–Sunday. Saturday is free in the morning only.
- "The coach assumes 2 kg steps at both gyms" for dumbbells until he checks the racks.
- "The bot answers only Brian's own Telegram account and ignores everyone else."
- "Session message at 07:00 Hong Kong time on training days; weekly review on Sunday at 20:00;
  body weight and waist prompt on Monday at 07:00. All three times are settings. If the PC was
  off at that time, the bot sends the message when it starts, on the same day only."
- "After each report the bot repeats what it logged ... He corrects it by replying."
- "Progression is rule-based and cautious: add weight only after he hits the top of the rep
  range on every set. Fat loss target at most 0.5-1% of body weight a week. The bot states that
  it gives general fitness guidance, not medical advice."
- "The program does not keep meal photos on disk. It stores only the estimate."
- "Python 3.12 in a conda env named `gym-coach`. Dependencies: the `anthropic` SDK only. The
  program calls Telegram's HTTP interface directly with `httpx` ... Tests use pytest with a fake
  Telegram and a fake Claude."
- Windows rules from the working agreement: absolute paths, headless start with
  `conhost.exe --headless`, no `-ExecutionPolicy Bypass`.

## Acceptance criteria
The "Done when" lists in `docs/milestones.md`, milestones 1 to 3.

## Shared resources
- `data\gym.db`, `data\*.md`, `.env` and the conda env exist only in the project folder
  (slot 1). Tests must use a temporary database and `examples\`, never `data\`.
- Only one process may poll a Telegram bot token at a time: only slot 1 runs the real bot.
- `src\gym_coach\router.py` and `src\gym_coach\app.py` are touched by several tasks; those
  tasks are chained with `needs:` so they never run at once.

---

## Phase 1 – Daily session and report (sonnet) (archived)
All 24 tasks ticked; moved to `docs/plans/archive/2026-11-13-telegram-gym-coach.md` on 2026-12-04.

## Phase 2 – Meal photos and body numbers (sonnet)

Brian, 2026-11-16: "Yes, build now". Tasks 12 to 15 (code and tests only) are built now, beside
milestone 1's live check (Task 11); they count as serving the current milestone. Task 16 and Phase 3
still wait for Task 11.

- [x] **Task 12: daily calorie and protein targets** (beside earlier phases) (ticked 2026-11-16, slot 1: targets.py; 115 tests and ruff pass)
  - Files: create `src\gym_coach\targets.py`, `tests\test_targets.py`.
  - Done when: tests pass for the formula on the made-up profile, including: the weekly loss
    implied by the deficit never exceeds 1% of body weight; protein is 1.8 g per kg of body
    weight; targets recompute when a new body weight is stored.
  - Notes: resting energy by the Mifflin-St Jeor formula, activity factor 1.4, deficit 400 kcal
    a day, capped by the 1% rule. Pure code, no model call. Reads weight from the latest `body`
    row, falling back to the profile.

- [x] **Task 13: meal photo estimates** needs: Task 12 (beside earlier phases) (ticked 2026-11-16, slot 1: meals.py, photo and text meals, meal_correction intent; 123 tests and ruff pass)
  - Files: create `src\gym_coach\meals.py`, `tests\test_meals.py`; modify
    `src\gym_coach\router.py`.
  - Done when: tests pass with the fakes: a photo message leads to one fast-model call with
    the image, one `meals` row, and a reply like "About 650 kcal, 35 g protein (chicken rice).
    Today: 1,420 of 2,000 kcal, 78 of 130 g protein."; a caption ("half portion") is passed to
    the model; "that was 400 kcal" corrects the last meal; no image bytes are written to disk.
  - Notes: use the Telegram photo size chosen in Task 3. A text-only meal ("had two eggs and
    toast") is logged the same way; add the `meal` intent to the router. The reply says
    estimates from photos are rough.

- [x] **Task 14: weekly body numbers** needs: Task 13 (beside earlier phases) (ticked 2026-11-16, slot 1: Monday 07:00 prompt, body intent with 5 kg check; 131 tests and ruff pass)
  - Files: modify `src\gym_coach\router.py`, `src\gym_coach\scheduler.py`; create
    `tests\test_body.py`.
  - Done when: tests pass: Monday 07:00 sends one prompt for weight and waist; "81.6 kg, waist
    91" stores one `body` row; a weight more than 5 kg from the last one is questioned before it
    is stored.

- [x] **Task 15: ceiling check end to end** needs: Task 13 `[parallel-ok]` (beside earlier phases) (ticked 2026-11-16, slot 2: 124 tests and ruff pass)
  - Files: create `tests\test_ceiling_e2e.py`.
  - Done when: the test seeds `api_calls` to US$5.00 for the month, sends a photo and a report
    through the router with the fakes, and asserts that no model call happens and both replies
    state the limit; `/cost` still works.

- [x] **Task 14b: the weekly check-in asks for weight only** `[parallel-ok]` (Brian restarted the bot; log: "bot started" 2026-11-17 00:41, after the code commits of 00:26 and 00:35, no error after except Telegram connection retries; checked by the orchestrator)
  - Files: modify `src\gym_coach\scheduler.py` (the Monday prompt), `src\gym_coach\router.py`
    (the "did not catch your weight" reply and the router prompt's wording), `tests\test_body.py`.
  - Done when: tests pass: the Monday 07:00 prompt and the "did not catch" reply name body weight
    only and give the example "81.6 kg"; "81.6 kg" stores one `body` row; "81.6 kg and 91 cm
    round the middle" still stores both numbers (the column and the stored rows stay). Then
    restart the bot through its scheduled task, as in Task 9k, and read `data\bot.log`: "bot
    started" and no error after it.
  - Notes: Brian, 2026-11-17: "gym: drop it" (the waist question). No change to the database
    schema and no stored row is removed.

- [x] **Task 14c: exercise messages without the form tip** `[parallel-ok]` (Brian restarted the bot; log: "bot started" 2026-11-17 00:41, after the code commits of 00:26 and 00:35, no error after except Telegram connection retries; checked by the orchestrator)
  - Files: the module that builds each exercise message caption (find the form cue that is cut at
    about 150 characters) and its tests.
  - Done when: tests pass: an exercise message caption holds the task line (name, sets, reps,
    weight) and no form tip; one setting (default off) turns the tip back on, with a test for
    each state. The stored tips stay in the data. The bot restart follows Task 14b's (same
    scheduled task); if the restart is refused, mark the task waiting on Brian's restart.
  - Notes: Brian, 2026-11-17: "gym: tip can be for later, drop it for now, and reconsider when I
    request".

- [x] **Task 14d: the form tip is back, as one short line** `[parallel-ok]` (done 2026-11-17: Brian re-registered and restarted the task (Brian: "bot started"); orchestrator read data/bot.log: "starting (pid 14848)" 15:21:48.477, "bot started" 15:21:48.777, "claude client ready" 15:21:50; task priority 4) (was waiting: Brian's restart, 2026-11-17: code and tests done, 151 tests and ruff pass; restart through the scheduled task refused by the auto-mode check; orchestrator or Brian restarts `gym-coach-bot` and checks data/bot.log shows "bot started" after the commit)
  - Why: Brian, 2026-11-17: "gym tip: if it's just one line it's okay" (after seeing that the tip is one line of text under the exercise line).
  - Files: the caption builder (`src/gym_coach/albums.py`), the tip source (`src/gym_coach/illustrations.py`, `CUE_CHARS`), the setting from Task 14c, their tests.
  - Done when: tests pass: with the default settings an exercise caption is the task line plus one tip line; the tip is the first instruction sentence, cut at a word end to at most 60 characters with "..." when longer (60 is the orchestrator's call for one line on a phone; Brian may change it), and holds no line break; the Task 14c setting still turns the tip off. Then restart the bot through its scheduled task and check `data/bot.log` shows "bot started" after the commit and no error; if the restart is refused, mark the task waiting on Brian's restart.

- [x] **Task 14e: the bot hangs at start and writes no log line (bug; the bot is down)** (opus) `[parallel-ok]` (done 2026-11-17: Brian re-registered and restarted the task (Brian: "bot started"); orchestrator read data/bot.log: "starting (pid 14848)" 15:21:48.477, "bot started" 15:21:48.777, "claude client ready" 15:21:50; task priority 4) (was waiting: Brian's restart, 2026-11-17: cause found and fixed, 157 tests and ruff pass. Cause: the logon task runs at Task Scheduler priority 7 (below-normal CPU, low disk) and `build()` imported the anthropic SDK (2,824 modules) before "bot started"; on the busy PC pid 28844 was still in that import after 48 min, while a normal-priority start on a copy of the data logged "starting" at +0.2 s and "bot started" at +0.7 s. Fix: `boot.py` writes "starting" before the heavy imports, the Claude client loads lazily in a background thread, the install script sets `-Priority 4`. No network call is made during start. Restart refused by the auto-mode check: Brian runs `Stop-ScheduledTask gym-coach-bot`, then `scripts\install-logon-task.ps1`, then `Start-ScheduledTask gym-coach-bot`; orchestrator checks data/bot.log shows "starting" then "bot started" within 2 minutes, twice in a row)
  - Symptom (orchestrator, 2026-11-17): Brian stopped and started the scheduled task `gym-coach-bot`; the new copy (`pythonw.exe -m gym_coach`, pid 28844, started 13:50:42) was alive 17 minutes later with 375 ms of CPU time, 25 MB, 2 threads, and `data/bot.log` has no line after 13:41:51 (the old copy's last warning) and no "bot started". The old copy is gone; `Test-NetConnection api.telegram.org -Port 443` succeeds; the task state is Running. The start of 00:39 on 17 Nov took 98 s to its "bot started" line. `main()` in `src/gym_coach/app.py`: lock, `setup_logging`, `build`, then the log line, so it hangs in imports, the lock, logging setup or `build` (which may fetch the illustrations catalogue or call the network without a timeout). The PC is busy (many workers, queue jobs; the repo is under OneDrive).
  - What: find where it hangs (for example `py-spy dump` on the live pid, or `python -X importtime -v -m gym_coach` with a separate data folder and a fake token so the real lock, database and chat are not touched), fix the cause, and make the start log its first line before anything that can block ("starting", then "bot started"), with a timeout on every network call made during start. A failing test first where the cause can be tested.
  - Done when: after a restart of the scheduled task, `data/bot.log` shows "bot started" within 2 minutes of the process start, twice in a row, and no error after; tests and ruff pass. If the worker's restart is refused, mark the task waiting on Brian's stop and start (`Stop-ScheduledTask gym-coach-bot`, then `Start-ScheduledTask gym-coach-bot`), and say so in the ENDED message. It must be up before 07:00 on 18 Nov (next session message).

- [x] **Task 14f: replies and pictures get lost when a Telegram call fails (bug, live)** (opus) `[parallel-ok]` (done: bot restarted since, see Task R4) (was waiting: Brian's restart, 2026-11-17: code done, 172 tests and ruff pass; restart refused by the auto-mode check, orchestrator asked Brian and does the 2-hour bot.log check. (1) every send (text, album, single picture, file download) tries 4 times, pauses 1, 3, 8 s, only on ConnectError/ConnectTimeout/PoolTimeout (the request never left the PC), so an answered send is never repeated; the poll keeps its own 5 s pause. (2) `handle`: the reply, the exercise message and each picture part are guarded separately; a failed album falls back to its text, a failed reply still lets the exercise go out, a failed photo download answers "send it again". The "failing album still sends the text" test passed before the change (send_parts already fell back); the other three failed first. (3) Cause, 200 getMe calls per variant from this PC: a new connection per call failed 28 and 26 of 200 (IPv4-bound and default) in the TLS handshake, `SSL: UNEXPECTED_EOF_WHILE_READING`, median 0.84 to 0.85 s; a kept connection failed 0 of 200 (both), median 0.28 s. IPv4 = default: curl -6 cannot connect, no IPv6 route. DNS is a VPN's (103.86.96.100), so the cut is likely on that path (inferred). Kept: one kept connection, 30 s idle expiry (`new_http_client`); errors now log the cause text with the token removed. (4) log lines `received text (N chars)` / `received photo (caption N chars)` and `replied: M messages, P pictures, S s after receipt`. (5) the catalogue files lat pulldowns and low rows under cable: `kinds_of` adds cable for pulldown/low-row towers, ties prefer the closer name and two-handed variants; 'Lat pulldown' -> Wide-Grip Lat Pulldown, 'Seated low row' -> Seated Cable Rows, written into the stored sessions 19-29 Nov (illustration key only, no model call). (6) on the board. ConnectError lines today before the fix: 133 in 17.5 h, about 8 an hour; count after the restart to be written beside it by the orchestrator) <!-- task id=14f model=opus parallel=1 -->
  - Brian, 2026-11-17 17:10: "Please check gym project, app not behaving nirmally". Facts from
    `data/bot.log` (orchestrator, 17:12): the bot runs (started 15:21:48) and its Claude calls
    answer 200, but calls to Telegram fail now and then with `ConnectError`: 221 such lines in
    the log, 33 since 15:00 today. A failed poll is tried again, a failed send is not:
    17:09:26 `handling a message failed ... sendMessage failed: ConnectError` (`app.py` line 58:
    the reply was built and then dropped, he got nothing); 17:10:57 `sending pictures failed;
    sending the text ... send album failed: ConnectError` (pictures dropped). From the same PC,
    six plain `curl https://api.telegram.org/` calls at 17:14 all connected in under 0.05 s, so
    the line is not down; the failures are short and come and go. The log holds no line for a
    message received or sent, so nobody can tell from it what he asked and what he got.
    Replies are also slow: one message makes two to five Claude calls, up to 37 s apart.
  - Files: `src/gym_coach/telegram.py`, `src/gym_coach/app.py`, their tests, the planner where
    it logs `has no illustration`.
  - Do: (1) every send (`sendMessage`, album, single picture, file download) tries again on a
    connection error: 4 tries, pauses 1, 3, 8 s, then raises; a send is never repeated once
    Telegram answered. (2) In `handle`, a failure of one part (pictures, the exercise message)
    never stops the text reply from going out. (3) Find why connecting fails so often and say
    it in the plan line with the evidence: log the cause text of the error (never the URL, it
    holds the token); test IPv4 against IPv6 for api.telegram.org (a transport bound to
    `0.0.0.0` forces IPv4) and one new connection per call against a kept one; keep what
    measures better over 200 calls to `getMe`. (4) Log one line per message received (kind and
    length only, no text) and per reply sent (parts, pictures, seconds from receipt to last
    send). (5) 'Lat pulldown' and 'Seated low row' have no picture: give them one from the
    stored set or say in the plan line why none fits. (6) Report where the seconds of a slow
    reply go (count and time of the Claude calls for one "next" during a session); change
    nothing there, write it on the board for Brian.
  - Done when: failing tests first: a send that fails twice and then works delivers once; a
    failing album still sends the text; a failing exercise message still sends the reply.
    Tests and lint pass. Then restart the bot through its scheduled task `gym-coach-bot` (if
    the restart is refused, ask the orchestrator: Brian runs it) and read `data/bot.log`: over
    the next 2 hours with at least one exchange, no `handling a message failed` and no
    `sending pictures failed` without a later successful send, and the count of
    `ConnectError` lines per hour written beside today's (about 8 an hour).

- [ ] **Task 14g: what the 17 Nov session shows beyond lost sends (bug, live)** (opus) `[parallel-ok]` (waiting: next real session, Thu 19 Nov; code on main and bot restarted 17:40:39 on it; orchestrator reads the `chat` table and `data/bot.log`) <!-- task id=14g wait=other model=opus parallel=1 -->
  - Brian, 2026-11-17: "Can you see the conversation? If so you should be able to figure out
    along with the gym app trace and log". The bot keeps no message text and the orchestrator
    cannot read his Telegram, so the session was rebuilt from `data/gym.db` (read-only) and
    `data/bot.log`. Facts (checked 17:25):
    - Three replies were dropped in eight minutes (17:09:26, 17:15:21, 17:17:02) and one set
      of pictures (17:10:57). Each dropped reply came after the work was done: a report is
      saved, the reply saying so never arrives, so he cannot tell whether to send it again.
    - `kv flow:2026-11-17` = 2 (Lat pulldown is "shown") yet two sets of Lying leg curl
      (index 3) are logged and Lat pulldown has 2 of 3 sets; Machine shoulder press and Seated
      cable row have none. The session row says `done` since the first set
      (`reports.py` line 43), with 10 of 18 sets logged.
    - 17:10:41 and 17:10:44: two Opus calls (14,555 and 16,292 input tokens) wrote a whole new
      proposed week, 23 to 29 Nov, in the middle of the session: a message of his was read
      as "change the plan". Most likely (inferred, not seen) he asked to change an exercise of
      today's session.
  - Files: `src/gym_coach/router.py`, `src/gym_coach/reports.py`, `src/gym_coach/store.py`,
    `src/gym_coach/app.py`, `src/gym_coach/prompts.py`, their tests.
  - Do: (1) keep the chat: one table in `data/gym.db` (git-ignored) with time, direction,
    text, and whether the send reached Telegram; rows older than 30 days are removed
    (orchestrator's call, 2026-11-17; Brian may change it). (2) A reply that could not be
    delivered within Task 14f's tries is kept and sent first when the next send works,
    marked "(late)". (3) While a session is on, a request to change an exercise changes
    today's session only (swap or drop that exercise, keep the logged sets) and never writes
    a new week; a new week is proposed only on `/propose`, or on a change request when a
    proposed week is waiting. Before writing code, write the three to five message kinds he
    could have sent at 17:09 to 17:10 and what each should do, in the plan line. (4) The
    exercise "shown" follows what he reports: a set for a later exercise of today moves the
    pointer there, and exercises with sets missing are listed at "Session done" instead of
    being passed over in silence. (5) The day is marked `done` when the flow closes or at
    the evening report, not at the first set. (6) The proposed week 23 to 29 Nov stays as it
    is: only Brian approves or drops it.
    (7) The bot reads each message with the session in view (Brian, 2026-11-17: "It seems
    to me the Telegram bot has no context and cannot read previous messages, please fix that
    because if missed message it messes everything without the capability to handle session
    messages"). Checked: `router._handle` gives the model the one message alone, and
    `_answer` adds only the profile and today's plan. From now on every model call that
    reads a message (the sorting call and the answer) also gets: the last 12 chat lines of
    today from the chat table of (1), each bot line marked delivered or not delivered;
    today's session with the sets logged per exercise and the exercise now shown. The
    sorting prompt says so: a short message ("same again", "35 12", "the other one", "I
    already told you") is read against those lines; a report that repeats one whose reply
    was not delivered is not logged twice (the bot answers with the state instead); when
    the message cannot be placed, the bot asks one short question and changes nothing.
    Keep the fast model for sorting; write the added tokens per message on the board.
  - Message kinds at 17:09 to 17:10 and what each does (slot 1, 2026-11-17, before code):
    - "can I do seated row instead of lat pulldown, it's taken": swap that exercise in today's
      session (equipment must be on today's gym list, else one short question); its logged
      sets stay; the new exercise gets the sets still to do and the same rep range; if it was
      the exercise shown, the new one's message goes out.
    - "drop the shoulder press, my shoulder hurts": drop it from today's session (kept with
      the sets already logged, if any); the next exercise is shown if it was the one shown.
    - "35 is too heavy for leg curl, make it 30": today's weight for that exercise changes.
    - "less leg work next week" (a change to a future week): with a proposed week waiting it
      revises that week; without one it is kept as a note, the reply says so, and the next
      `/propose` uses it. No new week is written.
    - "what can I do instead of lat pulldown?" (a question): answered, nothing changes.
  - Orchestrator, 2026-11-17: (5) the day is `done` when the flow closes, or by a silent
    21:00 job for an approved strength day with sets logged. The task ends waiting on the
    next real session (orchestrator reads the chat table and bot.log).
  - Done when: failing tests first for (2) to (5). Tests and lint pass. Restart the bot
    through its scheduled task (if refused, ask the orchestrator), then in the next real
    session read the chat table and `data/bot.log` (tests for (7): a repeated report after
    an undelivered reply logs once; "same again" logs the last set again): every message of his has a delivered
    reply, the pointer matches the sets logged, and no new week appears unless he asked.

- [ ] **Task 14h: Brian's 17 Nov list: traces, photo kinds, own exercises, no surprise weeks, faster replies (bug, live)** (opus) (Brian's direct instructions, 2026-11-17 evening; built in his chat session, not by a worker) <!-- task id=14h model=opus -->
  - Brian, 2026-11-17: "the image is supposed to be a gym query but the bot confuses it as
    meal. Please fix that"; "the bot should also save chat history for debugging purpose, not
    just the interpreted set. What if I made a typo"; "fix slow replies"; at the third lat
    pulldown set "last same set done" got "today's full-body session is done"; "Lying leg curl
    and shoulder press and cable now missing" got a whole new week ("Home gym, Tue 24 Nov");
    "it keeps asking me for Lat pulldown when I've already done them"; "if you cannot see [the
    replies], you should work on adding logs and traces in database".
  - Already done by hand (chat session, 17 Nov; db backed up to
    `data/gym.db.bak-17nov-fix`): Lying leg curl set 4 (a copy of set 1) deleted; his own
    exercise "Plate halo" (10 kg plate, 3 x 10) added to today's session and logged; the
    weight-plate photo stored as a 0 kcal meal deleted.
  - Files: `src/gym_coach/router.py`, `app.py`, `store.py`, `meals.py`, `llm.py`,
    `telegram.py`, `reports.py`, a new `scripts/show_chat.py`, their tests.
  - Do:
    (1) Keep the chat for good (Brian wants it for debugging): drop the 30-day prune.
    (2) A trace per incoming message in `data/gym.db`: the chat row it answers, what the bot
    understood (intent and the parsed JSON, or "local" when no model call), each model
    call's seconds, the total seconds to the reply, any error. A trace failure never stops
    the reply. `scripts/show_chat.py --day YYYY-MM-DD` prints the chat with its traces, so a
    misread or a typo can be found. Each logged set also gets a save time (a `saved_at` column
    on `logged_sets`, added to the existing db on start, old rows left empty), which
    `show_chat.py` prints in time order (Brian approved, 2026-11-17; the rest of the
    orchestrator's "what each message changed" addition is on hold).
    (3) A photo is not always a meal. With a caption, the caption is read like a text (the
    sorting call is told a photo came with it); only a meal intent sends the image to the
    meal estimate. Without a caption, the image call says meal or not; a non-meal is never
    stored as a meal and the bot asks what it is.
    (4) His own exercises: a set for an exercise that is not in today's session and is not a
    clear match for one (the sorting call says so) is logged under its own name and added to
    today's session (marked `"own": true`), never relabelled as the shown exercise.
    (5) A message saying sets are missing or the log is wrong ("X and Y now missing") gets
    today's log and what is missing, changing nothing; it is never a plan change.
    (6) No surprise weeks: a chat message never writes or revises a week by itself. A
    future-week change with a proposed week waiting asks "Revise the proposed week D1 to D2
    with: <change>? Reply yes." and revises only on yes; while today's strength session is
    open (approved, not done) it is only kept as a note for `/propose`.
    (7) A set reported for an exercise other than the one shown: the reply names the
    exercise logged and its sets, then "Now: <shown exercise>"; the pointer still follows
    later exercises (Task 14g); the session closes only when no exercise has sets left.
    (8) Typos: the reply echoes what was logged; a weight over 1.5 times or under half the
    plan or the last set of that exercise adds "Typo? Reply with the right number."
    (9) Faster replies: send Telegram's "typing" action on receipt; a plain set report for
    the shown exercise ("35 12", "35kg 12 12 10") is read locally with no model call; photos
    are shrunk to at most 1024 px before an image call. Measure receipt-to-reply seconds per
    message kind before and after, and write them on the board.
  - Done when: failing tests first for (2) to (8); tests and lint pass; the bot restarted on
    the new code; one real message checked in the chat and trace tables.

- [ ] **Task 14i: the whole workout in view (bug, live)** (opus) needs: Task 14h (same files) <!-- task id=14i needs=14h model=opus -->
  - Brian, 2026-11-17: "I've already proposed for the bot to keep history, at least throughout
    the gym session. I can prompt to start the session which has context"; on how a workout
    starts: "sure, default, it should intelligently pick up if gym session has already
    started". Checked: Task 14g gives each model call only today's last 12 chat lines; on
    17 Nov he sent about 40 messages in the workout.
  - Do: (1) A workout opens on "start", or on its own when a message shows the workout has
    begun (a set, or a question about one of today's exercises). The open time is kept.
    (2) While it is open, every model call that reads a message gets every chat line since
    it opened (not 12), plus the sets saved and the current exercise. (3) It closes when no
    exercise has sets left, on "end", or at the 21:00 close. (4) Each message's trace
    records the current exercise after it. Measure the added tokens and cost for a 40-message
    workout and write them on the board.
    (5) Brian, 2026-11-17: "photo that sits within the gym session after start command is
    never a meal picture, always a query": while a workout is open, a photo is never sent to
    the meal estimate; it is read as a question or report about the workout.
    (6) Brian, 2026-11-17: "it should only ask to plan the week AFTER the current week is
    completed": the bot asks to plan or revise next week only once this week's last planned
    session is done or skipped (or its day has passed); before that a week change is kept as
    a note. (Inferred, to confirm: `/propose` typed by Brian still works at any time.)
    (7) Repeat Telegram's "typing" action every 4 s until the reply is sent (it shows for
    about 5 s only).
    (8) Brian, 2026-11-17, on "X and Y now missing": "the bot should be able to intelligently
    pick up that either something went wrong with the messages it sends or I misread it. It
    should verify which is the case, and self correct if I am right or ask if I misread".
    The bot checks his claim against the workout's chat and the saved sets. If he reported
    sets in the chat that were never saved (or were saved wrong, or a reply never arrived),
    it saves or fixes them and says what it changed. If the sets are saved as he reported
    them, it shows them and asks whether he misread. Replaces Task 14h's "log_check" reply,
    which only showed the log.
    (9) The sorting call's JSON leaves out empty fields (about half a second per message).
  - Done when: failing tests first; tests and lint pass; the bot restarted; the next real
    workout checked in the chat and trace tables.

- [ ] **Task 14j: warm-up first, stretching last, a button to finish** (opus) needs: Task 14i (same files) <!-- task id=14j needs=14i model=opus -->
  - Brian, 2026-11-17: "at the end of the session, the bot should remind me to do stretching,
    and when I am done there should be a simple way to close the gym session"; "I find that I
    am not sweating enough during the last gym session. Please include warm up exercises such
    as bear walk to enable warmup fully".
  - Do: (1) Every strength session starts with a warm-up, sent right after the day's list and
    before the first exercise: a fixed routine of about 8 minutes that needs no equipment
    (bear crawl, jumping jacks, high knees, arm circles, bodyweight squats; times or reps
    each), kept in one list in the code so it is easy to change. Its sets are not logged; the
    first exercise follows when he says he is done with it (or reports a first set).
    (2) When the last exercise is done, the bot reminds him to stretch (a short list of
    about 5 minutes for the muscles of the day) and shows a Telegram reply-keyboard button
    "Finish session". The button sends a normal text; the bot then closes the workout (Task
    14i's close), sends the summary, and removes the button. Typing "finish" or "end" works
    the same. The 21:00 close still closes a workout he never finished.
  - Done when: failing tests first; tests and lint pass; the bot restarted; the next real
    workout checked in the chat and trace tables.

- [x] **Task 14k: planned weights come from what he last lifted** (opus) `[parallel-ok]` (slot 1 only)
  - Asked by Brian, 2026-11-24: "curious for the gym coach app would it use my previous weight to recommend current weight"; told that it does not, and offered a task: "please do." Then: "also it should be able to retrieve past reps for the same task" (the reps of each earlier set of the same exercise, not the weight alone: in the history the planner reads, in the last-time line, and when he asks the coach what he did before).
  - Found by the orchestrator in the code: `planner.propose` gives the model the profile, the equipment lists, the dates and the week's earlier proposal only; `router.context` gives the workout coach today's sets only. `store.logged_sets(date)` holds every earlier set but nothing reads the earlier days back.
  - Files: modify `src/gym_coach/store.py`, `planner.py`, `router.py` (and `coach.py` if the wording of the prompt needs it), with their tests.
  - Do: (1) a store reader that returns, per exercise (matched by the same name key the log uses), the sets of the last 3 days it was logged on (date, weight, reps per set). (2) The week proposal's prompt carries that history for every exercise logged in the last 8 weeks, and tells the model: start an exercise he has done before from his last logged weight; raise it by the smallest step the equipment allows only when he reached the top of the rep range on every set last time; keep it when he did not; lower it when he missed the bottom of the range; an exercise with no history gets a weight from the profile as now. The proposal message says in one short line per changed exercise why the weight moved. (3) During a workout, today's session lines in the coach's context show, per exercise, what he did last time ("last: 35 kg x 10, 10, 8 on 19 Nov"), so the coach can answer "what did I lift last time" and suggest a weight. (4) No stored set is changed; an already approved week is not rewritten.
  - Done when: failing tests first, then tests prove (1) to (4) with a stub model (the prompt text holds the history lines; an exercise with no history has none; the context shows the last-time line); pytest and ruff pass; the bot restarted through its scheduled task `gym-coach-bot` and `data/bot.log` shows "bot started" after the commit with no error for 3 minutes. If the permission check refuses the restart, do not retry: mark the task waiting and tell the orchestrator.
  - Notes: the raise and lower rules are the orchestrator's call (2026-11-24; Brian may change them). Tasks 14h to 14j are built (in Brian's chat session) though unticked, so this task does not wait on them. The orchestrator asks Brian to look at the next proposed week.

- [x] **Task 14l: the day's weights follow his last session, also for a week planned earlier (bug, live)** (opus) `[parallel-ok]` (slot 1 only) (done 2026-11-24, slot 1: `weights.py` sets the weight by the 14k rule; `Router.plan`, the coach and the 07:00 list read sessions through it; today's weights are written into the stored session once (kv `weights:<day>`) so a weight he sets before his first set stays; the week proposal applies the same function and its message lists each moved weight. Step and matching rules are the orchestrator's calls of 2026-11-24 (decisions.md); slot 1 narrowed equipment matching to machines after the live print showed "Incline dumbbell press" taking the flat bench press's sets. 368 tests pass (347 before; 21 new in `tests/test_14l.py`; one 14k test's made-up data put three exercises on one machine and now gives each its own, and two 14k lines changed wording), ruff clean; the 5 wiring tests fail on the old code. Bot restarted through `gym-coach-bot`: "bot started" 18:24:59, no error after for 3 minutes. Live db read-only, 26 Nov: Lat pulldown 42 kg (up from 35 x 12, 12, 12), Seated cable row 27.5, Shoulder press 28 (from Machine shoulder press), Lying leg curl 35 (home 17 Nov; parents 22 Nov as a note), Dumbbell squat 16, Triceps pushdown 12.5 kept, Incline dumbbell press 10 (no history). Today's 24 Nov session (no set logged) was rewritten by the running bot at 18:25 to Chest press 35, Lat pulldown 42, Seated cable row 27.5, Shoulder press 28, Leg extension 35, Lying leg curl 35, Stiff-legged deadlift 16. Paid calls: none)
  - Symptom (Brian, 2026-11-24, in the gym, after Task 14k went live: "why don't it use last time weight"). The bot's 18:09 schedule for 24 Nov (chat table, read by the orchestrator): "2. Lat pulldown, 25 kg (last time 35 kg x 12)", "3. Seated cable row, 20 kg (last time 25 kg x 15)", "5. Leg extension, 20 kg (last time 28 kg x 15)", "6. Lying leg curl, 15 kg (last time 21 kg x 15)", "7. Stiff-legged dumbbell deadlift, 10 kg (last time 14 kg x 15)"; "1. Chest press, 20 kg" and "4. Shoulder press, 15 kg" show no last time at all.
  - Causes (orchestrator, from `data/gym.db` read-only): (a) the week 22 to 29 Nov was written before Task 14k and Task 14k only changes weights when a week is proposed anew, so every stored session of this week keeps its old weights; (b) the history is matched by exercise name, and the plan says "Chest press" and "Shoulder press" where the sets of 17 Nov are logged as "Machine chest press" (21, 28, 28 kg) and "Machine shoulder press" (21, 21, 21 kg).
  - Files: modify `src/gym_coach/router.py`, `store.py`, `planner.py`, `coach.py` as needed, with tests.
  - Do: (1) One function in code (no model call) gives the weight to use for an exercise from its history by Task 14k's rule (last top weight; one step up when every set of the last day reached the top of the rep range or more; keep otherwise; lower when a set missed the bottom). The step is the smallest gap seen in that exercise's logged weights (the machines here move in 7 kg plates: 21, 28, 35), else 2.5 kg, dumbbells 2 kg. (2) Every strength session not yet started (no set logged that day), proposed or approved, shows and uses that weight for each exercise with history, on the day's list, the exercise card and in the coach's context; the stored planned weight is the fallback for an exercise with no history. The line says where it came from ("35 kg, last time 35 kg x 12, 12, 12" or "42 kg, up from 35 kg x 12, 12, 12"). (3) The same machine is the same exercise: match history by the name key first, then by the same equipment at the same gym (the plan session of the day the sets were logged names the equipment), so "Chest press" finds "Machine chest press". History from the other gym's machine is shown as a note only ("parents gym: 21 kg x 15"), not used for the weight. (4) The week proposal uses the same function, so a newly proposed week and the day's list agree. (5) Stored sets are never changed.
  - Done when: failing tests first; tests prove (1) to (5), among them the 24 Nov case built from the rows above (lat pulldown 35 x 12, 12, 12 gives one step up from 35; seated cable row 20, 22.5, 25 x 15 gives a weight above 25; chest press finds the 17 Nov machine sets); pytest and ruff pass; then restart the bot through its scheduled task `gym-coach-bot` and check `data/bot.log` shows "bot started" with no error for 3 minutes, and with the live database opened read-only print what the 26 Nov session would show (no message sent). If the permission check refuses the restart, do not retry: mark the task waiting and tell the orchestrator.
  - Notes: Brian may be mid-workout on 24 Nov; a restart between his messages is fine (the workout state is in the database). Do not send him a message.

- [x] **Task 14m: read the trend across his sets: struggling or too easy, and recommend accordingly** (opus) `[parallel-ok]` needs: Task 14l (slot 1 only) (done 2026-11-24, slot 1: warm-up first, live at 18:34:17: the coach context always holds the fixed routine and its state, SYSTEM forbids another warm-up, a `start_workout` tool runs `Router._start`, `/today` says the warm-up comes first; 5 tests in `tests/test_14m_warmup.py`. Labels: `weights.read_sets` reads the last day as too easy, steady or struggling by the plan rule plus three orchestrator calls (decisions.md, 2026-11-24): reaching the top counts as over it; struggling stays at the weight where it went wrong, one step under only after two struggling days at that weight; too easy wins when the last set at the day top weight reached the top of the range. The list, card, proposal and coach context show the weight with its reason; the coach sees "today so far: <label>: go up / hold / drop" per exercise; stored sets unchanged. 386 tests pass (373 after the warm-up part; 13 new in `tests/test_14m.py`, 11 of them fail on the old code; 14 older 14k, 14l and session tests changed to the new wording, shoulder press and leg extension cases by the new rule), ruff clean. Bot restarted through `gym-coach-bot` three times (18:34:17 warm-up, 18:40:21 labels, 18:43:33 rule B), "bot started" each time, no error after for 3 minutes. Live db copy, 26 Nov: Dumbbell squat 16, Lying leg curl 35 (28 x 12 felt easy), Incline dumbbell press 10 (no history), Seated cable row 27.5, Shoulder press 28, Lat pulldown 42 (all felt easy), Triceps pushdown with rope 12.5 (reps fell 15, 12, 10). Paid calls: none)
  - Asked by Brian, 2026-11-24: "also it should be able to see from my last rep whether I'm struggling (decreasing rep / weight etc) or if it's too easy (increasing rep / weight)" and "and provide recommendation accordingly".
  - Files: the weight function of Task 14l and its callers (`router.py`, `planner.py`, `coach.py`), with tests.
  - Do: (1) From the sets of the last day an exercise was done (and the two days before it when they exist), code labels the exercise: "struggling" when reps fall from set to set at the same weight by 3 or more in total, or he lowered the weight during the day, or a set ended under the bottom of the rep range; "too easy" when he raised the weight during the day and still reached the top of the range or more on the last set, or every set went over the top of the range; "steady" otherwise. Examples from his log: lying leg curl 22 Nov 21 kg x 15, 12, 10 is struggling; machine chest fly 22 Nov 21, 28, 35 kg x 15, 15, 15 is too easy; dumbbell bench press 19 Nov 12 kg x 12 then 10 kg x 15, 15 lowered the weight. (2) The recommendation follows the label and replaces Task 14l's plain rule where they differ: too easy = start at his last top weight and go one step up; steady = his last top weight, aim for one more rep; struggling = stay at (or one step under) the weight where the reps fell and aim to hold the reps across all sets. The day's list, the exercise card and a newly proposed week show the weight with a short reason ("42 kg: last time 35 kg felt easy, 15, 15, 15", "21 kg again: reps fell 15, 12, 10 last time"). (3) During the workout the coach's context carries the same label for today's sets as they come in, so after a set it can say to go up, hold or drop for the next set. (4) Stored sets are never changed.
  - Done when: failing tests first; tests prove (1) to (4) with the three examples above; pytest and ruff pass; bot restarted through its scheduled task `gym-coach-bot`, `data/bot.log` shows "bot started" and no error for 3 minutes; with the live database read-only, print what the 26 Nov session would show (no message sent). If the permission check refuses the restart, do not retry: mark the task waiting and tell the orchestrator.
  - Added 2026-11-24 18:35 (sent to the worker by message; do this first): Brian, in the gym: "warm up is gone". Chat 18:30: he asked "Warm up?" and the coach made one up; "We used to have a different warmup set". Cause: the fixed warm-up of Task 14j is sent only by the word "start" or the 07:00 flow; a free-text request for the schedule goes to the coach model, which has neither the warm-up text nor a way to start the workout. Do: the coach's context carries the fixed warm-up and its state and never invents another; a coach tool starts the workout as "start" does and returns the fixed warm-up; the day's list says the warm-up comes first while it is not done. Test: "Warm up?" with a stub model gives the fixed routine and sets the warm-up key.
  - Notes: the thresholds are the orchestrator's call (2026-11-24; Brian may change them). Do not send Brian a message.

- [x] **Task 14n: the coach reports past sets exactly, and his own word on effort beats the rep count (bug, live)** (opus) `[parallel-ok]` (slot 1 only)
  - Symptom (Brian, 2026-11-24, mid-workout: "Currently the app is unable to retrieve that correct, please check our ongoing session"). Chat table, 24 Nov: 18:45:58 he asked "I mean how did last session chest press went"; the coach: "On 17 Nov you did chest press at 28 kg: 12 reps on the first set, then 15 on the second." 18:46:14 "There should be 3 sets"; the coach answered about today's 3 sets. 18:46:40 "17 Nov 28kg x12 then x15, that's only 2 sets"; the coach: "You're right, last time's log shows only two chest press sets". 18:46:52 "That's a mistake"; the coach repeated two sets. The record (`logged_sets`, 17 Nov, Machine chest press) has three: 21 kg x 15, 28 kg x 12, 28 kg x 15. Also 18:44:39 and 18:44:56: after "35kg x15 done" the coach called it "too easy" and said to aim for 8-12; he answered "Today is not easy, I barely managed, will probably only do 12 for second set". And "How did my last session go", asked while on the chest press, got a recap of every exercise of three days.
  - Cause to prove (orchestrator's reading): the history line the coach sees is "21 kg x 15; 28 kg x 12, 15", which the model reads as two sets at 28 kg and drops the first; nothing tells it to list every set or to check the record before agreeing with a correction; the too-easy label looks at reps only.
  - Do: (1) Past sets reach the coach (context line and the `past_sets` tool) one per set with its number and the count: "17 Nov, 3 sets: set 1 21 kg x 15, set 2 28 kg x 12, set 3 28 kg x 15". The card's short line may stay short. (2) System text: when he asks about an earlier day, list every set from the record with its weight and reps, call `past_sets` when the context does not hold it, never say a set count or number that the record does not show, and never agree that the record is different without reading it again; when the record and his memory differ, say what the record holds and ask whether to correct it. (3) While an exercise is in progress, "last session" / "last time" means that exercise unless he names another or says the whole session. (4) His own word on effort wins: "barely", "hard", "struggled", "easy", "too light" and the like are saved as the set's effort (the column exists) and the label and next-set advice follow it over the rep count (35 kg x 15 "barely managed" is not too easy: hold); with no word from him and reps over the top of the range the coach asks how it felt in a few words instead of calling it easy. The effort saved also feeds the next session's recommendation. (5) A tool to correct a set of an earlier day (date, exercise, set number, weight, reps; or add / remove a set) that states the old and new values, so he can fix a wrong record by saying so.
  - Done when: failing tests first; tests prove (1) to (5), among them the 17 Nov chest press case with a stub model (the context holds three numbered sets) and the 35 x 15 "barely managed" case (effort saved, label not too easy); replay the six messages 18:44:51 to 18:46:52 through the real coach model on a copy of the database (paid, a few cents; write the cost on the board) and paste the replies in the board note: each must name three sets for 17 Nov; pytest and ruff pass; bot restarted through its scheduled task, `data/bot.log` shows "bot started" and no error for 3 minutes. If the permission check refuses the restart, do not retry: mark the task waiting and tell the orchestrator.
  - Notes: Brian is mid-workout; restart between his messages. Do not send him a message.

- [x] **Task 14o: show last time's sets, suggest no weight and no reps** (opus) `[parallel-ok]` (slot 1 only)
  - Asked by Brian, 2026-11-24, mid-workout, after Tasks 14l to 14n: "For reps, no need to suggest weight and rep, just show last time data". This replaces the recommendations of Tasks 14k to 14m (his earlier "and provide recommendation accordingly").
  - Do: (1) The day's list, the exercise card, the 07:00 list and the coach's replies show, per exercise, what he did the last time, every set ("last time, 17 Nov: 21 kg x 15, 28 kg x 12, 28 kg x 15"), and no recommended weight, no target reps, no "up from", no "aim for", no "go up / hold / drop" after a set. After a set the coach confirms what it logged and names what is left (sets of this exercise, then the next exercise), nothing more, unless he asks for advice. (2) An exercise with no history shows "no earlier record" in place of last time; the planned sets count and rep range of the plan stay on the card. (3) When he asks ("what should I lift", "is that too easy"), the coach may answer from the labels of Task 14m; the labels and the weight function stay in the code for that and are not shown unasked. (4) The week proposal lists exercises with last time's sets the same way, without recommended weights. (5) The system text of the coach says all this plainly.
  - Done when: failing tests first; tests prove (1) to (5) (the 24 Nov list holds each exercise's last sets and none of "up from", "aim", "go up", a weight not in the record); replay his messages of 24 Nov 18:44 to 18:48 through the real coach model on a copy of the database (a few cents, cost on the board): no reply suggests a weight or a rep count; pytest and ruff pass; bot restarted through its scheduled task, `data/bot.log` shows "bot started" and no error for 3 minutes. If the permission check refuses the restart, do not retry: mark the task waiting and tell the orchestrator.
  - Notes: points (2) to (4) are the orchestrator's reading (2026-11-24; Brian may change them). He may still be mid-workout: restart between his messages. Do not send him a message.
  - Result (slot 1, 2026-11-24): `messages.exercise_line` shows "(last time, 17 Nov: 21 kg x 15, 28 kg x 12, 28 kg x 15)" or "(no earlier record)" and no weight; `weights.with_last_time` adds it to every strength session the router, scheduler and proposal show (never stored); the coach context keeps the weight and today's reading behind "if he asks"; SYSTEM says confirm, name what is left, nothing more; the proposal drops its weight lines. 415 tests pass (12 new in `tests/test_14o.py`, 10 of them failing on the old code; 16 older tests now expect the new form), ruff clean. Replay #234-#248 through claude-haiku-5-5 on a copy of the db (state at 18:44:37): no reply names a weight or rep count to do; #248 "Set 2 is saved: 35 kg x 12. One set of chest press left." US$0.0108. Bot restarted through `gym-coach-bot` at 19:48:31, "bot started", no error for 3 minutes.

- [x] **Task 16: live check of meals** needs: Task 13, Task 14 (slot 1 only) (checkpoint) (done 2026-12-08: Brian: "I've done that before") (was waiting: inbox, 2026-11-16: bot restarted through the scheduled task at 15:31 on the Task 12-14 code, log clean; Brian sends one real meal photo at a real meal or session, question in docs/inbox.md. Slot 1 never committed this mark; the orchestrator restored it) <!-- task id=16 needs=13,14 slot=1 -->
  - Done when: Brian sends one real meal photo and gets an estimate and a daily total; the
    month's cost in `/cost` rose by less than US$0.01 for that photo; the card asks Brian
    whether the estimate looked reasonable.

- [x] **Task 14p: no approval needed; fixed Tue/Thu/Sun strength and Mon/Wed/Fri jog** (opus) `[parallel-ok]` (slot 1 only)
  - Why: Brian, 2026-11-25 (see decisions): no cardio reminder came today because the 25 Nov cardio row in `plan_sessions` is "proposed" and `scheduler.py:59` reminds only "approved" sessions. Brian: "no need my approval, now always Tue Thu Sun for gym and Mon Wed Fri for jog".
  - What: reminders and the morning flow treat a planned session as approved (no approval step); the planner always lays out strength Tue/Thu/Sun (Sun at parents') and a jog Mon/Wed/Fri, nothing on Saturday; the weekly proposal message says the week as information, with no approve question. Mark the stored sessions of 26, 27 and 29 Nov approved now (a jog for 25 Nov is past its reminder; leave its status unless he logs it). Wording "jog" in his chat language.
  - Done when: a failing test first that a "proposed" session gets its reminder; tests for the fixed weekday layout; bot restarted through its scheduled task and bot.log shows "bot started" with no error; `plan_sessions` shows 26/27/29 Nov approved; tomorrow's (26 Nov) strength reminder is due at its usual time (check the scheduler's next due time in the log or a dry run).
  - Notes: the database write is allowed for this task (Brian's word above); no test Telegram messages to Brian.

- [x] **Task 14q: a shared Strava run picture is logged as the day's jog** (opus) `[parallel-ok]` (slot 1 only)
  - Why: Brian, 2026-11-25, on tracking jogs: "the distance and speed should come from phone GPS", then he will record runs in Strava (free) and share Strava's summary picture to the bot: "I mean share strava to telegram", "could we check that? and see if needs to modify the app for tat". Today `router.handle_photo` sends a captioned photo, or any photo during a workout, to the coach with the image (it has `log_cardio`); a photo with no caption outside a workout goes to the meal estimate.
  - What: (1) check first, with no message to Brian: make 3 realistic Strava-style share pictures (a run summary card with distance, moving time, pace, e.g. 5.12 km, 31:48, 6:13 /km; one with a map, one dark theme, one in Chinese units/labels if Strava offers it) and run them through the real router and model (a few cents): with the caption "today's jog", with no caption outside a workout, and on a non-jog day. Record what was logged. (2) fix what fails: a running-app summary picture with no caption is recognised as a run, not a meal; log_cardio saves distance and minutes read from it (moving time); store or compute pace (min/km) and show it in the reply, the day's summary and the weekly review; a second picture of the same run updates instead of duplicating. (3) restart the bot through its scheduled task and check bot.log.
  - Also (Brian, 2026-11-25: "possible to add to Telegram a link to my Strava start run page?"): find out whether a link can open Strava straight on its record screen (a Strava deep link such as strava://record, or an https link Strava's app opens; Telegram buttons only take http/https/tg links, so a custom scheme may need an https page that redirects). If one works on Android and iOS, add a "Start run in Strava" button to the jog reminder; if not, say so in the Progress line with what was tried. Brian's phone type is not known: ask him through the inbox only if needed.
  - Done when: tests first (pace from distance and minutes; caption-less run picture routed to the run path, meal picture still to meals); the replay of the 3 pictures logs the right distance, minutes and pace in all cases (numbers in the task Progress line, cost reported); bot restarted, "bot started" with no error. No test Telegram messages to Brian.
  - Progress (2026-11-25, slot 1): done. Check first, on the old code it was not run: a caption-less photo outside a workout went straight to the meal estimate, whose prompt had no run case. Built: the meal estimate answers `"run": true` for a running-app summary (Strava, any language), and the router then gives the picture to the coach. `log_cardio` takes `moving_time` as shown ("31:48", "1:02:15"), read by the code to the second. A second log of the same run (minutes and distance within 5 %) updates the saved row and doesn't add one. `cardio_text` shows the time and pace ("jogging 31:48 min, 5.12 km, 6:13 /km, avg 131 bpm") in the reply, the day's summary and the coach context. The weekly review (Task 18) does not exist yet: it should use `reports.cardio_text`. Also fixed: a jog on a strength day no longer marks that day's strength session done. Replay through the real router and claude-haiku-5-5, each on a copy of gym.db, 3 made-up Strava-style pictures (light with map: 5.12 km, 31:48, 6:13 /km; dark with heart rate: 6.40 km, 41:15, 6:27 /km, 134 bpm; Chinese labels: 4.03 公里, 26:07, 6:29 /公里) x (caption "today's jog" on Fri 27 Nov; no caption on Fri 27 Nov; no caption on Thu 26 Nov, a strength day). All 9 logged the right distance, time and pace, with no meal added. Jog day set to done; strength day left approved, and the reply says the session is still open. Same run twice (map picture, then a dark picture with 131 bpm) gave one row with 131 bpm added. On the first run Haiku rounded 26:07 to 26.1 min (shown as 26:06), which is why `moving_time` was added; the second run was exact. Paid calls: two replays, US$0.0184 each, US$0.037 in total. 451 tests pass (426 before; 25 new in `tests/test_14q.py`; 2 in `tests/test_cardio.py` now expect the pace), ruff clean. Bot restarted through `gym-coach-bot` at 18:32:50, "bot started", no error.
  - Strava link: no link opens Strava straight on its record screen from a Telegram button. (1) `strava://record` (and `strava://record/new/start`) is an undocumented custom scheme, and Telegram URL buttons take only http(s)/tg links (a custom scheme gets "Unsupported URL protocol"). (2) Strava's iOS app links (`www.strava.com/.well-known/apple-app-site-association`) cover /dashboard, /activities/*, /athletes/* and others, with no record path; `https://www.strava.com/nfc/record` and `/record` return 404. (3) An https page that redirects to `strava://record` would need hosting, which is publishing. Built instead (orchestrator's answer A): the jog reminder carries an inline "Open Strava" button to `https://www.strava.com/dashboard`, which opens the app on iOS (on Android probably the same, not verified), one tap from Record. The orchestrator asks Brian at Friday's reminder whether it opened the app.

## Phase 3 – Weekly review (sonnet)

- [ ] **Task 17: progress numbers** needs: Task 16 <!-- task id=17 needs=16 -->
  - Files: create `src\gym_coach\progress.py`, `tests\test_progress.py`; modify
    `src\gym_coach\router.py`.
  - Done when: tests pass: `/progress` returns, for the last four weeks, sessions done out of
    planned, the best set per exercise per week, body weight and waist per week, and average
    daily kcal and protein; weeks with no data show "no data", not zero.
  - Notes: pure code from the database, no model call.

- [ ] **Task 18: weekly review and next week's plan** needs: Task 17 <!-- task id=18 needs=17 -->
  - Files: create `src\gym_coach\review.py`, `tests\test_review.py`; modify
    `src\gym_coach\scheduler.py`, `src\gym_coach\planner.py`.
  - Done when: tests pass with FakeClaude and a fake clock: Sunday 20:00 sends one review and
    stores next week's sessions as `approved`; an exercise where every set reached the top of
    the rep range goes up by the smallest step (2 kg dumbbells, one plate on machines, default
    2.5 kg); one where any set fell below the bottom of the range for two sessions goes down one
    step; otherwise it holds; a model plan that breaks these rules or the equipment check is
    corrected by code, not sent as is.
  - Notes: the coach model gets Task 17's numbers, the profile and both equipment lists, and
    writes at most 12 lines: what went well, what to change, the body and food trend against
    the 0.5–1% rule. The code computes each exercise's next weight; the model only words the
    review and may swap an exercise for an equivalent on available equipment.

- [ ] **Task 19: live check of the review** needs: Task 18 (slot 1 only) (checkpoint) <!-- task id=19 needs=18 slot=1 -->
  - Done when: a review triggered by hand (`python -m gym_coach --review-now`) arrives in
    Brian's chat from his real records, and the card asks him whether the review and next
    week's plan read sensibly; `pytest -q` and `ruff check .` pass.
