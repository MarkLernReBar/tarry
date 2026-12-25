"""Dates checked against a separate calculator that walks the calendar a day at a time, and the faults found by trying to break the engine."""
import json, os, pathlib, random, re, shutil, subprocess, sys, unittest
from datetime import date, timedelta
from math import ceil
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_core as C
import tarry as T
from test_tarry import Base
CORE = os.path.join(C.ROOT, "app", "core.js")
ONE = timedelta(1)
number = lambda d: (d - date(1970, 1, 1)).days
tx = lambda out: re.search(r"saved (tx_\w+)", out)[1]


class Slow:
    """The rules as the README and the skill give them, with none of the engine's code."""

    def __init__(self, week, closed, off):
        self.week, self.closed, self.off = week, closed, off

    def works(self, d, who):
        return d.weekday() in self.week and d not in self.closed and not any(a <= d <= b for a, b in self.off.get(who, ()))

    def walk(self, d, n, who, way=ONE):
        while True:
            if self.works(d, who):
                n -= 1
                if n <= 0:
                    return d
            d += way

    def run(self, tasks, today, promises):
        """{id: last day}, for tasks listed after what they wait for."""
        out, done = {}, {t["id"] for t in tasks if t["status"] == "done"}
        for t in tasks:
            get, who, lead, due, start = t.get, t.get("owner"), t.get("lead"), t.get("due"), t.get("start")
            n = ceil(t["left"] if "left" in t and lead is None else get("days", 1))
            if t["status"] == "done":
                f = t["done_at"]
            elif t["status"] == "doing":
                b = max(t["left_at"] if "left" in t else t["begun"], start or date.min)
                if "left" in t:
                    f = self.walk(b, ceil(t["left"]), who)
                elif lead:
                    f = b + timedelta(lead - 1)
                elif "days" not in t and due:
                    f = max(due, start or due)
                else:
                    f = self.walk(b, n, who) if n else b
                f = max(f, today if lead and "left" not in t else self.walk(today, 1, who))
            elif lead:
                f = self.outside(t, tasks, out, today, promises)
            else:
                begin = max([today, start or today, t["until"] if t["status"] == "waiting" else today] + [out[d] + ONE * bool(n or lead) for d in get("after", ()) if d not in done])
                if due and not start and promises:  # the last day to begin and still keep the promise
                    begin = max(begin, self.walk(due, n, who, -ONE) if n else due)
                f = self.walk(begin, n, who) if n else begin
            out[t["id"]] = f
        return out

    def outside(self, t, tasks, out, today, promises):
        """The last day of a printer or a permit that nobody has marked as begun."""
        by, state = {x["id"]: x for x in tasks}, t["status"]
        length = lambda first: first + timedelta(t["lead"] - 1)
        if state == "waiting" and t.get("begun") and not t.get("until"):
            return max(today, length(max(t["begun"], t.get("start") or t["begun"])))
        facts = []  # days it can't have begun before
        for d in t.get("after", ()):
            if by[d]["status"] == "done":
                facts.append(by[d]["done_at"] + ONE)
            else:
                facts.append(max(today, out[d] + ONE))
        if t.get("start"):
            facts.append(t["start"])
        first = max(facts) if facts else today
        if state == "waiting" and t.get("until"):
            if t.get("begun"):
                first, facts = t["begun"], [t["begun"]]
            if not facts or t["until"] >= first:
                return max(today, t["until"])  # they named the day
            if t.get("begun"):
                return max(today, length(max(first, t.get("start") or first)))
        if t.get("due") and not t.get("start") and promises:
            first = max(first, self.walk(length(t["due"]) - 2 * timedelta(t["lead"] - 1), 1, None, -ONE))
        return max(today, length(self.walk(first, 1, None)))


