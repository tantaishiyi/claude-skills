"""Message board and done-ledger for agent sessions that cannot wake each other.

  python board.py send <from> <to[,to]> "text" [--fyi] [--replaces id1,id2]
  python board.py list <group>                  open asks to <group> (or to all) + fyi from the last 3 days
  python board.py done <id> <group> ["note"]    receipt; an ask without one stays open and gets nagged
  python board.py audit                         JSON: open asks per group, duplicate ids, unknown recipients
  python board.py log <group> "what was done" [--keys a,b] [--ref url]
  python board.py find <word> [word ...] [--days 90]
  python board.py recent [days] [group]
  python board.py --selftest

ask = the recipient has to do something and send a receipt. fyi = information only, hidden after 3 days.
Files live in $BOARD_DIR (default ./board): messages.jsonl and done.jsonl, both append-only, plus an
optional groups.json: {"groups": ["life", "research", "teaching"], "aliases": {"thesis": "research"}}.
With groups.json only those names (and "all") are accepted; without it any name is.
"""
import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

FYI_DAYS = 3


def board_dir():
    return Path(os.environ.get("BOARD_DIR") or "board")


def config(d):
    f = d / "groups.json"
    if not f.exists():
        return None, {}
    c = json.loads(f.read_text(encoding="utf-8"))
    return tuple(c["groups"]), {k.lower(): v for k, v in c.get("aliases", {}).items()}


def canon(d, name):
    """Canonical group name, or None. Free-form names drift (teach / teaching / class) and nobody reads the board."""
    groups, aliases = config(d)
    name = str(name).strip()
    if not name:
        return None
    if name == "all" or groups is None:
        return name.lower() if name.isascii() else name
    if name in groups:
        return name
    return aliases.get(name.lower()) or next((g for g in groups if g.lower() == name.lower()), None)


def jsonl(p):
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue  # one broken line must not hide the rest
    return out


def load(d):
    rows, state = [], {}
    for r in jsonl(d / "messages.jsonl"):
        if "text" in r:
            rows.append(r)
        if r.get("status"):
            state[r["id"]] = r["status"]  # later status lines (done, replaced) win
    return rows, state


def append(p, *recs):
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def now():
    return dt.datetime.now().strftime("%Y-%m-%dT%H:%M:%S")


def age_h(r, t):
    try:
        return (t - dt.datetime.fromisoformat(r["ts"])).total_seconds() / 3600
    except (KeyError, ValueError):
        return 0


def need(d, name, what):
    g = canon(d, name)
    if g is None:
        groups, _ = config(d)
        sys.exit(f"unknown {what} '{name}'; known: {', '.join(groups or ())}")
    return g


def send(d, frm, to, text, fyi=False, replaces=()):
    f = need(d, frm, "sender")
    ts = [need(d, t, "recipient") for t in to.split(",")]
    if not text.strip() or text.startswith("--"):  # a flag swallowed as the body once lost several messages
        sys.exit("empty message text (or a flag where the text should be)")
    rows, _ = load(d)
    ids = {r["id"] for r in rows}
    base = f"r-{dt.datetime.now():%m%d-%H%M%S}-{f}"
    rid, n = base, 2
    while rid in ids:  # ids must never collide: a later line with the same id would hide the earlier one
        rid, n = f"{base}-{n}", n + 1
    msg = {"id": rid, "from": f, "to": ",".join(dict.fromkeys(ts)), "ts": now(),
           "kind": "fyi" if fyi else "ask", "status": "fyi" if fyi else "open", "text": text}
    old = [x for x in replaces if x in ids]
    append(d / "messages.jsonl", msg, *({"id": x, "status": "replaced", "by": f, "ts": msg["ts"], "note": "replaced by " + rid} for x in old))
    return rid


def pending(d, me, include_all=True):
    rows, state = load(d)
    t = dt.datetime.now()
    want = {me, "all"} if include_all else {me}
    out = []
    for r in rows:
        to = {canon(d, x) for x in str(r.get("to", "")).split(",")}
        if r.get("from") == me or not (want & to):
            continue
        if (r["kind"] == "ask" and state.get(r["id"]) == "open") or (r["kind"] == "fyi" and age_h(r, t) <= FYI_DAYS * 24):
            out.append(r)
    return out


def done(d, rid, by, note=""):
    b = need(d, by, "group")
    if rid not in {r["id"] for r in load(d)[0]}:
        sys.exit("no such message: " + rid)
    append(d / "messages.jsonl", {"id": rid, "status": "done", "by": b, "ts": now(), "note": note})


def audit(d):
    rows, state = load(d)
    t = dt.datetime.now()
    seen, dup, unknown = set(), set(), []
    for r in rows:
        (dup if r["id"] in seen else seen).add(r["id"])
        if not {canon(d, x) for x in str(r.get("to", "")).split(",")} - {None}:
            unknown.append(r["id"])
    groups = {}
    for g in sorted({x for r in rows for x in str(r.get("to", "")).split(",")} - {"all"}):
        g = canon(d, g)
        asks = [r for r in pending(d, g, include_all=False) if r["kind"] == "ask"] if g else []
        if asks:
            groups[g] = {"open": len(asks), "oldest_h": round(max(age_h(r, t) for r in asks)),
                         "items": [{"id": r["id"], "from": r["from"], "age_h": round(age_h(r, t)), "text": r["text"][:300]} for r in asks]}
    return {"now": now(), "groups": groups, "dup_ids": sorted(dup), "unknown_to": unknown}


