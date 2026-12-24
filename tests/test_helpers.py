"""Several people on one task: one owner, whose days the dates follow, and helpers, whose work is counted. And what `load` leaves out: work with no date, and people who have left."""
import csv, io, json, os, random, re, shutil, subprocess, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_tarry import Base, ROOT, T
from test_engine import Memory
CORE = os.path.join(ROOT, "app", "core.js")


class Crew(Base):
    def setUp(self):
        super().setUp()
        for n in ("Lena Fox", "Sam Roe"):
            self.ok("person", n)

    def task(self, name):
        return self.ends(name)

    def crew(self, name):
        t = self.task(name)
        return t["owner"], [(x["name"].split()[0], x["share"]) for x in t.get("with", [])]

    def work(self, day="2027-01-04"):
        return {n.split()[0]: [(w["work"], w["room"]) for w in ws[:2]] for n, ws in json.loads(self.ok("load", "--json", day=day)).items() if n != "no_date"}

    def test_ways_to_write_it(self):
        self.ok("task", "A", "owner=Tom;Lena", "days=5", "due=2027-01-08")
        self.assertEqual(self.crew("A"), ("Tom Adeyemi", [("Lena", 100)]))
        self.ok("task", "B", "owner=Tom, Lena 50%", "days=1")
        self.assertEqual(self.crew("B"), ("Tom Adeyemi", [("Lena", 50)]))
        self.ok("set", "B", "with+=Sam 12.5%")
        self.assertEqual(self.crew("B")[1], [("Lena", 50), ("Sam", 12.5)])
        self.ok("set", "B", "with+=Lena; Sam 20%")  # a share nobody mentions stays
        self.assertEqual(self.crew("B")[1], [("Lena", 50), ("Sam", 20)])
        self.ok("set", "B", "with-=Sam")
        self.ok("set", "B", "owner=Lena")  # she can't help herself
        self.assertEqual(self.crew("B"), ("Lena Fox", []))
        self.ok("set", "B", "with=Lena;Tom")
        self.assertEqual(self.crew("B"), ("Lena Fox", [("Tom", 100)]))
        self.ok("set", "B", "owner=Sam")  # says who owns it, and nothing about who helps
        self.assertEqual(self.crew("B"), ("Sam Roe", [("Tom", 100)]))
        self.ok("set", "B", "owner=Tom; Lena", "with=Sam 10%")
        self.assertEqual(self.crew("B"), ("Tom Adeyemi", [("Lena", 100), ("Sam", 10)]))
        self.ok("set", "B", "with=")
        self.assertEqual(self.crew("B"), ("Tom Adeyemi", []))
        self.batch({"do": "person", "as": "n", "set": {"name": "Noor"}}, {"do": "task", "set": {"title": "C", "owner": "$n", "with": ["Lena 50%", "Tom"]}})
        self.assertEqual(self.crew("C"), ("Noor", [("Lena", 50), ("Tom", 100)]))
        self.assertEqual([p["f"]["name"] for p in T.live(T.Plan(self.d).S, "person")], ["Priya Nair", "Tom Adeyemi", "Lena Fox", "Sam Roe", "Noor"])

    def test_what_it_asks(self):
        self.ok("task", "A", "owner=Tom")
        self.assertIn('"Bo; Kim"', self.no("set", "A", "owner=Bo, Kim"))
        self.ok("person", "Acme, Inc.")
        self.ok("set", "A", "owner=Acme, Inc.")
        self.assertEqual(self.crew("A"), ("Acme, Inc.", []))
        self.assertIn("no share", self.no("set", "A", "owner=Tom 50%"))
        for bad in ("Lena 0%", "Lena 120%"):
            self.assertIn("1% to 100%", self.no("set", "A", "with=" + bad))
        self.assertIn("Nobody called", self.no("set", "A", "with-=Nobody Here"))
        self.assertIn("one owner", self.no("project", "P", "owner=Tom;Lena"))

    def test_dates_stay_and_work_is_counted(self):
        self.ok("task", "A", "owner=Tom", "days=5", "due=2027-01-08")
        was = self.task("A")
        self.ok("set", "A", "with=Lena; Sam 50%")
        now = self.task("A")
        self.assertEqual([was[k] for k in ("starts", "finishes", "late")], [now[k] for k in ("starts", "finishes", "late")])
        w = self.work()
        self.assertEqual([w[n][0] for n in ("Tom", "Lena", "Sam")], [(5, 5), (5, 5), (2.5, 5)])
        out = self.ok("set", "Lena", "off=2027-01-07 to 2027-01-08")
        self.assertIn("'A' keeps its date, but Lena Fox is there for 3 of its 5 days", out)
        self.assertEqual(self.work()["Lena"][0], (3, 3))  # less help, not help squeezed into three days
        self.assertEqual(self.task("A")["finishes"], "2027-01-08")
        self.assertIn("Lena Fox is there for 3 of its 5 days", self.ok("get", "A"))
        self.assertIn("Lena Fox is there for 3 of its 5 days", self.ok("why", "A"))
        self.assertIn("a helper who is away", self.ok("check"))
        self.assertNotIn("keeps its date", self.ok("set", "A", "notes=x"))  # said once, not at every change
        self.ok("set", "Tom", "off=2027-01-05")  # it runs on the owner's days
        self.assertEqual([self.task("A")["finishes"], self.work()["Lena"][0][0], self.work()["Lena"][1][0]], ["2027-01-11", 2, 1])

    def test_time_that_passes_is_nobodys_work(self):
        self.batch(*[{"do": "task", "set": dict({"title": n, "owner": "Tom", "with": "Lena", "due": "2027-01-08"}, **f)} for n, f in (("Print", {"lead": 3}), ("Launch", {"days": 0}))])
        self.assertEqual(self.work()["Lena"][0][0], 0)
        self.assertNotIn("keeps its date", self.ok("set", "Lena", "off=2027-01-04 to 2027-01-08"))

    def test_everywhere_it_shows(self):
        self.site()
        self.ok("set", "Build", "with=Lena; Sam 50%")
        said = "Tom Adeyemi with Lena Fox and Sam Roe 50%"
        for c in (["today", "Lena"], ["plan"], ["get", "Build"], ["get", "Lena"], ["find", "lena fox"], ["report"], ["why", "Site"]):
            self.assertIn(said, self.ok(*c), c)
        self.assertNotIn("Copy  Priya", self.ok("today", "Lena"))
        self.assertIn("with: Lena Fox; Sam Roe 50%", self.ok("recent"))
        self.assertNotIn("\n  with: ", self.ok("get", "Build"))
        self.assertIn("share", self.ok("report", "--json"))
        rows = list(csv.DictReader(io.StringIO(self.ok("export"))))
        self.assertEqual([(r["Assignee"], r["Helpers"]) for r in rows], [("Priya Nair", ""), ("Tom Adeyemi", "Lena Fox; Sam Roe 50%"), ("", "")])
        self.ok("view", "Site", "--outside")
        with open(os.path.join(self.d, "out", "plan.html"), encoding="utf-8") as f:
            self.assertFalse("Lena Fox" in f.read())
        self.ok("view", "Site")
        with open(os.path.join(self.d, "out", "plan.html"), encoding="utf-8") as f:
            self.assertTrue("Lena Fox" in f.read())

    def test_leaving(self):
        self.site()
        self.ok("set", "Build", "with=Lena")
        out = self.ok("set", "Lena", "gone=2027-01-12")
        self.assertIn("They help with these past it, which keep their owner and their date: Build", out)
        self.assertIn("LEAVING: Lena Fox's last day is Tue Jan 12. Still helping after it with: Build", self.ok("today"))
        self.assertEqual(self.work()["Lena"], [(0, 5), (2, 2)])
        self.assertIn("no longer help with 1 open task: Build", self.ok("delete", "Lena"))
        self.assertEqual(self.crew("Build"), ("Tom Adeyemi", []))
        self.ok("restore", "Lena Fox")
        self.assertEqual(self.crew("Build"), ("Tom Adeyemi", [("Lena", 100)]))

    def test_undo_copy_repeat(self):
        self.site()
        self.ok("set", "Build", "with=Lena 50%")
        self.ok("set", "Build", "owner=Lena")
        self.ok("undo")
        self.assertEqual(self.crew("Build"), ("Tom Adeyemi", [("Lena", 50)]))
        self.ok("copy", "Site", "Shop")
        self.ok("copy", "Site", "Bare", "--no-owners")
        got = {t["project"]: t.get("with") for t in json.loads(self.ok("plan", "--json"))["tasks"] if t["title"] == "Build"}
        self.assertEqual(sorted(map(str, got.values())), sorted(["None"] + ["[{'name': 'Lena Fox', 'share': 50}]"] * 2))
        self.ok("task", "Backups", "owner=Tom", "with=Sam", "every=weekly", "due=2027-01-08")
        self.ok("done", "Backups")
        self.assertEqual([[x["name"] for x in t["with"]] for t in json.loads(self.ok("plan", "--all", "--json"))["tasks"] if t["title"] == "Backups"], [["Sam Roe"]] * 2)

    def test_in_and_out_again(self):
        p = os.path.join(self.tmp.name, "x.csv")
        with open(p, "w", encoding="utf-8") as f:
            f.write('Task,Owner,Days\nA,"Tom, Lena",2\nB,"Tom[50%],Sam[25%]",3\nC,"Tom, TBD",1\n')
        self.ok("import", p)
        self.assertEqual([self.crew(x) for x in "ABC"], [("Tom Adeyemi", [("Lena", 100)]), ("Tom Adeyemi", [("Sam", 25)]), ("Tom Adeyemi", [])])
        self.assertEqual(self.task("C")["x:Also on it"], "TBD")
        self.assertIn("nothing new", self.ok("import", p))
        out, d = os.path.join(self.tmp.name, "out.csv"), os.path.join(self.tmp.name, "two")
        self.ok("export", "--out", out)
        self.ok("init", d=d)
        self.ok("import", out, d=d)
        S = T.Plan(d).S
        self.assertEqual({T.label(t): [(T.label(S[i]), n) for i, n in T.helpers(S, t)] for t in T.live(S, "task")}, {"A": [("Lena Fox", 100)], "B": [("Sam Roe", 25)], "C": []})

    def test_level_counts_helpers(self):
        """Ana has room on her own list and none once her help is counted, so nothing may be put on her or pushed into her time away."""
        self.batch({"do": "project", "as": "p", "set": {"name": "Shop", "due": "2027-01-22"}}, {"do": "task", "set": {"title": "Checkout", "project": "$p", "owner": "Tom", "with": "Lena", "days": 5, "due": "2027-01-08"}},
                   {"do": "task", "set": {"title": "Search", "project": "$p", "owner": "Lena", "days": 4}}, {"do": "task", "set": {"title": "Ads", "owner": "Priya", "with": "Sam", "days": 5, "due": "2027-01-08"}})
        self.assertIn("Lena Fox, week of Jan 4: 9.0 days of work, 5 days there", self.ok("load"))
        out = self.ok("level", "Lena")
        self.assertIn("Start 'Search' on Mon Jan 11", out)
        self.ok("level", "Lena", "--apply")
        self.assertEqual(self.work()["Lena"], [(5, 5), (4, 5)])

    def test_level_never_moves_work_away_from_its_helpers(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Shop", "due": "2027-02-26"}}, {"do": "task", "set": {"title": "Own", "project": "$p", "owner": "Lena", "days": 5, "due": "2027-01-08"}},
                   {"do": "task", "set": {"title": "Shared", "project": "$p", "owner": "Tom", "with": "Lena", "days": 5}}, {"do": "set", "ref": "Lena", "set": {"off": "2027-01-11 to 2027-01-15"}})
        got = json.loads(self.ok("level", "Lena", "--json"))["people"][0]["plans"][0]
        self.assertEqual([(x["title"], x["start"]) for x in got["starts"]], [("Shared", "2027-01-18")])

    def test_level_hands_over_only_the_help(self):
        self.batch({"do": "task", "set": {"title": "Own", "owner": "Lena", "days": 5, "due": "2027-01-08"}}, {"do": "task", "set": {"title": "Shared", "owner": "Tom", "with": "Lena", "days": 5, "due": "2027-01-08"}})
        out = self.ok("level", "Lena")
        self.assertIn("OR give Lena Fox's part of 'Shared' to", out)
        self.assertNotIn("'Shared' to Tom", out)


