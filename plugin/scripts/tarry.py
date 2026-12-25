#!/usr/bin/env python3
"""tarry.py - the engine behind Tarry, a project plan that lives in Claude.

A plan is a folder:
    TARRY.md          how this team works, in prose
    log/<who>.jsonl   every change ever made, one JSON object per line, append-only

One log entry sets fields on one thing (a project, task, person, note or the plan itself):
    {"t": when, "w": who, "tx": change id, "n": position in it, "k": kind, "id": thing, "f": {field: value}}
The newest entry wins, field by field, so two people can work at once and the logs merge by themselves.

Dates are worked out, not typed. A task has a promise (`due`) and a forecast (computed from work left, what it waits
for, who is away and which days are worked). app/core.js computes the same forecast for the live page; tests/ keeps them equal.

Standard library only. No network access. Python 3.8+.
"""
import argparse, collections, contextlib, difflib, functools, hashlib, io, json, os, re, secrets, shutil, sys, unicodedata
from datetime import date, datetime, timedelta, timezone

VERSION = "0.6.0"
HERE = os.path.dirname(os.path.abspath(__file__))
ALPHA = "23456789abcdefghjkmnpqrstvwxyz"
STATUS = ("todo", "doing", "waiting", "done")
SAY = {"todo": "To do", "doing": "Doing", "waiting": "Waiting", "done": "Done"}
ALIAS = {"to do": "todo", "not started": "todo", "open": "todo", "backlog": "todo", "in progress": "doing", "started": "doing", "working on it": "doing", "wip": "doing", "active": "doing",
         "blocked": "waiting", "stuck": "waiting", "on hold": "waiting", "paused": "waiting", "complete": "done", "completed": "done", "finished": "done", "closed": "done"}
FIELDS = {
    "plan": {"name": "s", "week": "week", "holidays": "days", "tz": "s"},
    "person": {"name": "s", "email": "s", "role": "s", "off": "ranges", "gone": "d"},
    "project": {"name": "s", "goal": "s", "due": "d", "owner": "id", "status": ("active", "paused", "done")},
    "task": {"title": "s", "project": "id", "section": "s", "status": STATUS, "owner": "id", "start": "d", "due": "d", "days": "n", "lead": "n", "left": "n", "left_at": "d", "after": "ids", "parent": "id",
             "prio": ("high", "low"), "every": "every", "ends": "d", "done_at": "d", "begun": "d", "until": "d", "waiting_on": "s", "notes": "s", "word": "id", "with": "crew"},
    "note": {"on": "id", "text": "s", "said_by": "s", "said_at": "d"},
}
NAME = {"project": "name", "person": "name", "task": "title", "plan": "name", "note": "text"}
STAMP = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z\Z", re.A)
DAY = re.compile(r"^\d{4}-\d\d-\d\d\Z", re.A)
EVERY = re.compile(r"^[1-9]\d?[dwm]\Z", re.A)
GAP = re.compile(r"^(start)?([+-]\d{1,3}[dc])?\Z", re.A)  # field gap:<id>, for a link in `after`: +2d working days, +2c calendar days, -3d an overlap, start+5d from the other's start
GAP_SAID = re.compile(r"^(?P<name>.*?)(?P<head>\s+start)?(?:(?:\s+(?=-)|\s*(?=\+))(?P<sign>[+-])\s*(?P<n>\d+(?:\.\d+)?)\s*(?P<cal>calendar\s+|working\s+)?(?P<unit>d|days?|w|weeks?|h|hrs?|hours?|m|mins?|minutes?|months?))?\s*\Z", re.A | re.I | re.S)
OWN = re.compile(r"^status:w_[0-9a-z]{1,40}\Z", re.A)  # a status of the team's own, on the plan: [name, kind, place]. A task in it has the kind in `status` and w_... in `word`
SHIFT = re.compile(r"^([+-]?) *(\d{1,3}) *(calendar +|working +)?(d|days?|w|weeks?)\Z", re.A)  # how far a date moves from where it is
CONTROL = re.compile("[\x00-\x08\x0b-\x1f\x7f\ud800-\udfff]")  # nothing a person types; some of it can rewrite a terminal
EPOCH = date(1970, 1, 1).toordinal()
FAR = 3660  # working days we are willing to look ahead


class Stop(Exception):
    """A request that can't be carried out as asked. Nothing was saved."""


# ---------------------------------------------------------------- small helpers

@functools.lru_cache(maxsize=200000)
def fold(s):
    return " ".join("".join(x for x in unicodedata.normalize("NFKD", str(s).lower()) if not unicodedata.combining(x)).split())


def new_id(p):
    return p + "_" + "".join(secrets.choice(ALPHA) for _ in range(9))


def num(iso):
    """A day as a number, so dates can be added up. None for anything that isn't a real day from 1970 to 2199."""
    if not (isinstance(iso, str) and DAY.match(iso) and "1970" <= iso[:4] < "2200"):
        return None
    try:
        return date.fromisoformat(iso).toordinal() - EPOCH
    except ValueError:
        return None


def iso(n):
    return None if n is None else date.fromordinal(n + EPOCH).isoformat()


def nice(n, today=None):
    if n is None:
        return "no date"
    if today is not None and 0 <= n - today <= 1:
        return ("today", "tomorrow")[n - today]
    d = date.fromordinal(n + EPOCH)
    s = d.strftime("%a %b ") + str(d.day)
    return s if today is None or abs(n - today) < 300 else s + d.strftime(" %Y")


def many(n, one, more=None):
    return "%d %s" % (n, one if n == 1 else more or one + "s")


def clean(kind, field, v):
    """The value if this field can hold it, else None. Other people and programs write logs too, so this is asked on the way in. core.js has the same rules."""
    if field == "deleted":
        return v if isinstance(v, bool) else None
    if field.startswith("x:"):
        return v if isinstance(v, str) and v and len(v) <= 5000 else None
    if field.startswith("gap:"):
        return v if kind == "task" and isinstance(v, str) and v and GAP.match(v) else None
    if kind == "plan" and OWN.match(field):
        return v if (isinstance(v, list) and len(v) == 3 and isinstance(v[0], str) and 0 < len(v[0]) <= 60 and isinstance(v[1], str) and v[1] in STATUS
                     and isinstance(v[2], (int, float)) and not isinstance(v[2], bool) and 0 <= v[2] <= 1000) else None
    ty = FIELDS[kind].get(field)
    if isinstance(ty, tuple):
        return v if v in ty and isinstance(v, str) else None
    if ty in ("s", "id"):
        return v if isinstance(v, str) and v and len(v) <= 20000 else None
    if ty == "d":
        return v if num(v) is not None else None
    if ty == "n":
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 2000 else None
    if ty == "every":
        return v if isinstance(v, str) and EVERY.match(v) else None
    if not isinstance(v, list) or not v:
        return None
    if ty == "ids":
        return v if all(isinstance(x, str) and x for x in v) else None
    if ty == "days":
        return v if all(num(x) is not None for x in v) else None
    if ty == "week":
        return v if all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 6 for x in v) else None
    if ty == "crew":  # who helps the owner, and how much of each day: [[person, percent]]
        return v if all(isinstance(x, list) and len(x) == 2 and isinstance(x[0], str) and x[0] and isinstance(x[1], (int, float)) and not isinstance(x[1], bool) and 0 < x[1] <= 100 for x in v) else None
    if ty == "ranges":
        return v if all(isinstance(x, list) and len(x) == 2 and num(x[0]) is not None and num(x[1]) is not None and x[0] <= x[1] for x in v) else None
    return None


def sound(e):
    return (isinstance(e, dict) and isinstance(e.get("t"), str) and bool(STAMP.match(e["t"])) and all(isinstance(e.get(k), str) and 0 < len(e[k]) <= 200 for k in ("w", "tx", "id"))
            and isinstance(e.get("n"), int) and not isinstance(e["n"], bool) and e["n"] >= 0 and isinstance(e.get("k"), str) and e["k"] in FIELDS and isinstance(e.get("f"), dict))


# ---------------------------------------------------------------- state

class State(dict):
    """Everything there is, by id. Remembers what was worked out from it until something changes, so that big plans stay quick.
    Put a new thing in to change it; never alter one in place."""

    def __init__(self, xs=()):
        super().__init__(xs)
        self.kinds, self.memo = {}, {}
        for i, x in self.items():
            self.kinds.setdefault(x["k"], {})[i] = x

    def __setitem__(self, i, x):
        super().__setitem__(i, x)
        self.kinds.setdefault(x["k"], {})[i] = x
        self.memo = {}

    def once(self, key, make):
        if key not in self.memo:
            self.memo[key] = make()
        return self.memo[key]


def lay(x, e):
    """Put one entry's fields on a thing. A gap lives and dies with its link: taken off by anybody, in any order, it doesn't come back when the link does."""
    k, fs, old = e["k"], e["f"], x["f"]
    had = old.get("after") or ()
    if "status" in fs and "word" in old and "word" not in fs and (fs["status"] is None or fs["status"] in STATUS) and (fs["status"] or "todo") != st(x):
        del old["word"]  # written by an older page or script, which doesn't know the word is there
    for f, v in fs.items():
        if v is None:
            old.pop(f, None)
        elif clean(k, f, v) is not None:
            old[f] = v
    if k == "task" and ("after" in fs or any(f.startswith("gap:") for f in fs)):
        for f in [f for f in old if f.startswith("gap:") and (f[4:] not in (old.get("after") or ()) or (f[4:] not in had and f not in fs))]:
            del old[f]


def replay(events):
    """Everything there is, from the log. {id: {id, k, f, t: created, u: updated, by, pos}}"""
    S = {}
    for e in events:
        x = S.get(e["id"])
        if x is None:
            x = S[e["id"]] = {"id": e["id"], "k": e["k"], "f": {}, "t": e["t"], "u": e["t"], "by": e["w"], "pos": len(S)}
        if x["k"] != e["k"]:
            continue
        x["u"] = e["t"]
        lay(x, e)
    return State(S)


def live(S, kind):
    return S.once(kind, lambda: [x for x in S.kinds.get(kind, {}).values() if not x["f"].get("deleted")])


def grouped(S, kind, field):
    """What is live of a kind, by one of its fields: the tasks of each project, the notes on each thing."""
    def make():
        out = {}
        for x in live(S, kind):
            out.setdefault(x["f"].get(field), []).append(x)
        return out
    return S.once((kind, field), make)


def tasks_of(S, pid):
    return grouped(S, "task", "project").get(pid, [])


def parts_of(S, tid):
    return [t for t in grouped(S, "task", "parent").get(tid, []) if t["id"] != tid]


def label(x):
    return x["f"].get(NAME[x["k"]]) or "(untitled)"


def st(t):
    return t["f"].get("status", "todo")


def stages(S):
    """Every status in order: the four, and the team's own among them. The four sit at 1 to 4. [{id, name, kind, place}]"""
    def make():
        p = S["plan"]["f"] if "plan" in S and S["plan"]["k"] == "plan" else {}
        out = [{"id": s, "name": SAY[s], "kind": s, "place": n} for n, s in enumerate(STATUS, 1)] + [{"id": f[7:], "name": v[0], "kind": v[1], "place": v[2]} for f, v in p.items() if f.startswith("status:")]
        return sorted(out, key=lambda s: (s["place"], s["id"] not in STATUS, s["id"]))
    return S.once("stages", make)


def stage(S, t):
    """Where a task stands: the team's own status if its word names one of the right kind, else the plain one. So a word can never contradict the kind."""
    k, w = st(t), t["f"].get("word")
    return next((s for s in stages(S) if s["id"] == w and s["kind"] == k), None) or next(s for s in stages(S) if s["id"] == k)


def word(S, t):
    """The team's own word for where it stands, or None."""
    s = stage(S, t) if "word" in t["f"] else None
    return s["name"] if s and s["id"] not in STATUS else None


def helpers(S, t):
    """Who else is on a task besides its owner, once each: [(person, percent of the day)]."""
    out = {}
    for i, n in t["f"].get("with") or ():
        if i != t["f"].get("owner") and i not in out and i in S and S[i]["k"] == "person" and not S[i]["f"].get("deleted"):
            out[i] = n
    return list(out.items())


def on_it(S, t):
    return [t["f"].get("owner")] + [i for i, _ in helpers(S, t)]


class Calendar:
    """Which days get worked: the team's week and holidays, and each person's time away."""

    def __init__(self, S):
        p = S["plan"]["f"] if "plan" in S and S["plan"]["k"] == "plan" else {}
        self.week = set(p.get("week") or (0, 1, 2, 3, 4))
        self.closed = {num(x) for x in p.get("holidays") or ()}
        self.off = {x["id"]: [(num(a), num(b)) for a, b in x["f"].get("off") or ()] for x in live(S, "person")}
        self.gone = {x["id"]: num(x["f"]["gone"]) for x in live(S, "person") if x["f"].get("gone")}

    def free(self, d, who):
        return (d + 3) % 7 in self.week and d not in self.closed and not any(a <= d <= b for a, b in self.off.get(who, ()))

    def there(self, d, who):
        """Free, and not after their last day. The forecast doesn't ask this: it takes it that somebody takes the work over."""
        return self.free(d, who) and d <= self.gone.get(who, d)

    def step(self, d, who, way=1):
        """The first working day from d on, or back."""
        for _ in range(FAR):
            if self.free(d, who):
                return d
            d += way
        return d

    def span(self, d, n, who, way=1):
        """The last day of n days' work that begins on d; the first, going back."""
        d = self.step(d, who, way)
        for _ in range(int(n) - 1):
            d = self.step(d + way, who, way)
        return d

    def count(self, a, b, who):
        return sum(self.free(d, who) for d in range(a, min(b, a + FAR) + 1))


@functools.lru_cache(maxsize=4096)
def gap_of(g):
    """(from the start and not the end, days, by the calendar) of a gap as it is stored."""
    head, by = GAP.match(g).groups()
    return bool(head), int(by[:-1]) if by else 0, bool(by) and by[-1] == "c"


def opens(cal, r, g, size):
    """The first day a link with a gap lets the next task start. `r` is the forecast of the one before; `size` is 0 for a milestone, which falls on the day the wait ends.
    Working days are the team's: a gap is nobody's work."""
    head, n, by_cal = gap_of(g)
    d = r["s"] if head else r["f"]
    if by_cal:
        d += n
    elif n > 0:
        d = cal.span(d, n + 1, None) if head else cal.span(d + 1, n, None)
    elif n < 0:
        d = cal.span((d if head else cal.step(d, None, -1)) - 1, -n, None, -1)
    return d if head else d + size


def gap_stored(head, sign, n, by_cal):
    return ("start" if head else "") + ("%s%d%s" % (sign, n, "c" if by_cal else "d") if n else "")


def gap_short(g):
    """A gap as it is written after a name: +2d, +2 calendar days, start +5d."""
    head, n, by_cal = gap_of(g)
    return " ".join(filter(None, ("start" if head else "", ("%+d calendar day%s" % (n, "" if abs(n) == 1 else "s") if by_cal else "%+dd" % n) if n else "")))


def gap_says(g, name):
    """A gap in words: 2 calendar days after Plaster ends."""
    head, n, by_cal = gap_of(g)
    return "%s %s %s" % (many(abs(n), "calendar day" if by_cal else "working day") + (" after" if n > 0 else " before") if n else "when", name, "starts" if head else "ends")


def tied(S, t, d):
    """The name of a task that `t` waits for, with the gap if there is one."""
    g = t["f"].get("gap:" + d)
    return label(S[d]) + (" " + gap_short(g) if g else "")


def waits(S):
    """What each task waits for: its own links, and those of anything it is part of. (ids by task, parts by task, gaps by task and id where there are any: a link met twice has both)"""
    return S.once("waits", lambda: _waits(S))


def _waits(S):
    T = {t["id"]: t for t in live(S, "task")}
    kids, out, gaps = {}, {}, {}
    for t in T.values():
        p = t["f"].get("parent")
        if p in T and p != t["id"]:
            kids.setdefault(p, []).append(t["id"])
    for i in T:
        xs, j, seen, with_gap = [], i, {}, False
        while j in T and j not in seen:
            seen[j] = True
            f = T[j]["f"]
            xs += [d for d in f.get("after") or () if d in T and d != i and d not in xs]
            with_gap = with_gap or any(k.startswith("gap:") for k in f)
            j = f.get("parent")
        out[i] = xs
        if with_gap:
            gaps[i] = {d: [T[j]["f"].get("gap:" + d, "") for j in seen if d in (T[j]["f"].get("after") or ())] for d in xs}
    return out, kids, gaps


def holds(S):
    """What each task may not start before, and until when it is waiting: its own days, or those of what it is part of. {task id: (start, until)}"""
    return S.once("holds", lambda: _holds(S))


def _holds(S):
    T, out = {t["id"]: t for t in live(S, "task")}, {}
    for i in T:
        start, until, j, seen = None, None, i, set()
        while j in T and j not in seen:
            seen.add(j)
            f, state = T[j]["f"], st(T[j])
            if state != "done" and start is None:
                start = num(f.get("start"))
            if state == "waiting" and num(f.get("until")) is not None:
                until = max(num(f["until"]), until or 0)
            j = f.get("parent")
        out[i] = start, until
    return out


