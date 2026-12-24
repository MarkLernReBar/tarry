"""Levelling: what it proposes holds in the real forecast, costs as little as trying everything does, and is never applied by itself."""
import itertools, json, os, random, subprocess, sys, time, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_tarry import Base, ROOT, T
from test_core import story
import tarry_level as L
L.T = T
MON = "2027-01-18"


def plan(S, today):
    P = T.Plan.__new__(T.Plan)
    for n, (i, x) in enumerate(S.items()):
        x.update(id=i, pos=n, t="", u="", by="")
    P.S = P.S0 = T.State(S)
    P.today, P.events, P.new, P.notes = today, [], [], []
    return P


def solve(P, who, weeks):
    F, floors = T.forecast(P.S, P.today), {t["id"]: T.num(t["f"]["start"]) for t in T.live(P.S, "task") if t["f"].get("start")}
    c = L.crunch(P, L.soonest(P, floors), L.deadlines(P.S, F), who, F, 10 ** 6)
    return L.solve(P, P.S, floors, lambda w: c, who, weeks, L.WORK), L.Desk(P.S, P.today, floors, weeks), c


class Say(Base):
    def shop(self, *more, search={}):
        self.batch({"do": "project", "as": "p", "set": {"name": "Shop", "due": "2027-02-05"}}, {"do": "person", "set": {"name": "Sam"}}, {"do": "person", "set": {"name": "Ana"}},
                   {"do": "task", "as": "c", "set": {"title": "Checkout", "project": "$p", "owner": "Sam", "days": 5, "due": "2027-01-22"}},
                   {"do": "task", "as": "s", "set": dict({"title": "Search", "project": "$p", "owner": "Sam", "days": 4}, **search)},
                   {"do": "task", "as": "t", "set": {"title": "Test", "project": "$p", "owner": "Ana", "days": 3, "after": ["$s"]}}, *more, day=MON)

    def level(self, *a, **k):
        return self.ok("level", *a, day=MON, **k)

    def starts(self, *a):
        return {x["title"]: x["start"] for p in json.loads(self.level("--json", *a))["people"] for x in p["plans"][0]["starts"]}

    def log(self):
        with open(os.path.join(self.d, "log", "me.jsonl"), encoding="utf-8") as f:
            return [json.loads(x) for x in f]

    def test_a_way_out_and_back(self):
        self.shop()
        self.assertIn("`level`", self.ok("load", day=MON))
        was, n = self.ok("plan", "--json", day=MON), len(self.log())
        out = self.level("Sam")
        for s in ("9 days of work in the week of Jan 18, and is there for 5", "Do first: 'Checkout'", "Start 'Search' on Mon Jan 25", "'Test' to Tue Feb 2", "Every promise that holds now still holds", "NOTHING SAVED"):
            self.assertIn(s, out)
        self.assertEqual(len(self.log()), n)
        self.assertIn("RIPPLE", self.level("Sam", "--apply"))
        self.assertEqual([(e["k"], e["f"], e["src"]) for e in self.log()[n:]], [("task", {"start": "2027-01-25"}, "level")])
        self.assertNotIn("`level`", self.ok("load", day=MON))
        self.assertIn("Nobody has more work", self.level())
        self.ok("undo", day=MON)
        self.assertEqual(self.ok("plan", "--json", day=MON), was)

    def test_when_a_promise_has_to_break(self):
        self.shop(search={"due": "2027-01-22"})
        n, out = len(self.log()), self.level()
        self.assertIn("It can't be done without breaking a promise. From Mon Jan 18 to Fri Jan 22 Sam is there for 5 days, and 9 days of work", out)
        self.assertIn("'Checkout' lands Thu Jan 28, 6 days after its promise", out)
        self.assertIn("'Search' lands Thu Jan 28, 6 days after its promise", out)
        self.assertRegex(out, r"OR give 'Search' to (Ana|Priya Nair|Tom Adeyemi) \(\d days free")
        self.assertIn("--even-late", self.no("level", "--apply", day=MON))
        self.assertEqual(len(self.log()), n)
        self.level("--apply", "--even-late")
        self.assertEqual([list(e["f"]) for e in self.log()[n:]], [["start"]])  # and nobody was given anything

    def test_part_of_a_task(self):
        """Nobody has room for a whole one, one person has room for part."""
        self.batch(*[{"do": "person", "set": {"name": n}} for n in ("Sam", "Ana")], {"do": "delete", "ref": "Priya"}, {"do": "delete", "ref": "Tom"}, {"do": "task", "set": {"title": "One", "owner": "Sam", "days": 4, "due": "2027-01-22"}},
                   {"do": "task", "set": {"title": "Two", "owner": "Sam", "days": 4, "due": "2027-01-22"}}, {"do": "task", "set": {"title": "Hers", "owner": "Ana", "days": 2, "due": "2027-01-22"}}, day=MON)
        out = self.level("Sam")
        self.assertNotIn("OR give", out)
        self.assertIn("OR split 'One': 3 days of it to Ana", out)

    def test_two_promises_inside_a_week(self):
        """Four days of work by Tuesday: the week has room, and the forecast shows both as met."""
        self.batch({"do": "person", "set": {"name": "Sam"}}, *[{"do": "task", "set": {"title": t, "owner": "Sam", "days": 2, "due": "2027-01-19"}} for t in ("One", "Two")], day=MON)
        out = self.level()
        self.assertIn("no week with more work than days", out)
        self.assertIn("From Mon Jan 18 to Tue Jan 19 Sam is there for 2 days, and 4 days of work", out)

    def test_what_it_leaves_alone(self):
        """Work under way, a start somebody gave, an answer that isn't in yet, a paused project."""
        self.shop({"do": "project", "as": "q", "set": {"name": "Asleep", "status": "paused"}}, {"do": "task", "set": {"title": "Later", "project": "$q", "owner": "Sam", "days": 9}},
                  {"do": "set", "ref": "$c", "set": {"status": "doing"}}, {"do": "task", "set": {"title": "Copy", "owner": "Sam", "days": 4, "status": "waiting", "waiting_on": "legal", "until": "2027-01-27"}},
                  {"do": "task", "set": {"title": "Fixed", "owner": "Sam", "days": 4, "start": "2027-02-01", "due": "2027-02-12"}}, search={"due": "2027-02-02"})
        s = self.starts("Sam")
        self.assertFalse(set(s) & {"Checkout", "Later"}, s)
        self.assertGreaterEqual(s.get("Copy", "9"), "2027-01-27")
        self.assertGreaterEqual(s.get("Fixed", "9"), "2027-02-01")

    def test_someone_leaving(self):
        self.shop({"do": "set", "ref": "Sam", "set": {"gone": "2027-01-26"}})
        s, F = self.starts("Sam"), json.loads(self.level("--json"))["people"][0]["plans"][0]
        self.assertTrue(all(x["finishes"] <= "2027-01-26" for x in F["starts"]), F)
        self.assertNotIn("2027-01-25", s.values())

    def test_its_own_starts_can_move_again(self):
        """Sam gets quicker: what levelling put off may come forward, and what a person fixed may not."""
        self.shop()
        self.level("--apply")
        P = T.Plan(self.d, None, MON)
        self.assertEqual(L.floors_of(P), {})
        self.batch({"do": "task", "set": {"title": "Urgent", "owner": "Sam", "days": 5, "start": "2027-01-25", "due": "2027-01-29"}}, {"do": "done", "ref": "Checkout", "at": MON}, day=MON)
        self.assertEqual(self.starts("Sam"), {"Search": "2027-01-19"})
        self.ok("set", "Search", "start=2027-01-26", day=MON)
        self.assertGreater(self.starts("Sam")["Search"], "2027-01-26")

    def test_a_circle_and_a_stranger(self):
        self.shop()
        self.assertIn("Nobody called", self.no("level", "Zed", day=MON))
        self.assertIn("from 1 to 26", self.no("level", "--weeks", "0", day=MON))
        ids = {t["title"]: t["id"] for t in json.loads(self.ok("plan", "--json", day=MON))["tasks"]}
        with open(os.path.join(self.d, "log", "you.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"t": "2027-01-18T00:00:00.000000Z", "w": "you", "tx": "x", "n": 0, "k": "task", "id": ids["Search"], "f": {"after": [ids["Test"]]}}) + "\n")
        self.assertIn("wait for each other", self.no("level", day=MON))

    def test_same_answer_every_time(self):
        self.shop({"do": "task", "set": {"title": "More", "owner": "Sam", "days": 4, "due": "2027-02-01"}}, search={"due": "2027-01-27"})
        outs = {subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "tarry.py"), "level", "--dir", self.d, "--today", MON], env=dict(os.environ, PYTHONHASHSEED=str(n), PYTHONIOENCODING="utf-8"), capture_output=True).stdout for n in range(4)}
        self.assertEqual(len(outs), 1)
        self.assertIn(b"Sam has", outs.pop())

    def test_load_counts_what_is_left(self):
        self.ok("task", "Old", "owner=Tom", "days=5", "status=doing", day=MON)
        self.assertEqual(json.loads(self.ok("load", "--json", day="2027-01-21"))["Tom Adeyemi"][0]["work"], 2)

    def test_two_thousand_tasks(self):
        R, day = random.Random(2), lambda a, b: T.iso(T.num(MON) + R.randrange(a, b))
        S = {"p%d" % i: {"k": "person", "f": {"name": "P %d" % i}} for i in range(30)}
        S.update({"q%d" % i: {"k": "project", "f": {"name": "Q %d" % i, "due": day(60, 200)}} for i in range(40)})
        for i in range(2000):
            S["t%d" % i] = {"k": "task", "f": dict({"title": "T %d" % i, "project": "q%d" % (i // 50), "owner": "p%d" % R.randrange(30), "days": R.choice([.5, 1, 2, 5])}, **({"after": ["t%d" % (i - 1)]} if i % 50 and R.random() < .6 else {"start": day(0, 90)}), **({"due": day(10, 150)} if R.random() < .3 else {}))}
        with open(os.path.join(self.d, "log", "me.jsonl"), "w", encoding="utf-8") as f:
            for n, (i, x) in enumerate(S.items()):
                f.write(json.dumps({"t": "2027-01-01T00:00:00.%06dZ" % n, "w": "me", "tx": "x", "n": n, "k": x["k"], "id": i, "f": x["f"]}) + "\n")
        t = time.time()
        self.assertIn("P ", self.level())
        self.assertLess(time.time() - t, 12)  # about two seconds here; slow machines run this too


class Holds(unittest.TestCase):
    def small(self, R):
        """A week or two of work for two people, some of it promised."""
        today = T.num("2027-01-04") + R.choice([0, 0, 1, 3])
        day = lambda a, b: T.iso(today + R.randrange(a, b))
        S = {"plan": {"k": "plan", "f": {"holidays": [day(1, 10)]} if R.random() < .2 else {}}, "sam": {"k": "person", "f": {"name": "Sam"}}, "ana": {"k": "person", "f": {"name": "Ana"}}, "pr": {"k": "project", "f": {"name": "P", **({"due": day(8, 26)} if R.random() < .5 else {})}}}
        if R.random() < .3:
            S["sam"]["f"]["off"] = [[day(3, 4), day(4, 7)]]
        if R.random() < .15:
            S["sam"]["f"]["gone"] = day(8, 25)
        for i in range(4):
            f = {"title": "t%d" % i, "project": "pr", "owner": ("sam", "ana")[i % 2], "days": R.randrange(1, 6)}
            if R.random() < .45:
                f["due"] = day(3, 22)
            elif R.random() < .25:
                f["start"] = day(0, 8)
            if i and R.random() < .35:
                f["after"] = ["t%d" % R.randrange(i)]
            S["t%d" % i] = {"k": "task", "f": f}
        return plan(S, today)

    def cost(self, P, D, changes):
        """What a set of starts costs by the real forecast alone, or None if it leaves a week too full."""
        F0 = T.forecast(P.S, P.today)
        F, late, _ = L.judge(P, L.with_(P.S, changes), 3)
        for i, ws in T.loads(L.with_(P.S, changes), F, P.today, 14).items():
            for n, w in enumerate(ws):
                if D.over((i, n), w["work"]) > (0 if i == "sam" and n < 3 else D.over((i, n), D.cells.get((i, n), 0))) + 1e-6:
                    return None
        gone = D.gone["sam"]
        if gone is not None and any(t["f"]["owner"] == "sam" and F[t["id"]]["f"] > gone and F[t["id"]]["f"] > F0[t["id"]]["f"] for t in T.live(P.S, "task")):
            return None
        return len(late), sum(x["finishes"] - max(x["promised"], F0[x["id"]]["f"] if x["id"] in F0 else T.project_end(P.S, F0, x["id"])[0]) for x in late), len(changes)

    def test_as_good_as_trying_everything(self):
        R, tried = random.Random(3), 0
        for _ in range(130):
            P = self.small(R)
            r, D, _ = solve(P, "sam", 3)
            if not r["over"]:
                continue
            days = [None] + [d for d in range(P.today, P.today + 26) if D.cal.free(d, "sam")]
            all_ = [self.cost(P, D, {i: {"start": T.iso(d)} for i, d in zip(("t0", "t2"), ds) if d is not None}) for ds in itertools.product(days, days)
                    if all(d is None or d >= D.floors.get(i, 0) for i, d in zip(("t0", "t2"), ds))]
            best = min((c for c in all_ if c), default=None)
            p = next((p for p in r["plans"] if p["done"]), None)
            self.assertEqual(p and self.cost(P, D, {i: {"start": d} for i, d in p["starts"].items()}), best, {i: x["f"] for i, x in P.S.items()})
            tried += 1
        self.assertGreater(tried, 20)

    def test_finds_an_order_that_is_there(self):
        """Work laid out one after another, promised with little or no room, some of it needed by someone else; then the starts are taken away."""
        R, tried = random.Random(5), 0
        for k in (6, 10, 16) * 8:
            today = d = T.num("2027-01-04")
            S = {"sam": {"k": "person", "f": {"name": "Sam"}}, "ana": {"k": "person", "f": {"name": "Ana"}}}
            cal, tasks, room = T.Calendar(T.State()), {}, R.choice([1, 3, 6])
            for i in range(k):
                n = R.randrange(1, 6)
                s = cal.step(d, None)
                f = cal.span(s, n, None)
                d = f + 1
                t = tasks["t%02d" % i] = {"k": "task", "f": {"title": "t", "owner": "sam", "days": n}}
                end = cal.span(f, R.randrange(1, room + 1), None)
                if R.random() < .7:
                    t["f"]["due"] = T.iso(end)
                else:  # the promise is on what comes after it, and that can't be done any sooner
                    tasks["u%02d" % i] = {"k": "task", "f": {"title": "u", "days": 2, "after": ["t%02d" % i], "due": T.iso(cal.span(end + 1, 2, None))}}
                if R.random() < .4:
                    t["f"]["start"] = T.iso(max(today, s - R.randrange(12)))
            ids = list(tasks)
            R.shuffle(ids)
            r, _, tight = solve(plan(dict(S, **{i: tasks[i] for i in ids}), today), "sam", 12)
            self.assertIsNone(tight, "it said this can't be done")
            if r["over"]:
                self.assertTrue(r["plans"] and r["plans"][0]["done"] and not r["plans"][0]["late"])
                tried += 1
        self.assertGreater(tried, 15)

    def test_odd_plans(self):
        """Plans nobody would write by hand. The search and the whole forecast must agree about every task, and no promise may land later unless it says so."""
        R, n = random.Random(8), 0
        for _ in range(700):
            x = story(R)
            for e in x["events"]:  # links to earlier ones only, so that most plans have no circle in them
                if T.sound(e):
                    e["f"] = {k: [d for d in v if d < e["id"]] if k == "after" and isinstance(v, list) and all(isinstance(d, str) for d in v) else v for k, v in e["f"].items() if k != "parent" or isinstance(v, str) and v < e["id"]}
                    if e["k"] == "task" and x["today"] % 2:  # and in half of them one person has most of the work
                        e["f"]["owner"] = R.choice(["p_0", "p_0", "p_0", "p_1"])
                    if e["k"] == "project" and x["today"] % 2:
                        e["f"].pop("status", None)
            P = T.Plan.__new__(T.Plan)
            P.events = sorted([e for e in x["events"] if T.sound(e)], key=lambda e: (e["t"], e["tx"], e["n"]))
            P.S = P.S0 = T.replay(P.events)
            P.today = x["today"]
            if any(T.loop(P.S, i) for i in T.looped(P.S)):
                continue
            D, F0 = L.Desk(P.S, P.today, L.floors_of(P), 6), T.forecast(P.S, P.today)
            for i, ws in T.loads(P.S, F0, P.today).items():
                for w, y in enumerate(ws):
                    self.assertAlmostEqual(y["work"], D.cells.get((i, w), 0))
            y = L.Try(D)
            some = sorted(D.T.keys() - T.undated(P.S))  # what has no date is never moved
            for i in R.sample(some, min(4, len(some))):
                y = y.step(i, **R.choice([{"start": T.iso(P.today + R.randrange(40))}, {"owner": R.choice(sorted(D.people))}]))
            F = T._forecast(L.with_(P.S, y.set), P.today, False)
            for i in F:
                self.assertEqual([F[i][k] for k in ("s", "f", "eff", "dated")], [y.at(i)[k] for k in ("s", "f", "eff", "dated")], i)
            _, late, work = L.judge(P, L.with_(P.S, y.set), 6)
            self.assertEqual({z["id"] for z in late}, set(y.harm))
            for c, m in work.items():
                self.assertAlmostEqual(m, y.load(c))
            for who in D.people:
                r, _, _ = solve(P, who, 6)
                for p in r["plans"]:
                    self.assertEqual({i for i in F0 if i in p["F"] and T.st(P.S[i]) != "done" and p["F"][i]["late"] and p["F"][i]["f"] > F0[i]["f"]}, {z["id"] for z in p["late"]} & set(F0))
                    self.assertTrue(all(T.num(d) >= (L.floors_of(P).get(i) or 0) for i, d in p["starts"].items()))
                    n += 1
        self.assertGreater(n, 40)


if __name__ == "__main__":
    unittest.main()
