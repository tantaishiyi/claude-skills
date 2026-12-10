---
name: shared-browser-lock
description: Coordinate several Claude Code sessions and scheduled tasks that drive the same real browser (Claude in Chrome) or another single shared resource, with an expiring file lock and a time-slot table. Use before any step that touches the shared browser (posting, uploading, switching accounts, switching which browser the extension controls), when adding a new scheduled task that needs the browser, or when posts land on the wrong account or browser tab groups keep disconnecting.
---

# One browser, many agents

When several sessions and scheduled tasks share one logged-in browser, they break each other in ways that do not raise errors:

- **Account switches are browser-wide.** On sites like X, switching accounts switches every tab. Task A switches to `@alt`, and task B, which believes it is on `@main`, posts to the wrong account.
- **The browser extension controls one browser at a time.** If one session selects a different browser (for example Edge for a work account), every other session's tab group in the first browser disconnects. We saw one such switch make a scheduled job lose its tab group four times; that run finished only one item.
- **Large uploads freeze the browser**, and other tasks using it time out.
- **Background tabs get throttled.** A session that switches away from a tab while waiting for a long answer (for example a chat model generating) can find it stalled.

`lock.py` is a small file lock with expiry. Every session or task takes it before touching the browser and frees it when done.

## Use

```bash
python lock.py take news-digest read-only "read the morning list" --min 20 --wait 8
#   ... use the browser ...
python lock.py free news-digest

python lock.py who                         # who holds it now
python lock.py extend news-digest --min 15 # still working
python lock.py --selftest
```

- `<who>` is the task id, or `<project>-session` for an interactive session. Name the task, not the project: if most tasks belong to one project, a per-project lock lets them all in at once.
- `<account>` is the identity this job will act as. It is printed to anyone who waits.
- `--min` is the expected duration. The lock expires after it, so a crashed session cannot block everyone.
- Exit code 1 means someone else holds it. A scheduled task skips that step and says so in its report. A session waits. Nobody forces it.
- `--name` gives each browser or device its own lock. If the accounts are spread over separate browser profiles, each profile gets its own lock and they can run in parallel. The same lock works for other one-at-a-time resources, for example `--name render` so only one video render runs on the machine.
- Lock files live in `$AGENT_LOCK_DIR` (default `~/.agent-locks`).

## Rules for every agent

1. Take the lock before the first browser action; free it right after the last one. Close only the tabs you opened.
2. **Read back the active account right before every post, upload or comment** (the avatar menu, the profile handle). If it is not the one in your lock, stop.
3. Switching which browser the extension controls also needs the lock, because it disconnects the others. Switch back immediately and free the lock.
4. Switch accounts with the site's own "switch account"; do not log out and back in.
5. Identify browsers by the extension's device id, not by labels like "Browser 2". The labels change when browsers reconnect.
6. A built-in browser pane that is separate from the user's browser does not need this lock.

## Time-slot table

The lock prevents collisions; a timetable prevents waiting. Put the scheduled tasks in fixed slots and leave free windows for interactive sessions. Write the table where every agent reads it (a shared README), and register each new browser task in it before creating the task.

| Time | Who uses the browser |
|---|---|
| 07:15–07:45 | news-digest (read-only) |
| 09:00–10:40 | daily-replies (@alt) |
| 12:40–13:30 | second-account-replies (@second) |
| 13:30–18:00 | **free: interactive sessions** (uploads, one-off jobs) |
| 19:00–20:15 | evening-replies (@main) |
| 20:15–23:30 | free: interactive sessions |

- Scheduled tasks may not start on the minute. In our setup start times varied by up to about 13 minutes, so every slot keeps some slack.
- Long or heavy jobs (big uploads, renders) go in the free windows, with a short `--min`, one item per lock, and they let a higher-priority session go first if it is waiting.
- When a site stops responding inside your slot, free the lock and report it instead of retrying in a loop.
