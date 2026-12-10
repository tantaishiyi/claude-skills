"""Advisory lock with expiry for one shared resource (a browser, a GPU, a deploy slot) that several
agent sessions and scheduled tasks use.

  python lock.py take <who> <account> ["what for"] [--min 60] [--wait 8] [--name browser]
  python lock.py free <who> [--name browser]
  python lock.py extend <who> [--min 30] [--name browser]
  python lock.py who [--name browser]
  python lock.py --selftest

<who>: a scheduled task's id, or "<project>-session" for an interactive session. Name the task, not the
project: if most tasks belong to one project, a per-project lock lets them all in at once.
<account>: the identity this job will act as (e.g. @main, @alt, read-only). It is shown to whoever waits.
--min: expected duration; the lock expires after it, so a crashed session cannot hold it forever.
--wait: minutes to wait (polling every 30 s) if someone else holds it.
Exit code 0 = ok, 1 = held by someone else: skip the step and report it, or wait. Never force it.
Lock files: $AGENT_LOCK_DIR (default ~/.agent-locks)/<name>.lock. One name per browser or resource.
"""
import argparse
import json
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

FMT = "%Y-%m-%dT%H:%M:%S"


def lock_path(name):
    return Path(os.environ.get("AGENT_LOCK_DIR") or Path.home() / ".agent-locks") / f"{name}.lock"


def read(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except ValueError:  # a broken lock file nobody can claim counts as expired
        return {"who": "?", "account": "?", "note": "unreadable lock file", "until": "2000-01-01T00:00:00"}


def expired(lk):
    try:
        return datetime.now() > datetime.strptime(lk["until"], FMT)
    except (KeyError, TypeError, ValueError):
        return True


def until(minutes):
    return (datetime.now() + timedelta(minutes=minutes)).strftime(FMT)


def show(lk):
    return f"{lk.get('who')} as {lk.get('account')}: {lk.get('note', '')} (since {str(lk.get('since', ''))[11:16]}, until {str(lk.get('until', ''))[11:16]})"


def try_take(p, who, account, note, minutes):
    lk = read(p)
    if lk and expired(lk):
        # ponytail: taking over an expired lock is not atomic; two takers in the same second after expiry
        # could both win. Fine for agents that take a lock every few minutes; use a lock server if not.
        p.unlink(missing_ok=True)
        lk = None
    if lk:
        if lk.get("who") != who:
            return False, lk
        lk.update(account=account, note=note, until=until(minutes))  # same owner taking again = renew
        p.write_text(json.dumps(lk, ensure_ascii=False), encoding="utf-8")
        return True, lk
    new = {"who": who, "account": account, "note": note, "since": datetime.now().strftime(FMT),
           "until": until(minutes), "pid": os.getpid()}
    p.parent.mkdir(parents=True, exist_ok=True)
    try:  # O_EXCL: if two takers arrive at the same instant, only one creates the file
        fd = os.open(p, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False, read(p) or {}
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(new, ensure_ascii=False))
    return True, new


def release(p, who, extend_min=None):
    """Free (or extend) a lock you hold. Returns (ok, message)."""
    lk = read(p)
    if not lk:
        return extend_min is None, "already free"
    if lk.get("who") != who:
        return False, "held by someone else: " + show(lk)
    if extend_min is None:
        p.unlink(missing_ok=True)
        return True, "freed"
    lk["until"] = until(extend_min)
    p.write_text(json.dumps(lk, ensure_ascii=False), encoding="utf-8")
    return True, "extended to " + lk["until"][11:16]


def selftest():
    import tempfile
    p = Path(tempfile.mkdtemp()) / "t.lock"
    assert try_take(p, "a", "@main", "post", 5)[0]
    ok, lk = try_take(p, "b", "@alt", "upload", 5)
    assert not ok and lk["who"] == "a"                                  # someone else holds it
    assert try_take(p, "a", "@alt", "renew", 10)[0] and read(p)["account"] == "@alt"  # owner renews
    assert not release(p, "b")[0] and not release(p, "b", 30)[0]         # only the owner frees or extends
    assert release(p, "a", 30)[0]
    assert release(p, "a")[0] and read(p) is None
    assert not release(p, "a", 30)[0]                                    # cannot extend a free lock
    p.write_text(json.dumps({"who": "crashed", "until": "2000-01-01T00:00:00"}))
    assert try_take(p, "b", "@main", "", 5)[0]                           # expired lock is taken over
    p.write_text("{broken")
    assert try_take(p, "c", "@main", "", 5)[0]                           # unreadable lock counts as expired
    print("selftest ok")


def main():
    if sys.argv[1:] == ["--selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(description="Shared-resource lock for agent sessions")
    ap.add_argument("cmd", choices=["take", "free", "who", "extend"])
    ap.add_argument("who", nargs="?")
    ap.add_argument("account", nargs="?")
    ap.add_argument("note", nargs="?", default="")
    ap.add_argument("--min", type=int, default=60)
    ap.add_argument("--wait", type=float, default=0)
    ap.add_argument("--name", default="browser", help="which resource; one lock per browser or device")
    a = ap.parse_args()
    p = lock_path(a.name)

    if a.cmd == "who":
        lk = read(p)
        print("free" if not lk else ("(expired) " if expired(lk) else "in use: ") + show(lk))
        return 0
    if not a.who:
        sys.exit("give <who>: a task id or '<project>-session'")
    if a.cmd == "take":
        if not a.account:
            sys.exit("give <account>: the identity this job will act as, or read-only")
        deadline = time.time() + a.wait * 60
        while True:
            ok, lk = try_take(p, a.who, a.account, a.note, a.min)
            if ok:
                print("ok, lock taken:", show(lk))
                return 0
            if time.time() >= deadline:
                print("held:", show(lk), "-- do not touch the browser. Skip this step and report it, or wait.")
                return 1
            time.sleep(min(30, max(1, deadline - time.time())))
    ok, msg = release(p, a.who, a.min if a.cmd == "extend" else None)
    print(("ok, " if ok else "") + msg)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