def up(n):
    return int(-(-n // 1))


def forecast(S, today):
    """The plan as it stands, and in `soon` the earliest last day each task could have if nobody waited for a promised date."""
    return S.once(("forecast", today), lambda: _both(S, today))


def _both(S, today):
    F, soon = _forecast(S, today, False), _forecast(S, today, True)
    for i, r in F.items():
        r["soon"] = soon[i]["f"]
        for k in ("by", "at", "gap"):
            r[k + "_soon"] = soon[i][k]
    return F


def _forecast(S, today, asap):
    """When everything really happens. {task id: {s, f: first and last day, why, by, late, est, eff}}
    `why` is what set the start: today, start (not before), dep, due (no start given and there is room, so it sits at its promise), until, begun, or done; `by` is the task it waited for.
    `at` is the task that set the first day, when that isn't what set the last: a part of it, or a link; `gap` is the gap on that link, or "part".
    Parts are inside the task they belong to. If that task has a size of its own, it is the size of the whole, so the parts are not added on top of it."""
    cal, T = Calendar(S), {t["id"]: t for t in live(S, "task")}
    (after, kids, gaps), held, out, busy = waits(S), holds(S), {}, set()
    wanted = {d for t in T.values() for d in t["f"].get("after") or ()}  # something that others wait for has a place in the plan, even with no date of its own
    size, did = {}, {}  # days of work in each task with its parts, and how many of them are behind us

    def needs(i):
        return after[i] + kids.get(i, [])

    def links(i, size):
        """The first day each thing it waits for lets it start: (day, task, gap). Finished work holds nothing up, but paint still has to dry."""
        for d in after[i]:
            for g in gaps[i][d] if i in gaps else ("",):
                if d in out and (g or st(T[d]) != "done"):
                    yield opens(cal, out[d], g, size) if g else out[d]["f"] + size, d, g

    def since(i):
        """The same for time that passes by the calendar. The day after finished work is known, and it stays that day; what is only expected can't have let it begin before today."""
        for d in after[i]:
            for g in gaps[i][d] if i in gaps else ("",):
                if d in out:
                    x, f = opens(cal, out[d], g, 1) if g else out[d]["f"] + 1, T[d]["f"]
                    over = st(T[d]) == "done"
                    known = num(f.get("done_at")) is not None if over else st(T[d]) == "doing" and g[:5] == "start"
                    yield x if known else today if over and not g else max(x, today), d, g

    def work(i):
        t = T[i]["f"]
        who, state = t.get("owner"), st(T[i])
        due, start = num(t.get("due")), num(t.get("start"))
        mine = [k for k in kids.get(i, ()) if k in out and out[k]["dated"]]
        opened = [k for k in mine if st(T[k]) != "done"]
        last, first = max(opened, key=lambda k: out[k]["f"], default=None), min(opened, key=lambda k: out[k]["s"], default=None)
        inside, behind = sum(size[k] for k in mine), sum(did[k] for k in mine)
        sized = "days" in t or "left" in t or "lead" in t
        r = {"s": None, "f": None, "why": "today", "by": None, "at": None, "gap": "", "est": sized or last is not None, "dated": True}
        if state == "done":
            f = num(t.get("done_at"))
            f = today if f is None else f
            r.update(s=min(num(t.get("begun")) if t.get("begun") else f, f), f=f, why="done", eff=0)
        elif last is not None and not sized:  # a heading for its parts
            r.update(s=out[first]["s"], f=max(out[last]["f"], today), why="dep", by=last, at=first, gap="part", eff=0)
            for x, d, _ in links(i, 0):
                if x > r["f"]:
                    r.update(f=x, by=d)
        else:
            n = t.get("days")
            if n is None:
                n = max(1, cal.count(start, due, who)) if start is not None and due is not None and start <= due else 1
            lead = max(1, up(t["lead"])) if t.get("lead") else 0  # time that passes by the calendar, whoever is there: a printer, a permit
            if state != "doing" and "left" in t:
                n = t["left"]
            elif state != "doing" and n and behind:
                n = round(max(0, n - behind), 6)
            if state == "doing":
                s = num(t.get("begun"))
                s = today if s is None or s > today else s
                if "left" in t:
                    b = num(t.get("left_at"))
                    b = max(today if b is None else b, start or 0)
                    f = cal.span(b, up(t["left"]), who) if t["left"] else b
                    r["eff"] = t["left"]
                elif lead:
                    f, r["eff"] = max(s, start or 0) + lead - 1, 0
                elif "days" not in t and due is not None:
                    f, r["eff"] = max(due, start or 0), 1
                else:
                    f, r["eff"] = cal.span(max(s, start or 0), up(n), who) if n else max(s, start or 0), t.get("days", 1)
                r.update(s=s, f=max(f, today if lead and "left" not in t else cal.step(today, who)), why="begun")
            else:
                size1 = 1 if n or lead else 0  # a milestone falls on the day the work before it ends
                s, (begin, until), xs = today, held[i], links(i, size1)
                began = told = None
                if lead:  # a printer needs nobody here to begin: the time counts from when what it waits for let it, and not from today over and over
                    if state == "waiting":
                        began, told = num(t.get("begun")), num(t.get("until"))
                    if told is not None:  # the day they said it would be here, so its end; only what it is part of can still hold its start
                        until = held.get(t.get("parent"), (None, None))[1]
                    until = None if until is None else max(until, today)
                    xs = list(since(i))
                    if began is not None and began <= today:
                        r["why"], s, begin, until, xs = "begun", began, None, None, []
                    elif begin is not None or until is not None or xs:
                        s = -1
                if begin is not None and begin > s:
                    s, r["why"] = begin, "start"
                if until is not None and until > s:
                    s, r["why"] = until, "until"
                for x, d, g in xs:
                    if x > s:
                        s, r["why"], r["by"], r["gap"] = x, "dep", d, g
                if told is not None and r["why"] != "today" and told < s:
                    told = None  # it can't even begin by then, so what they said no longer holds
                if told is None and r["why"] != "begun" and due is not None and start is None and not asap:
                    b = cal.step(due - lead + 1, None, -1) if lead else cal.span(due, up(n), who, -1) if n else due
                    if b > s:
                        s, r["why"], r["by"], r["gap"] = b, "due", None, ""
                if told is not None:
                    f = max(told, today)
                    s, r["why"], r["by"], r["gap"] = min(cal.step(s, None), f), "until", None, ""
                elif lead:
                    s = s if r["why"] == "begun" else cal.step(s, None)
                    f = max((max(s, start or 0) if r["why"] == "begun" else s) + lead - 1, today)
                elif n:
                    s = cal.step(s, who)
                    f = cal.span(s, up(n), who)
                else:
                    f = s
                r.update(s=s, f=f, eff=0 if lead else t.get("days", 1) if "left" not in t else t["left"])
                r["at"] = r["by"]
            if last is not None:  # its size is for the whole of it, parts and all: it ends when that is up and every part is done
                if out[first]["s"] < r["s"]:
                    r.update(s=out[first]["s"], at=first, gap="part")
                if out[last]["f"] > r["f"]:
                    r.update(f=out[last]["f"], why="dep", by=last)
            if mine:  # the parts are counted by themselves, for whoever does them
                r["eff"] = max(0, r["eff"] - (sum(size[k] - did[k] for k in mine) if "left" in t else inside))
            if state == "doing" and "left" not in t:  # what is behind us is no work any more
                r["eff"] = min(r["eff"], cal.count(max(r["s"], today), r["f"], who))
        size[i] = 0 if t.get("lead") else max(t["days"], inside) if "days" in t else inside if mine else 1
        did[i] = size[i] if state == "done" else min(size[i], behind) if mine else max(0, size[i] - cal.count(max(r["s"], today), r["f"], who)) if state == "doing" else 0
        r["dated"] = state == "done" or due is not None or held[i][0] is not None or r["est"] or r["why"] != "today" or bool(needs(i)) or i in wanted
        r["late"] = due is not None and r["f"] > due
        out[i] = r

    for i in sorted(T):  # depth first, without recursion; a loop that two people made between them is cut where it is found
        stack, more = [i], {}
        while stack:
            j = stack[-1]
            if j in out:
                stack.pop()
                busy.discard(j)
                continue
            busy.add(j)
            if j not in more:
                more[j] = iter(needs(j))
            todo = next((d for d in more[j] if d not in out and d not in busy), None)
            if todo is None:
                work(j)
            else:
                stack.append(todo)
    return out


def loop(S, start):
    """A task that ends up waiting for itself, as the path round, or None."""
    T = S.kinds.get("task", {})
    if start not in T or T[start]["f"].get("deleted"):
        return None
    if start in (T[start]["f"].get("after") or ()) or T[start]["f"].get("parent") == start:
        return [start, start]
    prev, todo = {}, [start]
    while todo:
        i = todo.pop()
        need, j, seen = [], i, set()
        while j in T and j not in seen and not T[j]["f"].get("deleted"):  # its own links, and those of anything it is part of
            seen.add(j)
            need += [d for d in T[j]["f"].get("after") or () if d != i and d in T and not T[d]["f"].get("deleted")]
            j = T[j]["f"].get("parent")
        for d in need + [k["id"] for k in parts_of(S, i)]:
            if d == start:
                path = [i]
                while path[-1] != start:
                    path.append(prev[path[-1]])
                return [start] + path[:-1] + [start] if path[-1] == start and len(path) > 1 else [start, start]
            if d not in prev:
                prev[d] = i
                todo.append(d)
    return None


def knot(S, i):
    """The same for a task and everything that is part of it: what a heading waits for, its parts wait for."""
    todo, seen = [i], set()
    while todo:
        j = todo.pop()
        path = loop(S, j)
        if path:
            return path
        seen.add(j)
        todo += [k["id"] for k in parts_of(S, j) if k["id"] not in seen]
    return None


def looped(S):
    """Tasks that may be in a loop: what is left after taking away, over and over, whatever waits for nothing."""
    after, kids, _ = waits(S)
    need = {i: set(xs) | set(kids.get(i, ())) for i, xs in after.items()}
    back = {}
    for i, xs in need.items():
        for d in xs:
            back.setdefault(d, []).append(i)
    ready = [i for i, xs in need.items() if not xs]
    while ready:
        d = ready.pop()
        for i in back.get(d, ()):
            need[i].discard(d)
            if not need[i]:
                ready.append(i)
    return {i for i, xs in need.items() if xs} | {t["id"] for t in live(S, "task") if t["f"].get("parent") == t["id"] or t["id"] in (t["f"].get("after") or ())}


def project_end(S, F, pid):
    """(last day, the task that finishes last) of a project's open work."""
    xs = [t for t in tasks_of(S, pid) if st(t) != "done" and F[t["id"]]["dated"]]
    return max(((F[t["id"]]["f"], F[t["id"]]["late"], t["pos"], t["id"]) for t in xs), default=(None, 0, 0, None))[::3]


def behind(S, i):
    """Everything that comes after a task, however far on. A heading waits for what its parts wait for. An overlap may come before it, so that isn't after it."""
    def make():
        after, kids, gaps = waits(S)
        out = {}
        for j, xs in after.items():
            for d in [d for d in xs if j not in gaps or any(gap_of(g)[1] >= 0 for g in gaps[j][d])] + ([] if {"days", "left", "lead"} & set(S[j]["f"]) else kids.get(j, [])):
                out.setdefault(d, []).append(j)
        return out
    back, seen, todo = S.once("back", make), set(), [i]
    while todo:
        for j in back.get(todo.pop(), ()):
            if j not in seen:
                seen.add(j)
                todo.append(j)
    return seen


def kept(S, F, p):
    """The milestone that a project's promise is about, if all that runs past the day is work that waits for it: the dinner is on the day, the thank-you notes come after. Else None."""
    due, ts = num(p["f"].get("due")), tasks_of(S, p["id"])
    over = {t["id"] for t in ts if st(t) != "done" and F[t["id"]]["dated"] and due is not None and F[t["id"]]["f"] > due}
    return next((t for t in ts if over and t["f"].get("days") == 0 and not t["f"].get("lead") and num(t["f"].get("due")) == due and F[t["id"]]["f"] <= due and over <= behind(S, t["id"])), None)


def beyond(S, F, p):
    """What has no part in a project's promise: the work that comes after the event it is about."""
    event = kept(S, F, p)
    return behind(S, event["id"]) if event else set()


def spare(S, F, p):
    """Working days between the earliest everything in the project could be finished and the promise. Below zero is late, in plain days."""
    due, xs = num(p["f"].get("due")), [t for t in tasks_of(S, p["id"]) if st(t) != "done" and F[t["id"]]["dated"]]
    if due is None or not xs:
        return None
    later = beyond(S, F, p)
    xs = [t for t in xs if t["id"] not in later]
    end = max((F[t["id"]]["soon"] for t in xs), default=due)
    return due - end if end > due else S.once("calendar", lambda: Calendar(S)).count(end + 1, due, None)


def chain(S, F, tid):
    """What the date rests on, first cause first."""
    path, end, head = [], "_soon" if tid and F[tid]["why"] == "due" else "", False  # head: it is the first day of this one that counts, not the last
    while tid and tid not in path:
        path.append(tid)
        r = F[tid]
        tid, gap = r[("at" if head else "by") + end], r["gap" + end]
        head = tid == r["at" + end] and (gap.startswith("start") or head and gap == "part")
    return path[::-1]


def ripple(S0, F0, S1, F1):
    """What a change did to everybody else's dates."""
    T1 = {t["id"]: t for t in live(S1, "task")}
    moved = [(i, F0[i]["f"], F1[i]["f"]) for i, t in T1.items() if i in F0 and st(t) != "done" and st(S0[i]) != "done" and F1[i]["dated"] and F0[i]["f"] != F1[i]["f"]]
    ends = []
    for p in live(S1, "project"):
        a = project_end(S0, F0, p["id"])[0] if p["id"] in S0 else None
        b = project_end(S1, F1, p["id"])[0]
        due = num(p["f"].get("due"))
        x, y = spare(S0, F0, S0[p["id"]]) if p["id"] in S0 else None, spare(S1, F1, p)
        if a is not None and b is not None and (a != b or (y is not None and x != y)):
            ends.append((p, a, b, due, x, y))
    return moved, [i for i, _, _ in moved if F1[i]["late"] and not F0[i]["late"]], ends


def undated(S):
    """Open work that could be done at any time: no date on it, on what it is part of or on its project, no link either way, and not under way.
    The forecast puts it down for today, which says nothing about when it will be done."""
    def make():
        (after, _, _), held, T = waits(S), holds(S), {t["id"]: t for t in live(S, "task")}
        wanted, out = {d for xs in after.values() for d in xs}, set()
        for i, t in T.items():
            j, seen, fixed = i, set(), bool(after[i]) or held[i] != (None, None)
            while j in T and j not in seen and not fixed:
                seen.add(j)
                p = S.get(T[j]["f"].get("project"))
                fixed = "due" in T[j]["f"] or j in wanted or st(T[j]) == "doing" or bool(p) and p["k"] == "project" and not p["f"].get("deleted") and "due" in p["f"]
                j = T[j]["f"].get("parent")
            if not fixed and st(t) != "done":
                out.add(i)
        return out
    return S.once("undated", make)


def worked(cal, r, t, today):
    """The days from today on that a task is worked: its owner's."""
    return [d for d in range(max(r["s"], today), min(r["f"], today + FAR) + 1) if cal.free(d, t["f"].get("owner"))]


def anytime(S, F):
    """Per person, the work in `undated`, which belongs to no week."""
    out = {}
    for t in live(S, "task"):
        r = F[t["id"]]
        if t["id"] in undated(S) and r["dated"] and r["eff"] and not paused(S, t):
            for i, n in [(t["f"].get("owner"), 100)] + helpers(S, t):
                if i in S and S[i]["k"] == "person" and not S[i]["f"].get("deleted"):
                    x = out.setdefault(i, {"work": 0, "tasks": []})
                    x["work"] += r["eff"] * n / 100
                    x["tasks"].append(t["id"])
    return out


def loads(S, F, today, weeks=6):
    """Per person, per week: days of work against days there. Work is spread evenly over the days a task spans, the owner's days.
    A helper has their share of each of those days that they are there for: help that is away is less help, not later help. Work that has no date is in `anytime`."""
    cal = Calendar(S)
    mon = today - (today + 3) % 7
    out = {p["id"]: [{"week": mon + 7 * w, "work": 0.0, "room": sum(cal.there(d, p["id"]) for d in range(max(today, mon + 7 * w), mon + 7 * w + 7)), "tasks": [], "guessed": 0} for w in range(weeks)] for p in live(S, "person")}
    for t in live(S, "task"):
        r, who = F[t["id"]], t["f"].get("owner")
        if st(t) == "done" or not r["dated"] or not r["eff"] or paused(S, t) or t["id"] in undated(S):
            continue
        ds, more = worked(cal, r, t, today) or [r["f"]], helpers(S, t)
        for d in ds:
            w = (d - mon) // 7
            if 0 <= w < weeks:
                for i, n in ([(who, 100)] if who in out else []) + [x for x in more if cal.there(d, x[0])]:
                    x = out[i][w]
                    x["work"] += r["eff"] / len(ds) * n / 100
                    if t["id"] not in x["tasks"]:
                        x["tasks"].append(t["id"])
                        x["guessed"] += not r["est"]
    later = anytime(S, F)
    return {i: ws for i, ws in out.items() if cal.gone.get(i, today) >= today or i in later or any(w["tasks"] for w in ws)}  # whoever has left, and left nothing behind, isn't there to be asked


def absent(S, F, t, today):
    """Helpers who are away, or have left, on days this task is worked: [(person, days there, days it is worked)]. The date doesn't move for them, so it has to be said."""
    r, cal = F[t["id"]], S.once("calendar", lambda: Calendar(S))
    if st(t) == "done" or not r["dated"] or not r["eff"] or "with" not in t["f"] or paused(S, t):
        return []
    ds = worked(cal, r, t, today)
    return [x for x in ((i, sum(cal.there(d, i) for d in ds), len(ds)) for i, _ in helpers(S, t)) if x[1] < x[2]]


def paused(S, t):
    p = S.get(t["f"].get("project"))
    return bool(p) and (p["f"].get("status") in ("paused", "done") or bool(p["f"].get("deleted")))


def downstream(S, ids):
    """How many open tasks can't finish until this one does, for the tasks named. {task id: count}"""
    T, after = {t["id"]: t for t in live(S, "task") if st(t) != "done"}, waits(S)[0]
    back = {}
    for i, t in T.items():
        for d in after[i]:
            back.setdefault(d, []).append(i)
        if t["f"].get("parent") in T:
            back.setdefault(i, []).append(t["f"]["parent"])
    out = {}
    for i in ids:
        seen, todo = set(), [i]
        while todo:
            for d in back.get(todo.pop(), ()):
                if d not in seen and d != i:
                    seen.add(d)
                    todo.append(d)
        out[i] = len(seen)
    return out


def turn(i):
    """A repeating task's first id, and which time round this one is."""
    m = re.match(r"^(.+)~(\d{1,9})\Z", i, re.A | re.S)
    return (m[1], int(m[2])) if m else (i, 1)


def month_day(S, t):
    """The day of the month a repeating task is meant for: one for the 31st goes back to the 31st after a short month."""
    (root, n), d = turn(t["id"]), num(t["f"].get("due"))
    day = d and date.fromordinal(d + EPOCH).day
    while d and n > 1 and date.fromordinal(d + EPOCH + 1).day == 1:
        n -= 1
        old = S.get("%s~%d" % (root, n) if n > 1 else root)
        d = num(old["f"].get("due")) if old else None
        day = max(day, date.fromordinal(d + EPOCH).day) if d else day
    return day


def pace(every):
    return "every " + ("" if every[:-1] == "1" else every[:-1] + " ") + {"d": "day", "w": "week", "m": "month"}[every[-1]] + ("" if every[:-1] == "1" else "s")


def next_date(every, due, today, day=None):
    n, u = int(every[:-1]), every[-1]
    d = date.fromordinal((due if due is not None else today) + EPOCH)
    first, k = d, 0
    while k == 0 or d.toordinal() - EPOCH <= today:
        k += 1
        if u == "m":
            m = first.year * 12 + first.month - 1 + n * k
            for x in range(day or first.day, 27, -1):
                try:
                    d = date(m // 12, m % 12 + 1, x)
                    break
                except ValueError:
                    pass
            else:
                d = date(m // 12, m % 12 + 1, min(day or first.day, 28))
        else:
            d = first + timedelta(n * k * (7 if u == "w" else 1))
    return d.toordinal() - EPOCH


# ---------------------------------------------------------------- the plan on disk

@contextlib.contextmanager
def locked(root):
    """Stops two local processes interleaving. Best effort: some synced folders have no locks, and the log tolerates that."""
    f = None
    try:
        f = open(os.path.join(root, ".lock"), "a+")
        try:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX)
        except ImportError:
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_LOCK, 1)
    except OSError:
        pass
    try:
        yield
    finally:
        if f:
            f.close()


def later(t):
    """The next moment after a time in the log."""
    try:
        return (datetime.strptime(t, "%Y-%m-%dT%H:%M:%S.%fZ") + timedelta(microseconds=1)).strftime("%Y-%m-%dT%H:%M:%S.%fZ").rjust(27, "0")
    except (ValueError, OverflowError):  # not a real time, so a damaged line: the next in order will do
        n = int(re.sub(r"\D", "", t)) + 1
        return "{}-{}-{}T{}:{}:{}.{}Z".format(*(str(n).rjust(20, "0")[a:b] for a, b in ((0, 4), (4, 6), (6, 8), (8, 10), (10, 12), (12, 14), (14, 20)))) if n < 10 ** 20 else t


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", fold(s)).strip("-")[:40] or "me"


def append(path, events):
    """Add whole lines to a log and make sure they are on the disk, or leave the file as it was."""
    data = "".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in events).encode("utf-8", "replace")
    with open(path, "ab", buffering=0) as f:
        size = f.seek(0, 2)
        try:
            if size:
                with open(path, "rb") as g:
                    g.seek(-1, 2)
                    if g.read(1) != b"\n":  # a line that was cut off some other time must not spoil ours
                        data = b"\n" + data
            view = memoryview(data)
            while view:
                view = view[f.write(view):]
            os.fsync(f.fileno())
        except OSError as e:
            with contextlib.suppress(OSError):
                f.truncate(size)
            raise Stop("Nothing was saved: %s can't be written (%s)." % (path, e.strerror or e))


class Plan:
    outrun = ()  # tasks promised in this change for later than their project is

    def __init__(self, root, who=None, today=None):
        self.root, self.new, self.notes = root, [], []
        if not os.path.isdir(os.path.join(root, "log")):
            raise Stop("There is no plan in %s. Make one with `init`, or point --dir at the folder that holds log/." % os.path.abspath(root))
        self.events = self.read()
        self.S = replay(self.events)
        self.who = who or "me"
        self.tx = new_id("tx")
        self.today = num(today or os.environ.get("TARRY_TODAY")) if (today or os.environ.get("TARRY_TODAY")) else self.now_day()
        self.S0, self.alias, self.srcs = self.S, {}, None

    def writer(self, w):
        """The person a change was signed by, in full or by a first name, or as the page signs. Else what was signed."""
        key = lambda s: re.sub(r"[^a-z0-9]+", "-", fold(s)).strip("-") or fold(s)
        ps = live(self.S, "person")
        for test in (lambda p: key(label(p)) == key(w), lambda p: key(label(p).split()[0]) == key(w)):
            hit = [p for p in ps if test(p)]
            if len(hit) == 1:
                return label(hit[0])
        return w

    def when(self, t):
        """A time in the log, on the plan's clock."""
        try:
            d, tz = datetime.strptime(t, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc), None
            with contextlib.suppress(Exception):
                from zoneinfo import ZoneInfo
                tz = ZoneInfo(self.S["plan"]["f"]["tz"])
            return d.astimezone(tz).strftime("%Y-%m-%d %H:%M")
        except (ValueError, OverflowError, OSError):
            return t[:16].replace("T", " ")

    def now_day(self):
        tz = self.S.get("plan", {}).get("f", {}).get("tz")
        if tz:
            try:
                from zoneinfo import ZoneInfo
                return datetime.now(ZoneInfo(tz)).date().toordinal() - EPOCH
            except Exception:
                pass
        return date.today().toordinal() - EPOCH

    def read(self):
        seen, out, bad = set(), [], 0
        d = os.path.join(self.root, "log")
        for n in sorted(os.listdir(d)):
            if not n.endswith(".jsonl"):
                continue
            with open(os.path.join(d, n), encoding="utf-8-sig", errors="replace") as f:
                for line in f:
                    if not line.strip():
                        continue
                    try:
                        e = json.loads(line)
                    except (ValueError, RecursionError):
                        e = None
                    if not sound(e):
                        bad += 1
                    elif (e["tx"], e["n"]) not in seen:
                        seen.add((e["tx"], e["n"]))
                        out.append(e)
        if bad:
            self.notes.append("note: %s in log/ could not be read and %s skipped" % (many(bad, "line"), "was" if bad == 1 else "were"))
        return sorted(out, key=lambda e: (e["t"], e["tx"], e["n"]))

    # -- finding things

    def person(self, v, make=False):
        """A person by id, email or name; a first name will do if only one has it."""
        m = re.match(r"^(.+?)\s*<([^\s<>]+@[^\s<>]+)>$", str(v).strip())
        if m:  # "Name <address>": the address decides, then the name
            hit = [p for p in live(self.S, "person") if fold(p["f"].get("email", "")) == fold(m[2])] or [p for p in live(self.S, "person") if fold(label(p)) == fold(m[1]) and not p["f"].get("email")]
            if hit:
                if not hit[0]["f"].get("email"):
                    self.put("person", hit[0]["id"], {"email": m[2].lower()})
                return hit[0]["id"]
        ps, k = live(self.S, "person"), fold(v)
        for test in (lambda p: p["id"] == v or fold(p["f"].get("email", "")) == k or fold(label(p)) == k, lambda p: fold(label(p)).split()[:1] == [k] or fold(p["f"].get("email", "")).split("@")[0] == k,
                     lambda p: k and k.split()[0] == fold(label(p))):  # they were only known by a first name
            hit = [p for p in ps if test(p)]
            if len(hit) == 1:
                if make and k.startswith(fold(label(hit[0])) + " "):  # now we know the rest of the name
                    self.put("person", hit[0]["id"], {"name": str(v).strip()})
                return hit[0]["id"]
            if len(hit) > 1:
                raise Stop("Which %s? %s" % (v, "; ".join("%s (%s)" % (label(p), p["id"]) for p in hit)))
        if not make:
            near = difflib.get_close_matches(k, [fold(label(p)) for p in ps], 1, 0.6)
            raise Stop("Nobody called '%s' here.%s" % (v, " Did you mean %s?" % near[0].title() if near else ""))
        m = re.match(r"^(.*?)\s*<?([^\s<>]+@[^\s<>]+)>?$", str(v).strip())
        name, mail = (m[1].strip() or m[2].split("@")[0].replace(".", " ").title(), m[2].lower()) if m else (str(v).strip(), None)
        i = self.person_id(name, mail)
        i = new_id("p") if i in self.S else i
        self.put("person", i, {"name": name, **({"email": mail} if mail else {})})
        self.notes.append("new person: %s" % name)
        return i

    person_id = staticmethod(lambda name, mail: new_id("p"))  # an import works it out from the name

    def find(self, ref, kinds=("task", "project", "person"), gone=False):
        ref = str(ref).strip()
        x = self.S.get(self.alias.get(ref, ref))
        if x and x["k"] in kinds + (("note",) if len(kinds) == 3 else ()):
            if x["f"].get("deleted") and not gone:
                raise Stop("'%s' was deleted. `restore %s` brings it back." % (label(x), x["id"]))
            return x
        pool = [x for k in kinds for x in live(self.S, k)]
        k, within = fold(ref), None
        if not any(fold(label(x)) == k for x in pool) and " / " in ref:
            a, b = ref.split(" / ", 1)
            within, k = self.find(a, ("project",))["id"], fold(b)
            pool = [x for x in pool if x["f"].get("project") == within]
        elif not any(k in fold(label(x)) for x in pool) and ref[-1:] == ")":  # "Title (Project)", the way it is printed
            pool, k = [x for x in pool if x["k"] == "task" and fold(self.full(x)) == k] or pool, k
            k = fold(label(pool[0])) if pool and fold(self.full(pool[0])) == k else k
        for test in (lambda x: fold(label(x)) == k, lambda x: k and k in fold(label(x))):
            hit = [x for x in pool if test(x)]
            if len(hit) > 1:  # open work before finished work, active projects before the rest
                hit = [x for x in hit if x["k"] != "task" or (st(x) != "done" and not paused(self.S, x))] or hit
            if len(hit) == 1:
                return hit[0]
            if hit:
                raise Stop("'%s' could be: %s%s. Use the id, or the name with its project in brackets." % (ref, "; ".join("%s [%s]" % (y, x["id"]) for x, y in zip(hit, self.apart(hit[:8]))), "; and %d more" % (len(hit) - 8) if len(hit) > 8 else ""))
        near = difflib.get_close_matches(k, [fold(label(x)) for x in pool], 3, 0.5)
        raise Stop("Nothing here is called '%s'.%s" % (ref, " Close: %s" % "; ".join(near) if near else ""))

    def links(self, v):
        """What to wait for, as {id: gap}, from "Plaster; Plaster +2d; Plaster +2 calendar days; Build -3d; Build start +5d". None: no gap was mentioned."""
        out = {}
        for x in v if isinstance(v, list) else [v] if v in self.alias or v in self.S else [y.strip() for y in str(v).split(";")]:
            i, g = self.link(str(x).strip())
            out[i] = g if g is not None else out.get(i)
        return out

    def link(self, ref):
        m = GAP_SAID.match(ref)
        if ref in self.alias or ref in self.S or not (m["head"] or m["n"]) or not m["name"]:
            return self.find(ref, ("task",))["id"], None
        k, base = fold(ref), fold(m["name"])
        names = [fold(label(t)) for t in live(self.S, "task")]
        if any(k in n for n in names):  # a task whose name really ends like that
            if base in names:
                raise Stop("'%s' could be a task of that name, or '%s' with a gap. Use the id, such as \"t_abc %s\"." % (ref, m["name"], ref[len(m["name"]):].strip()))
            return self.find(ref, ("task",))["id"], None
        n, cal = 0, False
        if m["n"]:
            u, cal = fold(m["unit"]), fold(m["cal"] or "") == "calendar"
            wk = 7 if cal else len(Calendar(self.S).week)
            n = int(m["n"]) * {"d": 1, "w": wk}.get(u[0], 0) if m["n"].isdigit() else 0
            if n > 999 or not n and (not m["n"].isdigit() or int(m["n"])):
                raise Stop("'%s' isn't a gap I know. Write whole days: \"%s +2d\" (working days), \"+2 calendar days\", \"+1w\", \"-3d\" to overlap, or \"start +5d\"." % (ref[len(m["name"]):].strip(), m["name"]))
        try:
            return self.find(m["name"], ("task",))["id"], gap_stored(m["head"], m["sign"], n, cal)
        except Stop:
            if m["n"]:
                raise
            return self.find(ref, ("task",))["id"], None  # "Soft start" that isn't there: say so by its whole name

    def binned(self, ref):
        """Something deleted, by its name. None if the name says nothing, so that find can explain."""
        xs = [x for x in self.S.values() if x["f"].get("deleted") and x["k"] in ("task", "project", "person") and fold(label(x)) == fold(ref)]
        if len(xs) > 1:
            raise Stop("'%s' was deleted more than once: %s. Use the id." % (ref, "; ".join("%s [%s]" % (self.full(x), x["id"]) for x in xs[-8:])))
        return xs[0] if xs else None

    def came_from(self, src):
        """The task that came in from this one thing somewhere else, such as a form's answer or a task in another tool, even if it was deleted since. None if there is none, or making it was undone.
        Only an id is one thing: one word with a number in it. "Kickoff on 5 May", a day or a web address can be where many tasks came from."""
        src = str(src or "").strip()[:300]
        if re.search(r"\s|://", src) or not re.search(r"\d", re.sub(r"\d{4}-\d\d-\d\d", "", src)):
            return None
        if self.srcs is None:
            self.srcs, made, off = {}, set(), unmade(self.events)
            for e in self.events:
                if e["k"] == "task" and e["id"] not in made:
                    made.add(e["id"])
                    if e.get("src") and e["id"] not in off:
                        self.srcs[str(e["src"])] = e["id"]
            self.srcs.update({x["f"]["x:From"]: i for i, x in self.S.items() if x["k"] == "task" and "x:From" in x["f"] and i not in off})
        i = self.srcs.get(src) or next((e["id"] for e in self.new if e["k"] == "task" and src in (e.get("src"), e["f"].get("x:From")) and e["id"] not in self.S0), None)
        return self.S.get(i)

    def people(self, v, make=True):
        """Several people as they are written, "Tom; Lena 50%", as [(person, percent or None)]."""
        share = re.compile(r"^(.*\S)\s*(?:\[|\s)(\d+(?:\.\d+)?) ?%\]?$", re.S)
        bare = lambda x: share.match(x)[1] if share.match(x) else x

        def known(x):
            try:
                return bool(self.person(bare(x)))
            except Stop as e:
                return str(e).startswith("Which")
        xs = v if isinstance(v, list) else str(v).split(";")
        if len(xs) == 1 and isinstance(xs[0], str) and "," in xs[0] and not known(xs[0]):
            both = [y.strip() for y in xs[0].split(",") if y.strip()]
            if not all(known(y) for y in both):
                raise Stop("Is '%s' one person or several? For several, put ; between them: \"%s\". For one, add them first: person \"%s\"" % (xs[0].strip(), "; ".join(both), xs[0].strip()))
            xs = both
        out = {}
        for x in xs:
            x = "%s %s%%" % tuple(x) if isinstance(x, list) and len(x) == 2 else str(x).strip()
            if not x:
                continue
            m = share.match(x)
            if m and not 0 < float(m[2]) <= 100:
                raise Stop("'%s': a share is from 1%% to 100%% of the day" % x)
            out[self.person(self.alias.get(bare(x), bare(x)), make=make)] = (float(m[2]) if "." in m[2] else int(m[2])) if m else None
        return list(out.items())

    def full(self, x):
        p = self.S.get(x["f"].get("project")) if x["k"] == "task" else None
        return "%s (%s)" % (label(x), label(p)) if p else label(x)

    def apart(self, xs):
        """The names of things that are easily mixed up, each with what the others don't share."""
        lab = lambda i: label(self.S[i]) if i in self.S else None
        about = [{} if x["k"] != "task" else {"": x["f"].get("section"), "part of ": lab(x["f"].get("parent")), "for ": self.owner(x), "due ": x["f"].get("due") and nice(num(x["f"]["due"]), self.today), "is ": stage(self.S, x)["name"].lower()} for x in xs]
        return [self.full(x) + "".join(", " + k + v for k, v in a.items() if v and any(b.get(k) != v for b in about)) for x, a in zip(xs, about)]

    def owner(self, t):
        p = self.S.get(t["f"].get("owner"))
        return label(p) if p and not p["f"].get("deleted") else None

    def names(self, t):
        """Whoever is on it, the owner first: Tom with Lena and Sam 50%."""
        xs = [label(self.S[i]) + ("" if n == 100 else " %g%%" % n) for i, n in helpers(self.S, t)]
        return (self.owner(t) or "nobody") + (" with " + ", ".join(xs[:-1]) + (" and " if xs[1:] else "") + xs[-1] if xs else "")

    # -- writing

    def day(self, v):
        s = fold(v)
        if num(s) is not None:
            return s
        words = {"today": 0, "tomorrow": 1, "yesterday": -1}
        if s in words:
            return iso(self.today + words[s])
        m = re.match(r"^([+-]?\d{1,3}) ?(d|w)$", s)
        if m:
            return iso(self.today + int(m[1]) * (7 if m[2] == "w" else 1))
        days = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
        m = re.match(r"^(next )?(\w{3,9})$", s)
        k = [i for i, d in enumerate(days) if m and d.startswith(m[2])]
        if k:
            n = (k[0] - (self.today + 3)) % 7
            return iso(self.today + (n or 7 if m[1] else n))
        raise Stop("'%s' isn't a date I can be sure of. Write it as 2027-01-15, friday, tomorrow or +2w." % v)

    def shift(self, v, way=1):
        """What moves a day by so much from where it is: +3w is the same weekday, -2d working days."""
        m = SHIFT.match(fold(v))
        if not m or not int(m[2]):
            raise Stop("'%s' isn't a move I know. Write +3w (the same weekday), -2d (working days) or \"+10 calendar days\"." % v)
        n, cal, plain = int(m[2]) * way * (-1 if m[1] == "-" else 1), Calendar(self.S), fold(m[3] or "") == "calendar"
        if m[4][0] == "w":
            return lambda d: d + 7 * n if plain or not cal.free(d, None) else cal.step(d + 7 * n, None)
        return lambda d: d + n if plain else cal.span(d + (1 if n > 0 else -1), abs(n), None, 1 if n > 0 else -1)

    def stage(self, v):
        """A status by its name or id. The team's own come first, then the four and what else people call them."""
        k, xs = fold(v), stages(self.S)
        own = [s for s in xs if s["id"] not in STATUS]
        k2 = ALIAS.get(k, k)
        s = next((s for s in own if s["id"] == v), None) or next((s for s in own if fold(s["name"]) == k), None) or next((s for s in xs if s["id"] == k2), None)
        if not s:
            near = difflib.get_close_matches(k, [fold(x["name"]) for x in xs], 1, 0.6)
            raise Stop("status is one of: %s. Not '%s'.%s A status of your own is made with: status \"In review\" kind=doing" % (", ".join(x["name"] if x in own else x["id"] for x in xs), v, " Did you mean %s?" % near[0] if near else ""))
        return s

    def define(self, name, given=None, src=None):
        """Make or change a status of the team's own: kind, name, and its place, after or before another. Returns its id."""
        given = dict(given or {})
        name, own = " ".join(CONTROL.sub("", str(name or "")).split()), [s for s in stages(self.S) if s["id"] not in STATUS]
        odd = set(given) - {"kind", "name", "after", "before"}
        if odd:
            raise Stop("a status takes kind, name, and after or before, not %s" % ", ".join(sorted(odd)))
        old = next((s for s in own if s["id"] == name), None) or next((s for s in own if fold(s["name"]) == fold(name)), None)
        call = " ".join(CONTROL.sub("", str(given.get("name") or (old["name"] if old else name))).split())
        four = {fold(x) for s in STATUS for x in (s, SAY[s])}
        if not old and fold(name) in four or fold(call) in four:
            raise Stop("To do, Doing, Waiting and Done are always there. Your own needs another name, and a kind that is one of them.")
        if not call or len(call) > 60:
            raise Stop("a status needs a name of up to 60 characters")
        if any(fold(s["name"]) == fold(call) for s in own if s is not old):
            raise Stop("There is already a status called '%s'" % call)
        k = fold(given.get("kind") or (old["kind"] if old else ""))
        k = ALIAS.get(k, k)
        if k not in STATUS:
            raise Stop("%s needs a kind, so the forecast knows what it means: kind=todo, doing, waiting or done" % ("'%s'" % call if not given.get("kind") else "'%s' isn't one. '%s'" % (given["kind"], call)))
        if not old and len(own) >= 40:
            raise Stop("40 statuses of your own is as many as a board can show")
        xs = [s for s in stages(self.S) if s is not old]
        if given.get("after") or given.get("before"):
            by = self.stage(given.get("after") or given.get("before"))
            if by is old:
                raise Stop("'%s' can't go next to itself" % call)
            at = xs.index(by) + bool(given.get("after"))
        else:
            at = max(n for n, s in enumerate(xs) if s["kind"] == k) + 1  # after the last of its kind
        w = old["id"] if old else "w_" + hashlib.sha256(fold(call).encode("utf-8", "replace")).hexdigest()[:9]  # worked out from the name, so two people adding the same one make one
        if not old and ("status:" + w) in self.S.get("plan", {"f": {}})["f"]:
            w = new_id("w")
        place = old["place"] if old else None
        if not old or given.get("after") or given.get("before"):
            lo, hi = xs[at - 1]["place"] if at else 0, xs[at]["place"] if at < len(xs) else xs[-1]["place"] + 1
            place = round((lo + hi) / 2, 6)
            if not lo < place < hi or place > 900:  # no room left there: space them all out again
                xs.insert(at, {"id": w, "place": place})
                run, n, f = [], 0, {}
                for s in xs + [None]:
                    if s and s["id"] not in STATUS:
                        run.append(s)
                        continue
                    for m, x in enumerate(run, 1):
                        p = round(n + m / (len(run) + 1), 6)
                        if x["id"] == w:
                            place = p
                        elif p != x["place"]:
                            f["status:" + x["id"]] = [x["name"], x["kind"], p]
                    run, n = [], n + 1
                self.put("plan", "plan", f, src)
        new = [call, k, place]
        if old and new == [old["name"], old["kind"], old["place"]]:
            self.notes.append("no change: '%s' is already like that" % call)
            return w
        mine = [t for t in live(self.S, "task") if old and stage(self.S, t) == old]
        self.put("plan", "plan", {"status:" + w: new}, src)
        self.notes.append("status: %s, a kind of %s" % (call, SAY[k].lower()) + (", was %s" % old["name"] if old and old["name"] != call else ""))
        if old and old["kind"] != k:  # what is in it goes with it
            for t in mine:
                self.do({"do": "set", "ref": t["id"], "set": {"status": w}, "source": src})
        return w

    def drop(self, name, to=None, src=None):
        """Take a status of the team's own away. What is in it goes where they say, or stays as its plain kind."""
        s = self.stage(name)
        if s["id"] in STATUS:
            raise Stop("%s is one of the four that are always there" % s["name"])
        mine, to = [t for t in live(self.S, "task") if stage(self.S, t) == s], self.stage(to or s["kind"])
        if to is s:
            raise Stop("What is in '%s' has to go to another one" % s["name"])
        self.put("plan", "plan", {"status:" + s["id"]: None}, src)
        for t in mine:
            self.do({"do": "set", "ref": t["id"], "set": {"status": to["id"]}, "source": src})
        self.notes.append("status removed: %s. %s" % (s["name"], "Nothing was in it." if not mine else "%s now %s" % (many(len(mine), "task that was in it is", "tasks that were in it are"), to["name"])))

    def value(self, kind, f, v):
        """What the user wrote, as the field holds it. None clears."""
        if v is None or v == "" or v == []:
            return None
        ty = FIELDS[kind].get(f)
        if f == "word":
            raise Stop("Set status to the name of your own status; the rest follows")
        if isinstance(v, dict) or isinstance(v, list) and ty not in ("ids", "days", "ranges", "week"):
            raise Stop("%s takes one value, not %s" % (f, json.dumps(v, ensure_ascii=False)[:80]))
        if f.startswith("x:"):
            v = CONTROL.sub("", str(v)).strip()
            if not f[2:].strip():
                raise Stop("x: needs a name after it, such as x:Budget")
            if len(v) > 5000:
                raise Stop("%s is too long (%d characters, 5000 at most)" % (f, len(v)))
            return v or None
        if ty is None:
            near = difflib.get_close_matches(f, list(FIELDS[kind]), 1, 0.6)
            if kind == "task" and f in ("started", "began", "begin"):
                raise Stop("The day it began is begun=%s, which also makes it doing. start= is a day it can't begin before." % iso(self.today))
            raise Stop("A %s has no field '%s'.%s For something of your own, write it as x:%s." % (kind, f, " Did you mean %s?" % near[0] if near else "", f))
        if ty == "d":
            return self.day(v)
        if ty == "n":
            m = re.match(r"^(\d+(?:\.\d+)?|\.\d+) ?(d|days?|w|weeks?|h|hours?)?$", fold(v))
            if not m:
                raise Stop("%s is a number of %s days: 3, 0.5, 2w%s" % (f, "calendar" if f == "lead" else "working", "" if f == "lead" else " or 4h"))
            u = (m[2] or "d")[0]
            wk = 7 if f == "lead" else len(Calendar(self.S).week)
            x = float(m[1]) * (wk if u == "w" else 1) / (8 if u == "h" else 1)
            x = int(x) if x == int(x) else round(x, 3)
            if x > 2000:
                raise Stop("%s days is more than this can plan" % v)
            return x
        if f == "owner":
            xs = self.people(v)
            if len(xs) != 1:
                raise Stop("a %s has one owner" % kind)
            return xs[0][0]
        if f in ("project", "parent", "on"):
            return self.find(v, {"project": ("project",), "parent": ("task",)}.get(f, ("task", "project", "person")))["id"]
        if ty == "ids":
            return list(self.links(v))
        if isinstance(ty, tuple):
            s = fold(v)
            if s in ty:
                return s
            if f == "prio" and s in ("urgent", "critical", "top", "1", "p0", "p1"):
                return "high"
            if f == "prio" and s in ("normal", "medium", "none"):
                return None
            raise Stop("%s is one of: %s. Not '%s'." % (f, ", ".join(ty), v))
        if ty == "every":
            s = fold(v).replace("every ", "")
            s = {"daily": "1d", "day": "1d", "weekly": "1w", "week": "1w", "biweekly": "2w", "fortnightly": "2w", "other week": "2w", "monthly": "1m", "month": "1m", "quarterly": "3m", "quarter": "3m", "yearly": "12m", "year": "12m"}.get(s, s)
            m = re.match(r"^(\d{1,2}) ?(d|w|m)[a-z]*$", s)
            if not m or not EVERY.match(m[1] + m[2]):
                raise Stop("every is how often it comes back: daily (weekends too), weekly, 2w, monthly, 3m")
            return m[1] + m[2]
        if ty == "days":
            out = set()
            for x in v if isinstance(v, list) else str(v).split(","):
                a, b = [num(self.day(y)) for y in (re.split(r"\s*(?:\.\.|\bto\b)\s*", str(x).strip()) * 2)[:2]]
                if not 0 <= b - a <= 92:
                    raise Stop("'%s' isn't a stretch of days the team could be closed" % x)
                out |= {iso(d) for d in range(a, b + 1)}
            return sorted(out)
        if ty == "ranges":
            out = []
            for x in v if isinstance(v, list) else str(v).split(","):
                a, b = x if isinstance(x, list) and len(x) == 2 else (re.split(r"\s*(?:\.\.|\bto\b)\s*", str(x).strip()) * 2)[:2]
                a, b = self.day(a), self.day(b)
                if a > b:
                    raise Stop("time away ends before it starts: %s to %s" % (a, b))
                out.append([a, b])
            return sorted(out)
        if ty == "week":
            names = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
            try:
                return sorted({range(7).index(x) if isinstance(x, int) else names.index(fold(x)[:3]) for x in (v if isinstance(v, list) else str(v).split(","))})
            except ValueError:
                raise Stop("week is the days you work: mon,tue,wed,thu")
        s = CONTROL.sub("", str(v)).strip()
        if f == NAME[kind] and kind != "note":
            s = " ".join(s.split())
        if f == "tz":
            try:
                from zoneinfo import ZoneInfo
                ZoneInfo(s)
            except ImportError:
                pass
            except Exception:
                raise Stop("'%s' isn't a time zone name such as America/New_York" % s)
        if len(s) > 20000:
            raise Stop("%s is too long (%d characters, 20000 at most)" % (f, len(s)))
        return s or None

    def put(self, kind, i, f, src=None):
        last = (self.new or self.events or [{"t": ""}])[-1]["t"]
        t = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        if t <= last <= (datetime.now(timezone.utc) + timedelta(1)).strftime("%Y-%m-%dT%H:%M:%S.%fZ"):  # another computer's clock is ahead: still come after what we have seen
            t = later(last)
        if i in self.S and t <= self.S[i]["u"]:  # however far ahead it was, a change to the same thing must count
            t = later(self.S[i]["u"])
        e = {"t": t, "w": self.who, "tx": self.tx, "n": len(self.new), "k": kind, "id": i, "f": f}
        if src:
            e["src"] = str(src)[:300]
        self.new.append(e)
        self.S = self.apply(e)

    def apply(self, e):
        S = State(self.S) if self.S is self.S0 else self.S
        x = S.get(e["id"])
        x = dict(x, f=dict(x["f"]), u=e["t"]) if x else {"id": e["id"], "k": e["k"], "f": {}, "t": e["t"], "u": e["t"], "by": e["w"], "pos": len(S)}
        lay(x, e)
        S[e["id"]] = x
        return S

    def fields(self, kind, given, old, i=None):
        """Turn what was asked into fields, with what follows from them."""
        out, given, crew = {}, dict(given), None
        for f, v in list(given.items()):  # {"due": "+=2w"} is {"due+": "2w"}
            m = re.match(r"^\s*([+-])=\s*(.+)", v, re.S) if isinstance(v, str) and f[-1:] not in ("+", "-") and f[:2] != "x:" and f not in ("title", "name", "notes", "text") else None
            if m:
                del given[f]
                given[f + m[1]] = m[2]
        for f in given:
            twice = [g for g in given if g != f and g.rstrip("+-") == f.rstrip("+-") and FIELDS[kind].get(f.rstrip("+-")) in ("ids", "ranges", "days")]
            if twice:
                raise Stop("%s and %s in one step: the second would undo the first. Write them as two." % (f, twice[0]))
        if kind == "task" and given.get("owner") not in (None, "", []):  # the first one named owns it, and the rest help
            (who, n), *more = self.people(given.pop("owner")) or [(None, None)]
            if n is not None:
                raise Stop("The size is the owner's days, so an owner has no share. A share is for who helps: with=\"%s %g%%\"" % (label(self.S[who]), n))
            out["owner"] = who
            crew = dict(more) if more else None
        for f in [f for f in ("with", "with+", "with-") if kind == "task" and f in given]:
            v = given.pop(f)
            named = dict(self.people(v, f != "with-")) if v not in (None, "", []) else {}
            cur = {i: n for i, n in old.get("with") or ()} if crew is None and f != "with" else crew or {}
            crew = {i: n for i, n in cur.items() if i not in named} if f == "with-" else dict(cur, **{i: n or cur.get(i) for i, n in named.items()})
        if crew is not None or "owner" in out and "with" in old:
            crew = {i: n for i, n in old["with"]} if crew is None else crew
            out["with"] = [[i, n or 100] for i, n in crew.items() if i != out.get("owner", old.get("owner"))] or None
        count = re.match(r"^\s*(\d{1,3})\s*(?:x|times?)\s*\Z", str(given.get("ends") or ""), re.I | re.A) if kind == "task" else None
        times = int(count[1]) if count else 0
        if count:
            given.pop("ends")
            if not times:
                raise Stop("ends=\"6 times\" counts this one as the first, so 1 is the fewest")
        for f, v in given.items():
            if kind == "task" and f.rstrip("+-") == "after" and v not in (None, "", []):
                cur, named = list(old.get("after") or []), self.links(v)
                out["after"] = (cur + [i for i in named if i not in cur] if f[-1] == "+" else [i for i in cur if i not in named] if f[-1] == "-" else list(named)) or None
                if f[-1] != "-":  # after= says all of it, so a link without a gap has none; after+= leaves alone what it doesn't mention
                    out.update({"gap:" + i: g or None for i, g in named.items() if g is not None or f[-1] != "+"})
            elif f[-1:] in "+-" and FIELDS[kind].get(f[:-1]) in ("ids", "ranges", "days"):
                add, cur = self.value(kind, f[:-1], v) or [], list(old.get(f[:-1]) or [])
                if f[-1] == "+":
                    cur += [x for x in add if x not in cur]
                elif FIELDS[kind][f[:-1]] == "ranges":  # back for part of the time away
                    for a, b in add:
                        cur = [[x, y] for p, q in cur for x, y in ((p, min(q, iso(num(a) - 1))), (max(p, iso(num(b) + 1)), q)) if x <= y] if b < "2199-12-31" else [[p, min(q, iso(num(a) - 1))] for p, q in cur if p < a]
                else:
                    cur = [x for x in cur if x not in add]
                out[f[:-1]] = cur or None
            elif f[-1:] in ("+", "-") and FIELDS[kind].get(f[:-1]) == "d" and v not in (None, ""):
                if not old.get(f[:-1]):
                    raise Stop("There is no %s to move yet. Write the day: %s=2027-01-15" % (f[:-1], f[:-1]))
                out[f[:-1]] = iso(self.shift(v, 1 if f[-1] == "+" else -1)(num(old[f[:-1]])))
                self.notes.append("%s moves from %s to %s" % (f[:-1], nice(num(old[f[:-1]]), self.today), nice(num(out[f[:-1]]), self.today)))
            elif f[-1:] in ("+", "-") and FIELDS[kind].get(f[:-1]) == "n" and v not in (None, ""):
                by = (self.value(kind, f[:-1], v) or 0) * (1 if f[-1] == "+" else -1)
                for k in (f[:-1], "left") if f[:-1] == "days" else (f[:-1],):  # a bigger job has more of it left
                    if old.get(k) is None and k == f[:-1]:
                        raise Stop("There is no %s to add to yet. Write what it is: %s=5" % (k, k))
                    if old.get(k) is not None:
                        n = round(old[k] + by, 3)
                        if n < 0 or n == 0 and k != "left":
                            raise Stop("That would leave %s=%g. Write what it is now: %s=2" % (k, n, k))
                        if n > 2000:
                            raise Stop("%g days is more than this can plan" % n)
                        out[k] = int(n) if n == int(n) else n
                        self.notes.append("%s goes from %g to %g" % (k, old[k], n))
            elif kind == "task" and f == "status" and isinstance(v, str) and v:
                s = self.stage(v)
                out["status"], out["word"] = s["kind"], s["id"] if s["id"] not in STATUS else None
            else:
                out[f] = self.value(kind, f, v)
                if FIELDS[kind].get(f) == "d" and old.get(f) and re.match(r" *[+-]?\d+ ?[dw] *\Z", str(v), re.I):
                    self.notes.append("note: %s=%s counts from today. To move it from its old date, %s: %s%s=%s" % (f, v, nice(num(old[f]), self.today), f, "-" if str(v).strip()[0] == "-" else "+", str(v).strip().lstrip("+-")))
        if kind == "task":
            if out.get("every") and out.get("until") and not {"status", "waiting_on"} & set(out):
                raise Stop("until= is how long it waits for something. The last day it can come back is ends=%s" % out["until"])
            how, first = out.get("every", old.get("every")), out.get("due", old.get("due"))
            if times:
                if not how or not first:
                    raise Stop("To count the times it needs how often and the first date: every=weekly due=monday ends=\"%d times\"" % times)
                last, on = num(first), month_day(self.S, {"id": i or "", "f": {"due": first}})
                for _ in range(times - 1):
                    last = next_date(how, last, last, on)
                    if last > num("2199-12-31"):
                        raise Stop("%d times %s goes past the year 2199" % (times, pace(how)))
                out["ends"] = iso(last)
            if out.get("ends") and not how:
                raise Stop("ends= is the last day something that repeats can come back. Say how often as well, such as every=weekly. For the day it was promised, use due=")
            if "every" in out and old.get("ends") and "ends" not in out and not (how and old.get("every")):
                out["ends"] = None
            if (out.get("waiting_on") or out.get("until")) and "status" not in out:
                out["status"] = "waiting"
            if out.get("begun") and num(out["begun"]) > self.today:
                raise Stop("%s hasn't come yet, so it can't have begun then. For a day it can't begin before, use start=" % out["begun"])
            if out.get("begun") and "status" not in out and old.get("status", "todo") == "todo":
                out["status"] = "doing"
            if out.get("left") is not None and "status" not in out and old.get("status", "todo") != "doing":
                out["status"] = "doing"
            if "left" in out:
                out["left_at"] = iso(self.today) if out["left"] is not None else None
                if out["left"] == 0:
                    raise Stop("No work left means it is done: use `done`.")
            s = out.get("status")
            if "status" in out and s != old.get("status", "todo"):
                if s == "done":
                    out.setdefault("done_at", iso(self.today))
                elif old.get("done_at"):
                    out["done_at"] = None
                if s == "doing":
                    if i and old.get("lead") and old.get("status") != "done":  # the time was already being counted, and saying so doesn't start it again
                        r = forecast(self.S, self.today)[i]
                        if r["why"] != "due" and r["s"] < self.today <= r["s"] + max(1, up(old["lead"])) - 1:
                            out.setdefault("begun", iso(r["s"]))
                    if not old.get("begun") or old.get("status") != "done" and "left" not in old and "left" not in out:  # taken up again: the days in between were no work
                        out.setdefault("begun", iso(self.today))
                    if "left" in old:
                        out.setdefault("left_at", iso(self.today))
                    if old.get("start", "") > iso(self.today):  # it has started, whatever was planned
                        out.setdefault("start", None)
                if old.get("status") == "waiting":
                    out.setdefault("waiting_on", None)
                    out.setdefault("until", None)
            elif out.get("done_at") and old.get("status") != "done":
                raise Stop("done_at goes with status done")
            if out.get("done_at") and num(out["done_at"]) > self.today:
                raise Stop("%s hasn't happened yet, so it can't have been finished then" % out["done_at"])
            a, b = out.get("start"), out.get("due")
            if a and b and a > b:
                raise Stop("That starts %s, after it is due %s." % (a, b))
            if "status" in out:  # kind and word are always written together, so of two changes at once the later one stands whole
                if (s or "todo") == old.get("status", "todo"):
                    out.setdefault("word", old.get("word"))
                out.setdefault("word", None)
                if (len(stages(self.S)) > 4 or "word" in old) and (s, out["word"]) != (old.get("status"), old.get("word")):
                    return {f: v for f, v in out.items() if v != old.get(f) or f in ("status", "word")}
        return {f: v for f, v in out.items() if v != old.get(f)}

    def do(self, op, force=False):
        if not isinstance(op, dict):
            raise Stop("each step is an object such as {\"do\": \"task\", \"set\": {\"title\": ...}}")
        do, src, S0 = op.get("do"), op.get("source"), None
        given = op.get("set") or {}
        if not isinstance(given, dict):
            raise Stop("'set' holds fields: {\"title\": \"Send the draft\"}")
        if do in ("task", "project", "person"):
            f = self.fields(do, given, {})
            name = f.get(NAME[do])
            if not name:
                raise Stop("a %s needs a %s" % (do, NAME[do]))
            twin = [x for x in live(self.S, do) if fold(label(x)) == fold(name) and (do != "task" or (x["f"].get("project") == f.get("project") and x["f"].get("parent") == f.get("parent") and st(x) != "done"))]
            if twin and not (force or op.get("force")):
                raise Stop("There is already a %s called '%s' [%s]. Change that one with `set`, or repeat with --force if it is a different one." % (do, label(twin[0]), twin[0]["id"]))
            had = self.came_from(src) if do == "task" and not (force or op.get("force")) else None
            if had:
                raise Stop("%s has come in already: %s [%s]%s. Leave it out, or change that one with `set`. If this is a second task from the same place, repeat with --force." % (src, self.full(had), had["id"], ", deleted since" if had["f"].get("deleted") else ", done" if st(had) == "done" else ""))
            if do == "task" and f.get("parent") and not f.get("project"):
                f["project"] = self.S[f["parent"]]["f"].get("project")
            i = new_id({"task": "t", "project": "pr", "person": "p"}[do])
            self.put(do, i, {k: v for k, v in f.items() if v is not None}, src)
            self.gap_note(i, f)
            if op.get("as"):
                self.alias["$" + str(op["as"]).lstrip("$")] = i
        elif do in ("set", "done", "delete", "restore"):
            if do == "done":
                given = dict(given, status="done", **({"done_at": op["at"]} if op.get("at") else {}))
            if "ref" not in op:
                raise Stop("'%s' needs a ref" % do)
            x = self.S.get("plan") if do == "set" and op["ref"] == "plan" and "plan" in self.S else (self.binned(op["ref"]) if do == "restore" else None) or self.find(op["ref"], gone=do == "restore")
            i, S0 = x["id"], x
            if do == "done" and st(x) == "done":
                given["status"] = stage(self.S, x)["id"]  # finished already, in their own word for it
            if do == "delete":
                self.put(x["k"], i, {"deleted": True}, src)
                if x["f"].get("every") and st(x) != "done":
                    self.notes.append("'%s' won't come back" % label(x))
                mine = [t for t in live(self.S, "task") if t["f"].get("owner") == i and st(t) != "done"] if x["k"] == "person" else []
                if mine:
                    self.notes.append("note: %s now nobody's: %s" % (many(len(mine), "open task is", "open tasks are"), "; ".join(label(t) for t in mine[:6]) + (" and more" if len(mine) > 6 else "")))
                mine = [t for t in live(self.S, "task") if t["f"].get("owner") != i and any(j == i for j, _ in t["f"].get("with") or ()) and st(t) != "done"] if x["k"] == "person" else []
                if mine:
                    self.notes.append("note: they no longer help with %s: %s" % (many(len(mine), "open task"), "; ".join(label(t) for t in mine[:6]) + (" and more" if len(mine) > 6 else "")))
                if x["k"] == "project":
                    for t in tasks_of(self.S, i):
                        self.put("task", t["id"], {"deleted": True}, src)
                left = [t for t in live(self.S, "task") if i in (t["f"].get("after") or ())] if x["k"] == "task" else []
                if left:
                    self.notes.append("note: %s no longer waits for it: %s" % (many(len(left), "task"), "; ".join(label(t) for t in left[:6])) if len(left) == 1 else "note: %d tasks no longer wait for it: %s" % (len(left), "; ".join(label(t) for t in left[:6])))
                return i
            f = {"deleted": None} if do == "restore" else self.fields(x["k"], given, x["f"], i)
            if not f:
                if do == "set" and self.goes_on(x, given):
                    return i
                self.notes.append("no change: %s is already like that" % self.full(x))
                return i
            if NAME[x["k"]] in f and f[NAME[x["k"]]] is None:
                raise Stop("a %s needs a %s" % (x["k"], NAME[x["k"]]))
            also = [y.strip() for y in str(x["f"].get("x:Also on it", "")).split(",") if y.strip()]
            if f.get("owner") and any(fold(y) == fold(label(self.S[f["owner"]])) for y in also):
                f["x:Also on it"] = ", ".join(y for y in also if fold(y) != fold(label(self.S[f["owner"]]))) or None
            self.put(x["k"], i, f, src)
            self.gap_note(i, f)
            if "every" in f and f["every"] is None and st(self.S[i]) != "done":
                self.notes.append("'%s' won't come back after this one. If this one isn't needed either: delete %s" % (label(x), i))
            if f.get("gone"):
                F = forecast(self.S, self.today)
                over, more = past(self.S, F, i)
                self.notes.append("note: %s's last day is %s. %s" % (label(x), nice(num(f["gone"]), self.today), "Nothing of theirs runs past it." if not over else "These run past it and need someone; until then the forecast assumes a replacement at the same pace: " + "; ".join(label(t) for t in over[:8])) + (" They help with these past it, which keep their owner and their date: " + "; ".join(label(t) for t in more[:8]) if more else ""))
            if do == "restore" and x["k"] == "project":  # and what went with it
                tx = [e["tx"] for e in self.events if e["id"] == i and e["f"].get("deleted")][-1:]
                went = [self.S[j] for j in dict.fromkeys(e["id"] for e in self.events if e["tx"] in tx and e["f"].get("deleted")) if self.S[j]["f"].get("deleted")]
                back = [t for t in went if t["k"] == "task" and t["f"].get("project") == i]
                on = {i} | {t["id"] for t in back}
                for y in back + [n for n in went if n["k"] == "note" and n["f"].get("on") in on]:
                    self.put(y["k"], y["id"], {"deleted": None}, src)
            if do == "restore" and x["k"] != "person":  # undoing an import takes the people it made as well
                off = unmade(self.events)
                for j in dict.fromkeys(self.S[e["id"]]["f"].get("owner") for e in list(self.new)):
                    if j in off and self.S[j]["f"].get("deleted"):
                        self.put("person", j, {"deleted": None}, src)
            home = self.S.get(x["f"].get("project")) if x["k"] == "task" else None
            if home and f.get("due") and (num(home["f"].get("due")) or num(f["due"])) < num(f["due"]) and st(self.S[i]) != "done":
                self.outrun = [*self.outrun, i]
            if x["k"] == "task" and self.S[i]["f"].get("lead") and f.get("status") == "doing" and "left" not in self.S[i]["f"] and not given.get("begun"):
                self.notes.append("note: '%s' is counted from %s. If it began another day: set \"%s\" begun=<that day>" % (label(self.S[i]), nice(num(self.S[i]["f"].get("begun")), self.today), label(self.S[i])))
            if x["k"] == "task" and f.get("status") == "done" and st(x) != "done":
                self.finished(self.S[i])
            elif do == "set":
                self.goes_on(x, given)
            if x["k"] == "task" and st(x) == "done" and st(self.S[i]) != "done" and x["f"].get("every"):
                y = self.S.get("%s~%d" % (turn(i)[0], turn(i)[1] + 1))
                if y and not y["f"].get("deleted") and st(y) != "done":
                    self.notes.append("note: the next one, due %s, is still there as well. If it isn't needed: delete %s" % (nice(num(y["f"].get("due")), self.today), y["id"]))
            if x["k"] == "project" and f.get("status") == "done":
                n = sum(st(t) != "done" for t in tasks_of(self.S, i))
                if n:
                    self.notes.append("note: %s in it still open, and hidden from now on" % many(n, "task is", "tasks are"))
        elif do == "status":
            if op.get("remove"):
                self.drop(op.get("ref"), op.get("to"), src)
            else:
                self.define(op.get("ref"), given, src)
            return None
        elif do == "note":
            if not str(op.get("text") or "").strip():
                raise Stop("a note needs text")
            if not op.get("on"):
                raise Stop("a note needs `on`: the task or project it is about")
            i = new_id("n")
            self.put("note", i, {"on": self.find(op["on"])["id"], "text": self.value("note", "text", op["text"])}, src)
            return i
        else:
            raise Stop("I don't know how to '%s'. Steps are: project, task, person, set, done, note, delete, restore, status." % do)
        x = self.S[i]
        if x["k"] == "task" and ("after" in x["f"] or "parent" in x["f"] or do == "restore"):
            path = knot(self.S, i)
            was = State(dict(self.S, **{i: S0})) if path and S0 and not S0["f"].get("deleted") else None
            if path and not (was and knot(was, i)):  # two people can each add half of a circle; the way out must stay open
                raise Stop("Those would wait for each other forever: " + " waits for ".join("'%s'" % label(self.S[p]) for p in path))
        return i

    def gap_note(self, i, f):
        """Say how a gap was understood: it was read out of a name."""
        for k, g in f.items():
            if k.startswith("gap:") and k in self.S[i]["f"]:
                self.notes.append("link: '%s' can start %s" % (label(self.S[i]), gap_says(g, "'%s'" % label(self.S[k[4:]]))))

    def finished(self, t):
        f = t["f"]
        left = [k for k in parts_of(self.S, t["id"]) if st(k) != "done"]
        if left:
            self.notes.append("note: '%s' is done but %s of it still open: %s" % (label(t), many(len(left), "part is", "parts are"), ", ".join(label(k) for k in left[:5])))
        self.again(t)

    def goes_on(self, x, given):
        """One that was over, whose last day or pace is set anew: makes the next one, if there is one to make."""
        t, made = self.S[x["id"]], len(self.new)
        if x["k"] != "task" or st(x) != "done" or st(t) != "done" or not t["f"].get("every") or not (given.get("ends") or given.get("every")):
            return False
        root, n = turn(t["id"])
        later = [y for y in live(self.S, "task") if turn(y["id"])[0] == root and turn(y["id"])[1] > n]
        if later:
            y = max(later, key=lambda y: turn(y["id"])[1])
            self.notes.append("note: that was an earlier time round of '%s'. The latest is %s, due %s: set it there" % (label(t), y["id"], nice(num(y["f"].get("due")), self.today)))
        else:
            self.again(t, 1)
        return len(self.new) > made

    def again(self, t, back=0):
        """The next time round of something that repeats, unless it is past its last day."""
        f = t["f"]
        if f.get("every"):
            root, n = turn(t["id"])
            i = "%s~%d" % (root, n + 1)
            old = self.S.get(i)
            due = next_date(f["every"], num(f.get("due")), self.today - back, month_day(self.S, t))  # taken up again, today is not too late
            if f.get("ends") and due > num(f["ends"]):
                if old is None or old["f"].get("deleted"):
                    self.notes.append("that was the last one: '%s' was to come back until %s. To go on: set %s ends=<a later day>" % (label(t), nice(num(f["ends"]), self.today), t["id"]))
            elif old is None or old["f"].get("deleted"):  # deleted: this one was finished before and that was undone
                links = {}
                for d in f.get("after") or ():
                    x = self.S.get(d)
                    if x and x["k"] == "task" and not x["f"].get("deleted"):
                        if x["f"].get("every") == f["every"]:  # the next one of that, there already or not
                            links["%s~%d" % (turn(d)[0], turn(d)[1] + 1)] = f.get("gap:" + d)
                        elif st(x) != "done":
                            links[d] = f.get("gap:" + d)
                        elif x["f"].get("every"):
                            self.notes.append("note: the next one doesn't wait for '%s', which comes back at another pace. Link it if it should" % label(x))
                self.put("task", i, dict({k: None for k in (old["f"] if old else ())}, **{k: v for k, v in f.items() if k in ("title", "project", "section", "owner", "with", "days", "lead", "every", "ends", "notes", "prio", "parent") or k.startswith("x:")}, **{"gap:" + d: g for d, g in links.items() if g}, **({"after": list(links)} if links else {}), due=iso(due)))
                if loop(self.S, i):
                    self.put("task", i, {"after": None})
                home = self.S.get(f.get("project"))
                past_ = home and not f.get("ends") and num(home["f"].get("due")) is not None and due > num(home["f"]["due"]) >= (num(f.get("due")) or 0)
                self.notes.append("comes back: '%s', due %s%s" % (label(t), nice(due, self.today), ", until %s" % nice(num(f["ends"]), self.today) if f.get("ends") else
                                  ". That is after %s is promised, %s. If it stops there: delete %s" % (label(home), nice(num(home["f"]["due"]), self.today), i) if past_ else ". If that was the last one: delete %s. To say when it stops: set %s ends=<day>" % (i, i)))

    def save(self):
        if not self.new:
            return None
        append(os.path.join(self.root, "log", slug(self.who) + ".jsonl"), self.new)
        return self.tx


# ---------------------------------------------------------------- saying it

def past(S, F, who):
    """Open work that runs past somebody's last day: (what they own, what they help with)."""
    xs = [t for t in live(S, "task") if st(t) != "done" and who in on_it(S, t) and F[t["id"]]["f"] > num(S[who]["f"]["gone"])]
    return [t for t in xs if t["f"].get("owner") == who], [t for t in xs if t["f"].get("owner") != who]


def missing(P, F, t):
    """Lena is there for 3 of its 5 days."""
    return ["%s is there for %s of its %s" % (label(P.S[i]), n or "none", many(m, "day")) for i, n, m in absent(P.S, F, t, P.today)]


def line(P, F, t, project=False):
    r, f = F[t["id"]], t["f"]
    w = word(P.S, t)
    bits = [P.names(t)] + ([w] if w else [])
    if st(t) == "done":
        bits.append("done " + nice(r["f"], P.today) + (", %s after its promise" % many(r["f"] - num(f["due"]), "day") if r["late"] else ""))
    elif not r["dated"]:
        bits.append("no date")
    else:
        bits.append("finishes " + nice(r["f"], P.today) if r["f"] != r["s"] or st(t) == "doing" else ("on " if r["f"] - P.today > 1 else "") + nice(r["f"], P.today))
        if r["late"]:
            bits.append("LATE, promised " + nice(num(f["due"]), P.today))
        elif f.get("due"):
            bits.append("promised " + nice(num(f["due"]), P.today))
        if f.get("lead") and st(t) != "doing" and r["s"] < P.today:
            bits.append("counted from " + nice(r["s"], P.today))
    if st(t) == "waiting" and not (w and not f.get("waiting_on") and not f.get("until")):
        bits.append("waiting on " + f.get("waiting_on", "something not written down") + (" until " + nice(num(f["until"]), P.today) if f.get("until") else ""))
    if f.get("prio"):
        bits.append(f["prio"] + " priority")
    if f.get("every") and st(t) != "done":
        bits.append(pace(f["every"]) + (" until " + nice(num(f["ends"]), P.today) if f.get("ends") else ""))
    mark = {"todo": "[ ]", "doing": "[~]", "waiting": "[!]", "done": "[x]"}[st(t)]
    return "%s %s  %s  (%s)" % (mark, P.full(t) if project else label(t), ", ".join(bits), t["id"])


def room_says(P, end, due, y, was=None):
    """How much room there is before a promise, so that it adds up with the finish beside it. y is what spare() says: it counts from the earliest the work could be done."""
    here = P.S.once("calendar", lambda: Calendar(P.S)).count(end + 1, due, None)
    was = ", was %d" % was if was is not None and was != y and was >= 0 else ""
    if y == here:
        return (many(y, "working day") if y > 0 else "nothing") + " to spare" + (" (%s)" % was[2:] if was else "")
    early = " if everything is done as early as it can be"
    return "%s to spare (%d%s%s)" % (many(here, "working day"), y, early, was) if here > 0 else many(y, "working day") + " to spare" + (" (%s)" % was[2:] if was else "") + early


def names(xs, most=3):
    return ", ".join("'%s'" % label(x) for x in xs[:most]) + (" and %d more" % (len(xs) - most) if len(xs) > most else "")


def tell_ripple(P, F0, F1, limit=8):
    moved, _, ends = ripple(P.S0, F0, P.S, F1)
    mine = {e["id"] for e in P.new}
    moved = sorted(moved, key=lambda m: m[2])
    late0, late1 = lambda m: F0[m[0]]["late"], lambda m: F1[m[0]]["late"]
    broke, back = [m for m in moved if late1(m) and not late0(m)], [m for m in moved if late0(m) and not late1(m)]
    still = [m for m in moved if late0(m) and late1(m)]
    out = []

    def news(p):
        """What became of the promises in a project, which its own finish can hide."""
        bits = []
        for ms, one, more in ((broke, "now misses its promise", "now miss their promises"), (back, "makes its promise again", "make their promises again"), ([m for m in still if m[2] > m[1]], "was late and slips further", "were late and slip further")):
            xs = [P.S[m[0]] for m in ms if P.S[m[0]]["f"].get("project") == p]
            if xs:
                bits.append("%s %s" % (names(xs), one if len(xs) == 1 else more))
        return bits
    for p, a, b, due, x, y in ends:
        s = "%s now finishes %s instead of %s" % (label(p), nice(b, P.today), nice(a, P.today)) if a != b else "%s still finishes %s" % (label(p), nice(b, P.today))
        event = kept(P.S, F1, p)
        if event:
            s += ", after %s, in time for the promised %s" % (label(event), nice(due))
        elif due is not None:
            s += ", %s after the promised %s" % (many(b - due, "day"), nice(due, P.today)) if b > due else ", promised %s, with %s" % (nice(due, P.today), room_says(P, b, due, y, x))
        out.append("EFFECT  " + "; ".join([s] + news(p["id"])))
    told = {p["id"] for p, *_ in ends}
    for i in dict.fromkeys(P.S[m[0]]["f"].get("project") for m in moved):
        if i in P.S and i not in told and project_end(P.S, F1, i)[0] is not None:
            s = "%s still finishes %s" % (label(P.S[i]), nice(project_end(P.S, F1, i)[0], P.today))
            out.append("EFFECT  " + (s + ", but " + "; ".join(news(i)) if news(i) else s + ", with as much room as before"))
    seen = lambda ms: [m for m in ms if m[0] not in mine]
    first = [(m, "  NOW LATE, promised ") for m in seen(broke)] + [(m, "  back on time, promised ") for m in seen(back)] + [(m, "  STILL LATE, promised ") for m in seen(still)]
    rest = seen([m for m in moved if not late0(m) and not late1(m)])
    if first or rest:
        out.append("EFFECT  %s because of this:" % many(len(first) + len(rest), "other task moves", "other tasks move"))
        for (i, a, b), text in first + [(m, "") for m in rest[:limit]]:  # what became of a promise comes first and is never left out
            out.append("        %s: %s -> %s%s" % (label(P.S[i]), nice(a, P.today), nice(b, P.today), text and text + nice(num(P.S[i]["f"]["due"]), P.today)))
        if len(rest) > limit:
            out.append("        and %d more, none of them late" % (len(rest) - limit))
    return out


def outrun(P):
    """Tasks promised in this change for later than their project is, once the whole change is in."""
    out = {}
    for i in P.outrun:
        t = P.S[i]["f"]
        home = P.S.get(t.get("project"))
        if home and t.get("due") and home["f"].get("due") and t["due"] > home["f"]["due"]:
            out[home["id"]] = "note: %s itself is still promised for %s. If that promise moved too, set it on the project" % (label(home), nice(num(home["f"]["due"]), P.today))
    moved, still = {}, {}
    for e in P.new:  # what was to go on until a promise that has moved
        was, now = P.S0[e["id"]]["f"].get("due") if e["id"] in P.S0 else None, P.S[e["id"]]["f"]
        home = e["id"] if e["k"] == "project" else now.get("project")
        if e["k"] in ("task", "project") and e["f"].get("due") and was and home and was != now.get("due"):
            moved.setdefault((home, was), []).append(e["id"])
    for t in live(P.S, "task") if moved else ():
        by = [i for i in moved.get((t["f"].get("project"), t["f"].get("ends")), ()) if i != t["id"]]
        if by and t["f"].get("every") and st(t) != "done":
            still.setdefault((t["f"]["ends"], P.S[by[-1]]["f"]["due"]), []).append(t)
    for (was, now), ts in still.items():
        out[was, now] = "note: still %s back until %s, the day that promise was for: %s. If that moved too: ends=%s on %s" % (
            "comes" if len(ts) == 1 else "come", nice(num(was), P.today), "; ".join("'%s' [%s]" % (label(t), t["id"]) for t in ts[:4]) + (" and %d more" % (len(ts) - 4) if len(ts) > 4 else ""), now, "it" if len(ts) == 1 else "each")
    return list(out.values()) + comes(P) + shut(P)


def rounds(S, t, today):
    """How many more times something that repeats comes back after this one, if it is done today, and the day of the last."""
    f, n = t["f"], 0
    d = last = num(f.get("due"))
    day, end = month_day(S, t), num(f["ends"])
    while n < 5000:
        d = next_date(f["every"], d, today if not n else d, day)
        if d > end:
            break
        n, last = n + 1, d
    return n, last


def comes(P):
    """How often what this change touched still comes back: the count is a last day, so another pace or date changes how many there are."""
    says = []
    for i in dict.fromkeys(e["id"] for e in P.new if e["k"] == "task" and {"ends", "every", "due"} & set(e["f"])):
        t, was = P.S[i], P.S0.get(i)
        f = t["f"]
        if f.get("deleted") or st(t) == "done" or not (f.get("every") and f.get("ends")) or not was and turn(i)[1] > 1 or was and all(was["f"].get(k) == f.get(k) for k in ("ends", "every", "due")):
            continue
        n, last = rounds(P.S, t, P.today)
        home = P.S.get(f.get("project"))
        over = home and home["f"].get("due") and f["ends"] > home["f"]["due"]
        says.append("'%s' comes back %s until %s: %s%s" % (label(t), pace(f["every"]), nice(num(f["ends"]), P.today), "%d more after this one, the last due %s" % (n, nice(last, P.today)) if n else "this one is the last",
                    ". That goes on after %s is promised, %s, so the project will look late: take it out of the project if it isn't part of it" % (label(home), nice(num(home["f"]["due"]), P.today)) if over else ""))
    return says[:6] + (["and %d more that come back" % (len(says) - 6)] if len(says) > 6 else [])


def shut(P):
    """Promises that this change puts on a day nobody works."""
    cal, was, xs = Calendar(P.S), Calendar(P.S0), []
    closed = any(e["k"] == "plan" and {"week", "holidays"} & set(e["f"]) for e in P.new)
    given = {e["id"] for e in P.new if e["f"].get("due")}
    for x in live(P.S, "task") + live(P.S, "project") if closed or given else ():
        d = num(x["f"].get("due"))
        if d is None or d < P.today or cal.free(d, None) or st(x) == "done" or x["f"].get("status") == "done":
            continue
        if x["k"] == "task" and x["f"].get("every") and (x["f"]["every"][-1] == "d" or x["id"] not in P.S0 and turn(x["id"])[1] > 1):  # days it worked out by itself
            continue
        if x["id"] in given and x["f"]["due"] != P.S0.get(x["id"], {"f": {}})["f"].get("due") or closed and was.free(d, None):
            xs.append(x)
    if not xs:
        return []
    say = lambda x: "'%s', %s%s" % (label(x), nice(num(x["f"]["due"]), P.today), ", a holiday" if num(x["f"]["due"]) in cal.closed else "")
    return ["note: promised for a day nobody works here: %s. Right for some, such as an opening; otherwise ask which day was meant" % ("; ".join(say(x) for x in xs[:4]) + (" and %d more" % (len(xs) - 4) if len(xs) > 4 else ""))]


def early(P):
    """Tasks ticked off in this change while something they wait for is open: the wrong one may have been meant."""
    out = []
    for i in dict.fromkeys(e["id"] for e in P.new if e["k"] == "task" and e["f"].get("status") == "done"):
        t = P.S[i]
        if st(t) != "done" or t["f"].get("deleted") or i in P.S0 and st(P.S0[i]) == "done":
            continue
        for d in t["f"].get("after") or ():
            g = t["f"].get("gap:" + d, "")
            if d in P.S and not P.S[d]["f"].get("deleted") and st(P.S[d]) != "done" and not (g and (gap_of(g)[0] and st(P.S[d]) == "doing" or gap_of(g)[1] < 0)):
                out.append((t, P.S[d]))
    if not out:
        return []
    return ["note: '%s' waits for '%s', which is still open. Is that done too, or was another one meant?" % (label(t), label(d)) for t, d in out[:3]] + (["note: and %d more like that" % (len(out) - 3)] if len(out) > 3 else [])


def tell_load(P, F0, F1):
    """Who has too much once this is done, and what it was before."""
    mon, over = P.today - (P.today + 3) % 7, lambda w: w["work"] > w["room"] + .5
    last = max((F1[e["id"]]["f"] for e in P.new if e["id"] in F1), default=0)
    weeks = min(200, max(6, (last - mon) // 7 + 1))
    A, B, same = loads(P.S0, F0, P.today, weeks), loads(P.S, F1, P.today, weeks), []
    for i, ws in B.items():
        was = [w["work"] for w in A.get(i, [])] or [0] * weeks
        more = [(w, x) for w, x in zip(ws, was) if over(w) and w["work"] > x + .05]
        if more:
            print("LOAD    %s has too much: %s%s" % (label(P.S[i]), "; ".join("week of %s, %.1f days of work, %s there (%.1f before)" % (plain_day(P, w["week"])[4:], w["work"], many(w["room"], "day"), x) for w, x in more[:3]), "; and %s" % many(len(more) - 3, "more week") if len(more) > 3 else ""))
        elif any(map(over, ws)):
            same.append(label(P.S[i]))
        elif i in A and any(map(over, A[i])):
            print("LOAD    %s no longer has too much" % label(P.S[i]))
    if same:
        print("LOAD    too much already, and no worse for this: %s" % ", ".join(same))
    if not any(over(w) for ws in B.values() for w in ws):
        print("LOAD    nobody has too much, %d weeks ahead" % weeks)


def commit(P, a):
    """Save, then say what was saved and what it moved."""
    F0, F1 = forecast(P.S0, P.today), forecast(P.S, P.today)
    touched = list(dict.fromkeys(e["id"] for e in P.new))
    tx = None if getattr(a, "dry_run", False) else P.save()  # before anything is said: whoever is reading may stop listening
    if len(touched) > 60:
        print("%d things changed; the first 60:" % len(touched))
        touched.sort(key=lambda i: not (i in F1 and F1[i]["late"] and st(P.S[i]) != "done"))
    for i in touched[:60]:
        x = P.S[i]
        if x["k"] == "task" and not x["f"].get("deleted"):
            print(line(P, F1, x, True))
        elif x["f"].get("deleted"):
            print("deleted %s: %s  (%s)" % (x["k"], label(x), i))
        elif x["k"] == "plan" and all(k.startswith("status:") for e in P.new if e["id"] == i for k in e["f"]):
            pass  # the notes say it
        elif x["k"] == "plan":
            print("plan: %s  (plan)" % label(x))
            for e in days_off(x["f"]) if any({"week", "holidays"} & set(e["f"]) for e in P.new if e["id"] == i) else ():
                print("  " + e)
        elif x["k"] != "person" or "new person: " + label(x) not in P.notes:
            print("%s: %s  (%s)" % (x["k"], label(x), i))
    for n in P.notes + outrun(P) + early(P):
        print(n)
    for t in live(P.S, "task") if len(touched) <= 60 else ():
        for s in missing(P, F1, t) if "with" in t["f"] else ():
            if t["id"] not in P.S0 or absent(P.S0, F0, P.S0[t["id"]], P.today) != absent(P.S, F1, t, P.today):
                print("note: '%s' keeps its date, but %s" % (label(t), s))
    for s in tell_ripple(P, F0, F1):
        print(s)
    if a.cmd == "move" or a.cmd == "batch" and a.dry_run:
        tell_load(P, F0, F1)
    if getattr(a, "dry_run", False):
        print("NOTHING SAVED: this was a what-if")
    elif tx:
        print("saved %s" % tx)


def days_off(f):
    """The working week and the days the team is closed, in words."""
    week = [("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")[d] for d in f.get("week") or range(5)]
    runs = []
    for d in sorted({num(x) for x in f.get("holidays") or ()}):
        if runs and d == runs[-1][1] + 1:
            runs[-1][1] = d
        else:
            runs.append([d, d])
    say = lambda d: nice(d) + date.fromordinal(d + EPOCH).strftime(" %Y")
    return ["working week: " + ", ".join(week), "closed: " + ("; ".join(say(a) + (" to " + say(b) if b > a else "") for a, b in runs) or "no holidays set")]


def cause(P, F, i):
    """The first cause of a date, in words."""
    t, r = P.S[i], F[i]
    if t["f"].get("lead") and st(t) != "doing" and r["why"] in ("dep", "start", "due") and r["s"] <= P.today:
        n = max(1, up(t["f"]["lead"]))
        by = P.S[r["by"]] if r["by"] and st(P.S[r["by"]]) == "done" and r["gap"] == "" else None
        return "%s, counted from %s%s%s" % (many(n, "calendar day"), nice(r["s"], P.today), ", when '%s' was over" % label(by) if by else "", "; that time is up, so it is expected any day" if r["s"] + n - 1 < P.today else "")
    if r["why"] == "begun":
        if "left" in t["f"]:
            return "%s of work left as of %s" % (many(t["f"]["left"], "day") if t["f"]["left"] == 1 else "%g days" % t["f"]["left"], nice(num(t["f"].get("left_at")) if t["f"].get("left_at") else P.today, P.today))
        return "started %s" % nice(r["s"], P.today)
    if r["why"] == "dep" and r["by"] == r["at"] and r["gap"] not in ("", "part"):
        return "can start %s" % gap_says(r["gap"], label(P.S[r["at"]]))
    begin, until = holds(P.S)[i]
    whose, seen = t, {i}
    while r["why"] == "until" and (st(whose) != "waiting" or num(whose["f"].get("until")) != until) and whose["f"].get("parent") in F and whose["f"]["parent"] not in seen:
        whose = P.S[whose["f"]["parent"]]  # it is held by what it is part of
        seen.add(whose["id"])
    return {"today": "could start today", "start": "can't start before %s%s" % (nice(begin, P.today), "" if num(t["f"].get("start")) else ", like what it is part of"), "until": "waiting on %s until %s" % (whose["f"].get("waiting_on", "something"), nice(until, P.today)),
            "due": "put on its promised date, as there is room", "dep": "waits for the one before", "done": "done"}[r["why"]]


def brief(P, F, me=None):
    """What matters today, for one person or everyone."""
    T = [t for t in live(P.S, "task") if st(t) != "done" and not paused(P.S, t)]
    has = {t["f"].get("parent") for t in T}
    mine = [t for t in T if me is None or me in on_it(P.S, t)]
    after, _, gaps = waits(P.S)
    cal = P.S.once("calendar", lambda: Calendar(P.S))

    def clear(t, d, g):
        """Whether a link lets it start today. One counted from a start needs that start to have happened."""
        return opens(cal, F[d], g, 0 if t["f"].get("days") == 0 and not t["f"].get("lead") else 1) <= P.today and (not gap_of(g)[0] or st(P.S[d]) in ("doing", "done")) if g else st(P.S[d]) == "done"
    ready = lambda t: st(t) in ("todo", "doing") and t["id"] not in has and all(clear(t, d, g) for d in after[t["id"]] for g in (gaps[t["id"]][d] if t["id"] in gaps else ("",)))
    rank = lambda t: (not F[t["id"]]["late"], t["f"].get("prio") != "high", t["id"] in undated(P.S), F[t["id"]]["f"] - 2 * down[t["id"]], t["pos"])
    now = [t for t in mine if ready(t) and F[t["id"]]["dated"] and (F[t["id"]]["s"] <= P.today or st(t) == "doing")]
    down = downstream(P.S, [t["id"] for t in now] + [t["id"] for t in mine if st(t) == "waiting"])
    now.sort(key=rank)
    ids = {t["id"] for t in now}
    owned = {p["id"] for p in live(P.S, "project") if me and p["f"].get("owner") == me}
    late = lambda t: F[t["id"]]["late"]
    event = lambda t: t["f"].get("days") == 0 and F[t["id"]]["dated"] and F[t["id"]]["f"] <= P.today + 7
    yours = [t for t in T if t["f"].get("project") in owned and t["f"].get("owner") != me and (late(t) or event(t) or not P.owner(t) and t["f"].get("days") != 0)]  # what whoever runs it should know, though it isn't theirs to do
    yours.sort(key=lambda t: (not late(t), not event(t), F[t["id"]]["s"], t["pos"]))
    return {"now": now, "yours": yours, "waiting": [t for t in mine if st(t) == "waiting"], "late": [t for t in mine if F[t["id"]]["late"] and t["id"] not in ids and st(t) != "waiting"],
            "soon": sorted([t for t in mine if t["id"] not in ids and st(t) != "waiting" and not F[t["id"]]["late"] and F[t["id"]]["dated"] and F[t["id"]]["s"] <= P.today + 7], key=lambda t: (F[t["id"]]["s"], t["pos"])),
            "quiet": [t for t in mine if st(t) == "doing" and num(t["u"][:10]) <= P.today - 7], "loose": [t for t in mine if not F[t["id"]]["dated"]], "nobody": [t for t in T if not P.owner(t) and me is None and t["f"].get("days") != 0], "down": down}


def cmd_today(P, a):
    me = P.person(a.who) if a.who else None
    F = forecast(P.S, P.today)
    b = brief(P, F, me)
    if a.json:
        return dump({k: [t["id"] for t in v] if k != "down" else {i: n for i, n in v.items() if n} for k, v in b.items()})
    print("%s, %s%s" % (label(P.S["plan"]) if "plan" in P.S else "Plan", nice(P.today), ", for " + label(P.S[me]) if me else ""))
    ring = [i for i in sorted(looped(P.S))[:200] if loop(P.S, i)]
    if ring:
        print("CIRCLE: %s wait for each other, so these dates can't be trusted. Two people probably linked them at once; ask which link goes" % " and ".join(sorted("'%s'" % label(P.S[i]) for i in ring)[:4]))
    for p in [p for p in live(P.S, "person") if p["f"].get("gone")]:
        over, more = past(P.S, F, p["id"])
        if (over or more) and me is None:
            print("LEAVING: %s's last day is %s. %s" % (label(p), nice(num(p["f"]["gone"]), P.today), ". ".join(head + "; ".join(label(t) for t in xs[:6]) for head, xs in (("Still theirs after it: ", over), ("Still helping after it with: ", more)) if xs)))
    for p in live(P.S, "project"):
        if p["f"].get("status", "active") == "active" and (me is None or p["f"].get("owner") == me or any(me in on_it(P.S, t) for t in tasks_of(P.S, p["id"]))):
            print(project_line(P, F, p))
    for k, head in (("now", "DO NOW"), ("yours", "ALSO IN YOUR PROJECT"), ("late", "LATE, but not ready to start"), ("waiting", "WAITING ON SOMEONE"), ("soon", "NEXT 7 DAYS"), ("quiet", "NO NEWS FOR A WEEK"), ("nobody", "NOBODY'S JOB")):
        if b[k]:
            print("\n%s (%d)" % (head, len(b[k])))
            for t in b[k][:15]:
                n = b["down"].get(t["id"], 0)
                print("  " + line(P, F, t, True) + ("  <- %s for this" % many(n, "task waits", "tasks wait") if n and k in ("now", "waiting") else ""))
            if len(b[k]) > 15:
                print("  and %d more" % (len(b[k]) - 15))
    if b["loose"]:
        print("\n%s no date, no size and nothing waiting on %s, so not in the forecast." % (many(len(b["loose"]), "task has", "tasks have"), "it" if len(b["loose"]) == 1 else "them"))
    if not any(b[k] for k in ("now", "yours", "late", "waiting", "soon")):
        print("\nNothing needs doing today.")


def project_line(P, F, p):
    ts = tasks_of(P.S, p["id"])
    end, _ = project_end(P.S, F, p["id"])
    due, room = num(p["f"].get("due")), spare(P.S, F, p)
    s = "%s [%s]: %d of %d done" % (label(p), p["id"], sum(st(t) == "done" for t in ts), len(ts))
    if p["f"].get("status", "active") != "active":
        s += ", " + p["f"]["status"]
    if end is not None:
        s += ", finishes " + nice(end, P.today)
        if due is not None:
            event = kept(P.S, F, p)
            s += ", after %s, in time for the promised %s" % (label(event), nice(due)) if event else ", %s LATE (promised %s)" % (many(end - due, "day"), nice(due, P.today)) if end > due else ", promised %s, %s" % (nice(due, P.today), room_says(P, end, due, room))
    elif due is not None:
        s += ", promised " + nice(due, P.today)
    guessed = sum(1 for t in ts if st(t) != "done" and not F[t["id"]]["est"] and not (st(t) == "waiting" and t["f"].get("until")) and not (t["f"].get("start") and t["f"].get("due")))
    if end is not None and guessed:
        s += " (%s no size, counted as 1 day)" % many(guessed, "task has", "tasks have")
    return s


def cmd_status(P, a):
    """The statuses in order, and how many tasks are in each."""
    count = {}
    for t in live(P.S, "task"):
        i = stage(P.S, t)["id"]
        count[i] = count.get(i, 0) + 1
    if a.json:
        return dump([{"id": s["id"], "name": s["name"], "kind": s["kind"], "tasks": count.get(s["id"], 0)} for s in stages(P.S)])
    for s in stages(P.S):
        print("%s%s: %s" % (s["name"], "" if s["id"] in STATUS else ", a kind of " + SAY[s["kind"]].lower(), many(count.get(s["id"], 0), "task")))
    if len(stages(P.S)) == 4:
        print("To add your own: status \"In review\" kind=doing")


def cmd_plan(P, a):
    F = forecast(P.S, P.today)
    pick = P.stage(a.status) if a.status else None
    among = lambda t: not pick or stage(P.S, t) == pick or st(t) == pick["id"]  # one of the four means every status of that kind
    ps = [P.find(a.project, ("project",))] if a.project else [p for p in live(P.S, "project") if a.all or p["f"].get("status", "active") == "active"]
    if a.json:
        return dump({"today": iso(P.today), "projects": [dict(p["f"], id=p["id"], finishes=iso(project_end(P.S, F, p["id"])[0])) for p in ps],
                     **({"statuses": [{"name": s["name"], "kind": s["kind"]} for s in stages(P.S)]} if len(stages(P.S)) > 4 else {}),
                     "tasks": [dict({k: v for k, v in t["f"].items() if k != "word"}, **({"word": word(P.S, t)} if word(P.S, t) else {}), id=t["id"], status=st(t), owner=P.owner(t), **also(P, t), starts=iso(F[t["id"]]["s"]) if F[t["id"]]["dated"] else None, finishes=iso(F[t["id"]]["f"]) if F[t["id"]]["dated"] else None, late=F[t["id"]]["late"])
                               for t in live(P.S, "task") if (t["f"].get("project") in {p["id"] for p in ps} or not a.project) and among(t)]})
    ids = {p["id"] for p in live(P.S, "project")}
    groups = [(p, tasks_of(P.S, p["id"])) for p in ps]
    if not a.project:
        groups.append((None, [t for t in live(P.S, "task") if t["f"].get("project") not in ids]))
    if pick:
        a.all = a.all or pick["kind"] == "done"
        groups = [(p, [t for t in ts if among(t)]) for p, ts in groups]
        groups = [(p, ts) for p, ts in groups if ts]
        if not groups:
            return print("Nothing is in %s." % pick["name"])
    if not any(ts or p for p, ts in groups):
        print("Nothing planned yet.")
    for p, ts in groups:
        if p or ts:
            print(("\n" if p is not groups[0][0] and ps else "") + (project_line(P, F, p) if p else "No project"))
        done = [t for t in ts if st(t) == "done"]
        if not a.all:
            ts = [t for t in ts if st(t) != "done"]
        T, secs, shown = {t["id"] for t in ts}, {}, set()
        for t in ts:
            if t["f"].get("parent") not in T:
                secs.setdefault(t["f"].get("section"), []).append(t)
        for sec, tops in secs.items():
            if sec:
                print("  " + sec)
            for t in tops:
                show(P, F, t, T, 2 if sec else 1, shown)
        for t in ts:  # parts of each other, or a very deep nest: no line may go missing
            if t["id"] not in shown:
                show(P, F, t, T, 1, shown)
        if done and not a.all:
            print("  (%s hidden; --all shows them)" % many(len(done), "finished task"))


def also(P, t):
    """Its helpers by name, for --json. Nothing when it has none."""
    xs = [{"name": label(P.S[i]), "share": n} for i, n in helpers(P.S, t)]
    return {"with": xs} if xs or "with" in t["f"] else {}


def show(P, F, t, among, depth, shown):
    shown.add(t["id"])
    w = [tied(P.S, t, d) for d in t["f"].get("after") or () if d in F and (st(P.S[d]) != "done" or F[t["id"]]["at"] == d)]
    print("  " * depth + line(P, F, t) + ("  after: " + "; ".join(w) if w and st(t) != "done" else ""))
    for k in parts_of(P.S, t["id"]):
        if k["id"] in among and k["id"] not in shown and depth < 20:
            show(P, F, k, among, depth + 1, shown)


def cmd_get(P, a):
    x = P.S.get("plan") if a.ref == "plan" else None
    if x and not a.json:
        f = x["f"]
        print("%s (plan)" % label(x))
        for s in days_off(f):
            print("  " + s)
        if f.get("tz"):
            print("  time zone: " + f["tz"])
        print("  statuses: " + ", ".join(s["name"] for s in stages(P.S)))
        return print("  %s, %s, %s" % (many(len(live(P.S, "project")), "project"), many(len(live(P.S, "task")), "task"), many(len(live(P.S, "person")), "person", "people")))
    x = x or P.find(a.ref)
    F = forecast(P.S, P.today)
    if a.json:
        return dump(dict(x, **({"word": word(P.S, x)} if x["k"] == "task" and word(P.S, x) else {}), history=[{"change": e["tx"], "when": e["t"], "who": e["w"], "source": e.get("src"), "fields": {f: list(v) for f, v in d.items()}} for e, d in told(P, {x["id"]})[::-1]], forecast={k: iso(v) if k in "sf" else v for k, v in F[x["id"]].items()} if x["id"] in F else None))
    if x["k"] == "task":
        print(line(P, F, x, True))
        if F[x["id"]]["dated"] and st(x) != "done":
            print("  %s to %s: %s" % (nice(F[x["id"]]["s"]), nice(F[x["id"]]["f"]), cause(P, F, x["id"])))
        for s in missing(P, F, x):
            print("  %s. The date doesn't move for it" % s)
        for k, head in (("after", "waits for"),):
            for d in x["f"].get(k) or ():
                if d in F:
                    g = x["f"].get("gap:" + d)
                    print("  %s: %s%s" % (head, line(P, F, P.S[d], True), ", and can start " + gap_says(g, "it") if g else ""))
        for t in live(P.S, "task"):
            if x["id"] in (t["f"].get("after") or ()):
                print("  holds up: " + line(P, F, t, True))
            if t["f"].get("parent") == x["id"]:
                print("  part: " + line(P, F, t))
    elif x["k"] == "project":
        print(project_line(P, F, x))
    else:
        print("%s (%s)" % (label(x), x["id"]))
        for t in live(P.S, "task"):
            if x["id"] in on_it(P.S, t) and st(t) != "done":
                print("  " + line(P, F, t, True))
    skip = {"every", "ends", "title", "name", "owner", "project", "status", "after", "parent", "left_at", "word", "with"}
    for f, v in x["f"].items():
        if f not in skip and not f.startswith("gap:"):
            print("  %s: %s" % (f[2:] if f.startswith("x:") else f, v if not isinstance(v, list) else ", ".join(" to ".join(y) if isinstance(y, list) else str(y) for y in v)))
    if x["k"] == "project" and P.S.get(x["f"].get("owner")):
        print("  owner: " + label(P.S[x["f"]["owner"]]))
    for n in live(P.S, "note"):
        if n["f"].get("on") == x["id"]:
            print("  %s, %s: %s" % (n["f"].get("said_at") or n["t"][:10], n["f"].get("said_by") or n["by"], n["f"].get("text", "")))
    tell_history(P, x)


def as_much(P, F, path):
    """Tasks beside the chain that would move the same date if they took one working day more."""
    cal, (after, kids, gaps), out, on = Calendar(P.S), waits(P.S), {}, set(path)

    def lets(j, d, f, size):
        """The first day d would let j start if d ended on day f."""
        return max(opens(cal, dict(F[d], f=f), g, size) if g else f + size for g in (gaps[j][d] if j in gaps else ("",)))
    for j in path:
        t, r = P.S[j]["f"], F[j]
        opened = any(st(P.S[k]) != "done" for k in kids.get(j, ()))
        for d in after[j] + kids.get(j, []):
            if d in on or d in out or st(P.S[d]) == "done" or not F[d]["dated"] or st(P.S[j]) == "done":
                continue
            f = F[d]["f"] + 1 if P.S[d]["f"].get("lead") else cal.step(F[d]["f"] + 1, P.S[d]["f"].get("owner"))
            who, size, begin = None if t.get("lead") else t.get("owner"), int(t.get("days") != 0), r["s"]
            if d in kids.get(j, ()) or opened and not ("days" in t or "left" in t or "lead" in t) or r["why"] == "begun":
                hit = f > r["f"] and (d in kids.get(j, ()) or r["why"] != "begun")
            else:
                if opened:  # it shows its first part's start, so work out when its own work could begin
                    begin = max([P.today] + [x or 0 for x in holds(P.S)[j]] + [lets(j, x, F[x]["f"], size) for x in after[j] if st(P.S[x]) != "done"])
                    begin = cal.step(begin, who) if size else begin
                hit = r["by"] not in kids.get(j, ()) and (cal.step(lets(j, d, f, size), who) if size else lets(j, d, f, size)) > begin
            if hit:
                out[d] = True
    return list(out)


def cmd_why(P, a):
    x = P.find(a.ref, ("task", "project"))
    F = forecast(P.S, P.today)
    i = x["id"]
    if a.json:
        j = i if x["k"] == "task" else project_end(P.S, F, i)[1]
        return dump({"finishes": iso(F[j]["f"]) if j else None, "promised": x["f"].get("due"), "soonest": iso(F[j]["soon"]) if j else None,
                     "also": [{"id": k, "title": label(P.S[k]), "owner": P.owner(P.S[k])} for k in as_much(P, F, chain(P.S, F, j))] if j else [],
                     "chain": [{"id": k, "title": label(P.S[k]), "owner": P.owner(P.S[k]), "starts": iso(F[k]["s"]), "finishes": iso(F[k]["f"]), "because": cause(P, F, k)} for k in chain(P.S, F, j)] if j else []})
    if x["k"] == "project":
        print(project_line(P, F, x))
        _, i = project_end(P.S, F, i)
        if not i:
            return print("No open work with a date in it.")
    placed = F[i]["why"] == "due" and F[i]["soon"] < F[i]["f"]
    if placed:
        print("%s is put on its promised date, %s, as there is room. The soonest it could be is %s, if nothing waited for its promised date, because:" % (label(P.S[i]), nice(F[i]["f"], P.today), nice(F[i]["soon"], P.today)))
        F = _forecast(P.S, P.today, True)
        for r in F.values():
            r.update({k + "_soon": r[k] for k in ("by", "at", "gap")})
    else:
        print("%s finishes %s because:" % (label(P.S[i]), nice(F[i]["f"], P.today)))
    for n, j in enumerate(chain(P.S, F, i), 1):
        r, away = F[j], ""
        t = P.S[j]
        if t["f"].get("owner") in P.S:
            hit = [o for o in P.S[t["f"]["owner"]]["f"].get("off") or () if num(o[0]) <= r["f"] and num(o[1]) >= (r["s"] if n == 1 or not r["by"] else min(r["s"], F[r["by"]]["f"]))]
            away = "; %s is away %s" % (P.owner(t), ", ".join("%s to %s" % (nice(num(p)), nice(num(q))) for p, q in hit)) if hit and st(t) != "done" else ""
        print("  %d. %s: %s to %s, %s  (%s%s)" % (n, label(t), nice(r["s"]), nice(r["f"]), P.names(t), cause(P, F, j), away + "".join("; " + s for s in missing(P, F, t))))
    early = [j for j in chain(P.S, F, i) if F[j]["why"] == "due" and j != i]
    if early:  # worked out, not guessed: something else may hold it as well
        S = State({j: dict(x, f={k: v for k, v in x["f"].items() if k != "due"}) if j in early else x for j, x in P.S.items()})
        print("%s put on %s promised date but could be done sooner. That is right for an event. If %s wait until then, this could finish %s: set a start or a size, or `done`, or take the date off." % (
            " and ".join("'%s'" % label(P.S[j]) for j in early) + (" is" if len(early) == 1 else " are"), "its" if len(early) == 1 else "their", "it needn't" if len(early) == 1 else "they needn't", nice(_forecast(S, P.today, placed)[i]["f"], P.today)))
    level = [label(P.S[j]) for j in as_much(P, F, chain(P.S, F, i))]
    if level:
        print("There is no room beside these either: %s. To finish sooner, both sides have to get shorter." % "; ".join("'%s'" % x for x in level[:6]) + (" and %d more" % (len(level) - 6) if len(level) > 6 else ""))
    else:
        print("Every other task has some room before it moves this date. To finish sooner, shorten, split or reassign one of these.")
    gaps = [j for j in chain(P.S, F, i) if F[j]["by"] == F[j]["at"] and F[j]["gap"] not in ("", "part")]
    if gaps:
        print("Or change a gap: %s." % "; ".join("'%s' can start %s" % (label(P.S[j]), gap_says(F[j]["gap"], "'%s'" % label(P.S[F[j]["at"]]))) for j in gaps))
    heads = [label(P.S[F[j]["at"]]) for j in gaps if gap_of(F[j]["gap"])[0]]
    if heads:
        print("Of %s only the first day counts here: making it shorter changes nothing." % " and ".join("'%s'" % x for x in heads))


def tell_later(P, later, where):
    for i, x in later.items():
        print("NO DATE, so %s: %s has %s of work in %s that nothing waits for: %s" % (where, label(P.S[i]), "%g %s" % (round(x["work"], 1), "day" if round(x["work"], 1) == 1 else "days"), many(len(x["tasks"]), "task"), "; ".join(label(P.S[t]) for t in x["tasks"][:5]) + (" and %d more" % (len(x["tasks"]) - 5) if len(x["tasks"]) > 5 else "")))


def cmd_load(P, a):
    if not 1 <= a.weeks <= 52:
        raise Stop("--weeks is from 1 to 52")
    F = forecast(P.S, P.today)
    L, later = loads(P.S, F, P.today, a.weeks), anytime(P.S, F)
    if a.json:
        return dump(dict({label(P.S[i]): [dict(w, week=iso(w["week"]), work=round(w["work"], 1)) for w in ws] for i, ws in L.items()}, **({"no_date": {label(P.S[i]): dict(x, work=round(x["work"], 1)) for i, x in later.items()}} if later else {})))
    if not L:
        print("Nobody is in this plan yet.")
    for i, ws in L.items():
        print("%-18s %s" % (label(P.S[i])[:18], "  ".join("%s %4.1f/%d%s" % (nice(w["week"])[4:], w["work"], w["room"], "!" if w["work"] > w["room"] + .5 else " ") for w in ws)))
    spare_work = [t for t in live(P.S, "task") if st(t) != "done" and not P.owner(t) and F[t["id"]]["eff"] and not (st(t) == "waiting" and t["f"].get("until")) and not paused(P.S, t)]
    if spare_work:
        print("NOBODY'S YET: %s of work in %s, not counted above: %s" % (many(round(sum(F[t["id"]]["eff"] for t in spare_work), 1), "day"), many(len(spare_work), "task"), "; ".join(label(t) for t in spare_work[:8])))
    tell_later(P, later, "in no week above")
    print("Days of work / days there, by week starting. ! is more than half a day too much. A task with no size counts as 1 day.")
    for i, ws in L.items():
        for w in ws:
            if w["work"] > w["room"] + .5:
                print("%s, week of %s: %.1f days of work, %s there" % (label(P.S[i]), nice(w["week"])[4:], w["work"], many(w["room"], "day")))
                for t in w["tasks"][:8]:
                    print("    " + line(P, F, P.S[t], True))
                break
    if any(w["work"] > w["room"] + .5 for ws in L.values() for w in ws):
        print("The finishes above take it that all of this gets done side by side. `level` looks for starts that make it fit, and saves nothing.")


def cmd_report(P, a):
    """What changed since a day, from the log and not from anyone's memory. The forecast then is recomputed as of then."""
    since = num(P.day(a.since))
    if since >= P.today:
        raise Stop("--since is a day in the past, such as -7d")
    p = P.find(a.project, ("project",)) if a.project else None
    old = replay([e for e in P.events if e["t"][:10] <= iso(since)])
    F, F0 = forecast(P.S, P.today), forecast(old, since)
    ps = [p] if p else [x for x in live(P.S, "project") if x["f"].get("status", "active") == "active"]
    out, gone = [], {}
    for t in P.S.kinds.get("task", {}).values():
        if t["f"].get("deleted") and t["id"] in old and not old[t["id"]]["f"].get("deleted"):
            gone.setdefault(t["f"].get("project"), []).append(t)
    for p in ps:
        T = tasks_of(P.S, p["id"])
        end, last = project_end(P.S, F, p["id"])
        was = project_end(old, F0, p["id"])[0] if p["id"] in old else None
        both = [t for t in T if st(t) != "done" and t["id"] in old and F[t["id"]]["dated"] and t["id"] in F0 and st(old[t["id"]]) != "done"]
        x0, x1 = lambda t: F0[t["id"]], lambda t: F[t["id"]]
        turned = lambda ok: [(t, iso(x0(t)["f"]), iso(x1(t)["f"])) for t in both if ok(x0(t), x1(t))]
        r = {"project": label(p), "goal": p["f"].get("goal"), "promised": p["f"].get("due"), "promised_then": old[p["id"]]["f"].get("due") if p["id"] in old else None, "finishes": iso(end), "finished_then": iso(was),
             "done": [t for t in T if st(t) == "done" and (num(t["f"].get("done_at") or iso(P.today)) > since or t["id"] in old and st(old[t["id"]]) != "done")], "added": [t for t in T if t["t"][:10] > iso(since)] if p["id"] in old else [],
             "dropped": gone.get(p["id"], []),
             "broke": turned(lambda a, b: b["late"] and not a["late"]), "back": turned(lambda a, b: a["late"] and not b["late"]), "worse": turned(lambda a, b: a["late"] and b["late"] and b["f"] > a["f"]),
             "promises_moved": [(t, old[t["id"]]["f"]["due"], t["f"].get("due")) for t in T if t["id"] in old and old[t["id"]]["f"].get("due") and old[t["id"]]["f"]["due"] != t["f"].get("due")],
             "waiting": [t for t in T if st(t) == "waiting"], "late": [t for t in T if st(t) != "done" and F[t["id"]]["late"]],
             "next": sorted([t for t in T if st(t) in ("todo", "doing") and F[t["id"]]["dated"] and F[t["id"]]["s"] <= P.today + 7], key=lambda t: F[t["id"]]["f"]),
             "chain": chain(P.S, F, last) if last else [], "total": len(T), "closed": sum(st(t) == "done" for t in T)}
        out.append(r)
        if a.json:
            continue
        print(("" if p is ps[0] else "\n") + project_line(P, F, p))
        if r["goal"]:
            print("  goal: " + r["goal"])
        if was is not None and end is not None and was != end:
            print("  FORECAST MOVED: on %s this was going to finish %s; now %s" % (nice(since), nice(was), nice(end)))
        elif was is not None and end is not None:
            print("  still finishes the day it did on %s" % nice(since) + (", but not every promise in it stands as it did:" if r["broke"] or r["back"] or r["worse"] else ""))
        elif p["id"] not in old or old[p["id"]]["f"].get("deleted"):
            print("  nothing to compare with: this project wasn't in the plan yet on %s" % nice(since))
        elif was is None and end is not None:
            print("  nothing to compare with: it had no open work with a date on %s" % nice(since))
        for k, head in (("broke", "NOW LATE"), ("back", "back on time"), ("worse", "LATER STILL")):
            for t, x, y in r[k]:
                print("  %s: %s, %s -> %s, promised %s" % (head, label(t), nice(num(x), P.today), nice(num(y), P.today), nice(num(t["f"]["due"]), P.today) if t["f"].get("due") else "no day any more"))
        if r["promised_then"] and r["promised_then"] != r["promised"]:
            print("  PROMISE MOVED: %s -> %s" % (r["promised_then"], r["promised"]))
        for k, head in (("done", "done since"), ("added", "added since"), ("dropped", "dropped since"), ("late", "late"), ("waiting", "waiting"), ("next", "next 7 days")):
            xs = r[k] if k not in ("waiting", "next") else [t for t in r[k] if t not in r["late"][:20]]  # said once
            if xs:
                print("  %s (%d)" % (head, len(xs)))
                for t in xs[:20]:
                    print("    " + (line(P, F, t) if t["id"] in F else label(t)))
                if len(xs) > 20:
                    print("    and %d more" % (len(xs) - 20))
        for t, x, y in r["promises_moved"]:
            print("  promise moved: %s, %s -> %s" % (label(t), x, y or "none"))
        if len(r["chain"]) > 1 or (r["chain"] and end):
            print("  the date rests on: " + " > ".join(label(P.S[i]) for i in r["chain"]))
        about = grouped(P.S, "note", "on")
        for n in [] if a.no_notes else sorted((n for i in [p["id"]] + [t["id"] for t in T] for n in about.get(i, ())), key=lambda n: n["pos"]):
            if (n["f"].get("said_at") or n["t"][:10]) > iso(since):
                print("  said %s by %s, on %s: %s" % (n["f"].get("said_at") or n["t"][:10], n["f"].get("said_by") or n["by"], label(P.S[n["f"]["on"]]), n["f"].get("text", "")))
    if a.json:
        name = lambda t: {"id": t["id"], "title": label(t), "owner": P.owner(t), **also(P, t), **({"word": word(P.S, t)} if word(P.S, t) else {})}
        dump([dict({k: v if not isinstance(v, list) else [name(P.S[x]) if isinstance(x, str) else name(x) if isinstance(x, dict) else dict(name(x[0]), was=x[1], now=x[2]) for x in v] for k, v in r.items()}) for r in out])


def cmd_check(P, a):
    """What would make the forecast wrong."""
    F, found = forecast(P.S, P.today), []
    T = [t for t in live(P.S, "task") if st(t) != "done" and not paused(P.S, t)]
    has = {t["f"]["parent"] for t in T if t["f"].get("parent")}

    def say(xs, text):
        if xs:
            found.append({"what": text % many(len(xs), "task"), "tasks": [{"id": t["id"], "title": label(t), "owner": P.owner(t)} for t in xs]})
            if a.json:
                return
            print("%s: %s" % (text % many(len(xs), "task"), "; ".join("%s [%s]" % (P.full(t), t["id"]) for t in xs[:6]) + (" and %d more" % (len(xs) - 6) if len(xs) > 6 else "")))
    for t in [P.S[i] for i in sorted(looped(P.S))][:200]:
        path = loop(P.S, t["id"])
        if path:
            found.append({"what": "tasks that wait for each other", "tasks": [{"id": i, "title": label(P.S[i]), "owner": P.owner(P.S[i])} for i in path[:-1]]})
            if not a.json:
                print("LOOP: " + " waits for ".join("'%s'" % label(P.S[i]) for i in path))
            break
    say([t for t in T if not P.owner(t) and t["id"] not in has and t["f"].get("days") != 0], "%s with no owner")
    say([t for t in T if not F[t["id"]]["est"] and t["id"] not in has and not (st(t) == "waiting" and t["f"].get("until")) and F[t["id"]]["dated"] and not (t["f"].get("start") and t["f"].get("due"))], "%s with no size, counted as 1 day")
    say([t for t in T if not F[t["id"]]["dated"]], "%s with no date, size or link, so outside the forecast")
    say([t for t in T if st(t) == "waiting" and not t["f"].get("until")], "%s waiting with no date to chase it by")
    say([t for t in T if t["f"].get("lead") and st(t) in ("todo", "waiting") and F[t["id"]]["s"] >= P.today and (F[t["id"]]["why"] == "today" or F[t["id"]]["why"] == "dep" and st(P.S[F[t["id"]]["by"]]) == "done" and "done_at" not in P.S[F[t["id"]]["by"]]["f"])],
        "%s for someone outside with nothing to count from, so each day it moves a day: once they have it, set begun=<the day they got it>, or start=<the day they will>")
    say([t for t in T if st(t) == "doing" and num(t["u"][:10]) <= P.today - 7], "%s under way with no news for a week")
    say([t for t in T if t["f"].get("due") and num(t["f"]["due"]) < P.today], "%s past the promised date")
    say([t for t in live(P.S, "task") if st(t) != "done" and P.S.get(t["f"].get("project"), {"f": {}})["f"].get("deleted")], "%s in a project that was deleted, so left out of `today`. Restore it, or set another project")
    say([t for t in T if absent(P.S, F, t, P.today)], "%s with a helper who is away for some of it. The date doesn't allow for that; `get` says how long")
    for p in live(P.S, "person"):
        if p["f"].get("gone"):
            say([t for t in T if t["f"].get("owner") == p["id"] and F[t["id"]]["f"] > num(p["f"]["gone"])], "%%s still with %s after their last day, %s" % (label(p).replace("%", "%%"), nice(num(p["f"]["gone"]), P.today)))
    for p in live(P.S, "project"):
        if p["f"].get("status", "active") == "active" and tasks_of(P.S, p["id"]) and all(st(t) == "done" for t in tasks_of(P.S, p["id"])):
            found.append({"what": "a project with nothing left to do", "project": {"id": p["id"], "name": label(p)}})
            if not a.json:
                print("%s [%s] has nothing left to do: mark it done?" % (label(p), p["id"]))
    if a.json:
        return dump(found + [{"what": n} for n in P.notes])
    for n in P.notes:
        print(n)
    if not found:
        print("Nothing to fix.")


def cmd_find(P, a):
    F, k, hits = forecast(P.S, P.today), fold(" ".join(a.words)), []
    n = 0
    for x in P.S.values():
        if x["f"].get("deleted") or x["k"] == "plan":
            continue
        if k in fold(json.dumps(list(x["f"].values()) + [n[2:] for n in x["f"] if n.startswith("x:")] + ([word(P.S, x) or "", P.names(x)] if x["k"] == "task" else []), ensure_ascii=False)):
            n += 1
            hits.append({"id": x["id"], "kind": x["k"], "name": label(x), "on": x["f"].get("on")} if x["k"] == "note" else {"id": x["id"], "kind": x["k"], "name": label(x)})
            if n <= 40 and not a.json:
                on = P.S.get(x["f"].get("on"))
                print(line(P, F, x, True) if x["k"] == "task" else "%s: %s  (%s)%s" % (x["k"], label(x), x["id"], " on " + label(on) if on else ""))
    if a.json:
        return dump(hits)
    print("%s" % many(n, "match", "matches") + ("; the first 40 are shown" if n > 40 else ""))


def told(P, ids=None):
    """The log as what really changed: [(entry, {field: (old, new)})], oldest first."""
    S, out = {}, []
    for e in P.events:
        if ids is not None and e["id"] not in ids:
            continue
        x = S.setdefault(e["id"], {"k": e["k"], "f": {}})
        if x["k"] == e["k"]:
            was = dict(x["f"])
            lay(x, e)
            out.append((e, {f: (was.get(f), x["f"].get(f)) for f in dict.fromkeys([*e["f"], *was]) if was.get(f) != x["f"].get(f)}))
    return out


def plain_day(P, n):
    """A day by its date, for a record: never "today"."""
    return nice(n, None if abs(n - P.today) < 300 else P.today)


def in_words(P, e, d):
    """One entry of the log, for a person: due: Fri Jan 29 -> Mon Feb 15"""
    say = lambda f, v: "nothing" if v is None else plain_day(P, num(v)) if FIELDS[e["k"]].get(f) == "d" and num(v) is not None else " ".join(P.shown(f, v).split())
    if "deleted" in d:
        return "deleted" if d["deleted"][1] else "restored"
    if e["k"] == "note":
        return "note: " + say("text", d.get("text", (None, None))[1])
    new = NAME[e["k"]] in d and d[NAME[e["k"]]][0] is None
    d = {f: v for f, v in d.items() if f not in ("left_at", NAME[e["k"]] if new else "") and not (f == "status" and d.get("word", (0, None))[1])}
    xs = ["%s: %s" % ("status" if f == "word" and b else "your status" if f.startswith("status:") else f[2:] if f.startswith("x:") else P.field(f), say(f, b) if new or a is None else say(f, a) + " -> " + say(f, b)) for f, (a, b) in d.items() if f != "word" or b]
    return "; ".join((["added"] if new else []) + xs[:6]) + (" and %s" % many(len(xs) - 6, "more field") if len(xs) > 6 else "") or "nothing new"


def signed(P, e):
    src = str(e.get("src") or "")
    return "%s  %s%s" % (P.when(e["t"]), P.writer(e["w"]), " (undoing %s)" % src[5:] if src.startswith("undo ") else " (%s)" % src[:60] if src else "")


def tell_history(P, x, limit=5):
    """What happened to one thing, newest first."""
    ds = [(e, d) for e, d in told(P, {x["id"]}) if d][::-1]
    if ds:
        print("  history:")
    for e, d in ds[:limit]:
        print("    %s  %s  [%s]" % (signed(P, e), in_words(P, e, d), e["tx"]))
    if len(ds) > limit:
        print("    and %s: recent %s" % (many(len(ds) - limit, "older change"), x["id"]))


def cmd_recent(P, a):
    ids = None
    if a.ref:
        try:
            x = P.S["plan"] if a.ref == "plan" and "plan" in P.S else P.find(a.ref, gone=True)
        except Stop:
            x = P.binned(a.ref)
            if not x:
                raise
        ids = {x["id"]} | {t["id"] for t in P.S.values() if x["k"] == "project" and t["f"].get("project") == x["id"]}
        ids |= {n["id"] for n in P.S.values() if n["k"] == "note" and n["f"].get("on") in ids}
    size, txs = {}, {}
    for e in P.events:
        size[e["tx"]] = size.get(e["tx"], 0) + 1
    for e, d in told(P, ids):
        txs.setdefault(e["tx"], []).append((e, d))
    txs = list(txs.items())
    top = len(txs) if ids and a.n is None else max(1, a.n or 10)
    if a.json:
        return dump([{"change": tx, "when": es[0][0]["t"], "who": es[0][0]["w"], "source": es[0][0].get("src"), "entries": [{"kind": e["k"], "id": e["id"], "name": label(P.S[e["id"]]), "set": e["f"], "was": {f: v[0] for f, v in d.items()}} for e, d in es]} for tx, es in txs[-top:][::-1]])
    for tx, es in txs[-top:][::-1]:
        print("%s  %s  %s" % (tx, signed(P, es[0][0]), said(P, es, size[tx])))
    if len(txs) > top:
        print("and %s; -n shows more" % many(len(txs) - top, "older change"))


def said(P, es, size, limit=3):
    """A change in words, from its first entries."""
    es = [(e, d) for e, d in es if d] or es
    of = lambda x: label(P.S.get(x["f"].get("on"), x) if x["k"] == "note" else x)[:50]
    return "; ".join("%s: %s" % (of(P.S[e["id"]]), in_words(P, e, d)) for e, d in es[:limit]) + (" and %d more in the same change" % (size - len(es[:limit])) if size > len(es[:limit]) else "")


def _shown(self, f, v):
    if f in ("owner", "project", "parent", "on") and v in self.S:
        return label(self.S[v])
    if f == "word":
        return next((s["name"] for s in stages(self.S) if s["id"] == v), "one since removed")
    if f.startswith("status:") and clean("plan", f, v):
        return "%s, a kind of %s" % (v[0], SAY[v[1]].lower())
    if f == "with":
        return "; ".join((label(self.S[x]) if x in self.S else x) + ("" if n == 100 else " %g%%" % n) for x, n in v)
    if f == "after":
        return "; ".join(label(self.S[x]) if x in self.S else x for x in v)
    if f.startswith("gap:") and clean("task", f, v):
        return gap_short(v)
    return str(v)[:60]


Plan.shown = _shown
Plan.field = lambda self, f: "gap after " + label(self.S[f[4:]]) if f.startswith("gap:") and f[4:] in self.S else f


def undone(events, more=None):
    """The changes that have been undone (and `more`, if it were too), and the log without them and without the undoing.
    Undoing an undo brings the first change back."""
    aim, gone, born = {}, set(), {}

    def off(y):
        out = True
        while y:
            (gone.add if out else gone.discard)(y)
            out, y = not out, aim[y]
    for e in events:
        born.setdefault(e["id"], e["tx"])
        if e["tx"] not in aim:
            y = str(e.get("src", ""))
            y = y[5:] if y[:5] == "undo " and y[5:] in aim else None
            off(y)
            aim[e["tx"]] = y
    if more:
        off(more)
    # what a change made keeps its first fields and goes to the bin instead, in case it is restored by hand
    return gone, born, [e for e in events if (born[e["id"]] == aim[e["tx"]] and e["tx"] not in gone if aim[e["tx"]] else e["tx"] not in gone or born[e["id"]] == e["tx"])]


def unmade(events):
    """What is in the bin only because the change that made it, or the import that brought it back, was undone. Nobody deleted it on purpose, so it may come in again."""
    tx, born, bin_ = {}, {}, {}
    for e in events:
        tx.setdefault(e["tx"], str(e.get("src") or ""))
        born.setdefault(e["id"], e["tx"])
        if "deleted" in e["f"]:
            bin_[e["id"]] = e["tx"] if e["f"]["deleted"] else None
    out = set()
    for i, x in bin_.items():
        root = x
        for _ in range(len(tx)):  # an undo of an undo: what was it all about?
            if not (root and tx[root][:5] == "undo " and tx[root][5:] in tx):
                break
            root = tx[root][5:]
        if x and root != x and (root == born[i] or tx[root].startswith("import ")):
            out.add(i)
    return out


def undo(P, tx):
    """Put back what a change replaced, as a new change. Anything changed again since keeps its newer value."""
    es = [e for e in P.events if e["tx"] == tx]
    if not es:
        raise Stop("There is no change %s. `recent` lists them." % tx)
    _, born, rest = undone(P.events, tx)
    before, touched, place = replay(rest), {}, lambda e: (e["t"], e["tx"], e["n"])
    for e in es:
        touched.setdefault(e["id"], {}).update(e["f"])
    for i, fs in touched.items():
        k = P.S[i]["k"]
        if born[i] == tx:  # it made this, so it goes, whatever was written on it since
            f = {"deleted": True} if not P.S[i]["f"].get("deleted") else {}
        else:
            if "after" in fs and any(e["id"] == i and "after" in e["f"] and place(e) > place(es[-1]) for e in rest):  # the list was written again since and stands, so its gaps do too
                fs = {n: v for n, v in fs.items() if n[:4] != "gap:" or n[4:] not in (P.S[i]["f"].get("after") or ())}
            elif "after" in fs:  # gaps go and come back with their links
                fs = dict(fs, **{n: None for x in (before, P.S) for n in x[i]["f"] if n.startswith("gap:")})
            f = {n: before[i]["f"].get(n) for n in fs if before[i]["f"].get(n) != P.S[i]["f"].get(n)}
            if "status" in f and "word" in fs:
                f["word"] = before[i]["f"].get("word")
        if f:
            P.put(k, i, f, "undo " + tx)
    for i in touched:
        path = knot(P.S, i) if P.S[i]["k"] == "task" else None
        if path and not knot(P.S0, i):
            raise Stop("Undoing that would make these wait for each other forever: %s. Take one of those links off first." % " waits for ".join("'%s'" % label(P.S[p]) for p in path))


def cmd_undo(P, a):
    if not P.events:
        raise Stop("Nothing to undo.")
    writer = functools.lru_cache(None)(P.writer)  # asked for every line of the log
    gone, me = undone(P.events)[0], writer(P.who)
    left = [e for e in P.events if e["tx"] not in gone and not str(e.get("src", "")).startswith("undo ")]
    own = [e["tx"] for e in left if writer(e["w"]) == me]
    if not a.tx and not own:
        raise Stop("No change signed '%s' is left to undo.%s" % (me, " The last one is by %s: %s. To take that back: undo %s" % (writer(left[-1]["w"]), said(P, [x for x in told(P) if x[0]["tx"] == left[-1]["tx"]], sum(e["tx"] == left[-1]["tx"] for e in left), 1), left[-1]["tx"]) if left else ""))
    tx = a.tx or own[-1]
    undo(P, tx)
    es = [x for x in told(P) if x[0]["tx"] == tx]
    print("%s: %s  %s" % ("not undone" if not P.new else "would undo" if a.dry_run else "undone", signed(P, es[0][0]), said(P, es, len(es))))
    newer = [e for e in left[max(n for n, e in enumerate(left) if e["tx"] == tx) + 1:] if writer(e["w"]) != me] if not a.tx else []
    if newer:
        print("left alone: %s by %s. `recent` lists them" % (many(len({e["tx"] for e in newer}), "newer change"), ", ".join(dict.fromkeys(writer(e["w"]) for e in newer))))
    if not P.new:
        print("Nothing to put back: it was all changed again since.")
    commit(P, a)
    if P.new and not a.dry_run:
        print("To put it back: undo %s" % P.tx)


def cmd_move(P, a):
    """Many tasks at once: by so much from where they are, or a field of each. Promised dates stay unless they say so, for that is the news."""
    by, given = [x for x in a.fields if "=" not in x], pairs([x for x in a.fields if "=" in x])
    if len(by) > 1 or not (by or given):
        raise Stop("Say how far, such as +3w or -2d, or what each becomes, such as owner=Lee.")
    if {k.rstrip("+-") for k in given} & {"title", "after", "parent"}:
        raise Stop("title, after and parent are different for each task. Use `batch`.")
    if a.promises and not by:
        raise Stop("--promises goes with how far to move, such as +3w.")
    F, x = forecast(P.S, P.today), None if fold(a.what) == "all" else P.find(a.what)
    ts = [t for t in live(P.S, "task") if st(t) != "done"]
    if x and x["k"] == "task":
        mine, todo = {x["id"]}, [x["id"]]
        while todo:
            new = [k["id"] for k in parts_of(P.S, todo.pop()) if k["id"] not in mine]
            mine.update(new)
            todo += new
        ts = [t for t in ts if t["id"] in mine]
    elif x:
        ts = [t for t in ts if t["f"].get("project" if x["k"] == "project" else "owner") == x["id"]]
    for k, v in (("project", a.project and P.find(a.project, ("project",))["id"]), ("owner", a.owner and P.person(a.owner)), ("section", a.section)):
        if v:
            ts = [t for t in ts if fold(t["f"].get(k, "")) == fold(v)]
    names = lambda xs: "; ".join(P.full(t) for t in xs[:8]) + (" and %d more" % (len(xs) - 8) if len(xs) > 8 else "")
    if a.after:
        day = num(P.day(a.after))
        early = [t for t in ts if not F[t["id"]]["dated"] or F[t["id"]]["s"] <= day]
        ts = [t for t in ts if t not in early]
        if early:
            P.notes.append("left alone, as %s by %s or without a date: %s" % ("it starts" if len(early) == 1 else "they start", nice(day), names(early)))
    if not ts:
        raise Stop("Nothing open there to move.%s" % (" " + P.notes[-1][0].upper() + P.notes[-1][1:] if P.notes else ""))
    again = [t for t in ts if by and t["f"].get("every") and not (x and x["id"] == t["id"])]  # every week goes on being every week
    if again:
        ts = [t for t in ts if t not in again]
        P.notes.append("left alone, as %s back by the calendar: %s. To move one too, name it: move \"%s\" %s --promises" % ("it comes" if len(again) == 1 else "they come", names(again), label(again[0]), by[0]))
        if not ts:
            raise Stop("Nothing moves. " + P.notes[-1][0].upper() + P.notes[-1][1:])
    ids, change = {t["id"] for t in ts}, {t["id"]: dict(given) for t in ts}
    if by:
        to, back = P.shift(by[0]), by[0].strip()[0] == "-"
        still = [t for t in ts if not a.promises and "start" not in t["f"] and F[t["id"]]["why"] == "due"]
        going = [t for t in ts if st(t) == "doing" or st(t) == "waiting" and t["f"].get("lead") and {"begun", "until"} & set(t["f"]) or t["f"].get("lead") and F[t["id"]]["why"] == "dep" and st(P.S[F[t["id"]]["by"]]) == "done"]  # or somebody outside has it
        fixed = {t["id"] for t in still + going}
        moves = lambda i: i in ids and i not in fixed
        for t in ts:
            f, r, c = t["f"], F[t["id"]], change[t["id"]]
            if a.promises and f.get("due"):
                c["due"] = iso(to(num(f["due"])))
            if t["id"] in fixed or not r["dated"]:
                continue
            up_, seen = f.get("parent"), set()
            while up_ in ids and up_ not in seen and not P.S[up_]["f"].get("start"):
                seen.add(up_)
                up_ = P.S[up_]["f"].get("parent")
            follows = back or r["why"] == "dep" and moves(r["at"]) or r["gap"] == "part"
            if f.get("start"):
                c["start"] = iso(to(num(f["start"]) if follows else max(num(f["start"]), r["s"])))  # a start that has gone by counts from the day it could really begin
            elif not (follows or a.promises and f.get("due") or r["why"] == "start" and up_ in ids or not {"days", "left", "lead"} & set(f) and any(k["id"] in ids and F[k["id"]]["dated"] for k in parts_of(P.S, t["id"]))):
                c["start"] = iso(to(r["s"]))  # nothing here holds it, so it needs a day of its own to be later
        if a.promises and x and x["k"] == "project" and x["f"].get("due") and not (a.after or a.owner or a.section):
            P.do({"do": "set", "ref": x["id"], "set": {"due": iso(to(num(x["f"]["due"])))}, "source": a.source})
        if still:
            P.notes.append("%s at the promised date, and stay%s there: %s. --promises moves promised dates too" % (many(len(still), "task sits", "tasks sit"), "s" if len(still) == 1 else "", names(still)))
        if going:
            P.notes.append("under way, so the work goes on as it is: " + names(going))
    if x and x["k"] == "person" and given.get("owner"):
        led = [p for p in live(P.S, "project") if p["f"].get("owner") == x["id"]]
        if led:
            P.notes.append("%s still owns the project%s itself: %s" % (label(x), "s" * (len(led) > 1), "; ".join(label(p) for p in led[:8])))
    count = {k: sum(k in c for c in change.values()) for k in ("start", "due")}
    for i, c in change.items():
        for part in ([c] if c.get("start", "") <= c.get("due", "9") else [{k: c[k]} for k in c]) if c else ():  # one that starts after it is due may stay that way
            P.do({"do": "set", "ref": i, "set": part, "source": a.source})
    if not P.new:
        raise Stop("Nothing changes. %s" % (". ".join(P.notes) or "Nothing there has a start to move; the forecast starts work as soon as it can."))
    changed = len({e["id"] for e in P.new if e["k"] == "task"})
    P.notes.insert(0, "%s: %s of %s%s" % ("would change" if a.dry_run else "changed", changed, many(len(ts), "open task"), ", " + ", ".join(filter(None, ("%s moved" % many(count["start"], "start") if count["start"] else "", "%s moved" % many(count["due"], "promised date") if count["due"] else "", "the rest follow or stay" if changed < len(ts) else ""))) if by else ""))
    commit(P, a)


def cmd_copy(P, a):
    """The same project again, open, with its dates moved to a new end or start."""
    src, cal = P.find(a.project, ("project",)), Calendar(P.S)
    if a.due and a.start:
        raise Stop("Give --due or --start, not both: the other dates follow from one.")
    if any(fold(label(p)) == fold(a.name) for p in live(P.S, "project")):
        raise Stop("There is already a project called '%s'" % a.name)
    a.name = P.value("project", "name", a.name)
    if not a.name:
        raise Stop("a project needs a name")
    F0, rounds, last = forecast(P.S, P.today), {}, {}
    for t in tasks_of(P.S, src["id"]):  # something that comes back is one task, not one for each time round
        root, n = turn(t["id"])
        if root not in rounds or n < turn(rounds[root]["id"])[1]:
            rounds[root] = t
    ts, ids = list(rounds.values()), {root: new_id("t") for root in rounds}
    for e in P.events:
        if "start" in e["f"]:
            last[e["id"]] = e.get("src")
    leveled = {t["id"] for t in ts if t["f"].get("start") and last.get(t["id"]) == "level"}  # made room in other weeks than these
    # own fields and notes are about the old one
    keep = {fold(x) for x in a.keep or ()}
    own = list(dict.fromkeys(k for x in [src, *ts] for k in x["f"] if k.startswith("x:") and k != "x:Also on it"))
    odd = [x for x in a.keep or () if fold(x) not in {"notes", "all", *(fold(k[2:]) for k in own)}]
    if odd:
        raise Stop("There is no '%s' to keep. There is: notes, all%s" % (odd[0], "".join(", " + k[2:] for k in own)))
    kept = lambda k: k.startswith("x:") and ("all" in keep or fold(k[2:]) in keep or k == "x:Also on it" and not a.no_owners) or k == "notes" and bool(keep & {"all", "notes"})
    # where the dates go
    typed = [num(t["f"][k]) for t in ts for k in ("start", "due") if t["f"].get(k) and not (k == "start" and t["id"] in leveled)]
    began = [cal.span(F0[t["id"]]["f"], up(t["f"].get("days", 1)), None, -1) if st(t) == "done" and not t["f"].get("begun") and t["f"].get("days") else F0[t["id"]]["s"] for t in ts if F0[t["id"]]["dated"]]
    first = min(typed + began, default=P.today)
    end = num(src["f"].get("due")) or max(typed or [F0[t["id"]]["f"] for t in ts], default=P.today)
    old, new = (end, num(P.day(a.due))) if a.due else (first, num(P.day(a.start))) if a.start else (first, first)

    def move(d):
        """The same weekday if it all moves by whole weeks, else as many working days from the start or the end. A working day stays one."""
        if (new - old) % 7 == 0:
            return cal.step(d + new - old, None, -1) if d != old and new != old and cal.free(d, None) else d + new - old
        n = cal.count(d, old - 1, None) if d < old else cal.count(old + 1, d, None)
        return new if d == old or not n else cal.span(new - 1, n, None, -1) if d < old else cal.span(new + 1, n, None)

    def due(t):
        d, often = num(t["f"]["due"]), t["f"].get("every", "")
        x = move(d)
        if often[-1:] == "w":  # still on a Thursday
            x += (d - x) % 7
        elif often[-1:] == "m" and new != old:  # still on the 1st
            of, day = lambda d: date.fromordinal(d + EPOCH).day, month_day(P.S, t)
            while of(x) != day and not (of(x) < day and of(x + 1) == 1):
                x += 1
        return iso(x)
    pr, begins = new_id("pr"), move(first)
    f = {k: v for k, v in src["f"].items() if k == "goal" or k == "owner" and not a.no_owners or kept(k)}
    when = P.day(a.due) if a.due else iso(move(num(src["f"]["due"]))) if src["f"].get("due") else None
    P.put("project", pr, dict(f, name=a.name, **({"due": when} if when else {})))
    def loose(t):
        """Whether nothing in the copy says when this can start: no date, no link inside it, and the same for what it is part of."""
        free = lambda x: "due" not in x["f"] and F0[x["id"]]["dated"]
        if not free(t):
            return False
        seen, x = set(), t
        while x and x["id"] not in seen:
            seen.add(x["id"])
            me = turn(x["id"])[0]
            if x["f"].get("start") and x["id"] not in leveled or any(turn(d)[0] in ids and turn(d)[0] != me for d in x["f"].get("after") or ()):
                return False
            x = rounds.get(turn(x["f"].get("parent", ""))[0])
            if x and x["id"] not in seen and free(x):  # that one is held, or is given a start, and this follows it
                return False
        return True
    outside, waiting = [], 0
    for t in ts:
        f = {k: v for k, v in t["f"].items() if k in ("title", "section", "days", "lead", "prio", "every") or k in ("owner", "with") and not a.no_owners or kept(k)}
        if t["f"].get("start") and t["id"] not in leveled:
            f["start"] = iso(move(num(t["f"]["start"])))
        if t["f"].get("due"):
            f["due"] = due(t)
        latest = max((x for x in tasks_of(P.S, src["id"]) if turn(x["id"])[0] == turn(t["id"])[0]), key=lambda x: turn(x["id"])[1])["f"] if f.get("every") else {}
        if latest.get("ends") and f.get("due"):
            if latest["ends"] == src["f"].get("due"):  # until the opening, and the new one has its own
                f["ends"] = max(when, f["due"])
            else:  # as many times
                was, new_, on, on_ = num(t["f"]["due"]), num(f["due"]), month_day(P.S, t), date.fromordinal(num(f["due"]) + EPOCH).day
                while next_date(f["every"], was, was, on) <= num(latest["ends"]):
                    was, new_ = next_date(f["every"], was, was, on), next_date(f["every"], new_, new_, max(on or 0, on_) if f["every"][-1] == "m" else None)
                f["ends"] = iso(new_)
        links = {}
        for d in t["f"].get("after") or ():
            y = P.S.get(d)
            if turn(d)[0] in ids:
                links[ids[turn(d)[0]]] = t["f"].get("gap:" + d)
            elif y and not y["f"].get("deleted") and st(y) != "done":  # work it shares with other projects
                links[d] = t["f"].get("gap:" + d)
                outside.append("'%s' for '%s'" % (label(t), P.full(y)))
        links.pop(ids[turn(t["id"])[0]], None)  # one time round waited for the last
        if links:
            f.update({"after": list(links)}, **{"gap:" + d: g for d, g in links.items() if g})
        if turn(t["f"].get("parent", ""))[0] in ids:
            f["parent"] = ids[turn(t["f"]["parent"])[0]]
        if begins > P.today and loose(t):
            f["start"] = iso(begins)
            waiting += 1
        P.put("task", ids[turn(t["id"])[0]], dict(f, project=pr))
    F1 = forecast(P.S, P.today)
    tx = None if a.dry_run else P.save()
    print("copied %s to %s" % (many(len(ts), "task"), a.name))
    print(project_line(P, F1, P.S[pr]))
    late = [t for t in tasks_of(P.S, pr) if F1[t["id"]]["late"]]
    if late:
        print("LATE from the start, so there is too little time for the sizes and links: %s" % ("; ".join(label(t) for t in late[:8]) + (" and %d more" % (len(late) - 8) if len(late) > 8 else "")))
    if not (a.due or a.start) and (typed or src["f"].get("due")):
        print("Its dates are the old ones. --due or --start moves them.")
    elif waiting:
        print("%s with no date can start from %s" % (many(waiting, "task"), nice(begins, P.today)))
    if outside:
        print("still waits for work outside this project: %s" % "; ".join(outside[:6]) + (" and %d more" % (len(outside) - 6) if len(outside) > 6 else ""))
    said_ = sum(n["f"].get("on") in {src["id"], *(t["id"] for t in tasks_of(P.S, src["id"]))} for n in live(P.S, "note"))
    noted, gone = sum("notes" in t["f"] for t in ts), [k[2:] for k in own if not kept(k)]
    out = [x for x in ("the notes of %s (--keep notes)" % many(noted, "task") if noted and not kept("notes") else "", "%s of your own: %s (--keep \"%s\", or --keep all)" % (many(len(gone), "field"), ", ".join(gone[:12]) + (" and %d more" % (len(gone) - 12) if len(gone) > 12 else ""), gone[0]) if gone else "",
                       many(said_, "comment") if said_ else "", "%s set by `level`, for other weeks than these" % many(len(leveled), "start") if leveled else "") if x]
    if out:
        print("left out: " + "; ".join(out))
    tell_load(P, F0, F1)
    print("NOTHING SAVED: this was a what-if" if a.dry_run else "saved %s" % tx)


def cmd_view(P, a):
    """One file with the whole plan in it, to look at or send. Reads nothing from the web and can't change anything."""
    app = os.path.join(HERE, "..", "app")
    read = lambda n: open(os.path.join(app, n), encoding="utf-8").read()
    S, events = P.S, P.events
    if a.project:
        p = P.find(a.project, ("project",))["id"]
        after, kids, _ = waits(S)
        keep, todo = {p, "plan"}, [t["id"] for t in S.values() if t["k"] == "task" and t["f"].get("project") == p]
        mine = {p, "plan", *todo}
        while todo:  # with all that its dates rest on, elsewhere too, or the page would work out other dates
            i = todo.pop()
            if i not in keep:
                keep.add(i)
                todo += [x for x in [*after.get(i, ()), *kids.get(i, ()), S[i]["f"].get("parent")] if x in after]
        keep |= {x for i in list(keep) if i in S for x in [S[i]["f"].get("owner")] + [w for w, _ in S[i]["f"].get("with") or ()] + (S[i]["f"].get("after") or []) if x} | {n["id"] for n in S.values() if n["k"] == "note" and n["f"].get("on") in mine}
        S = {i: x for i, x in S.items() if i in keep}
    # the present state only: what was deleted or overwritten isn't in a file you send to someone
    events = [{"t": x["u"], "w": x["by"], "tx": "v", "n": n, "k": x["k"], "id": i, "f": {k: v for k, v in x["f"].items() if not (a.no_notes and k in ("notes",)) and k != "email"}} for n, (i, x) in enumerate(S.items()) if not x["f"].get("deleted") and not (a.no_notes and x["k"] == "note")]
    more = {}
    if a.outside:
        if not a.project:
            raise Stop("--outside is for one project: view \"Its name\" --outside")
        show_ = {"plan": ("tz", "week", "holidays"), "project": ("name", "due", "status"), "task": ("title", "project", "status", "due", "parent", "after", "done_at")}
        F = forecast(P.S, P.today)
        events = [dict(e, w="v", t="%sT00:00:00.000000Z" % iso(P.today), f=dict({k: v for k, v in e["f"].items() if k in show_[e["k"]] or (k == "days" and v == 0)}, **({"name": label(P.S[a_id])} if e["k"] == "plan" else {}))) for a_id in [p] for e in events if e["k"] in show_ and (e["k"] != "task" or e["f"].get("project") == p)]
        there = {e["id"] for e in events}
        for e in events:
            if e["f"].get("after"):
                e["f"]["after"] = [x for x in e["f"]["after"] if x in there]
        told = lambda k, v: v if k[:2] not in ("by", "at") or v in there else None  # how long a gap is stays inside, like the sizes
        more = {"F": [[i, {k: told(k, v) if k[:3] != "gap" else re.sub("[+-].*", "", v) for k, v in dict(r, soon=r["f"], by_soon=None, at_soon=None, gap_soon="", why="").items() if k not in ("eff", "est")}] for i, r in F.items() if i in there]}  # nor how soon it could be done, which is the room we keep
    j = json.dumps(dict(more, events=events, today=iso(P.today)), ensure_ascii=False).replace("<", "\\u003c").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")
    h = read("index.html").replace('<link rel="stylesheet" href="look.css" />', "<style>" + read("look.css") + "</style>").replace('<script src="core.js"></script>', "<script>window.TARRY_VIEW=" + j + "</script><script>" + read("core.js") + "</script>")
    out = a.out or os.path.join(P.root, "out", "plan.html")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(h)
    print("%s  (%d KB, a picture of %s: it won't update)" % (os.path.abspath(out), len(h) // 1024, nice(P.today)))


def cmd_export(P, a):
    import csv
    F, only = forecast(P.S, P.today), P.find(a.project, ("project",)) if a.project else None
    ours = [t for t in live(P.S, "task") if not only or t["f"].get("project") == only["id"]]
    if only and not ours:
        raise Stop("There is nothing in %s to write down" % label(only))
    own = sorted({k for t in ours for k in t["f"] if k.startswith("x:")})
    kinds = len(stages(P.S)) > 4  # with statuses of their own, what kind each is, for whoever reads this file next
    head = ["Task ID", "Name", "Section/Column", "Status", "Assignee", "Assignee Email", "Start Date", "Due Date", "Completed At", "Days", "Calendar Days", "Forecast Start", "Forecast Finish", "Projects", "Parent task", "Blocked By (Dependencies)", "Priority", "Notes", "Comments"]
    gaps_of = lambda t: "; ".join(tied(P.S, t, d) for d in t["f"].get("after") or () if "gap:" + d in t["f"] and d in P.S)
    gapped = any(k.startswith("gap:") for t in ours for k in t["f"])
    head += ["Blocked By with Gaps"] if gapped else []  # by itself: other tools look for plain names in the column before it
    crewed = any(helpers(P.S, t) for t in ours)
    head += ["Helpers"] if crewed else []  # by itself: other tools take one assignee
    head += ["Status Kind"] if kinds else []
    comes = any(t["f"].get("every") for t in ours)
    head += ["Repeats"] if comes else []
    more = [(h, k) for h, k in (("Repeats Until", "ends"), ("Waiting On", "waiting_on"), ("Waiting Until", "until"), ("Began", "begun"), ("Days Left", "left"), ("Left As Of", "left_at")) if any(k in t["f"] for t in ours)]
    head += [h for h, _ in more]
    called = collections.Counter(fold(label(t)) for t in ours)
    twins = any(called[fold(label(P.S[i]))] > 1 or ";" in label(P.S[i]) for t in ours for i in (t["f"].get("after") or []) + [t["f"].get("parent")] if i in P.S)
    head += ["Parent ID", "Blocked By IDs"] if twins else []  # a name that two tasks have doesn't say which, and one with a ; reads as two
    taken = {"Repeats", "Repeats Until", "Helpers", "Status Kind", "Blocked By with Gaps", "Waiting On", "Waiting Until", "Began", "Days Left", "Left As Of", "Parent ID", "Blocked By IDs"} | set(head)
    head += [k[2:] + (" (yours)" if k[2:] in taken else "") for k in own]
    ids_of = lambda f: [f["parent"] if f.get("parent") in P.S else "", "; ".join(" ".join(filter(None, (i, gap_short(f["gap:" + i]) if "gap:" + i in f else ""))) for i in f.get("after") or () if i in P.S)]
    lab = lambda i: label(P.S[i]) if i in P.S else ""
    said = {}
    for n in live(P.S, "note"):
        said.setdefault(n["f"].get("on"), []).append("%s, %s: %s" % (n["f"].get("said_by") or n["by"], n["f"].get("said_at") or n["t"][:10], n["f"].get("text", "")))
    rows = []
    for t in ours:
        f, r = t["f"], F[t["id"]]
        rows.append([t["id"], label(t), f.get("section", ""), stage(P.S, t)["name"], P.owner(t) or "", P.S[f["owner"]]["f"].get("email", "") if f.get("owner") in P.S else "", f.get("start", ""), f.get("due", ""), f.get("done_at", ""), f.get("days", ""), f.get("lead", ""),
                     iso(r["s"]) if r["dated"] else "", iso(r["f"]) if r["dated"] else "", lab(f.get("project")), lab(f.get("parent")), ", ".join(lab(d) for d in f.get("after") or ()), f.get("prio", ""), f.get("notes", ""), "\n".join(said.get(t["id"], []))] + ([gaps_of(t)] if gapped else []) + (["; ".join(label(P.S[i]) + ("" if n == 100 else " %g%%" % n) for i, n in helpers(P.S, t))] if crewed else []) + ([SAY[st(t)]] if kinds else []) + ([pace(f["every"]) if f.get("every") and st(t) != "done" else ""] if comes else []) + ["" if k == "ends" and st(t) == "done" else f.get(k, "") for _, k in more] + (ids_of(f) if twins else []) + [f.get(k, "") for k in own])
    if a.out and a.out.lower().endswith(".xlsx"):
        sheet(a.out, head, rows)
    else:
        out = open(a.out, "w", encoding="utf-8-sig", newline="") if a.out else sys.stdout
        w = csv.writer(out)
        w.writerow(head)
        w.writerows([["'" + v if isinstance(v, str) and v[:1] in tuple("=+-@\t\r") else v for v in r] for r in rows])  # a spreadsheet would run it as a formula
        if a.out:
            out.close()
    if a.out:
        print("%s written to %s" % (many(len(rows), "task"), a.out))


def sheet(path, head, rows):
    """An Excel file: one sheet, bold frozen header, real dates and numbers. Text stays text, so nothing in it can run."""
    import zipfile
    from xml.sax.saxutils import escape
    used = [n for n, h in enumerate(head) if h == "Name" or any(r[n] not in ("", None) for r in rows)]
    ns, off = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"', num("1970-01-01") - (date(1899, 12, 30).toordinal() - EPOCH)
    top = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'

    def ref(c, r):
        s, c = "", c + 1
        while c:
            c, m = divmod(c - 1, 26)
            s = chr(65 + m) + s
        return s + str(r)

    def cell(c, r, v, h):
        if v is None or v == "":
            return ""
        if isinstance(v, (int, float)):
            return '<c r="%s"><v>%s</v></c>' % (ref(c, r), v)
        if h != "Name" and num(v) is not None:
            return '<c r="%s" s="2"><v>%d</v></c>' % (ref(c, r), num(v) + off)
        text = escape(re.sub("[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(v))[:32000])
        return '<c r="%s" s="%d" t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (ref(c, r), 1 if r == 1 else 3, text)
    wide = [min(60, max(10, *(len(str(r[n]).split("\n")[0]) + 2 for r in [head] + rows))) for n in used]
    body = "".join('<row r="%d">%s</row>' % (y, "".join(cell(c, y, r[n], head[n]) for c, n in enumerate(used))) for y, r in enumerate([head] + rows, 1))
    parts = {
        "[Content_Types].xml": '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>',
        "_rels/.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": '<workbook %s xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Tasks" sheetId="1" r:id="rId1"/></sheets></workbook>' % ns,
        "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        "xl/styles.xml": '<styleSheet %s><numFmts count="1"><numFmt numFmtId="164" formatCode="d mmm yyyy"/></numFmts><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="4"><xf numFmtId="0"/><xf numFmtId="0" fontId="1" applyFont="1"/><xf numFmtId="164" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="left" vertical="top"/></xf><xf numFmtId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>' % ns,
        "xl/worksheets/sheet1.xml": '<worksheet %s><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>%s</cols><sheetData>%s</sheetData><autoFilter ref="A1:%s"/></worksheet>' % (ns, "".join('<col min="%d" max="%d" width="%d" customWidth="1"/>' % (n, n, w) for n, w in enumerate(wide, 1)), body, ref(len(used) - 1, len(rows) + 1)),
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n, x in parts.items():
            z.writestr(n, top + x)


def dump(x):
    print(json.dumps(x, ensure_ascii=False, indent=1, default=str))


# ---------------------------------------------------------------- commands

PLAYBOOK = """# How we work

Tarry reads this before it plans anything. Keep it short and in your own words.

- What we call things:
- Usual sizes (a landing page is 3 days, a review is 1):
- Who does what:
- What Claude may change without asking:
"""


def cmd_init(a):
    if os.path.isdir(os.path.join(a.dir, "log")) and os.listdir(os.path.join(a.dir, "log")):
        raise Stop("There is already a plan in %s" % os.path.abspath(a.dir))
    os.makedirs(os.path.join(a.dir, "log"), exist_ok=True)
    for n, text in (("TARRY.md", PLAYBOOK), (".gitignore", ".lock\nout/\n.cloud.json\n__pycache__/\n")):
        if not os.path.exists(os.path.join(a.dir, n)):
            with open(os.path.join(a.dir, n), "w", encoding="utf-8") as f:
                f.write(text)
    P = Plan(a.dir, a.who_am_i, a.today)
    f = {"name": a.name or "Plan"}
    for k in ("tz", "week", "holidays"):
        if getattr(a, k):
            f[k] = P.value("plan", k, getattr(a, k))
    P.put("plan", "plan", f)
    for x in a.person or ():
        P.person(x, make=True)
    P.save()
    print("plan '%s' made in %s%s" % (f["name"], os.path.abspath(a.dir), " with " + ", ".join(label(p) for p in live(P.S, "person")) if a.person else ""))


def pairs(xs):
    out = {}
    for x in xs or ():
        k, eq, v = x.partition("=")
        if not eq:
            raise Stop("write fields as name=value, not '%s'" % x)
        k, v = k.strip(), v.strip()
        if k in out and (k[-1:] not in ("+", "-") or k[:2] == "x:"):
            raise Stop("%s is given twice: %s and %s. Say it once" % (k, out[k], v))
        out[k] = v if k not in out else out[k] + ("; " if k[:-1] == "after" else ", ") + v
    return out


def once(xs):
    """An object read from JSON, unless it says one thing twice: the first would be lost without a word."""
    if len(dict(xs)) < len(xs):
        k = next(k for n, (k, _) in enumerate(xs) if k in dict(xs[:n]))
        raise Stop("'%s' is given twice in one step. Say it once, with all of it in a list" % k)
    return dict(xs)


def let_go(words):
    try:
        sys.stdout.write(words.getvalue())
        sys.stdout.flush()
    except OSError:
        sys.stdout = open(os.devnull, "w")


def main(argv=None):
    for s in (sys.stdout, sys.stderr, sys.stdin):
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    top = argparse.ArgumentParser(prog="tarry.py", description="A project plan as a folder of text. Dates are forecast, not typed.")
    top.add_argument("--version", action="version", version=VERSION)
    sub = top.add_subparsers(dest="cmd", metavar="command")

    def cmd(name, help, write=False):
        p = sub.add_parser(name, help=help)
        p.add_argument("--dir", default=".", help="the plan's folder")
        p.add_argument("--as", dest="who_am_i", help="who is making the change")
        p.add_argument("--today", help=argparse.SUPPRESS)
        if write:
            p.add_argument("--dry-run", action="store_true", help="show what it would move, save nothing")
        else:
            p.add_argument("--json", action="store_true")
        return p
    p = cmd("init", "make a plan")
    p.add_argument("--name")
    p.add_argument("--person", action="append", help='"Priya Nair <priya@acme.com>"')
    p.add_argument("--week", help="mon,tue,wed,thu,fri")
    p.add_argument("--holidays", help="2026-12-25,2027-01-01")
    p.add_argument("--tz", help="America/New_York")
    for k in ("project", "task", "person"):
        p = cmd(k, "add a " + k, True)
        p.add_argument("name")
        p.add_argument("fields", nargs="*", help="field=value")
        p.add_argument("--force", action="store_true")
        p.add_argument("--source")
    p = cmd("set", "change something, or `set plan holidays=...`", True)
    p.add_argument("ref")
    p.add_argument("fields", nargs="+")
    p.add_argument("--source")
    p = cmd("done", "finish tasks", True)
    p.add_argument("refs", nargs="+")
    p.add_argument("--at", help="the day it was finished, if not today")
    p = cmd("note", "write something down on a task or project", True)
    p.add_argument("ref")
    p.add_argument("text")
    p.add_argument("--source")
    for k in ("delete", "restore"):
        cmd(k, k + " something", True).add_argument("ref")
    p = cmd("batch", "many steps as one change, JSON on stdin", True)
    p.add_argument("--force", action="store_true")
    p = cmd("today", "what to do now")
    p.add_argument("who", nargs="?")
    p = cmd("plan", "projects and tasks with their forecast")
    p.add_argument("project", nargs="?")
    p.add_argument("--all", action="store_true", help="finished work too")
    p.add_argument("--status", help="only what is in this one; todo, doing, waiting and done mean every status of that kind")
    p = cmd("status", "your own statuses: list, add, change, remove", True)
    p.add_argument("ref", nargs="?", help='"In review"')
    p.add_argument("fields", nargs="*", help="kind=doing, name=, after= or before= another status")
    p.add_argument("--remove", action="store_true", help="tasks in it stay, as its plain kind")
    p.add_argument("--to", help="with --remove: the status its tasks go to")
    p.add_argument("--json", action="store_true")
    cmd("get", "one thing, with everything about it").add_argument("ref")
    cmd("why", "what a date rests on").add_argument("ref")
    cmd("load", "who has too much").add_argument("--weeks", type=int, default=6)
    p = cmd("level", "a way out when someone has too much: which start to move. Saves nothing without --apply")
    p.add_argument("who", nargs="?")
    p.add_argument("--weeks", type=int, default=6)
    p.add_argument("--apply", action="store_true", help="set the starts it found, unless that breaks a promise")
    p.add_argument("--even-late", action="store_true", help="the cheapest way, though it breaks a promise")
    p = cmd("report", "what changed since a day")
    p.add_argument("project", nargs="?")
    p.add_argument("--since", default="-7d")
    p.add_argument("--no-notes", action="store_true", help="leave notes out, for a report that goes outside")
    cmd("check", "what would make the forecast wrong")
    cmd("find", "search everything").add_argument("words", nargs="+")
    p = cmd("recent", "the latest changes, or every change to one thing")
    p.add_argument("ref", nargs="?")
    p.add_argument("-n", type=int, help="how many; 10, or all of them for one thing")
    p = cmd("move", "many tasks at once: later, sooner, or to someone else", True)
    p.add_argument("what", help="a project, a person, a task with its parts, or all")
    p.add_argument("fields", nargs="*", help="+3w or -2d from where they are, or field=value such as owner=Lee")
    p.add_argument("--promises", action="store_true", help="move the promised dates too")
    p.add_argument("--after", metavar="DAY", help="only what the forecast starts after this day")
    p.add_argument("--project", help="only in this project")
    p.add_argument("--owner", help="only this person's")
    p.add_argument("--section", help="only in this section")
    p.add_argument("--source")
    cmd("undo", "reverse a change", True).add_argument("tx", nargs="?")
    p = cmd("copy", "the same project again, with new dates", True)
    p.add_argument("project")
    p.add_argument("name")
    p.add_argument("--due", help="its last date")
    p.add_argument("--start", help="its first date")
    p.add_argument("--no-owners", action="store_true")
    p.add_argument("--keep", action="append", metavar="WHAT", help='what is left out otherwise: notes, a field of your own such as "Budget", or all')
    p = cmd("view", "one HTML file to look at or send")
    p.add_argument("project", nargs="?")
    p.add_argument("--out")
    p.add_argument("--no-notes", action="store_true")
    p.add_argument("--outside", action="store_true", help="for a client: the timeline alone, without people, notes, sizes or your own fields")
    p = cmd("export", "a spreadsheet of every task, or of one project: name it .xlsx for Excel, or .csv")
    p.add_argument("project", nargs="?")
    p.add_argument("--out")
    p = cmd("import", "bring in an export of Asana, monday.com, Trello or any table, or won deals (handoff/1)", True)
    p.add_argument("file")
    p.add_argument("--project", help="put everything in this project")
    p.add_argument("--map", action="append", help='"Column name=field"')
    p.add_argument("--dates", choices=["day/month", "month/day"], help="how the file writes a date such as 3/4")
    p.add_argument("--statuses", action="store_true", help="keep the file's own statuses as yours")
    p.add_argument("--kind", action="append", help='"With client=waiting": what one of its statuses means')
    p = cmd("cloud", "keep this folder and the live page in step")
    p.add_argument("action", choices=["in", "out", "sent", "status"])
    p.add_argument("files", nargs="*")
    p.add_argument("--slug")
    argv = list(sys.argv[1:] if argv is None else argv)
    for n in range(len(argv) - 1, 0, -1):  # "--since -7d": argparse takes -7d for an option
        if argv[n - 1] in ("--since", "--at", "--due", "--start") and re.match(r"-\d+[dw]$", argv[n]):
            argv[n - 1:n + 1] = [argv[n - 1] + "=" + argv[n]]
    a, more = top.parse_known_args(argv)
    if more and hasattr(a, "fields") and all(re.match(r"[^-=][^=]*=", x) or a.cmd == "move" and SHIFT.match(x) for x in more):  # name=value, or how far to move, written after an option
        a.fields = list(a.fields) + more
    elif more:
        top.error("I don't know what to do with: %s. A name that begins with - goes last, after --" % " ".join(more))
    if not a.cmd:
        top.print_help()
        return 0
    hold = contextlib.ExitStack()
    if hasattr(a, "dry_run"):  # a change is saved before anything is said: whoever is reading may stop listening
        words = io.StringIO()
        hold.callback(let_go, words)
        hold.enter_context(contextlib.redirect_stdout(words))
    try:
        if a.cmd == "init":
            cmd_init(a)
            return 0
        if a.cmd == "cloud":
            sys.path.insert(0, HERE)
            import tarry_cloud
            tarry_cloud.run(sys.modules[__name__], a)
            return 0
        if a.cmd == "batch":
            try:
                steps = json.load(sys.stdin, object_pairs_hook=once)
            except (ValueError, RecursionError) as e:
                raise Stop("That isn't JSON: %s" % e)
            if not isinstance(steps, list) or not steps:
                raise Stop("batch takes a list of steps")
        if hasattr(a, "dry_run") and not a.dry_run and os.path.isdir(os.path.join(a.dir, "log")):
            hold.enter_context(locked(a.dir))  # from reading to saving, so that two at once don't both add the same person
        P = Plan(a.dir, a.who_am_i, a.today)
        if not hasattr(a, "dry_run") and a.cmd != "check":
            for n in P.notes:
                print(n, file=sys.stderr)
        if a.cmd in ("project", "task", "person"):
            P.do({"do": a.cmd, "set": dict(pairs(a.fields), **{NAME[a.cmd]: a.name}), "source": a.source}, a.force)
        elif a.cmd == "set":
            P.do({"do": "set", "ref": a.ref, "set": pairs(a.fields), "source": a.source})
        elif a.cmd == "done":
            for r in a.refs:
                P.do({"do": "done", "ref": r, "at": a.at})
        elif a.cmd == "note":
            P.do({"do": "note", "on": a.ref, "text": a.text, "source": a.source})
        elif a.cmd == "status":
            if not a.ref:
                cmd_status(P, a)
                return 0
            if a.to and not a.remove:
                raise Stop("--to goes with --remove. To put it after another status: after=\"%s\"" % a.to)
            P.do({"do": "status", "ref": a.ref, "set": pairs(a.fields), "remove": a.remove, "to": a.to})
        elif a.cmd in ("delete", "restore"):
            P.do({"do": a.cmd, "ref": a.ref})
        elif a.cmd == "batch":
            for n, s in enumerate(steps, 1):
                try:
                    P.do(s, a.force)
                except Stop as e:
                    raise Stop("step %d: %s" % (n, e))
        elif a.cmd == "level":
            sys.path.insert(0, HERE)
            import tarry_level
            tarry_level.run(sys.modules[__name__], P, a)
            return 0
        elif a.cmd == "import":
            sys.path.insert(0, HERE)
            import tarry_import
            tarry_import.run(sys.modules[__name__], P, a)
            return 0
        else:
            {"today": cmd_today, "plan": cmd_plan, "get": cmd_get, "why": cmd_why, "load": cmd_load, "report": cmd_report, "check": cmd_check, "find": cmd_find, "recent": cmd_recent, "undo": cmd_undo, "copy": cmd_copy, "move": cmd_move,
             "view": cmd_view, "export": cmd_export}[a.cmd](P, a)
            return 0
        commit(P, a)
        return 0
    except Stop as e:
        hold.close()
        print("STOPPED: %s" % e, file=sys.stderr)
        return 2
    except BrokenPipeError:
        with contextlib.suppress(Exception):
            sys.stdout = open(os.devnull, "w")
        return 0
    except OSError as e:
        print("STOPPED: %s can't be used: %s" % (e.filename or "A file", e.strerror or e), file=sys.stderr)
        return 2
    finally:
        hold.close()


if __name__ == "__main__":
    sys.exit(main())
