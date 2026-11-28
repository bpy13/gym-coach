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

- [ ] **Task R2: fix the Telegram bot's gaps against the shared telegram-bot skill** (opus) `[parallel-ok]` (slot 1 only) (taken: slot 1, 2026-11-28 23:01)
  - Why: Brian, 2026-11-28: "And make telegram a skill so all services that use this can adopt the same skillset (probably need tailored spec for each app)"; the claude-framework Task R2 worker listed this app's gaps in `docs/telegram-spec.md` ("Gaps against the skill's rules"). Brian, 2026-11-28, on those gap fixes: "I thought I already ordered the fix, please go ahead".
  - What: read the shared skill (`/telegram-bot`) and fix every gap in that spec section, at least: the long-poll offset is saved to disk so a restart never logs a set twice; no dead-end replies (every message gets a useful answer or a clear next step, including stickers and voice notes); the outbox resends unsent replies after a restart whatever the day (a late one marked as late); backoff on long-poll errors; a restart script that restarts the bot and checks its log; the mangled bot.log path in CLAUDE.md corrected. Failing test first for each code fix. Update the gaps section to say what is fixed. The repo is PUBLIC: no personal data in commits.
  - Done when: tests for each fix pass; full suite and lint pass; the live bot restarted through the new restart script and its log shows it serving with no error for 3 minutes; the spec's gaps section updated; pushed. Do not send test messages to Brian.

## Self-review
- Each task quotes Brian's request and has a Done when line.