class Load(Base):
    def test_work_with_no_date_has_a_line_of_its_own(self):
        for n in "ABC":
            self.ok("task", "Idea " + n, "owner=Tom", "days=5")
        self.ok("task", "Fix", "owner=Tom", "days=1", "due=2027-01-04")
        out = self.ok("load")
        self.assertIn("NO DATE, so in no week above: Tom Adeyemi has 15 days of work in 3 tasks that nothing waits for: Idea A; Idea B; Idea C", out)
        self.assertRegex(out, r"Tom Adeyemi +Jan 4  1.0/5")
        self.assertEqual(json.loads(self.ok("load", "--json"))["no_date"]["Tom Adeyemi"]["work"], 15)
        self.assertIn("not counted here: Tom Adeyemi has 15 days", self.ok("level"))
        self.assertIn("  [ ] Fix", self.ok("today").split("DO NOW")[1].split("\n")[1])  # what is promised comes before what isn't

    def test_what_counts_as_a_date(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "P", "due": "2027-03-01"}}, {"do": "project", "as": "q", "set": {"name": "Q"}}, {"do": "task", "as": "h", "set": {"title": "heading", "due": "2027-03-01"}}, {"do": "task", "as": "g", "set": {"title": "group"}},
                   {"do": "task", "as": "a", "set": {"title": "first", "days": 1}}, {"do": "task", "set": {"title": "then", "days": 1, "after": ["$a"]}},
                   *[{"do": "task", "set": dict(f, title=n, days=1)} for n, f in {"promised project": {"project": "$p"}, "project": {"project": "$q"}, "due": {"due": "2027-02-01"}, "start": {"start": "2027-02-01"}, "until": {"until": "2027-02-01"}, "waiting": {"status": "waiting"},
                                                                                "doing": {"status": "doing"}, "part": {"parent": "$h"}, "part of nothing": {"parent": "$g"}}.items()])
        S = T.Plan(self.d, today="2027-01-04").S
        self.assertEqual({T.label(S[i]) for i in T.undated(S)}, {"group", "project", "waiting", "part of nothing"})

    def test_someone_who_left(self):
        self.ok("task", "Fix", "owner=Tom", "days=2", "due=2027-01-05")
        self.ok("set", "Priya", "gone=2027-01-06")
        w = json.loads(self.ok("load", "--json"))["Priya Nair"]
        self.assertEqual([x["room"] for x in w], [3, 0, 0, 0, 0, 0])
        self.assertNotIn("Priya", self.ok("load", day="2027-01-07"))
        self.ok("task", "Left behind", "owner=Priya", "days=2", "due=2027-01-15")
        self.assertIn("Priya Nair, week of Jan 11: 2.0 days of work, 0 days there", self.ok("load", day="2027-01-07"))

    def test_do_now_has_nothing_that_starts_later(self):
        self.ok("task", "Later", "owner=Tom", "days=2", "start=2027-02-04")
        self.ok("set", "Later", "due=2027-01-08")
        self.ok("task", "Now", "owner=Tom", "days=9", "due=2027-01-08")
        out = self.ok("today")
        self.assertIn("DO NOW (1)\n  [ ] Now", out)
        self.assertIn("LATE, but not ready to start (1)\n  [ ] Later", out)


