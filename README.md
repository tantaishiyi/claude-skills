# claude-skills

Three Claude Code skills taken from a personal setup where several Claude Code sessions, scheduled tasks and an LLM batch client work side by side on one machine. Two of them coordinate agents that share one browser or cannot reach each other, and the third is a document generator used for real manuscripts.

| Skill | What it does |
|---|---|
| [ieice-paper-docx](ieice-paper-docx/) | Markdown → IEICE technical report (信学技報) two-column .docx and PDF, with the page count and options to fit the page limit |
| [shared-browser-lock](shared-browser-lock/) | Expiring file lock and time-slot table for sessions and scheduled tasks that share one logged-in browser |
| [session-board](session-board/) | Append-only message board with receipts, plus a ledger of finished actions so no agent reminds the user about something already done |

Each folder has a `SKILL.md` (when to use it, how, and what went wrong before) and one Python script. The scripts use only the standard library, except `make_ieice.py`, which needs `python-docx`.

## Install

Copy a skill folder into `~/.claude/skills/` (all projects) or into a project's `.claude/skills/`. Claude Code picks it up from the `description` in `SKILL.md`.

## Self-tests

```bash
pip install python-docx
python ieice-paper-docx/make_ieice.py --selftest
python shared-browser-lock/lock.py --selftest
python session-board/board.py --selftest
```

The self-tests run offline and write only to a temporary folder. PDF export (`make_ieice.py --pdf`) also needs Microsoft Word on Windows or LibreOffice.

複数の Claude Code セッションを並行して使う中で作った Claude Code スキル集です（電子情報通信学会の研究会原稿の作成、共有ブラウザのロック、セッション間の伝言板）。

## License

MIT
