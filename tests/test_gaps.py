"""Links with a gap, an overlap, or counted from a start. The dates are checked against a second calculator written another way."""
import json, os, random, shutil, subprocess, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_tarry import Base, ROOT, T
MON = T.num("2027-01-04")


# ---------------------------------------------------------------- a second opinion
# Time is a line of midnights: a day d runs from d to d + 1. Nothing is stepped along the calendar as the engine does; days are tried one after the other,
# and the first that breaks no rule is taken. Working time between two midnights is counted by listing the days.

class Slow:
    def __init__(self, tasks, week, shut, off, today):
        self.t, self.week, self.shut, self.off, self.today, self.done = tasks, week, shut, off, today, {}
        self.first = {}

    def team(self, d):
        return (T.EPOCH + d - 1) % 7 in self.week and d not in self.shut

    def worked(self, a, b):
        """Working days between two midnights; negative when b is before a."""
        return sum(map(self.team, range(a, b))) if b >= a else -self.worked(b, a)

    def there(self, d, who):
        return self.team(d) and not any(a <= d <= b for a, b in self.off.get(who, ()))

    def lets(self, i, j):
        """The first day the link from j to i has nothing against."""
        side, n, unit = self.t[i]["after"][j]
        a, b = self.when(j)
        mark = a if side == "start" else b + 1  # the midnight the wait is counted from
        for d in range(self.today - 60, self.today + 400):
            mine = d + 1 if side == "end" and not self.t[i]["days"] else d  # a milestone is the end of its day
            if mine >= mark + n if unit == "c" or not n else self.worked(mark, mine) >= n and (self.t[i]["days"] or self.team(d)):
                return d

    def fits(self, i, d):
        """Whether task i may have d as its first day."""
        me = self.t[i]
        return (me["start"] is None or d >= me["start"]) and (not me["days"] or self.there(d, me["who"])) and all(d >= x for x in self.first[i])

    def when(self, i):
        if i not in self.done:
            self.first[i], d = [self.lets(i, j) for j in self.t[i]["after"]], self.today
            while not self.fits(i, d):
                d += 1
            left, e = self.t[i]["days"], d
            while left > 1 or left == 1 and not self.there(e, self.t[i]["who"]):
                left -= self.there(e, self.t[i]["who"])
                e += 1
            self.done[i] = (d, e)
        return self.done[i]


def small(R):
    """A small plan without circles, for both calculators: what the slow one takes, and the same as a log."""
    today, week = MON + R.randrange(7), R.choice([[0, 1, 2, 3, 4]] * 3 + [[0, 1, 2, 3], [6, 0, 1, 2, 3], [1, 4]])
    if (T.EPOCH + today - 1) % 7 not in week:  # a plan opened on a day off is the engine's own business: milestones may fall there
        today = next(d for d in range(today, today + 8) if (T.EPOCH + d - 1) % 7 in week)
    shut = {today + R.randrange(1, 30) for _ in range(R.randrange(4))}
    off = {"p_a": [(today + a, today + a + R.randrange(6)) for a in [R.randrange(25)]], "p_b": []}
    ids, tasks = ["t_%d" % i for i in range(R.randrange(3, 9))], {}
    for n, i in enumerate(ids):
        after = {}
        for j in R.sample(ids[:n], min(n, R.randrange(3))):
            side = R.choice(["end", "end", "start"])
            after[j] = (side, R.choice([0, 0, 1, 2, 5, -1, -2, -4]), R.choice("ddc"))
        tasks[i] = {"days": R.choice([0, 1, 2, 3, 5]), "who": R.choice(["p_a", "p_b", None]), "start": today + R.randrange(1, 12) if R.random() < .2 else None, "after": after}
    es = [("plan", "plan", {"name": "x", "week": week, **({"holidays": sorted(map(T.iso, shut))} if shut else {})}), ("project", "pr", {"name": "P", "due": T.iso(today + R.randrange(60))})]
    es += [("person", p, {"name": p, **({"off": [[T.iso(a), T.iso(b)] for a, b in xs]} if xs else {})}) for p, xs in off.items()]
    for i, t in tasks.items():
        f = {"title": i, "project": "pr", "days": t["days"], **({"owner": t["who"]} if t["who"] else {}), **({"start": T.iso(t["start"])} if t["start"] is not None else {})}
        if t["after"]:
            f["after"] = list(t["after"])
            for j, (side, n, unit) in t["after"].items():
                g = ("start" if side == "start" else "") + ("%+d%s" % (n, unit) if n else "")
                if g:
                    f["gap:" + j] = g
        es.append(("task", i, f))
    return tasks, set(week), shut, off, today, [{"t": "2027-01-01T00:00:00.%06dZ" % n, "w": "a", "tx": "x", "n": n, "k": k, "id": i, "f": f} for n, (k, i, f) in enumerate(es)]