def plan(R):
    today = date(R.choice([2026, 2027, 2028]), R.choice([1, 2, 3, 10, 11, 12]), R.randrange(1, 29))
    day = lambda a, b: today + timedelta(R.randrange(a, b))
    week = R.choice([[0, 1, 2, 3, 4]] * 3 + [[6, 0, 1, 2, 3], [0, 1, 2, 3], [2], [5, 6], list(range(7))])
    closed, off = {day(-5, 40) for _ in range(R.randrange(6))}, {}
    for p in ("p_a", "p_b", "p_c"):
        off[p] = [(a, a + timedelta(R.randrange(15))) for a in (day(-5, 40) for _ in range(R.randrange(3)))]
    tasks = []
    for i in range(R.randrange(2, 14)):
        t = {"id": "t_%02d" % i, "title": "x", "status": R.choice(["todo"] * 5 + ["doing", "waiting", "done"])}
        t.update({"todo": {}, "doing": {"begun": day(-15, 1)}, "waiting": {"until": day(-5, 20)}, "done": {"done_at": day(-15, 1)}}[t["status"]])
        if R.random() < .7:
            t["owner"] = R.choice(list(off))
        r = R.random()
        if r < .9:
            t.update({"lead": R.choice([1, 3, 7, 21])} if r < .25 else {"days": R.choice([0, .125, .5, 1, 1.5, 2, 3, 5, 10])})
        if t["status"] == "waiting" and "lead" in t and R.random() < .6:
            t.update(R.choice([{"begun": day(-15, 1)}, {"until": None}, {"until": None, "begun": day(-15, 1)}]))
            t = {k: v for k, v in t.items() if v is not None}
        if R.random() < .3:
            t["due"] = day(-10, 60)
        if R.random() < .2 and (r < .9 or t["status"] == "doing"):
            t["start"] = day(-10, 30)
        if t["status"] in ("todo", "doing") and R.random() < .2:
            t.update(left=R.choice([.5, 1, 4]), left_at=day(-8, 1))
        if tasks and R.random() < .6:
            t["after"] = [x["id"] for x in R.sample(tasks, min(len(tasks), R.randrange(1, 4)))]
        tasks.append(t)
    plain = lambda v: v.isoformat() if isinstance(v, date) else v
    es = []

    def put(k, i, f):
        es.append({"t": "2026-01-01T00:00:00.%06dZ" % len(es), "w": "a", "tx": "x", "n": len(es), "k": k, "id": i, "f": f})
    put("plan", "plan", {"week": week, **({"holidays": sorted(map(plain, closed))} if closed else {})})
    for p, xs in off.items():
        put("person", p, {"name": p, **({"off": [[plain(a), plain(b)] for a, b in xs]} if xs else {})})
    for t in R.sample(tasks, len(tasks)):
        put("task", t["id"], {k: plain(v) for k, v in t.items() if k != "id"})
    return es, today, Slow(set(week), closed, off), tasks


class Dates(unittest.TestCase):
    def test_against_a_separate_calculator(self):
        R = random.Random(4)
        for n in range(1500):
            es, today, slow, tasks = plan(R)
            F = T.forecast(T.replay(es), number(today))
            for key, promises in (("f", True), ("soon", False)):
                want = slow.run(tasks, today, promises)
                for t in tasks:
                    self.assertEqual(T.iso(F[t["id"]][key]), want[t["id"]].isoformat(), (n, key, t, today))


class Memory(T.Plan):
    """A plan with no folder."""

    def __init__(self, events, today):
        self.root, self.new, self.notes, self.alias, self.who, self.tx, self.today = None, [], [], {}, "me", T.new_id("tx"), today
        self.events = sorted(events, key=lambda e: (e["t"], e["tx"], e["n"]))
        self.S = self.S0 = T.replay(self.events)


JS = """const H=require(%s),fs=require('fs'),out=[];for(const x of JSON.parse(fs.readFileSync(0))){let ev=x.events;const txs=[],seq=[];
for(const [day,s] of x.steps){let r='ok';try{const c=s.do==='undo'?(txs.length?H.undo(ev,txs[s.n%%txs.length],'me'):{events:[]}):H.change(ev,[s],'me',day);if(c.events.length){ev=[...ev,...c.events];txs.push(c.tx)}}catch(e){if(!(e instanceof H.Stop))throw e;r='stop'}
seq.push([r,Object.fromEntries([...H.replay(ev).values()].map(v=>[v.id,v.f]))])}out.push(seq)}console.log(JSON.stringify(out))"""