JS = """const H=require(%s),fs=require('fs'),out=[];for(const x of JSON.parse(fs.readFileSync(0))){let ev=x.events,txs=[],seq=[];
for(const s of x.steps){let r='ok';try{const c=s.do==='undo'?(txs.length?H.undo(ev,txs[s.n%%txs.length],'me'):{events:[]}):H.change(ev,[s],'me',x.today);if(c.events.length){ev=[...ev,...c.events];txs.push(c.tx)}}catch(e){if(!(e instanceof H.Stop))throw e;r='stop'}
seq.push([r,Object.fromEntries([...H.replay(ev).values()].map(v=>[v.id,v.f]))])}out.push(seq)}console.log(JSON.stringify(out))"""


@unittest.skipUnless(shutil.which("node"), "Node not installed")
class Page(unittest.TestCase):
    maxDiff = 2000

    def test_the_page_and_the_script_write_the_same(self):
        R, cases, want, today = random.Random(5), [], [], T.num("2027-01-04")
        for _ in range(300):
            base = [{"t": "2026-01-01T00:00:00.%06dZ" % n, "w": "a", "tx": "b%d" % n, "n": 0, "k": k, "id": i, "f": f} for n, (k, i, f) in enumerate(
                [("person", "p_%d" % n, {"name": x}) for n, x in enumerate(["Tom Ade", "Lena Fox", "Sam Roe", "Fox, Inc."])] + [("task", "t_1", {"title": "A", "owner": "p_0", "every": "1w", "due": "2027-01-04"})])]
            who = lambda: R.choice(["Tom", "lena fox", "p_2", "Sam", "Fox, Inc.", "Nobody Here", "p_1"]) + R.choice(["", "", " 50%", " 12.5%", " 0%", " 101%"])
            steps, events, seq, txs = [], list(base), [], []
            for _ in range(R.randrange(2, 9)):
                s = R.choice([{"do": "undo", "n": R.randrange(9)}, {"do": "done", "ref": "t_1"}, {"do": "delete", "ref": "p_1"}] + [{"do": "set", "ref": "t_1", "set": f} for f in (
                    {"owner": R.choice(["p_0", "p_1", None])}, {"with": [who() for _ in range(R.randrange(4))]}, {"with": "; ".join(who() for _ in range(R.randrange(1, 4)))}, {"with": "Lena, Sam 50%"}, {"with": None}, {"owner": "p_2", "with": [who()]})] * 2)
                steps.append(s)
                P, r = Memory(events, today), "ok"
                P.person = lambda v, make=False, was=P.person: was(v)  # the page never makes a person out of a name
                try:
                    if s["do"] == "undo":
                        if txs:
                            T.undo(P, txs[s["n"] % len(txs)])
                    else:
                        P.do(dict(s))
                except T.Stop:
                    r = "stop"
                if r == "ok" and P.new:
                    events, _ = P.events + P.new, txs.append(P.tx)
                seq.append([r, {i: x["f"] for i, x in T.replay(sorted(events, key=lambda e: (e["t"], e["tx"], e["n"]))).items()}])
            cases.append({"events": base, "steps": steps, "today": today})
            want.append(seq)
        r = subprocess.run(["node", "-e", JS % json.dumps(CORE)], input=json.dumps(cases), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        for x, a, b in zip(cases, json.loads(r.stdout), want):
            for s, p, q in zip(x["steps"], a, b):
                self.assertEqual(p, json.loads(json.dumps(q)), s)


if __name__ == "__main__":
    unittest.main()