class Dates(unittest.TestCase):
    def test_against_a_second_calculator(self):
        R, met = random.Random(5), set()
        for n in range(1500):
            tasks, week, shut, off, today, es = small(R)
            S, slow = T.replay(es), Slow(tasks, week, shut, off, today)
            F = T.forecast(S, today)
            for i in tasks:
                self.assertEqual((F[i]["s"], F[i]["f"]), slow.when(i), (n, i, tasks))
                met.add(F[i]["gap"])
            # room to spare, counted the slow way
            end, due = max(slow.when(i)[1] for i in tasks), T.num(S["pr"]["f"]["due"])
            self.assertEqual(T.spare(S, F, S["pr"]), due - end if end > due else sum(slow.team(d) for d in range(end + 1, due + 1)))
            # the critical path is enough by itself to make the date: with every other task gone, the project ends on the same day
            last = T.project_end(S, F, "pr")[1]
            path = T.chain(S, F, last)
            only = {i: dict(tasks[i], after={j: g for j, g in tasks[i]["after"].items() if j in path}) for i in path}
            self.assertEqual(Slow(only, week, shut, off, today).when(last)[1], end, (n, path, tasks))
            # and each step of it really holds the next one back: pull it away and the next starts sooner
            for a, b in zip(path, path[1:]):
                free = dict(tasks, **{b: dict(tasks[b], after={j: g for j, g in tasks[b]["after"].items() if j == a}, start=None)})
                self.assertEqual(Slow(free, week, shut, off, today).when(b)[0], F[b]["s"], (n, a, b, tasks))
                self.assertGreater(F[b]["s"], today)
        self.assertGreater(len(met), 25)

    def one(self, f, g, day="2027-01-04", **more):
        """First and last day of B, which waits for A with gap g."""
        es = [{"t": "2027-01-01T00:00:00.%06dZ" % n, "w": "a", "tx": "x", "n": n, "k": "task", "id": i, "f": x} for n, (i, x) in enumerate([("a", f), ("b", {"title": "B", "days": 1, "after": ["a"], **({"gap:a": g} if g else {}), **more})])]
        r = T.forecast(T.replay(es), T.num(day))["b"]
        return T.iso(r["s"])[5:]

    def test_by_hand(self):
        a = {"title": "A", "days": 5}  # Monday 4 to Friday 8 January
        for g, want in ((None, "01-11"), ("+2d", "01-13"), ("+2c", "01-11"), ("+4c", "01-13"), ("-1d", "01-08"), ("-3d", "01-06"), ("-9d", "01-04"), ("start", "01-04"), ("start+3d", "01-07"), ("start+5d", "01-11"), ("start+5c", "01-11"), ("start+7c", "01-11"), ("start+8c", "01-12")):
            self.assertEqual(self.one(a, g), want, g)
        self.assertEqual([self.one(a, g, days=0) for g in (None, "+2d", "+2c", "-1d", "start+3d")], ["01-08", "01-12", "01-10", "01-07", "01-07"])

    def test_paint_dries_after_the_plaster_is_done(self):
        done = {"title": "A", "days": 5, "status": "done", "done_at": "2027-01-04"}
        self.assertEqual([self.one(done, g) for g in (None, "+2d", "+2c", "-2d")], ["01-04", "01-07", "01-07", "01-04"])
        self.assertEqual(self.one(done, "+2d", day="2027-01-12"), "01-12")
        self.assertEqual(self.one({"title": "A", "days": 9, "status": "doing", "begun": "2027-01-04"}, "start+5d", day="2027-01-06"), "01-11")

    def test_gap_from_a_heading_and_through_it(self):
        """A gap from a task that is only a heading counts from its first part; one that a heading waits with holds back its parts."""
        rows = [("h", {"title": "Build"}), ("h1", {"title": "Dig", "days": 2, "parent": "h", "start": "2027-01-06"}), ("h2", {"title": "Pour", "days": 9, "parent": "h", "after": ["h1"]}), ("x", {"title": "Test", "days": 12, "after": ["h"], "gap:h": "start+2d"}),
                ("k", {"title": "Fit out", "after": ["h1"], "gap:h1": "+3d"}), ("k1", {"title": "Doors", "days": 1, "parent": "k"}), ("k2", {"title": "Floor", "days": 1, "parent": "k", "after": ["h1"], "gap:h1": "+1d"})]
        S = T.replay([{"t": "2027-01-01T00:00:00.%06dZ" % n, "w": "a", "tx": "x", "n": n, "k": "task", "id": i, "f": f} for n, (i, f) in enumerate(rows)])
        F = T.forecast(S, MON)
        self.assertEqual([T.iso(F[i]["s"])[5:] for i in ("h", "x", "k1", "k2")], ["01-06", "01-08", "01-13", "01-13"])  # both gaps count for the floor: the longer one holds
        self.assertEqual(T.chain(S, F, "x"), ["h1", "h", "x"])  # Dig, not Pour: only the first day of Build matters
        self.assertEqual(T.chain(S, F, "k1"), ["h1", "k1"])


