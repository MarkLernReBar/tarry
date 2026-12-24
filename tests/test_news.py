"""Dates that shouldn't move by themselves, and changes told so that a broken promise can't be missed."""
import json, os, random, re, shutil, subprocess, sys, unittest
from datetime import date, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_engine import CORE, Memory, T
from test_tarry import Base


class Outside(Base):
    """A printer, a permit: time that passes by the calendar."""

    def f(self, title="Permit", day="2027-01-11"):
        return self.ends(title, day)["finishes"]

    def two(self, link="Form", **more):
        self.batch({"do": "task", "as": "f", "set": {"title": "Form", "days": 1}}, {"do": "task", "set": dict({"title": "Permit", "lead": 30, "after": link}, **more)})

    def test_it_counts_from_the_day_its_link_was_done(self):
        self.two()  # Monday the 4th; the 5th and 29 days more is the 3rd of February
        self.assertEqual(self.f(day="2027-01-04"), "2027-02-03")
        self.ok("done", "Form")
        for day, want in (("2027-01-04", "2027-02-03"), ("2027-01-05", "2027-02-03"), ("2027-01-20", "2027-02-03"), ("2027-02-03", "2027-02-03"), ("2027-02-09", "2027-02-09")):
            self.assertEqual(self.f(day=day), want, day)
        self.assertIn("30 calendar days, counted from Tue Jan 5, when 'Form' was over", self.ok("get", "Permit", day="2027-01-20"))
        self.assertIn("that time is up", self.ok("why", "Permit", day="2027-02-09"))

    def test_backdated_and_several(self):
        self.two()
        self.ok("done", "Form", "--at", "2027-01-11", day="2027-01-20")  # the 12th, and 29 days
        self.assertEqual(self.f(day="2027-01-20"), "2027-02-10")
        self.ok("task", "Fee", "days=2", day="2027-01-20")
        self.ok("set", "Permit", "after+=Fee", day="2027-01-20")
        self.assertEqual(self.f(day="2027-01-20"), "2027-02-20")  # the fee ends the 21st, so from the 22nd
        self.ok("done", "Fee", "--at", "2027-01-14", day="2027-01-20")
        self.assertEqual(self.f(day="2027-01-21"), "2027-02-13")  # the later of the two, the 15th

    def test_a_weekend_a_gap_and_a_parent(self):
        self.two("Form +2 calendar days")
        self.ok("done", "Form", "--at", "2027-01-05", day="2027-01-06")  # the 7th is shut, the 8th it can begin
        self.assertEqual(self.f(day="2027-01-11"), "2027-02-06")
        self.ok("set", "Permit", "after=Form")
        self.ok("set", "Form", "done_at=2027-01-08", day="2027-01-11")  # a Friday: from the Monday
        self.assertEqual(self.f(day="2027-01-20"), "2027-02-09")
        self.ok("task", "Papers", "after=Form")
        self.ok("set", "Permit", "after=", "parent=Papers")
        self.assertEqual(self.f(day="2027-01-20"), "2027-02-09")

    def test_start_and_nothing_at_all(self):
        self.ok("task", "Permit", "lead=30", "start=2027-01-06")
        self.assertEqual(self.f(day="2027-01-20"), "2027-02-04")
        self.assertNotIn("nothing to count from", self.ok("check", day="2027-01-20"))
        self.ok("set", "Permit", "start=")
        self.assertEqual([self.f(day="2027-01-20"), self.f(day="2027-01-21")], ["2027-02-18", "2027-02-19"])
        self.assertIn("nothing to count from", self.ok("check", day="2027-01-20"))

    def test_an_overlap_with_open_work_hasnt_begun(self):
        self.two("Form -1d")
        self.assertEqual(self.f(day="2027-01-06"), "2027-02-04")  # not from a day before today, as Form isn't done

    def test_marking_it_begun(self):
        self.two()
        self.ok("done", "Form")
        out = self.ok("set", "Permit", "status=doing", day="2027-01-18")
        self.assertIn("is counted from Tue Jan 5", out)
        self.assertEqual(self.f(day="2027-01-18"), "2027-02-03")
        self.ok("set", "Permit", "begun=2027-01-07", day="2027-01-18")
        self.assertEqual(self.f(day="2027-01-18"), "2027-02-05")
        self.assertIn("begun=2027-01-18", self.no("set", "Permit", "started=2027-01-07", day="2027-01-18"))
        self.assertIn("hasn't come yet", self.no("set", "Permit", "begun=2027-01-19", day="2027-01-18"))
        self.ok("task", "Print", "lead=7")
        self.assertIn("[~]", self.ok("set", "Print", "begun=2027-01-15", day="2027-01-18"))
        self.assertEqual(self.f("Print", "2027-01-18"), "2027-01-21")

    def test_the_day_they_named_is_the_end(self):
        self.ok("task", "Print", "lead=2w")
        self.ok("set", "Print", "waiting_on=the printer", "until=2027-01-15", day="2027-01-11")
        self.assertEqual(self.f("Print"), "2027-01-15")
        self.assertEqual(self.f("Print", "2027-01-19"), "2027-01-19")  # not there yet, so any day
        self.ok("task", "Files", "days=10")
        self.ok("set", "Print", "after=Files")  # done on the 22nd: the 15th can't be
        self.assertEqual(self.f("Print"), "2027-02-07")

    def test_waiting_keeps_the_count(self):
        self.ok("task", "Print", "lead=14", "begun=2027-01-04")
        self.ok("set", "Print", "waiting_on=the printer", day="2027-01-11")
        self.assertEqual(self.f("Print", "2027-01-12"), "2027-01-17")

    def test_no_day_passing_moves_it(self):
        """Every way of being tied to work that is over: the last day stays put until it has come, and is never in the past."""
        R, n = random.Random(3), 0
        for _ in range(600):
            day = date(2027, 3, 1)
            iso = lambda a, b: (day - timedelta(R.randrange(a, b))).isoformat()
            es = []

            def put(i, f, k="task"):
                es.append({"t": "2026-01-01T00:00:00.%06dZ" % len(es), "w": "a", "tx": "x", "n": len(es), "k": k, "id": i, "f": f})
            put("plan", {"week": R.choice([[0, 1, 2, 3, 4], [2], list(range(7))]), "holidays": [iso(-20, 20)]}, "plan")
            past = ["d%d" % i for i in range(3)]
            for i in past:
                put(i, {"title": i, "status": "done", "done_at": iso(1, 30), "begun": iso(30, 40)})
            tie = lambda: {"after": [d for d in past if R.random() < .7] or past[:1], **{"gap:" + d: R.choice(["+2d", "+5c", "-3d", "start+4d", "start"]) for d in past if R.random() < .4}}
            put("top", {"title": "top", **(tie() if R.random() < .5 else {})})
            put("x", {"title": "x", "lead": R.choice([3, 14, 30.5]), "parent": "top", "status": R.choice(["todo", "waiting"]), **tie(), **({"start": iso(-5, 20)} if R.random() < .3 else {})})
            S = T.replay(es)
            t0 = T.num(day.isoformat())
            for g in ("f", "soon"):
                ends = [T.forecast(S, t0 + k)["x"][g] for k in range(1, 60)]
                self.assertEqual(ends, [max(ends[0], t0 + k) if ends[0] > t0 + 1 else t0 + k for k in range(1, 60)])
                n += ends[0] > t0 + 5
        self.assertGreater(n, 200)

    @unittest.skipUnless(shutil.which("node"), "Node not installed")
    def test_the_page_changes_it_alike(self):
        R, cases, want = random.Random(5), [], []
        for _ in range(400):
            es, day, seq, steps = [], T.num("2027-02-01"), [], []
            for n, (i, f) in enumerate([("t_a", {"title": "a", "days": 2}), ("t_b", {"title": "b", "lead": R.choice([7, 20]), "after": ["t_a"], **({"due": "2027-03-20"} if R.random() < .3 else {})})]):
                es.append({"t": "2026-01-01T00:00:00.%06dZ" % n, "w": "a", "tx": "b%d" % n, "n": 0, "k": "task", "id": i, "f": f})
            events = list(es)
            for _ in range(8):
                day += R.choice([0, 1, 3, 9])
                d = T.iso(day - R.randrange(-2, 12))
                op = {"do": "set", "ref": R.choice(["t_a", "t_b", "t_b"]), "set": R.choice([{"status": "done"}, {"status": "doing"}, {"status": "doing"}, {"status": "todo"}, {"status": "waiting"}, {"begun": d}, {"waiting_on": "x", "until": d}, {"start": d}, {"lead": 9}])}
                P, done = Memory(events, day), "ok"
                try:
                    P.do(json.loads(json.dumps(op)))
                    events = events + P.new
                except T.Stop:
                    done = "stop"
                steps.append([day, op])
                S = T.replay(events)
                seq.append([done, {i: x["f"] for i, x in S.items()}, {i: r["f"] for i, r in T.forecast(S, day).items()}])
            cases.append({"events": es, "steps": steps})
            want.append(seq)
        js = """const H=require(%s),fs=require('fs'),out=[];for(const x of JSON.parse(fs.readFileSync(0))){let ev=x.events;const seq=[];for(const [day,s] of x.steps){let r='ok';try{ev=[...ev,...H.change(ev,[s],'me',day).events]}catch(e){if(!(e instanceof H.Stop))throw e;r='stop'}
const S=H.replay(ev);seq.push([r,Object.fromEntries([...S].map(([i,v])=>[i,v.f])),Object.fromEntries([...H.forecast(S,day)].map(([i,v])=>[i,v.f]))])}out.push(seq)}console.log(JSON.stringify(out))""" % json.dumps(CORE)
        r = subprocess.run(["node", "-e", js], input=json.dumps(cases), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        for a, b in zip(json.loads(r.stdout), want):
            self.assertEqual(a, b)


class Event(Base):
    def party(self, **dinner):
        self.batch({"do": "project", "as": "g", "set": {"name": "Gala", "due": "2027-01-16", "owner": "Priya"}}, {"do": "task", "set": dict({"title": "Dinner", "project": "$g", "days": 0, "due": "2027-01-16"}, **dinner)},
                   {"do": "task", "set": {"title": "Thanks", "project": "$g", "days": 2, "after": ["Dinner"], "owner": "Tom"}})

    def test_what_comes_after_the_day_isnt_late(self):
        self.party()
        out = self.ok("plan")
        self.assertIn("finishes Tue Jan 19, after Dinner, in time for the promised Sat Jan 16", out)
        self.assertNotIn("LATE", out)
        self.ok("done", "Dinner", day="2027-01-16")
        self.assertNotIn("LATE", self.ok("plan", day="2027-01-18"))
        self.assertIn("after Dinner, in time for", self.ok("set", "Thanks", "days=4", day="2027-01-18"))

    def test_but_anything_else_that_runs_past_it_is(self):
        self.party()
        self.assertIn("13 days after the promised Sat Jan 16", self.ok("task", "Test the lights", "project=Gala", "days=20"))
        self.assertIn("4 days after the promised", self.ok("set", "Test the lights", "days=1", "due=2027-01-20"))
        self.ok("delete", "Test the lights")
        self.assertIn("Gala now finishes", self.ok("set", "Dinner", "start=2027-01-18"))  # the day itself slips
        self.assertIn("LATE", self.ok("plan"))

    def test_a_project_with_another_day_than_the_milestone_is_late(self):
        self.party(due="2027-01-15")
        self.assertIn("3 days LATE (promised Sat Jan 16)", self.ok("plan"))

    def test_the_page_for_outside_leads_with_the_promise(self):
        self.party()
        js = "const H=require(%s),fs=require('fs');const V=JSON.parse(fs.readFileSync(0));const S=H.replay(V.events),F=new Map(V.F),p=H.live(S,'project')[0],m=H.promise(S,F,p);console.log(m?H.label(m):'none')" % json.dumps(CORE)

        def top():
            out = self.ok("view", "Gala", "--outside").split("  (")[0]
            with open(out, encoding="utf-8") as f:
                v = re.search(r"window\.TARRY_VIEW=(.*?)</script>", f.read())[1]
            return subprocess.run(["node", "-e", js], input=v, capture_output=True, text=True, encoding="utf-8").stdout.strip()
        if shutil.which("node"):
            self.assertEqual(top(), "Dinner")
            self.ok("task", "Test the lights", "project=Gala", "days=20")
            self.assertEqual(top(), "none")  # then the page has to say that it is late


class Mine(Base):
    def test_whoever_runs_it_hears_of_the_rest(self):
        self.batch({"do": "project", "as": "g", "set": {"name": "Gala", "owner": "Priya"}}, {"do": "task", "set": {"title": "Photos", "days": 1, "owner": "Priya", "project": "$g"}}, {"do": "task", "set": {"title": "Print", "days": 5, "project": "$g"}},
                   {"do": "task", "set": {"title": "Post", "days": 5, "project": "$g", "due": "2027-01-05", "owner": "Tom"}}, {"do": "task", "set": {"title": "Party", "days": 0, "project": "$g", "due": "2027-01-11"}},
                   {"do": "task", "set": {"title": "Ball", "days": 0, "project": "$g", "due": "2027-03-11"}}, {"do": "task", "set": {"title": "Tidy", "days": 3, "project": "$g", "owner": "Tom"}})
        out = self.ok("today", "Priya")
        self.assertEqual(re.findall(r"\] (\w+) \(Gala\)", out.split("ALSO IN YOUR PROJECT (3)")[1]), ["Post", "Party", "Print"])
        self.assertNotIn("ALSO IN", self.ok("today", "Tom"))
        self.assertNotIn("ALSO IN", self.ok("today"))


class Told(Base):
    def launch(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Fern"}}, {"do": "task", "set": {"title": "Build", "days": 5, "owner": "Tom", "project": "$p"}},
                   *[{"do": "task", "set": {"title": "A%d" % n, "days": 1, "after": ["Build"], "project": "$p"}} for n in range(1, 9)],
                   {"do": "task", "set": {"title": "Launch", "days": 0, "due": "2027-01-12", "after": ["A8"], "project": "$p"}}, {"do": "task", "set": {"title": "Invoice", "due": "2027-02-01", "project": "$p"}})

    def test_a_broken_promise_comes_first(self):
        self.launch()
        out = self.ok("set", "Tom", "off+=2027-01-04 to 2027-01-08")
        self.assertNotIn("room", out)
        self.assertIn("Fern still finishes Mon Feb 1, but 'Launch' now misses its promise", out)
        self.assertRegex(out, r"because of this:\n +Launch: .* NOW LATE, promised Tue Jan 12\n")
        self.assertIn("and 1 more, none of them late", out)
        out = self.ok("set", "Build", "days=9")
        self.assertIn("'Launch' was late and slips further", out)
        self.assertRegex(out, r"because of this:\n +Launch: .* STILL LATE, promised Tue Jan 12\n")
        out = self.ok("set", "Build", "days=5", "owner=Priya")
        self.assertIn("but 'Launch' makes its promise again", out)
        self.assertRegex(out, r"because of this:\n +Launch: .* back on time, promised Tue Jan 12\n")

    def test_every_broken_promise_is_listed(self):
        self.ok("task", "Build", "days=2")
        self.batch(*[{"do": "task", "set": {"title": "P%d" % n, "days": 0, "due": "2027-01-06", "after": ["Build"]}} for n in range(30)])
        self.assertEqual(self.ok("set", "Build", "days=5").count("NOW LATE"), 30)

    def test_nothing_broke(self):
        self.launch()
        self.assertIn("Fern still finishes Mon Feb 1, with as much room as before", self.ok("set", "A1", "start=2027-01-13", "--dry-run"))

    def redate(self, day):
        """As if everything so far had been written on that day."""
        d = os.path.join(self.d, "log")
        for n in os.listdir(d):
            with open(os.path.join(d, n), encoding="utf-8") as f:
                es = [json.loads(x) for x in f]
            with open(os.path.join(d, n), "w", encoding="utf-8") as f:
                for k, e in enumerate(es):
                    f.write(json.dumps(dict(e, t="%sT00:00:00.%06dZ" % (day, k))) + "\n")

    def test_the_report_says_what_broke(self):
        self.launch()
        self.redate("2027-01-04")
        out = self.ok("report", "Fern", "--since", "2027-01-04", day="2027-01-08")  # nobody did anything for four days
        self.assertIn("still finishes the day it did on Mon Jan 4, but not every promise in it stands as it did", out)
        self.assertRegex(out, r"NOW LATE: Launch, Tue Jan 12 -> .*, promised Tue Jan 12")
        self.assertEqual(json.loads(self.ok("report", "Fern", "--since", "2027-01-04", "--json", day="2027-01-08"))[0]["broke"][0]["title"], "Launch")
        self.assertIn("nothing to compare with", self.ok("report", "Fern", "--since", "2026-12-01"))
        self.assertIn("LATER STILL: Launch", self.ok("report", "Fern", "--since", "2027-01-08", day="2027-01-15"))

    def test_lists_say_when_they_are_cut(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Big"}}, *[{"do": "task", "set": {"title": "T%d" % n, "project": "$p", "due": "2027-01-01"}} for n in range(23)])
        out = self.ok("report", "Big")
        self.assertIn("late (23)", out)
        self.assertIn("    and 3 more", out)

    def test_a_promise_already_broken_when_made(self):
        self.ok("project", "Site")
        self.ok("task", "Build", "project=Site", "days=10")
        self.assertIn("Site still finishes Fri Jan 15, 5 days after the promised Sun Jan 10", self.ok("set", "Site", "due=2027-01-10"))

    def test_done_before_what_it_waits_for(self):
        self.batch({"do": "task", "set": {"title": "Approve"}}, {"do": "task", "set": {"title": "Print", "after": ["Approve"]}}, {"do": "task", "set": {"title": "Post", "after": ["Print"]}})
        self.assertIn("'Print' waits for 'Approve', which is still open", self.ok("done", "Print", "--dry-run"))
        self.assertNotIn("still open", self.ok("done", "Print", "Approve", "--dry-run"))

    def test_room_adds_up(self):
        self.batch({"do": "project", "as": "g", "set": {"name": "Gala", "due": "2027-02-12"}}, {"do": "task", "set": {"title": "Prep", "days": 2, "project": "$g"}}, {"do": "task", "set": {"title": "Numbers", "days": 1, "due": "2027-02-01", "after": ["Prep"], "project": "$g"}},
                   {"do": "task", "set": {"title": "Seats", "days": 2, "after": ["Numbers"], "project": "$g"}})
        self.assertIn("finishes Wed Feb 3, promised Fri Feb 12, 7 working days to spare (25 if everything is done as early as it can be)", self.ok("plan"))
        self.batch({"do": "task", "set": {"title": "Food", "days": 1, "due": "2027-01-29", "project": "Gala"}}, {"do": "set", "ref": "Seats", "set": {"after": ["Numbers", "Food"]}})
        self.assertIn("this could finish Tue Feb 2:", self.ok("why", "Seats"))  # taking one date off leaves the other
        self.ok("set", "Numbers", "due=")
        self.assertIn("'Food' is put on its promised date but could be done sooner. That is right for an event. If it needn't wait until then, this could finish Fri Jan 8:", self.ok("why", "Seats"))

    def test_a_field_given_twice(self):
        self.ok("set", "plan", "holidays+=2027-01-18", "holidays+=2027-02-15 to 2027-02-16")
        self.assertIn("closed: Mon Jan 18 2027; Mon Feb 15 2027 to Tue Feb 16 2027", self.ok("get", "plan"))
        self.assertIn("working week: Mon, Tue, Wed, Thu, Fri", self.ok("get", "plan"))
        self.assertEqual(json.loads(self.ok("get", "plan", "--json"))["id"], "plan")
        self.batch({"do": "task", "set": {"title": "A"}}, {"do": "task", "set": {"title": "B"}}, {"do": "task", "set": {"title": "C"}})
        self.ok("set", "C", "after+=A", "after+=B +2d")
        self.assertEqual(len(self.ends("C")["after"]), 2)
        self.assertIn("days is given twice", self.no("set", "A", "days=2", "days=3"))
        self.assertIn("one step", self.no("set", "Tom", "off+=2027-01-05", "off-=2027-01-06"))
        self.assertIn("given twice", self.no("batch", stdin='[{"do":"set","ref":"A","set":{"days":1,"days":2}}]'))


if __name__ == "__main__":
    unittest.main()
