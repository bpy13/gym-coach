# Requests: gym-coach

Goal: answer Brian's requests that fit this project's scope, outside any milestone plan. Each request
becomes one task here, written by the orchestrator with Brian's words, and a worker builds it (repo
CLAUDE.md, docs/decisions.md and the project rules apply). Drafts (emails, answers, interview prep,
cheat sheets) are written to a file the task names; the orchestrator checks them and passes them on.

Constraints: as in docs/decisions.md and CLAUDE.md. A request outside the project's scope, or one
that needs a decision only Brian can make, goes to docs/inbox.md instead.

Acceptance: each task's "Done when" line.

## Tasks

- [x] **Task R1: carry over what the pinned session knew, before it retires** (sonnet) `[parallel-ok]`
  - Why: Brian is retiring the pinned sessions and handing new requests to the orchestrator's workers (Brian, 2026-11-26: "I'm not retiring the project, only the pinned session. Honestly it should cover all the currently pinned session except for hk-games marketing, and dating"). A worker sees only repo files, so what the session learned in chat must be written into the repo.
  - Source: the pinned session local_3cf33aa9 "Gym Coach"; transcripts are the .jsonl files in `C:\Users\brian\.claude\projects\C--Users-brian-OneDrive-Documents-workspace-repo-gym-coach\` (each /clear starts a new file: read all of them, Brian's own messages first).
  - What: (1) Brian's rulings and preferences given only in chat go into docs/decisions.md as decisions, each ending `(Brian, <date>: "<his words>")`; (2) facts and how-tos the session learned (setup steps, how to run or restart a live service, where data lives, known pitfalls) go into CLAUDE.md or a docs file; (3) lines in CLAUDE.md or docs that are now stale or wrong are corrected (for example "not run by the orchestrator's workers" or "not registered": the project is now registered); (4) anything unfinished in the session becomes an entry in docs/open-items.md (or the inbox if only Brian can decide).
  - Done when: the commit lists each added decision and fact with its source date; nothing contradicts docs/decisions.md; `git diff --stat` touches only docs and CLAUDE.md; pushed. Report the count of rulings and facts added.
  - Notes: read only from the transcripts; never read `.env` or `secrets`; never copy tokens, keys, passwords, phone numbers or other people's names or messages into the repo; no code changes.

- [x] **Task R2: fix the Telegram bot's gaps against the shared telegram-bot skill** (opus) `[parallel-ok]` (slot 1 only)
  - Why: Brian, 2026-11-28: "And make telegram a skill so all services that use this can adopt the same skillset (probably need tailored spec for each app)"; the claude-framework Task R2 worker listed this app's gaps in `docs/telegram-spec.md` ("Gaps against the skill's rules"). Brian, 2026-11-28, on those gap fixes: "I thought I already ordered the fix, please go ahead".
  - What: read the shared skill (`/telegram-bot`) and fix every gap in that spec section, at least: the long-poll offset is saved to disk so a restart never logs a set twice; no dead-end replies (every message gets a useful answer or a clear next step, including stickers and voice notes); the outbox resends unsent replies after a restart whatever the day (a late one marked as late); backoff on long-poll errors; a restart script that restarts the bot and checks its log; the mangled bot.log path in CLAUDE.md corrected. Failing test first for each code fix. Update the gaps section to say what is fixed. The repo is PUBLIC: no personal data in commits.
  - Done when: tests for each fix pass; full suite and lint pass; the live bot restarted through the new restart script and its log shows it serving with no error for 3 minutes; the spec's gaps section updated; pushed. Do not send test messages to Brian.

- [x] **Task R3: a scheduled watcher restarts the bot if it stops** (sonnet) `[parallel-ok]` (slot 1 only) (scripts, tests, docs done 2026-11-28; Brian registered the task 2026-11-29 ~23:47, Brian: "done"; orchestrator checked gym-coach-watch is Ready. live check done 2026-11-29: bot stopped 23:53:39, watcher restarted it 23:55:04 "bot started", 00:00 alive, one process)
  - Why: shared telegram-bot skill rule 17 (nothing restarts a dead bot; open-items after Task R2). Brian, 2026-11-28: "yes, add a scheduled task that restarts the gym bot if it stops".
  - What: a small script (e.g. `tools/watch-gym-coach.ps1`) that checks whether the bot process is alive (and its log has advanced recently); if not, it calls `tools/restart-gym-coach.ps1` and logs one line (restarted / alive) to `data/watch.log`. Register a Windows scheduled task for the current user (no admin rights, hidden window, no sound) that runs it every 5 minutes and at log-on. Never start a second copy when the bot is alive. Document it in CLAUDE.md / docs/operations (how to stop and remove the task). The repo is PUBLIC: no personal data in commits.
  - Done when: `Get-ScheduledTask` shows the task enabled; a test of the "alive" check passes; stopping the bot on purpose makes the watcher restart it within 5 minutes (bot.log shows the new start, watch.log the restart line); a later run logs "alive" and starts nothing; pushed. No test Telegram messages to Brian.

- [x] **Task R4: no more weight reminders; find why no session reminder went out this week** (opus) `[parallel-ok]` (slot 1 only) (done 2026-12-03: cause was that nothing planned a week by itself; scheduler now plans the rest of an empty week at 07:00; weight prompt removed; 4 Dec jog and 6 Dec strength planned, Sat off; bot restarted 13:15, clean 3 min; API cost US$0.14)
  - Why: Brian, 2026-12-03: "gym coach needs to stop asking for my weight, I will measure and provide, no need to remind. Also the scheduled gym session reminder did not show up, not sure if because I did not answer to the weight enquiry or not". Orchestrator found: gym.db kv has `sent:body:2026-11-30` (the weekly weight question went out Mon 30 Nov), the last `sent:session` key is 2026-11-29, and plan_sessions has no row after 2026-11-29, so no session was planned for the week of 30 Nov; the bot is alive (watch.log) and long-poll errors in bot.log are retried.
  - What: (1) stop the bot asking or reminding Brian for his weight (or other body measures); keep accepting and saving a weight whenever he sends one. (2) Find the root cause of no sessions from 30 Nov: whether the week plan waits on the weight answer, on a plan approval, or something else; fix it so the week is planned and the 07:00 session message goes out without any answer from Brian; a missing weight must never block planning. (3) Plan the rest of this week (from 4 Dec) under the rules in docs/decisions.md (cardio Mon Wed Fri, strength Tue Thu Sun, Sunday at his parents' gym, 07:00 send). (4) Restart the bot through tools/restart-gym-coach.ps1.
  - Done when: tests for both fixes pass (no weight prompt sent on the body-question day; a week with no weight answer still gets sessions and a 07:00 message); full suite and lint pass; plan_sessions has rows for 4-6 Dec; the bot restarted and its log shows serving with no error for 3 minutes; the cause written in the commit; pushed. No test messages to Brian.

## Self-review
- Each task quotes Brian's request and has a Done when line.