class Merge(unittest.TestCase):
    def test_a_gap_lives_and_dies_with_its_link(self):
        """Whoever writes, and in whatever order the logs meet: no gap without its link, none that comes back by itself, and links and gaps on others are never lost."""
        R = random.Random(8)
        for n in range(400):
            es = [{"t": "2027-01-01T00:00:0%d.000000Z" % R.randrange(9), "w": R.choice("ab"), "tx": "x%d" % k, "n": 0, "k": "task", "id": "t", "f": f} for k, f in enumerate(
                {**({"after": R.choice([["p"], ["p", "q"], ["q"], ["r", "p"], None])} if R.random() < .6 else {}), **({"gap:" + R.choice("pqr"): R.choice(["+2d", "start", "-1d", None])} if R.random() < .6 else {})} for _ in range(9))]
            es.sort(key=lambda e: (e["t"], e["tx"], e["n"]))
            f = T.replay(es)["t"]["f"]
            links, gaps = [], {}  # the rule, said another way
            for e in es:
                new = e["f"].get("after", links) or []
                gaps = {d: g for d, g in gaps.items() if d in new}
                for k, g in e["f"].items():
                    if k[:4] == "gap:" and k[4:] in new:
                        gaps[k[4:]] = g
                links = new
            self.assertEqual((f.get("after") or [], {k[4:]: g for k, g in f.items() if k[:4] == "gap:"}), (links, {d: g for d, g in gaps.items() if g}))


