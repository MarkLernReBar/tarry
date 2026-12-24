"""Levelling: a way out when someone has more work in a week than days.

The forecast lets one person's tasks run side by side, so too much work shows in `load` and not in the dates. This looks for a few
later (or sooner) starts after which no week holds more than there are days for, and no promise lands later than it did.
The search asks the real forecast about the few tasks each move touches. What it finds is then worked out again on the whole plan,
and only that second answer is shown. It writes nothing but `start`; giving work to someone else is only ever suggested.
"""
import heapq

T = None  # tarry.py, handed over by run
SLACK = .5  # the half day that `load` lets pass
MARK = "level"  # the source on starts written here, so that a later run may move them again
WORK = 100000  # tasks to work out before settling for the best found; counted, not timed, so the answer is always the same
CROWD = 5  # people sorted out in one go


class Desk:
    """One plan being levelled: what each task waits for, and what a changed start or owner does to everything after it."""

    def __init__(self, S, today, floors, weeks):
        self.S, self.today, self.floors, self.weeks = S, today, floors, weeks
        self.mon = today - (today + 3) % 7
        self.T = {t["id"]: t for t in T.live(S, "task")}
        self.after, self.kids, self.gaps = T.waits(S)
        self.cal, self.days, self.rooms, self.near = T.Calendar(S), {}, {}, {}
        self.back, self.wanted = {}, {d for t in self.T.values() for d in t["f"].get("after") or ()}
        for i, xs in self.after.items():
            for d in xs:
                self.back.setdefault(d, []).append(i)
        for p, ks in self.kids.items():
            for k in ks:
                self.back.setdefault(k, []).append(p)
        self.F = T._forecast(S, today, False)
        self.people = {p["id"]: p for p in T.live(S, "person")}
        self.gone = {i: T.num(p["f"].get("gone")) for i, p in self.people.items()}
        self.promised = {p["id"]: T.num(p["f"]["due"]) for p in T.live(S, "project") if p["f"].get("due") and p["f"].get("status") != "done"}
        self.beyond = {p: T.beyond(S, self.F, S[p]) for p in self.promised}  # what comes after an event that is on time can't break its promise
        self.ends = {p: max((self.F[t["id"]]["f"] for t in T.tasks_of(S, p) if T.st(t) != "done" and self.F[t["id"]]["dated"] and t["id"] not in self.beyond[p]), default=0) for p in self.promised}
        self.due = {i: T.num(t["f"].get("due")) for i, t in self.T.items()}
        self.shares, self.cells, self.fixed, self.mine = {}, {}, {}, {}
        for i in self.T:
            self.shares[i] = self.share(i, self.F[i])
            for c, n in self.shares[i].items():
                self.cells[c] = self.cells.get(c, 0) + n
                if not movable(self, i):
                    self.fixed[c] = self.fixed.get(c, 0) + n
            for who in T.on_it(S, self.T[i]):
                self.mine.setdefault(who, []).append(i)
        self.spent, self.purse = 0, 0

    def allow(self, n):
        self.purse = self.spent + n

    def broke(self):
        return self.spent > self.purse

    def free(self, d, who):
        if (d, who) not in self.days:
            self.days[d, who] = self.cal.free(d, who)
        return self.days[d, who]

    def room(self, c):
        if c not in self.rooms:
            who, w = c
            self.rooms[c] = sum(self.cal.there(d, who) for d in range(max(self.today, self.mon + 7 * w), self.mon + 7 * w + 7))
        return self.rooms[c]

    def over(self, c, work):
        """Days too many. What is under way can't be put off, so a week it fills by itself is as good as it gets."""
        x = work - max(self.room(c) + SLACK, self.fixed.get(c, 0))
        return x if x > 1e-6 else 0

    def share(self, i, r, change=None):
        """Days of work a task puts in each week of whoever is on it, as `load` counts them. `change`: fields it would have instead."""
        t = self.T[i]
        if T.st(t) == "done" or not r["dated"] or not r["eff"] or T.paused(self.S, t) or i in T.undated(self.S):
            return {}
        t = dict(t, f=dict(t["f"], **change)) if change else t
        who = t["f"].get("owner")
        ds, more, out = [d for d in range(max(r["s"], self.today), min(r["f"], self.today + T.FAR) + 1) if self.free(d, who)] or [r["f"]], T.helpers(self.S, t), {}
        for d in ds:
            for p, n in ([(who, 100)] if who in self.people else []) + [x for x in more if self.cal.there(d, x[0])]:
                c = (p, (d - self.mon) // 7)
                out[c] = out.get(c, 0) + n
        return {c: r["eff"] * n / 100 / len(ds) for c, n in out.items()}

    def around(self, i):
        """(what can move when this task does, what has to be worked out with it, what those wait for)"""
        if i not in self.near:
            down, todo = {i}, [i]
            while todo:
                j = todo.pop()
                for d in self.back.get(j, []) + self.kids.get(j, []):  # its parts too: they can't start before it may
                    if d not in down and T.st(self.T[d]) != "done":
                        down.add(d)
                        todo.append(d)
            full, todo = set(down), list(down)
            while todo:
                for d in self.kids.get(todo.pop(), ()):
                    if d not in full:
                        full.add(d)
                        todo.append(d)
            for j in list(full):  # a part waits for what the task above it waits for, even when that one is ticked off
                while self.T[j]["f"].get("parent") in self.T and self.T[j]["f"]["parent"] not in full:
                    j = self.T[j]["f"]["parent"]
                    full.add(j)
            self.near[i] = sorted(down), sorted(full), sorted({d for j in full for d in self.after[j]} - full)
        return self.near[i]

    def work(self, i, set_, at):
        """The forecast of everything that moves with task i, by the engine itself, on a small plan where what it waits for is already known."""
        down, full, edge = self.around(i)
        self.spent += len(full) + len(edge) + 3
        xs = {k: x for k, x in self.S.kinds.get("plan", {}).items()}
        for j in full:
            t = self.T[j]
            f = dict(t["f"], **set_[j]) if j in set_ else t["f"]
            heads = [d for d in f.get("after") or () if d in edge and T.gap_of(f.get("gap:" + d, ""))[0]]
            if heads:  # it follows the first day of these, so give it a stand-in for that day
                f = dict({k: v for k, v in f.items() if k[:4] != "gap:" or k[4:] not in heads}, after=[d + "^" if d in heads else d for d in f["after"]], **{"gap:" + d + "^": f["gap:" + d] for d in heads})
                xs.update({d + "^": {"id": d + "^", "k": "task", "pos": 0, "f": self.over_with(at(d), d)} for d in heads})  # finished or not, a gap counts from its first day
            xs[j] = dict(t, f=f)
            if f.get("owner") in self.people:
                xs[f["owner"]] = self.people[f["owner"]]
        for j in edge:
            done = T.st(self.T[j]) == "done"
            xs[j] = {"id": j, "k": "task", "pos": 0, "f": self.over_with(at(j), j) if done else {"title": "-", "days": 0, "start": T.iso(at(j)["f"])}}
        F = T._forecast(T.State(xs), self.today, False)
        return {j: dict(F[j], dated=True) if j in self.wanted else F[j] for j in down}  # finished work that waited for it isn't in the small plan

    def over_with(self, r, i):
        t = self.T[i]
        if T.st(t) not in ("doing", "done") and r["s"] >= self.today:  # still to begin, so that day is not a fact yet
            return {"title": "-", "days": 0, "start": T.iso(r["s"])}
        return {"title": "-", "status": "done", "begun": T.iso(r["s"]), **({} if T.st(t) == "done" and "done_at" not in t["f"] else {"done_at": T.iso(r["f"])})}


class Try:
    """The plan with some starts or owners changed."""

    def __init__(self, desk, set_=None, F=None, cells=None):
        self.desk, self.set, self.F, self.cells = desk, set_ or {}, F or {}, cells or {}
        self.harm, self.bad, self.thin, self.stir = {}, False, False, 0

    def at(self, i):
        return self.F.get(i) or self.desk.F[i]

    def owner(self, i):
        return self.set.get(i, {}).get("owner", self.desk.T[i]["f"].get("owner"))

    def crew(self, i):
        t = self.desk.T[i]
        return T.on_it(self.desk.S, dict(t, f=dict(t["f"], **self.set[i])) if i in self.set else t)

    def load(self, c):
        return self.cells.get(c, self.desk.cells.get(c, 0))

    def step(self, i, **change):
        D = self.desk
        set_ = dict(self.set)
        set_[i] = dict(set_.get(i, {}), **change)
        new = D.work(i, set_, self.at)
        set_[i] = {f: v for f, v in set_[i].items() if v != D.T[i]["f"].get(f)}
        if not set_[i]:
            del set_[i]
        x = Try(D, set_, dict(self.F), dict(self.cells))
        for j, r in new.items():
            old = self.at(j)
            if j != i and all(old[k] == r[k] for k in ("s", "f", "eff", "dated")):
                continue
            x.F[j] = r
            a, b = D.share(j, old, self.set.get(j)), D.share(j, r, x.set.get(j))
            for c, n in a.items():
                x.cells[c] = x.load(c) - n
            for c, n in b.items():
                x.cells[c] = x.load(c) + n
            if "with" in D.T[j]["f"] and sum(b.values()) < sum(D.shares[j].values()) - 1e-6:  # it would run while a helper is away: that is less help, not less work
                x.bad = x.thin = True
        x.weigh()
        return x

    def weigh(self):
        """Promises that land later than they did, and whether this is a move we never make: work past someone's last day, or away from its helpers."""
        D, late, ends = self.desk, {}, {}
        for j, r in self.F.items():
            f, was, who = D.T[j]["f"], D.F[j], self.owner(j)
            due, p = D.due[j], f.get("project")
            if due is not None and r["f"] > due and r["f"] > was["f"]:
                late[j] = r["f"] - max(due, was["f"])
            end = D.gone.get(who)
            if end is not None and r["f"] > end and (was["f"] <= end or r["f"] > was["f"] or who != f.get("owner")):
                self.bad = True
            if r["f"] != was["f"] or r["s"] != was["s"]:
                self.stir += abs(r["f"] - was["f"]) * {"high": 3, "low": .5}.get(f.get("prio"), 1) * (1 if r["f"] > was["f"] else .3) + abs(r["s"] - was["s"]) * .01
            if p in D.promised and r["dated"] and j not in D.beyond[p] and r["f"] > ends.get(p, 0):
                ends[p] = r["f"]
        for p, end in ends.items():
            due = max(D.promised[p], D.ends[p])
            if end > due:
                late[p] = end - due
        self.harm = late
        self.stir = round(self.stir, 6)

    def swamped(self, who, weeks):
        """How far over this person is, in days, week by week."""
        return {w: x for w in range(weeks) for x in [self.desk.over((who, w), self.load((who, w)))] if x}

    def spills(self, who, weeks):
        """A week made too full where it was not, or fuller: someone else's, or after the weeks we are looking at."""
        D = self.desk
        return any((c[0] != who or c[1] >= weeks) and D.over(c, n) > D.over(c, D.cells.get(c, 0)) + 1e-6 for c, n in self.cells.items())


def movable(D, i):
    t = D.T[i]
    return T.st(t) in ("todo", "waiting") and i not in T.undated(D.S) and not t["f"].get("lead") and t["f"].get("days") != 0 and not any(T.st(D.T[k]) != "done" for k in D.kids.get(i, ()))


def in_week(x, who, w):
    """This person's tasks with work in that week."""
    D = x.desk
    return [i for i in D.mine.get(who, []) if (who, w) in (D.share(i, x.at(i), x.set.get(i)) if i in x.F or i in x.set else D.shares[i])]


def moves(x, who, weeks, late):
    """Every other start worth trying for one task of the first week that is too full."""
    D, over = x.desk, x.swamped(who, weeks)
    first = min(over)
    left = sum(over.values())
    here = in_week(x, who, first)
    sooner = list(here)
    for i in sooner:  # to bring a task forward, what it waits for may have to come first
        j = x.at(i)["by"]
        if x.at(i)["why"] == "dep" and j not in sooner and who in x.crew(j):
            sooner.append(j)
    for i in here:
        if not movable(D, i):
            continue
        d, tries = x.at(i)["s"], 0
        while tries < 60:
            d, tries = D.cal.step(d + 1, who), tries + 1
            y = x.step(i, start=T.iso(d))
            if y.bad and not y.thin or (y.harm and not late):
                break
            if y.thin or y.at(i)["s"] == x.at(i)["s"]:  # later they are back
                continue
            if y.spills(who, weeks):
                continue
            yield y
            now = y.swamped(who, weeks)
            if not any(p == who and w in now for p, w in D.share(i, y.at(i))) and sum(now.values()) < left:
                break  # it sits where there is room; later only moves it further than it has to
    for i in sooner:
        t, r = D.T[i]["f"], x.at(i)
        if not movable(D, i) or not (r["why"] == "due" or r["why"] == "start" and D.floors.get(i, 0) < r["s"]):
            continue
        d, floor = r["s"], max(D.today, D.floors.get(i, 0))
        for _ in range(60):
            d = D.cal.step(d - 1, who, -1)
            if d < floor:
                break
            y = x.step(i, start=T.iso(d))
            if y.at(i)["s"] != d:
                break  # something else holds it from here on
            if y.bad or y.spills(who, weeks) or (y.harm and not late):
                continue
            yield y
            now = y.swamped(who, weeks)
            if i in here and not any(p == who and w in now for p, w in D.share(i, y.at(i))) and sum(now.values()) < left:
                break


def cost(x):
    """What a finished plan costs: promises broken first, then by how many days, then how much it changes."""
    return len(x.harm), sum(x.harm.values()), len(x.set), x.stir, sorted((i, sorted(s.items())) for i, s in x.set.items())


def cheaper(x, who, weeks):
    """The same plan with single starts shifted for as long as that breaks less."""
    D = x.desk
    while True:
        best = x
        for i in sorted(set(x.set) | {i for w in range(weeks) for i in in_week(x, who, w)}):
            if not movable(D, i):
                continue
            d = D.cal.step(max(D.today, D.floors.get(i, 0)), who)
            for _ in range(60):
                if d > x.at(i)["s"] + 21 or D.broke():
                    break
                y = x.step(i, start=T.iso(d))
                if not y.bad and cost(y) < cost(best) and not y.swamped(who, weeks) and not y.spills(who, weeks):
                    best = y
                d = D.cal.step(d + 1, who)
        if best is x or D.broke():
            return best
        x = best


def search(x, who, weeks, late=False, wide=8, budget=WORK):
    """The fewest changed starts that leave no week too full. Several half-finished plans are kept going at once, the most promising first.
    Returns (finished plans, cheapest first; the best unfinished one)."""
    D = x.desk
    D.allow(budget)
    left = lambda y: round(sum(y.swamped(who, weeks).values()), 6)
    rank = lambda z: (round(left(z) + (len(z.harm) + .1 * sum(z.harm.values()) if late else 0), 6), len(z.set)) + cost(z)
    keep, good, best, extra = [x], [], x, 2 if late else 0
    for _ in range(60):
        seen = {}
        for y in keep:
            for z in moves(y, who, weeks, late):
                seen.setdefault(tuple(sorted((i, s.get("start"), s.get("owner")) for i, s in z.set.items())), z)
                if D.broke():
                    break
        good += [z for z in seen.values() if not left(z)]
        keep = heapq.nsmallest(wide, [z for z in seen.values() if left(z)], key=rank)
        if good:
            extra -= 1
        if D.broke() or not keep or extra < 0:
            break
        if left(keep[0]) <= left(best) - max(1, len(keep[0].set) - len(best.set)):  # half a way out is only worth it if each change takes away a day
            best = keep[0]
    return sorted(good, key=cost), best


def find(x, who, weeks, late, budget):
    """The same, and when single moves lead nowhere, or break something, everything put in order from the start."""
    D = x.desk
    good, best = search(x, who, weeks, late, budget=budget // 2)
    if not good or late:
        last = deadlines(D.S, D.F)
        by, size = lambda i: last.get(i, D.F[i]["f"] + T.FAR), lambda i: D.F[i]["eff"] * 7 / 5
        for key in (lambda i: (by(i), D.F[i]["s"], i), lambda i: (by(i) - size(i), i), lambda i: (D.F[i]["s"], by(i), i), lambda i: (by(i) + size(i), i)):
            D.allow(budget // 8)
            y = in_order(x, who, weeks, key)
            if y and (late or not y.harm):
                good.append(fewer(y, who, weeks))
    if late:
        D.allow(budget // 4)
        good = [cheaper(y, who, weeks) for y in sorted(good, key=cost)[:8]]
    return sorted(good, key=cost), best


def fewer(x, who, weeks):
    """A finished plan without the changes it turns out not to need."""
    for i in sorted(x.set, key=lambda i: (abs(x.at(i)["s"] - x.desk.F[i]["s"]), i)):
        if x.desk.broke():
            break
        y = x.step(i, **{f: x.desk.T[i]["f"].get(f) for f in x.set.get(i, ())})
        if not y.swamped(who, weeks) and not y.bad and not y.spills(who, weeks) and set(y.harm) <= set(x.harm) and sum(y.harm.values()) <= sum(x.harm.values()):
            return fewer(y, who, weeks)
    return x


def in_order(x, who, weeks, key):
    """Everything this person can still move, put in one at a time where there is room: the way out when single moves lead nowhere."""
    D, mine = x.desk, [i for i in x.desk.mine.get(who, []) if movable(x.desk, i) and any(p == who and w < weeks for p, w in x.desk.shares[i])][:120]
    used, todo = dict(D.cells), sorted(mine, key=key)
    for i in mine:
        for c, n in D.shares[i].items():
            used[c] -= n
    cap = lambda c: max(D.room(c) + SLACK, D.fixed.get(c, 0), D.cells.get(c, 0) if c[1] >= weeks else 0) + 1e-6
    y = x
    while todo:
        i = next((i for i in todo if not any(d in todo for d in D.around(i)[2])), todo[0])
        todo.remove(i)
        own = D.T[i]["f"].get("owner")  # it runs on its owner's days, also where `who` only helps
        z = y.step(i, start=T.iso(D.cal.step(max(D.today, D.floors.get(i, 0)), own)))
        all_ = sum(D.shares[i].values()) - 1e-6
        fits_in = lambda r: sum(D.share(i, r).values()) >= all_ and all(used.get(c, 0) + n <= cap(c) for c, n in D.share(i, r).items())
        for _ in range(9):  # one is enough unless its length depends on where it starts
            if fits_in(z.at(i)):
                break
            if D.broke():
                return None
            r = z.at(i)
            d, long_ = r["s"], sum(D.free(d, own) for d in range(r["s"], r["f"] + 1))
            for _ in range(200):
                d = D.cal.step(d + 1, own)
                if fits_in(dict(r, s=d, f=D.cal.span(d, long_, own))):
                    break
            z = y.step(i, start=T.iso(d))
        y = z
        for c, n in D.share(i, y.at(i)).items():
            used[c] = used.get(c, 0) + n
    return None if y.swamped(who, weeks) or y.bad or y.spills(who, weeks) else y


def soonest(P, floors):
    """The first day each task could start if nothing waited for a promised date, or for a start that levelling put there."""
    S = {}
    for i, x in P.S.items():
        if x["k"] == "task" and x["f"].get("start") and x["f"]["start"] != T.iso(floors.get(i)):
            x = dict(x, f={k: v for k, v in dict(x["f"], start=T.iso(floors.get(i))).items() if v is not None})
        S[i] = x
    return {i: max(P.today, r["s"]) for i, r in T._forecast(T.State(S), P.today, True).items()}


def deadlines(S, F):
    """The last day each task can finish without breaking a promise that holds now: its own, its project's, or one further on that needs it."""
    cal, (after, kids, gaps), last = S.once("calendar", lambda: T.Calendar(S)), T.waits(S), {}
    held = {p["id"]: T.num(p["f"]["due"]) for p in T.live(S, "project") if p["f"].get("due") and T.st(p) != "done" and ((T.project_end(S, F, p["id"])[0] or 0) <= T.num(p["f"]["due"]) or T.kept(S, F, p))}
    beyond = {i for p in held for i in T.beyond(S, F, S[p])}
    for i in reversed(list(F)):  # the forecast has worked out what a task waits for before the task
        t, r = S[i], F[i]
        if T.st(t) == "done":
            continue
        f, due = t["f"], T.num(t["f"].get("due"))
        ds = [d for d in (last.get(i), due if due is not None and r["f"] <= due else None, held.get(f.get("project")) if r["dated"] and i not in beyond else None) if d is not None]
        if not ds:
            continue
        d = last[i] = min(ds)
        for k in kids.get(i, ()):  # it ends when its last part does
            last[k] = min(d, last.get(k, d))
        if T.st(t) != "doing":
            days = f.get("left", f.get("days", 0 if kids.get(i) else 1))  # a heading takes no time of its own
            if f.get("lead"):
                d -= max(1, T.up(f["lead"]))
            elif days:
                d = cal.span(d, 1 if kids.get(i) else T.up(days), f.get("owner"), -1) - 1
            size = 1 if f.get("lead") or days else 0
            for k in after[i]:
                for g in gaps[i][k] if i in gaps else ("",):
                    head, n, _ = T.gap_of(g) if g else (False, 0, False)
                    if head:  # held by its first day, which says nothing sure about its last
                        continue
                    end = d + 3 * abs(n) + 30 if n else d
                    while n and T.opens(cal, {"s": end, "f": end}, g, size) > d + size:
                        end -= 1
                    last[k] = min(end, last.get(k, end))
    return last


def crunch(P, soon, last, who, F, end):
    """The stretch of days, starting before end, where most work has to happen that can't fit, whatever the order: {from, to, work, there, tasks}, or None.
    `soon` and `last` say where each task has to lie; only promises that hold in the forecast count."""
    cal, xs, best = P.S.once("calendar", lambda: T.Calendar(P.S)), [], None
    for t in T.grouped(P.S, "task", "owner").get(who, ()):
        i, r = t["id"], F[t["id"]]
        if T.st(t) != "done" and r["dated"] and r["eff"] and i in last and not T.paused(P.S, t):  # what they only help with is left out: it may be done without them
            xs.append((last[i], soon[i], r["eff"], i))
    xs.sort()
    for a in sorted({x[1] for x in xs if x[1] < end}):
        work, there, d, ids = 0, 0, a, []
        for due, s, eff, i in xs:
            if s < a:
                continue
            while d <= due:
                there, d = there + cal.there(d, who), d + 1
            work += eff
            ids.append(i)
            if work - there > SLACK + 1e-6 and (best is None or work - there > best["work"] - best["there"] + 1e-6):
                best = {"from": a, "to": due, "work": work, "there": there, "tasks": list(ids)}
    return best


def judge(P, S, weeks):
    """A changed plan, worked out whole by the real forecast: (forecast, promises that land later than promised and than they did, days of work by person and week)."""
    F0, F, late = T.forecast(P.S, P.today), T._forecast(S, P.today, False), []
    for x in T.live(S, "task") + T.live(S, "project"):
        i, due = x["id"], T.num(x["f"].get("due"))
        if due is None or T.st(x) == "done":
            continue
        was, now = (F0[i]["f"] if i in F0 else None, F[i]["f"]) if x["k"] == "task" else (due if i in P.S and T.kept(P.S, F0, P.S[i]) else T.project_end(P.S, F0, i)[0], T.project_end(S, F, i)[0])
        if now is not None and now > max(due, due if was is None else was) and not (x["k"] == "project" and T.kept(S, F, x)):
            late.append({"id": i, "promised": due, "finishes": now, "was_late": was is not None and was > due})
    return F, sorted(late, key=lambda x: (x["finishes"] - x["promised"], x["id"])), {(i, n): w["work"] for i, ws in T.loads(S, F, P.today, weeks).items() for n, w in enumerate(ws)}


def fits(D, work, who):
    """Nobody has a week made too full, or fuller than it was, and this person has none left."""
    return all(not D.over(c, n) if c[0] == who else D.over(c, n) <= D.over(c, D.cells.get(c, 0)) + 1e-6 for c, n in work.items())


def with_(S, changes):
    return T.State({i: dict(x, f=dict(x["f"], **changes[i])) if i in changes else x for i, x in S.items()})


def hand_over(P, S, D, who, weeks, budget, want=3):
    """Tasks someone else has room for, each tried by itself, then with later starts for the rest. Nobody's skill is known here, so each comes with the little there is to go by."""
    x, out, known = Try(D), [], {}
    base = sum(x.swamped(who, weeks).values())
    for t in D.T.values():
        k = t["f"].get("owner"), t["f"].get("project")
        known[k] = known.get(k, 0) + 1
    role = lambda q: T.fold(D.people[q]["f"].get("role", ""))
    for i in sorted({i for w in x.swamped(who, weeks) for i in in_week(x, who, w)}, key=lambda i: (D.T[i]["pos"], i)):
        t = D.T[i]
        if any(T.st(D.T[k]) != "done" for k in D.kids.get(i, ())):
            continue
        for q in D.people:
            if q in T.on_it(S, t):
                continue
            own = t["f"].get("owner") == who
            y = x.step(i, **{"owner": q} if own else {"with": [[q if p == who else p, n] for p, n in t["f"]["with"]]})
            left = round(sum(y.swamped(who, weeks).values()), 6)
            if y.bad or y.harm or left > base - 1e-6 or y.spills(who, weeks):
                continue
            n = known.get((q, t["f"].get("project")), 0) if t["f"].get("project") else 0
            w = max(0, (y.at(i)["s"] - D.mon) // 7)
            free = round(D.room((q, w)) - D.cells.get((q, w), 0), 1)
            same = bool(role(q) and role(q) == role(who))
            out.append(((left, T.st(t) == "doing", not same, not n, -free, t["pos"], D.people[q]["pos"]), y, {"task": i, "to": q, "week": D.mon + 7 * w, "free": free, "same_project": n, "same_role": same, "helps": not own}))
    out.sort(key=lambda o: o[0])
    picked, tried = [], set()
    for key, y, g in out:
        if g["task"] in tried or len(picked) == want or len(tried) == 8:
            continue
        tried.add(g["task"])
        if key[0]:  # not enough alone
            good, _ = search(y, who, weeks, wide=3, budget=budget // 30)
            if not good:
                continue
            y = good[0]
        F, late, work = judge(P, with_(S, y.set), weeks)
        if not late and fits(D, work, who):
            picked.append(dict(g, starts={j: s["start"] for j, s in y.set.items() if "start" in s}, finishes=F[g["task"]]["f"]))
    return picked


def share_out(P, S, D, who, weeks):
    """Part of a task to someone else, when no whole one fits: as much as is too much. The parts run side by side, and what waited for the task waits for both."""
    x, tries = Try(D), 0
    many = max(1, T.up(round(max(x.swamped(who, weeks).values()), 6)))
    for i in sorted({i for w in x.swamped(who, weeks) for i in in_week(x, who, w)}, key=lambda i: (-D.F[i]["eff"], D.T[i]["pos"], i)):
        f = D.T[i]["f"]
        if T.st(D.T[i]) != "todo" or f.get("owner") != who or T.helpers(S, D.T[i]) or D.kids.get(i) or "left" in f or f.get("days", 0) <= many:
            continue
        n, w = many, max(0, (D.F[i]["s"] - D.mon) // 7)
        for q in sorted((q for q in D.people if q != who and (D.gone[q] is None or D.gone[q] >= D.F[i]["f"])), key=lambda q: (D.cells.get((q, w), 0) - D.room((q, w)), D.people[q]["pos"]))[:2]:
            if tries == 8:
                return []
            tries += 1
            part = i + "+"
            new = {j: dict(t, f=dict(t["f"], after=t["f"]["after"] + [part], **({"gap:" + part: t["f"]["gap:" + i]} if "gap:" + i in t["f"] else {}))) for j, t in D.T.items() if i in (t["f"].get("after") or ())}
            new[i] = dict(D.T[i], f=dict(f, days=f["days"] - n))
            new[part] = dict(D.T[i], id=part, pos=len(S), f=dict(f, days=n, owner=q))
            F, late, work = judge(P, T.State(dict(S, **new)), weeks)
            if not late and fits(D, work, who):
                return [{"task": i, "to": q, "days": n, "finishes": max(F[i]["f"], F[part]["f"])}]
    return []


# ---------------------------------------------------------------- the command

def solve(P, S, floors, tight, who, weeks, budget):
    """What there is to say about one person. S is the plan with what was already found for others. Every plan in the answer was worked out again by the real forecast."""
    D = Desk(S, P.today, floors, weeks)
    x, room = Try(D), [D.room((who, w)) for w in range(weeks)]
    out = {"who": who, "before": [D.cells.get((who, w), 0) for w in range(weeks)], "room": room, "crunch": tight(who), "plans": [], "give": [], "split": [], "F0": D.F}
    out["over"] = [w for w in range(weeks) if out["before"][w] > room[w] + SLACK + 1e-6]
    if not out["over"]:
        return out
    out["first"] = in_week(x, who, out["over"][0])

    def take(y, done=True):
        S1 = with_(S, y.set)
        F, late, work = judge(P, S1, weeks)
        if done and not fits(D, work, who):
            raise T.Stop("What was found for %s doesn't hold when the whole plan is worked out again, so it isn't shown. Nothing was changed." % T.label(P.S[who]))
        return {"starts": {i: s["start"] for i, s in y.set.items()}, "S": S1, "F": F, "late": late, "after": [work.get((who, w), 0) for w in range(weeks)], "done": done}
    if x.swamped(who, weeks):
        good, best = find(x, who, weeks, False, budget // 3)
        if good:
            D.allow(budget // 20)
            out["plans"] = [take(fewer(good[0], who, weeks))]
        else:
            seen = []
            for y in find(x, who, weeks, True, budget // 3)[0]:
                if len(seen) < 3 and not any(set(y.harm) >= h for h in seen):
                    seen.append(set(y.harm))
                    out["plans"].append(take(fewer(y, who, weeks)))
            if not out["plans"] and best.set:
                out["plans"] = [take(best, False)]
    after = out["plans"][0] if out["plans"] else None
    if after and not after["late"] and all(n <= r + SLACK + 1e-6 for n, r in zip(after["after"], room)):
        return out
    D.fixed = {}  # work under way can't be put off, but it can be handed over
    out["give"] = hand_over(P, S, D, who, weeks, budget)
    out["split"] = [] if out["give"] else share_out(P, S, D, who, weeks)
    return out


def floors_of(P):
    """The start each task was given by a person. One that levelling put there may be moved again, back to this."""
    out = {}
    for e in P.events:
        if e["k"] == "task" and "start" in e["f"] and e.get("src") != MARK:
            out[e["id"]] = T.num(e["f"]["start"])
    return {i: d for i, d in out.items() if d is not None}


def run(tarry, P, a):
    global T
    T = tarry
    if not 1 <= a.weeks <= 26:
        raise T.Stop("--weeks is from 1 to 26")
    ring = [i for i in sorted(T.looped(P.S)) if T.loop(P.S, i)]
    if ring:
        raise T.Stop("Some tasks wait for each other, so no date can be trusted: %s. Take one of those links off first." % " and ".join("'%s'" % T.label(P.S[i]) for i in ring[:4]))
    F, floors = T.forecast(P.S, P.today), floors_of(P)
    soon, last, mon = soonest(P, floors), deadlines(P.S, F), P.today - (P.today + 3) % 7
    tight = lambda who: crunch(P, soon, last, who, F, mon + 7 * a.weeks)
    if a.who:
        whos = [P.person(a.who)]
    else:
        over = {i: [n for n, w in enumerate(ws) if w["work"] > w["room"] + SLACK + 1e-6] for i, ws in T.loads(P.S, F, P.today, a.weeks).items()}
        whos = sorted((i for i in over if over[i] or tight(i)), key=lambda i: (over[i][:1] or [99], P.S[i]["pos"]))
    later, whos = [T.label(P.S[i]) for i in whos[CROWD:]], whos[:CROWD]
    S, found, ok = P.S, [], {}
    for who in whos:
        r = solve(P, S, floors, tight, who, a.weeks, WORK // len(whos))
        found.append(r)
        r["kept"] = bool(r["plans"]) and (not r["plans"][0]["late"] or a.even_late)
        if r["kept"]:
            S = r["plans"][0]["S"]
            ok.update(r["plans"][0]["starts"])
    idle = {i: x for i, x in T.anytime(P.S, F).items() if not a.who or i in whos}
    ok = {i: d for i, d in ok.items() if d != P.S[i]["f"].get("start")}
    steps = [{"do": "set", "ref": i, "set": {"start": d}, "source": MARK} for i, d in sorted(ok.items(), key=lambda x: (x[1], P.S[x[0]]["pos"]))]
    if a.json and not a.apply:
        return T.dump(dict(as_json(P, found, mon, steps), then=later, **({"no_date": {T.label(P.S[i]): x for i, x in idle.items()}} if idle else {})))
    for r in found:
        if r["kept"] or not a.apply:
            tell(P, F, r, mon)
    if later:
        print("Then too: %s. Run `level` again after this, or `level <name>`.\n" % ", ".join(later))
    if not found:
        print("Nobody has more work than days in the next %s." % T.many(a.weeks, "week"))
    if not a.apply:
        T.tell_later(P, idle, "not counted here")
        if steps:
            print("NOTHING SAVED. `level%s%s --apply` sets %s, and one `undo` takes %s back." % (" \"%s\"" % T.label(P.S[whos[0]]) if a.who else "", " --even-late" if a.even_late else "", "this start" if len(steps) == 1 else "these %d starts" % len(steps), "it" if len(steps) == 1 else "them all"))
        elif any(r["plans"] for r in found):
            print("NOTHING SAVED. This breaks a promise, so it is for a person to choose: `level%s --even-late --apply` does the first one." % (" \"%s\"" % T.label(P.S[whos[0]]) if a.who else ""))
        return
    if not steps:
        raise T.Stop("Nothing was changed: %s" % ("every way found breaks a promise. If that is all right, add --even-late." if any(r["plans"] for r in found) else "there is no start to set."))
    left = [T.label(P.S[r["who"]]) for r in found if r["plans"] and not r["kept"]]
    if left:
        print("NOT DONE for %s: it would break a promise. Add --even-late if that is all right." % " and ".join(left))
    for s in steps:
        P.do(s)
    print()
    T.commit(P, a)


def size(n):
    return "%g %s" % (round(n, 1), "day" if round(n, 1) == 1 else "days")


def tell(P, F, r, mon):
    was, name, day = r["F0"], T.label(P.S[r["who"]]), lambda d: T.nice(d, None if d is None or abs(d - P.today) < 300 else P.today)
    title = lambda i: "'%s'" % T.label(P.S[i])
    week = lambda n: T.nice(mon + 7 * n)[4:]
    c = r["crunch"]
    tight = c and "From %s to %s %s is there for %s, and %s of work has to be done in that time to keep every promise: %s." % (day(c["from"]), day(c["to"]), name, T.many(c["there"], "day"), size(c["work"]), ", ".join("%s (%s)" % (title(i), size(F[i]["eff"])) for i in c["tasks"][:6]) + (" and %d more" % (len(c["tasks"]) - 6) if len(c["tasks"]) > 6 else ""))
    if not r["over"]:
        print("%s has no week with more work than days." % name)
        if tight:
            print("  BUT not every promise can hold, in any order. %s The forecast shows them all as met, because it lets one person's tasks run side by side. One promise has to move, or someone else has to take one of these." % tight)
        return print()
    w = r["over"][0]
    print("%s has %s of work in the week of %s, and is there for %s.%s" % (name, size(r["before"][w]), week(w), T.many(r["room"][w], "day"), " Also too full: " + ", ".join("%s (%s of work, %s there)" % (week(n), size(r["before"][n]), r["room"][n]) for n in r["over"][1:4]) + "." if r["over"][1:] else ""))

    def starts(p, pad="  "):
        for n, (i, d) in enumerate(sorted(p["starts"].items(), key=lambda x: (x[1], P.S[x[0]]["pos"])), 1):
            d, t = T.num(d), P.S[i]
            due = T.num(t["f"].get("due"))
            print(pad + "%d. Start %s %s%s, not %s: finishes %s%s" % (n, title(i), "sooner, on " if d < was[i]["s"] else "on ", day(d), day(was[i]["s"]), day(p["F"][i]["f"]), ", promised " + day(due) if due is not None else ""))
        also = [t for t in T.live(P.S, "task") if T.st(t) != "done" and t["id"] not in p["starts"] and F[t["id"]]["dated"] and p["F"][t["id"]]["f"] != was[t["id"]]["f"]]
        if also:
            print(pad + "Moves with it: " + "; ".join("%s to %s" % (title(t["id"]), day(p["F"][t["id"]]["f"])) for t in also[:4]) + (" and %d more" % (len(also) - 4) if len(also) > 4 else ""))
        print(pad + "Then, days of work / days there: " + ", ".join("%s %g/%d" % (week(n), round(x, 1), y) for n, (x, y) in enumerate(zip(p["after"], r["room"])) if n <= max(r["over"] + [n for n, (x, y) in enumerate(zip(p["after"], r["before"])) if abs(x - y) > .01])))

    def broken(p):
        return "; ".join("%s lands %s, %s after its promise%s" % (title(x["id"]), day(x["finishes"]), T.many(x["finishes"] - x["promised"], "day"), " (it was late already)" if x["was_late"] else "") for x in p["late"][:5]) + ("; and %d more" % (len(p["late"]) - 5) if len(p["late"]) > 5 else "")
    ps = r["plans"]
    best = ps[0] if ps else None
    if best and not best["late"]:
        stay = sorted((i for i in r["first"] if i not in best["starts"]), key=lambda i: (best["F"][i]["f"] if P.S[i]["f"].get("due") is None else T.num(P.S[i]["f"]["due"]), P.S[i]["pos"]))
        if stay and best["done"]:
            print("  Do first: %s" % ", ".join(title(i) for i in stay[:5]) + (" and %d more" % (len(stay) - 5) if len(stay) > 5 else ""))
        starts(best)
        print("  Every promise that holds now still holds%s." % (", and nobody else gets too much" if best["done"] else ". This eases it; no set of starts was found that clears it"))
        if any(n > m + SLACK + 1e-6 for n, m in zip(best["after"], r["room"])) and best["done"]:
            print("  What is still too much is work already under way, which a later start can't move.")
        if tight:
            print("  BUT that is week by week. Day by day, one promise is too tight in any order. " + tight)
    elif best:
        print("  It can't be done without breaking a promise. " + tight if tight else "  No set of starts was found that keeps every promise.")
        print("  The cheapest break%s found:" % ("" if len(ps) == 1 else "s"))
        for n, p in enumerate(ps):
            print("  %s) %s" % ("abc"[n], broken(p)))
            starts(p, "     ")
    else:
        print("  Other starts don't help: the work is under way already, or can't move without giving someone else too much or running past someone's last day.")
        if tight:
            print("  " + tight)
    for g in r["give"]:
        why = [size(g["free"]) + " free in the week of " + T.nice(g["week"])[4:]] + (["the same role"] if g["same_role"] else []) + (["%s in the same project" % T.many(g["same_project"], "task")] if g["same_project"] else [])
        print("  OR give %s%s to %s (%s): %severy promise holds, and it finishes %s. Only a person knows if %s can do it" % (name + "'s part of " if g["helps"] else "", title(g["task"]), T.label(P.S[g["to"]]), ", ".join(why), "with " + " and ".join("%s started %s" % (title(i), day(T.num(d))) for i, d in sorted(g["starts"].items(), key=lambda x: x[1])) + ", " if g["starts"] else "", day(g["finishes"]), T.label(P.S[g["to"]])))
    for g in r["split"]:
        print("  OR split %s: %s of it to %s, side by side. Every promise holds, and it finishes %s. Only a person knows if it can be split" % (title(g["task"]), size(g["days"]), T.label(P.S[g["to"]]), day(g["finishes"])))
    if (ps and best["late"] or not ps) and not r["give"] and not r["split"]:
        print("  Nobody else has room to take one of these, or part of one, and keep every promise.")
    print()


def as_json(P, found, mon, steps):
    name = lambda i: {"id": i, "title": T.label(P.S[i])}
    weeks = lambda r, xs: [{"week": T.iso(mon + 7 * n), "work": round(x, 1), "room": r["room"][n]} for n, x in enumerate(xs)]
    starts = lambda s: [dict(name(i), start=d) for i, d in sorted(s.items(), key=lambda x: (x[1], P.S[x[0]]["pos"]))]
    return {"people": [{"name": T.label(P.S[r["who"]]), "weeks": weeks(r, r["before"]), "too_full": [T.iso(mon + 7 * n) for n in r["over"]],
                        "cannot_fit": r["crunch"] and {"from": T.iso(r["crunch"]["from"]), "to": T.iso(r["crunch"]["to"]), "work": round(r["crunch"]["work"], 1), "there": r["crunch"]["there"], "tasks": [name(i) for i in r["crunch"]["tasks"]]},
                        "plans": [{"starts": [dict(x, finishes=T.iso(p["F"][x["id"]]["f"])) for x in starts(p["starts"])], "clears_it": p["done"], "weeks": weeks(r, p["after"]), "breaks": [dict(name(x["id"]), promised=T.iso(x["promised"]), finishes=T.iso(x["finishes"])) for x in p["late"]]} for p in r["plans"]],
                        "give": [dict(name(g["task"]), to=T.label(P.S[g["to"]]), as_helper=g["helps"], free=g["free"], starts=starts(g["starts"]), finishes=T.iso(g["finishes"])) for g in r["give"]],
                        "split": [dict(name(g["task"]), to=T.label(P.S[g["to"]]), days=g["days"], finishes=T.iso(g["finishes"])) for g in r["split"]]} for r in found], "batch": steps}