def log(d, group, what, keys="", ref=""):
    rec = {"ts": now(), "group": need(d, group, "group"), "what": what,
           "keys": [k.strip() for k in keys.replace("，", ",").split(",") if k.strip()], "ref": ref}
    append(d / "done.jsonl", rec)
    return rec


def find(d, words=(), days=90, group=None):
    since = (dt.datetime.now() - dt.timedelta(days=days)).strftime("%Y-%m-%d")
    hits = [r for r in jsonl(d / "done.jsonl") if r.get("ts", "") >= since and (not group or r.get("group") == group)]
    words = [w.lower() for w in words]
    return [r for r in hits if not words or any(w in " ".join([r["what"], *r.get("keys", []), r.get("ref", "")]).lower() for w in words)]


def fmt_done(r):
    return f"{r['ts'][:16]}  [{r['group']}] {r['what']}" + (f" | {', '.join(r['keys'])}" if r.get("keys") else "") + (f" | {r['ref']}" if r.get("ref") else "")


def selftest():
    import contextlib, io, tempfile
    d = Path(tempfile.mkdtemp())
    (d / "groups.json").write_text(json.dumps({"groups": ["life", "research", "teaching"], "aliases": {"thesis": "research"}}))
    rid = send(d, "life", "thesis", "Please send the abstract draft.")
    assert load(d)[0][0]["to"] == "research"                                   # alias resolved
    assert [r["id"] for r in pending(d, "research")] == [rid] and not pending(d, "life")  # sender does not see its own
    rid2 = send(d, "life", "research", "Same second, different id.")
    assert rid2 != rid
    for bad in (lambda: send(d, "life", "nobody", "x"), lambda: send(d, "life", "research", "--fyi"), lambda: done(d, "r-none", "life")):
        with contextlib.redirect_stderr(io.StringIO()):
            try:
                bad(); raise AssertionError("should have exited")
            except SystemExit:
                pass
    rid3 = send(d, "life", "research", "Ignore the two above; send it Friday.", replaces=[rid, rid2])
    assert [r["id"] for r in pending(d, "research")] == [rid3]                 # replaced asks no longer wait
    done(d, rid3, "research", "sent")
    assert not pending(d, "research")
    send(d, "teaching", "all", "Deployed version 2.", fyi=True)
    old = {"id": "r-old", "from": "teaching", "to": "all", "ts": "2000-01-01T00:00:00", "kind": "fyi", "status": "fyi", "text": "old news"}
    append(d / "messages.jsonl", old)
    assert [r["text"] for r in pending(d, "research")] == ["Deployed version 2."]  # old fyi expired
    send(d, "research", "teaching", "Can you check slide 4?")
    a = audit(d)
    assert a["groups"]["teaching"]["open"] == 1 and "research" not in a["groups"] and not a["dup_ids"], a
    log(d, "teaching", "Submitted the attendance form", keys="attendance form,November")
    assert find(d, ["ATTENDANCE"]) and not find(d, ["invoice"]) and find(d, group="teaching")
    print("selftest ok")


def main():
    if sys.argv[1:] == ["--selftest"]:
        return selftest()
    ap = argparse.ArgumentParser(description="Message board for agent sessions")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("send"); s.add_argument("frm"); s.add_argument("to"); s.add_argument("text")
    s.add_argument("--fyi", action="store_true"); s.add_argument("--replaces", default="")
    s = sub.add_parser("list"); s.add_argument("group")
    s = sub.add_parser("done"); s.add_argument("id"); s.add_argument("group"); s.add_argument("note", nargs="?", default="")
    sub.add_parser("audit")
    s = sub.add_parser("log"); s.add_argument("group"); s.add_argument("what"); s.add_argument("--keys", default=""); s.add_argument("--ref", default="")
    s = sub.add_parser("find"); s.add_argument("words", nargs="+"); s.add_argument("--days", type=int, default=90)
    s = sub.add_parser("recent"); s.add_argument("days", nargs="?", type=int, default=3); s.add_argument("group", nargs="?")
    a = ap.parse_args()
    d = board_dir()

    if a.cmd == "send":
        print(send(d, a.frm, a.to, a.text, a.fyi, [x for x in a.replaces.split(",") if x]))
    elif a.cmd == "list":
        me = need(d, a.group, "group")
        rows = pending(d, me)
        for r in rows:
            print(f"[{r['id']}]{' (fyi)' if r['kind'] == 'fyi' else ''} from {r['from']}: {r['text']}")
        if any(r["kind"] == "ask" for r in rows):
            print(f'When one is handled: board.py done <id> {me} "one-line note"')
        if not rows:
            print("No messages for you.")
    elif a.cmd == "done":
        done(d, a.id, a.group, a.note); print("ok", a.id)
    elif a.cmd == "audit":
        print(json.dumps(audit(d), ensure_ascii=False, indent=1))
    elif a.cmd == "log":
        print(fmt_done(log(d, a.group, a.what, a.keys, a.ref)))
    else:
        hits = find(d, a.words, a.days) if a.cmd == "find" else find(d, days=a.days, group=a.group)
        print("\n".join(map(fmt_done, hits)) or "(nothing)")


if __name__ == "__main__":
    sys.exit(main())