class Say(Base):
    def house(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "House", "due": "2027-01-22"}}, {"do": "task", "as": "a", "set": {"title": "Plaster", "project": "$p", "days": 3}},
                   {"do": "task", "as": "b", "set": {"title": "Paint", "project": "$p", "days": 2, "after": ["$a +2 calendar days"]}}, {"do": "task", "set": {"title": "Build", "project": "$p", "days": 8, "after": ["Paint"]}})

    def gap(self, title="Paint"):
        t = self.ends(title)
        return [(next(x["title"] for x in json.loads(self.ok("plan", "--json", "--all"))["tasks"] if x["id"] == d), t.get("gap:" + d)) for d in t.get("after", [])]

    def test_ways_to_write_it(self):
        self.house()
        self.assertEqual(self.gap(), [("Plaster", "+2c")])
        for said, want in (("Plaster +2d", "+2d"), ("plaster+3d", "+3d"), ("Plaster + 2 days", "+2d"), ("Plaster +1w", "+5d"), ("Plaster +2 working days", "+2d"), ("Plaster +1 calendar day", "+1c"), ("Plaster +2 calendar weeks", "+14c"), ("Plaster -3d", "-3d"), ("Plaster start +5d", "start+5d"),
                           ("Plaster start", "start"), ("House / Plaster start -1 calendar day", "start-1c"), ("Plaster +0d", None), ("Plaster", None)):
            self.batch({"do": "set", "ref": "Paint", "set": {"after": said}})
            self.assertEqual(self.gap(), [("Plaster", want)], said)
        for said in ("Plaster +1.5d", "Plaster +4h", "Plaster +2000d"):
            self.assertIn("isn't a gap I know", self.no("set", "Paint", "after=" + said))
        self.assertIn("called 'Soft start'", self.no("set", "Paint", "after=Soft start"))

    def test_names_that_end_like_a_gap(self):
        self.house()
        self.batch({"do": "task", "set": {"title": "Curing +2d"}}, {"do": "task", "set": {"title": "Soft start"}}, {"do": "task", "set": {"title": "Plaster +2d"}})
        self.ok("set", "Build", "after=Curing +2d; Soft start")
        self.assertEqual(self.gap("Build"), [("Curing +2d", None), ("Soft start", None)])
        self.ok("set", "Build", "after=Curing +2d +1d; Soft start start +1d")
        self.assertEqual(self.gap("Build"), [("Curing +2d", "+1d"), ("Soft start", "start+1d")])
        self.assertIn("could be a task of that name", self.no("set", "Build", "after=Plaster +2d"))
        ids = {t["title"]: t["id"] for t in json.loads(self.ok("plan", "--json"))["tasks"]}
        self.ok("set", "Build", "after=%s +2d; %s" % (ids["Plaster"], ids["Plaster +2d"]))
        self.assertEqual(self.gap("Build"), [("Plaster", "+2d"), ("Plaster +2d", None)])

    def test_adding_taking_off_undo(self):
        self.house()
        self.ok("set", "Build", "after=Plaster +4d; Paint start")
        self.ok("set", "Build", "after+=Paint")  # already there: its gap stays
        self.assertEqual(self.gap("Build"), [("Plaster", "+4d"), ("Paint", "start")])
        self.ok("set", "Build", "after+=Paint +1d")
        self.assertEqual(self.gap("Build"), [("Plaster", "+4d"), ("Paint", "+1d")])
        self.ok("set", "Build", "after-=Plaster")
        self.assertNotIn("+4d", self.ends("Build").values())
        self.ok("set", "Build", "after+=Plaster")
        self.assertEqual(self.gap("Build"), [("Paint", "+1d"), ("Plaster", None)])
        self.ok("set", "Build", "after=Plaster +4d; Paint +1d")
        self.ok("set", "Build", "after-=Plaster")
        self.ok("undo")
        self.assertEqual(self.gap("Build"), [("Plaster", "+4d"), ("Paint", "+1d")])
        self.assertIn("gap after Plaster", self.ok("recent"))
        self.assertIn("forever", self.no("set", "Plaster", "after=Build start +2d"))

    def test_why_ripple_today(self):
        self.house()
        out = self.ok("why", "House")
        self.assertIn("can start 2 calendar days after Plaster ends", out)
        self.assertIn("House now finishes", self.ok("set", "Paint", "after=Plaster +6 calendar days"))
        self.ok("task", "Test", "project=House", "days=9", "after=Build start +4d")
        out = self.ok("why", "House")
        self.assertIn("can start 4 working days after Build starts", out)
        self.assertIn("Of 'Build' only the first day counts", out)
        self.ok("done", "Plaster")
        self.assertNotIn("DO NOW", self.ok("today"))  # it still has to dry
        self.assertIn("DO NOW (1)\n  [ ] Paint", self.ok("today", day="2027-01-11"))
        self.ok("set", "Build", "status=doing", day="2027-01-11")
        self.assertNotIn("[ ] Test", self.ok("today", day="2027-01-12").split("NEXT")[0])
        self.assertIn("[ ] Test", self.ok("today", day="2027-01-15").split("NEXT")[0])  # Build is still open, and that is fine

    def test_copy_export_outside(self):
        self.house()
        self.ok("copy", "House", "House 2")
        ts = [t for t in json.loads(self.ok("plan", "--json"))["tasks"] if t["title"] == "Paint"]
        self.assertEqual([t["gap:" + t["after"][0]] for t in ts], ["+2c", "+2c"])
        self.ok("delete", "House 2")
        for n in ("x.csv", "x.xlsx"):  # out, and in again somewhere else
            p, d = os.path.join(self.tmp.name, n), os.path.join(self.tmp.name, n + "d")
            self.ok("export", "--out", p)
            self.ok("init", d=d)
            self.ok("import", p, d=d)
            t = next(t for t in json.loads(self.ok("plan", "--json", d=d))["tasks"] if t["title"] == "Paint")
            self.assertEqual(t["gap:" + t["after"][0]], "+2c")
        p = os.path.join(self.tmp.name, "v.html")
        self.ok("view", "House", "--outside", "--out", p)
        with open(p, encoding="utf-8") as f:
            sent = f.read().split("window.TARRY_VIEW=")[1].split("</script>")[0]
        self.assertNotIn("+2c", sent)  # like a size, that stays inside

    def test_import(self):
        p = os.path.join(self.tmp.name, "a.csv")
        links = ["", "1FS+2 days", "1SS", "1FS-1d", "1FS+3 edays", "1SS +1w", "1FS+e2d", "1SS+50%", "1FS+4h", "1FF", "1SF+1d", "1FS+foo", "1,2FS+1d", "1"]
        with open(p, "w", encoding="utf-8") as f:
            f.write("Task Name,Duration,Predecessors\n" + "".join('T%d,4d,"%s"\n' % x for x in enumerate(links, 1)))
        out = self.ok("import", p)
        ts = {t["title"]: t for t in json.loads(self.ok("plan", "--json"))["tasks"]}
        got = [[t.get("gap:" + d, "") for d in t.get("after", [])] for t in (ts["T%d" % n] for n in range(1, len(links) + 1))]
        self.assertEqual(got, [[], ["+2d"], ["start"], ["-1d"], ["+3c"], ["start+5d"], ["+2c"], ["start+2d"], ["+1d"], [], [], [""], ["", "+1d"], [""]])
        for said in ("+50% is counted in whole days, as +2, and won't follow", "+4h is counted in whole days, as +1", "'T10' has to finish when 'T1' finishes (1FF)", "'T11' has to finish when 'T1' starts (1SF+1d)", "+foo isn't one I can read"):
            self.assertIn(said, out)