class Changes(unittest.TestCase):
    maxDiff = 3000

    @unittest.skipUnless(shutil.which("node"), "Node not installed")
    def test_the_page_and_the_script_change_a_plan_alike(self):
        R, cases, want = random.Random(8), [], []
        for _ in range(500):
            ids, base, steps, seq, txs, day = ["t_%d" % i for i in range(5)], [], [], [], [], T.num("2027-01-25")
            for n, (k, i, f) in enumerate([("person", "p_1", {"name": "A"}), ("project", "pr_1", {"name": "X", "due": "2027-03-01"})] + [
                    ("task", i, {"title": i, "project": "pr_1", "days": R.choice([1, 2, 5]), **({"every": R.choice(["1m", "1w", "2d"]), "due": R.choice(["2027-01-31", "2027-01-30", "2027-02-28"]), **({"ends": R.choice(["2027-02-14", "2027-03-31"])} if R.random() < .5 else {})} if R.random() < .4 else {})}) for i in ids]):
                base.append({"t": "2026-01-01T00:00:00.%06dZ" % n, "w": "a", "tx": "b%d" % n, "n": 0, "k": k, "id": i, "f": f})
            events = list(base)
            for _ in range(R.randrange(3, 14)):
                day += R.choice([0, 0, 1, 5, 20])
                d, i, r, done = lambda a=-20, b=20: T.iso(day + R.randrange(a, b)), R.choice(ids), R.random(), True
                f = R.choice([{"status": R.choice(T.STATUS)}, {"waiting_on": "x", "until": d()}, {"until": d()}, {"left": R.choice([1, 2.5])}, {"start": d()}, {"due": d()}, {"after": [R.choice(ids)]}, {"after": None}, {"parent": R.choice(ids)}, {"parent": None},
                              {"done_at": d(-9, 2)}, {"days": None}, {"owner": "p_1"}, {"ends": d(-5, 60)}, {"every": R.choice(["1w", "1m", None])}, {"every": "1w", "ends": d(0, 30)}, {"every": "1w", "until": d()}, {"every": "1w"}, {"ends": "2027-03-31"}, {"left": None}, {"status": "doing", "start": d()}, {"status": "done", "done_at": d(-9, 2)}])
                s = {"do": "undo", "n": R.randrange(50)} if r < .25 else {"do": "done", "ref": i} if r < .45 else {"do": "delete", "ref": i} if r < .5 else {"do": "set", "ref": i, "set": f}
                steps.append([day, s])
                P = Memory(events, day)
                try:
                    if s["do"] != "undo":
                        P.do(s)
                    elif txs:
                        T.undo(P, txs[s["n"] % len(txs)])
                except T.Stop:
                    done = False
                if done and P.new:
                    events += P.new
                    txs.append(P.tx)
                seq.append(["ok" if done else "stop", {i: x["f"] for i, x in Memory(events, day).S.items()}])
            cases.append({"events": base, "steps": steps})
            want.append(seq)
        r = subprocess.run(["node", "-e", JS % json.dumps(CORE)], input=json.dumps(cases), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        for c, js, py in zip(cases, json.loads(r.stdout), json.loads(json.dumps(want))):
            self.assertEqual(js, py, c["steps"])

    def test_undo_goes_all_the_way_back(self):
        """One at a time from the last, and an undo undone is as if neither had happened."""
        R = random.Random(3)
        seen = lambda es: {i: x["f"] for i, x in Memory(es, 0).S.items() if not x["f"].get("deleted")}
        for _ in range(400):
            es, past = [], []
            for n in range(R.randrange(3, 12)):
                P = Memory(es, 20000 + n)
                ids, ps = [x["id"] for x in T.live(P.S, "task")], [x["id"] for x in T.live(P.S, "project")]
                f = {"title": "n%d" % n, "days": 2, "owner": "Zed", "every": "weekly", **({"project": R.choice(ps)} if ps else {})}
                steps = [{"do": "task", "set": f}, {"do": "project", "set": {"name": "p%d" % n}}] + [{"do": "delete", "ref": i} for i in ps[:1] + ids[:1]]
                if ids:
                    steps += [{"do": "set", "ref": R.choice(ids), "set": g} for g in ({"status": "doing"}, {"left": 3}, {"waiting_on": "y"}, {"status": "done"}, {"owner": "Zed Smith"}, {"start": "+3w"}, {"after": [R.choice(ids)]})]
                try:
                    P.do(R.choice(steps))
                except T.Stop:
                    continue
                if P.new:
                    past.append((seen(es), P.tx))
                    es = es + P.new
            for before, change in reversed(past):
                now = seen(es)
                P = Memory(es, 20030)
                T.undo(P, change)
                es = es + P.new
                self.assertEqual(seen(es), before)
                if P.new and R.random() < .3:
                    for back in (now, before):
                        Q = Memory(es, 20030)
                        T.undo(Q, P.tx)
                        es, P = es + Q.new, Q
                        self.assertEqual(seen(es), back)


class Faults(Base):
    def f(self, title, day="2027-01-04"):
        return self.ends(title, day)["finishes"]

    def raw(self, *xs):
        with open(os.path.join(self.d, "log", "other.jsonl"), "a", encoding="utf-8") as f:
            f.writelines(json.dumps(dict({"t": "2026-01-01T00:00:00.000000Z", "w": "a", "tx": "r%d" % n, "n": 0, "k": "task", "id": "t_raw", "f": {}}, **x)) + "\n" for n, x in enumerate(xs))

    def test_calendar_time_keeps_its_promise(self):
        self.assertNotIn("LATE", self.ok("task", "Print", "lead=1w", "due=2027-01-29"))  # a week back is a Saturday: order on the Friday, not the Monday after
        self.assertEqual(self.f("Print"), "2027-01-28")

    def test_calendar_time_passes_while_its_owner_is_away(self):
        self.ok("task", "Permit", "lead=9d", "owner=Tom", "status=doing")
        self.ok("set", "Tom", "off=2027-01-11 to 2027-01-22")
        self.assertEqual([self.f("Permit", d) for d in ("2027-01-08", "2027-01-09", "2027-01-11")], ["2027-01-12"] * 3)

    def test_work_taken_up_again(self):
        """The days spent waiting were not days of work."""
        self.ok("task", "Sized", "days=5", "status=doing")
        self.ok("task", "Left", "left=5")
        for x in ("Sized", "Left"):
            self.ok("set", x, "waiting_on=the client", "until=2027-01-18")
            self.assertEqual(self.f(x), "2027-01-22")
            self.ok("set", x, "status=doing", day="2027-01-18")
            self.assertEqual(self.f(x, "2027-01-18"), "2027-01-22")

    def test_put_down_until_a_day_and_started_early(self):
        self.ok("task", "Parked", "days=5", "status=doing")
        self.ok("set", "Parked", "start=2027-01-18")
        self.assertEqual(self.f("Parked"), "2027-01-22")
        self.ok("task", "Early", "days=5", "start=2027-01-18")
        self.ok("set", "Early", "status=doing")
        self.ok("set", "Early", "left=2")
        self.assertEqual(self.f("Early"), "2027-01-05")

    def test_a_whole_that_cannot_start_holds_its_parts(self):
        self.ok("task", "Whole", "start=2027-02-01")
        self.ok("task", "Part", "days=2", "parent=Whole")
        self.ok("task", "Own", "days=2", "parent=Whole", "start=2027-01-05")
        self.assertEqual([self.f(x) for x in ("Part", "Whole", "Own")], ["2027-02-02", "2027-02-02", "2027-01-06"])
        self.assertIn("can't start before Mon Feb 1, like what it is part of", self.ok("why", "Part"))
        self.ok("set", "Whole", "waiting_on=the bank", "until=2027-02-10")
        self.assertEqual(self.f("Part"), "2027-02-11")
        self.assertIn("waiting on the bank until Wed Feb 10", self.ok("why", "Part"))

    def test_until_alone_means_waiting(self):
        self.ok("task", "Answer", "days=2", "until=2027-01-15")
        self.assertEqual(self.f("Answer"), "2027-01-18")

    def test_the_31st_comes_back(self):
        self.ok("task", "Close the books", "every=monthly", "due=2027-01-31")
        for d in ("2027-01-29", "2027-02-26", "2027-03-31", "2027-04-30"):
            self.ok("done", "Close the books", day=d)
        self.assertEqual([t["due"] for t in json.loads(self.ok("plan", "--all", "--json"))["tasks"]], ["2027-01-31", "2027-02-28", "2027-03-31", "2027-04-30", "2027-05-31"])

    def test_load_counts_what_is_left(self):
        self.ok("task", "Draft", "days=5", "owner=Tom", "status=doing")
        self.assertEqual(json.loads(self.ok("load", "--json", day="2027-01-07"))["Tom Adeyemi"][0]["work"], 2)

    def test_why_names_everything_with_no_room(self):
        self.batch(*[{"do": "task", "set": {"title": x, "days": n}} for x, n in (("Copy", 5), ("Photos", 5), ("Legal", 3))], {"do": "task", "set": {"title": "Launch", "days": 1, "after": ["Copy", "Photos", "Legal"]}})
        out = self.ok("why", "Launch")
        self.assertIn("no room beside these either: 'Photos'. ", out)
        self.assertNotIn("Every other task has some room", out)
        self.assertEqual([x["title"] for x in json.loads(self.ok("why", "Launch", "--json"))["also"]], ["Photos"])
        self.ok("set", "Copy", "days=6")
        self.assertIn("Every other task has some room", self.ok("why", "Launch"))

    def test_why_names_what_a_heading_waits_for(self):
        self.ok("task", "Permit", "days=9")
        self.ok("task", "Phase", "after=Permit")
        self.ok("task", "Digging", "parent=Phase", "days=1", "status=doing")
        self.assertIn("1. Permit:", self.ok("why", "Phase"))

    def test_a_promise_made_too_early_is_said(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Shop"}}, {"do": "task", "set": {"title": "Build", "project": "$p", "days": 5}})
        self.assertIn("Shop still finishes Fri Jan 8, 2 days after the promised Wed Jan 6", self.ok("set", "Shop", "due=2027-01-06"))

    def test_undo_twice_and_undo_an_undo(self):
        one = tx(self.ok("task", "Draft", "days=1"))
        self.ok("set", "Draft", "days=2")
        self.ok("set", "Draft", "days=3")
        self.ok("undo")
        self.ok("undo")
        self.assertEqual(self.ends("Draft")["days"], 1)
        self.ok("set", "Draft", "days=4")
        self.ok("undo", tx(self.ok("undo")))
        self.assertEqual(self.ends("Draft")["days"], 4)
        self.ok("undo")
        self.assertEqual(self.ends("Draft")["days"], 1)
        self.ok("undo", one)  # what made it, with later changes on it: it goes, rather than staying as a task with no name
        self.assertEqual(json.loads(self.ok("plan", "--json"))["tasks"], [])

    def test_undo_cannot_make_a_circle(self):
        self.ok("task", "Egg")
        self.ok("task", "Hen", "after=Egg")
        change = tx(self.ok("set", "Hen", "after="))
        self.ok("set", "Egg", "after=Hen")
        self.assertIn("wait for each other forever", self.no("undo", change))

    def test_small_corrections(self):
        self.ok("task", "Draft")
        self.ok("done", "Draft")
        self.ok("done", "Draft", "--at", "2027-01-02")  # it was done, but not today
        self.assertEqual(self.ends("Draft")["done_at"], "2027-01-02")
        self.ok("set", "Tom", "off=2027-01-18 to 2027-01-22")
        self.ok("set", "Tom", "off-=2027-01-20")  # in that day after all
        self.assertEqual(json.loads(self.ok("get", "Tom", "--json"))["f"]["off"], [["2027-01-18", "2027-01-19"], ["2027-01-21", "2027-01-22"]])
        self.ok("set", "Tom", "off-=2027-01-01 to 2027-02-01")
        self.assertNotIn("off", json.loads(self.ok("get", "Tom", "--json"))["f"])

    def test_finished_before_the_report_and_said_after(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Shop"}}, {"do": "task", "set": {"title": "Draft", "project": "$p"}}, {"do": "task", "set": {"title": "Build", "project": "$p"}})
        real = date.today().isoformat()  # the log is stamped with the real day
        ahead = lambda k: T.iso(T.num(real) + k)
        self.raw({"t": ahead(5) + "T12:00:00.000000Z", "id": self.ends("Draft")["id"], "f": {"status": "done", "done_at": ahead(-3)}})
        self.assertIn("done since (1)", self.ok("report", "--since", ahead(2), day=ahead(7)))

    def test_what_is_gone_or_no_task(self):
        i = re.search(r"\((t_\w+)\)", self.ok("task", "Old"))[1]
        self.ok("delete", "Old")
        for a in (["get", i], ["why", i], ["set", i, "days=1"], ["done", i], ["task", "New", "after=" + i], ["note", i, "x"]):
            self.assertIn("was deleted", self.no(*a))
        self.ok("restore", i)
        self.ok("note", "Old", "hello")
        self.assertIn("called", self.no("why", re.search(r"n_\w+", self.ok("find", "hello"))[0]))
        self.ok("task", "plan")
        self.assertIn("deleted task: plan", self.ok("delete", "plan"))

    def test_a_task_left_in_a_deleted_project_is_mentioned(self):
        change = tx(self.ok("project", "Shop"))
        self.ok("task", "Build", "project=Shop", "days=2")
        self.ok("undo", change)
        self.assertIn("1 task in a project that was deleted", self.ok("check"))

    def test_a_clock_far_ahead_does_not_swallow_changes(self):
        self.ok("task", "Draft", "days=2")
        self.raw({"t": "2199-01-01T00:00:00.000000Z", "id": self.ends("Draft")["id"], "f": {"days": 7}})
        self.ok("set", "Draft", "days=1")
        self.assertEqual(self.ends("Draft")["days"], 1)
        self.ok("task", "Other")
        self.assertNotIn("2199", self.ends("Other")["id"] + json.loads(self.ok("get", "Other", "--json"))["t"])

    def test_damaged_lines(self):
        self.raw({"k": []}, {"k": {}}, {"t": "2026-02-02T99:99:99.999999Z", "f": {"title": "Odd time"}}, {"t": "9999-12-31T23:59:59.999999Z", "id": "t_end", "f": {"title": "The end"}},
                 {"id": "t_a~b", "f": {"title": "Odd id", "every": "1w"}}, {"k": "person", "id": "p_raw", "f": {"name": "\u0301"}}, {"id": "t_half", "f": {"title": "half \ud83d"}})
        self.ok("task", "New", "owner=Zed")
        self.ok("set", "Odd time", "days=2")
        self.ok("set", "The end", "days=2")
        self.assertIn("comes back", self.ok("done", "Odd id"))
        self.assertIn("2 lines in log/", self.run_("today")[2])
        r = subprocess.run([sys.executable, T.__file__, "plan", "--dir", self.d], capture_output=True)
        self.assertEqual((r.returncode, b"half ?" in r.stdout), (0, True), r.stderr)

    def test_a_copy_has_one_of_what_repeats(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Shop"}}, {"do": "task", "set": {"title": "Review", "project": "$p", "every": "weekly", "due": "2027-01-04"}})
        self.ok("done", "Review")
        self.assertIn("copied 1 task", self.ok("copy", "Shop", "Shop 2"))
        self.assertIn("needs a name", self.no("copy", "Shop", " "))

    def test_fields_after_an_option(self):
        self.ok("task", "Draft", "days=3", "--dry-run", "owner=Tom")
        self.assertEqual(json.loads(self.ok("plan", "--json"))["tasks"], [])
        self.ok("task", "Draft", "days=3", "--source", "a call", "owner=Tom")
        self.assertEqual(self.ends("Draft")["owner"], "Tom Adeyemi")

    def test_no_what_if_saves(self):
        self.site()
        change = tx(self.ok("set", "Copy", "days=6"))
        self.ok("task", "Gone")
        self.ok("delete", "Gone")
        read = lambda: {p.name: p.read_bytes() for p in pathlib.Path(self.d, "log").iterdir()}
        was = read()
        for a in (["task", "X", "owner=Someone new"], ["project", "X"], ["person", "X"], ["set", "Copy", "days=9"], ["done", "Copy"], ["note", "Copy", "x"], ["delete", "Site"], ["restore", "Gone"], ["undo"], ["undo", change], ["copy", "Site", "Site 2"]):
            self.assertIn("NOTHING SAVED", self.ok(*a, "--dry-run"))
            self.assertEqual(read(), was, a)

    def test_several_at_once_add_one_person(self):
        go = lambda n: subprocess.Popen([sys.executable, T.__file__, "task", "Job %d" % n, "owner=Zed Quill", "--dir", self.d, "--as", "w%d" % n], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for r in range(2):
            for p in [go(r * 8 + n) for n in range(8)]:
                out = p.communicate()[0]
                self.assertEqual(p.returncode, 0, out)
        self.assertEqual(sum(t["owner"] == "Zed Quill" for t in json.loads(self.ok("plan", "--json"))["tasks"]), 16)
        self.assertEqual(self.ok("today", "Zed").count("for Zed Quill"), 1)


if __name__ == "__main__":
    unittest.main()
