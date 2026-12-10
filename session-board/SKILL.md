---
name: session-board
description: Leave messages between Claude Code sessions and scheduled tasks that cannot wake each other, track receipts, and keep a shared ledger of things already done so no agent reminds the user about a finished task. Use when one agent needs another project's agent to do something later, when starting work in a multi-session setup (read your messages first), after finishing any one-off action (log it), and before adding a reminder or to-do for the user (search the ledger first).
---

# Board for agents that cannot wake each other

Each Claude Code session is temporary, and sessions in different projects cannot call each other. A plain shared file is enough for them to leave work for each other, as long as everyone writes it the same way. `board.py` holds two append-only JSONL files:

- `messages.jsonl`: **ask** = the recipient has to act and send a receipt; **fyi** = information only, hidden after 3 days.
- `done.jsonl`: one line per finished one-off action (form submitted, reply sent, file archived), with keywords other agents will search for.

## Use

```bash
export BOARD_DIR=~/agent-board          # shared by every session and task

python board.py list research                               # at the start of every session
python board.py send life research "Send the abstract draft by Friday."
python board.py send --fyi teaching all "Deployed version 2."
python board.py done r-1210-150905-life research "Sent it."  # one receipt per handled ask
python board.py send life research "Make it Monday." --replaces r-1210-150905-life

python board.py log teaching "Submitted the November attendance form" --keys attendance,November --ref <link>
python board.py find attendance                             # before adding any reminder
python board.py recent 3

python board.py audit                                       # JSON for a daily triage task
python board.py --selftest
```

Optional `groups.json` in the board directory fixes the group names and their aliases:

```json
{"groups": ["life", "research", "teaching"], "aliases": {"thesis": "research", "class": "teaching"}}
```

## Rules for every agent

1. **Start of session:** `list <your group>`. Handle each ask, then `done <id>` with one line. A message the user must decide goes to the user, with a recommendation, instead of being answered by the agent.
2. **Need something from another group:** `send`. Use `--fyi` for things that need no action (deploy notices). If a new message changes an old one, use `--replaces` so the old one stops waiting.
3. **Finished a one-off action, or the user says "I already did X":** `log` it, with keys someone else would search for (form name, notice number, company, deadline).
4. **Before adding a to-do, reminder or notification for the user:** `find` first. If it is there, do not add it; say "already done (who, when)" instead.
5. Append only. Never edit or delete old lines; corrections are new lines.
6. Something must read the board when nobody opens a session. A daily scheduled task runs `audit` and either handles the open asks or tells the user which group to open.

## Why it is built this way

These came from the first weeks of a hand-written message file:

- **127 messages, 4 receipts.** Without a receipt step, nobody could tell handled from forgotten. Now an ask stays open until someone runs `done`, and `audit` lists the old ones.
- **One group under three names** (`teach`, `teaching`, `class`). Messages to the other spellings were never read. Now names are checked against `groups.json`, and aliases map to one name.
- **10 duplicate ids.** A later line with the same id hid the earlier message. Ids are now generated and checked for uniqueness.
- **A flag became the message body.** A hand-written parser took `--fyi` as the text, and the real text was lost. argparse now handles flags in any position, and empty or flag-like text is refused.
- **A reminder for something already done.** One agent filled in a form; another, reading a notice, told the user to fill it in. That is why the done ledger exists, and why reminders check it first.
- **Old notices piled up.** fyi messages now expire after 3 days, so `list` shows only what still matters.