@unittest.skipUnless(shutil.which("node"), "Node not installed")
class Page(unittest.TestCase):
    def test_the_page_reads_and_says_gaps_the_same(self):
        gaps = ["+1d", "+2d", "-1c", "+14c", "start", "start-1d", "start+5c", "+1c"]
        said = ["+2d", "+ 2 days", "+1w", "+2 calendar weeks", "-3d", "start", "start +5d", "+1 working day", "+0d", "+1000d", "2d", "+1.5d", "zap"]
        js = """const H=require(%s),[g,s]=JSON.parse(require('fs').readFileSync(0));const S=H.replay([]);
        console.log(JSON.stringify([g.map(x=>[H.gapShort(x),H.gapSays(x,'A'),H.gapRead(H.gapShort(x),5)]),s.map(x=>{try{return H.gapRead(x,5)}catch(e){if(!(e instanceof H.Stop))throw e;return null}})]))""" % json.dumps(os.path.join(ROOT, "app", "core.js"))
        r = subprocess.run(["node", "-e", js], input=json.dumps([gaps, said]), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        a, b = json.loads(r.stdout)
        self.assertEqual(a, [[T.gap_short(g), T.gap_says(g, "A"), g] for g in gaps])
        self.assertEqual(b, ["+2d", "+2d", "+5d", "+14c", "-3d", "start", "start+5d", "+1d", "", None, None, None, None])


if __name__ == "__main__":
    unittest.main()
