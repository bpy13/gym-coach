# Inbox

## Open

## Answered

**Can you send the bot one real meal photo and tell me if its estimate looked reasonable?** (from slot 1, 2026-11-16, plan Task 16, live check of meals)
- What it is: the bot can now estimate calories and protein from a photo of a meal and keep a running total for the day. It has only been tested with fake data, so it needs one real photo.
- Example: you photograph your lunch and send it in the Telegram chat. The bot replies something like "About 650 kcal, 35 g protein (chicken rice). Today: 1,420 of 2,000 kcal, 78 of 130 g protein." Then you send `/cost` to see that the month's cost rose by less than US$0.01.
- Why it matters: if the estimate is far off or the reply is wrong, the meal feature (milestone 2) needs fixing before the weekly review builds on it. Until you do this, the weekly review tasks wait.
- Options: **Default:** send one photo now (the bot was restarted on the new code today), then reply "ok" if the estimate looked reasonable, or say what was off. Or send it later; the tasks that wait stay waiting.
- Card sent 2026-11-16, card 1 (orchestrator). Bot restart at 15:31 checked in bot.log: "bot started", no error after.
- Brian (2026-11-16): "for the gym bot, I want to set further specification of what I need. If you insist that I message the bot on Telegram just to test connectivity, that's fine, otherwise that can wait until a real gym session". Orchestrator: no test message is needed (the bot answered him on 13 Nov); this check waits for a real meal or session.
- Brian (2026-12-08): "gym: I've done that before, not sure why you still ask" (done; closed).

**Can you run one command to switch on the bot watcher?** (from slot 1, 2026-11-28, requests plan Task R3, the watcher that restarts the bot)
- What it is: the watcher script is written and tested, but my session was not allowed to create the Windows scheduled task `gym-coach-watch`. It runs every 5 minutes and at log-on, and restarts the bot only if the bot process is gone.
- Example: open PowerShell and run `powershell -NoProfile -File C:\Users\brian\OneDrive\Documents\workspace\repo\gym-coach\tools\register-gym-coach-watch.ps1`. It prints "Registered task gym-coach-watch". To remove it later, add `-Remove` to the same command.
- Why it matters: without the task, nothing restarts a dead bot. After you reply, a later run stops the bot on purpose once to check that the watcher brings it back, so the bot is off for up to 5 minutes then.
- Options: **Default:** you run the command and reply "registered"; the live test runs when you are not mid-workout. Or say "skip the live test" and the task is ticked on the tests alone.
- Card sent 2026-11-29 (in chat, with the command).
- Answer 2026-11-29 ~23:47, Brian: "done" (= registered; task gym-coach-watch is Ready). Default holds: live test next.
- Live check done 2026-11-30 (slot 1): watcher restarted the bot within 2 minutes; Task R3 ticked.

**Can you create the Telegram bot and put three keys into the `.env` file?** (from session "kickoff", 2026-11-13, plan Task 10, the Telegram bot and keys)
- What it is: the program needs three secret values that only you can get: a token for a new
  Telegram bot, your own Telegram user number, and an Anthropic API key. They go into the file
  `C:\Users\brian\OneDrive\Documents\workspace\repo\gym-coach\.env`, which git ignores.
- Example: in Telegram you message the account "BotFather", send `/newbot`, pick a name, and it
  replies with a token that looks like `1234567890:AAH...`. The orchestrator walks you through
  each step, one at a time.
- Why it matters: without these the bot cannot message you, and the builders cannot run the
  real end-to-end check (plan Task 11). All other tasks carry on meanwhile.
- Options: **Default:** you do it when the orchestrator sends the first step, and you also set
  a US$5 monthly spend limit in the Anthropic Console as a second safety net. Or tell the
  orchestrator a later time.
- Brian (2026-11-13): "API keys added" (bot token and Anthropic key set; the user number stays empty).
- Brian (2026-11-13): "ok" (to the orchestrator's question "How should the bot learn your Telegram user number?"; Default: the bot saves the first sender's number and confirms in Telegram; Brian messages it as soon as it starts). Plan Task 9a.
- 2026-12-17: an auto-build request from the owner through the Telegram bot -> Task R11: Remove a past cardio entry.
