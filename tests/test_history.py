"""Who changed what, undo in words, repeating work, templates, and many tasks at once."""
import csv, io, json, os, random, re, shutil, subprocess, sys, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_tarry as B
import test_engine as E
T = B.T
tx = lambda out: re.findall(r"saved (tx_\w+)", out)[-1]


class Plan(B.Base):
    def tasks(self, project, day=B.DAY):
        return {t["title"]: t for t in json.loads(self.ok("plan", project, "--json", "--all", day=day))["tasks"]}

    def fern(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Fern", "due": "2027-02-12", "x:Budget": "32000"}},
                   {"do": "task", "as": "a", "set": {"title": "Deposit", "project": "$p", "days": 2, "owner": "Tom", "notes": "Slow payer", "x:Approval": "Approved"}},
                   {"do": "task", "as": "b", "set": {"title": "Build", "project": "$p", "days": 8, "owner": "Tom", "after": ["$a +1d"]}},
                   {"do": "task", "as": "c", "set": {"title": "Review", "project": "$p", "days": 1, "due": "2027-02-03", "section": "Later"}},
                   {"do": "task", "set": {"title": "Launch", "project": "$p", "days": 0, "due": "2027-02-12", "after": ["$b", "$c"]}})


class Undo(Plan):
    def test_says_what_and_how_to_put_it_back(self):
        self.site()
        self.ok("set", "Copy", "due=2027-01-08")
        self.ok("set", "Copy", "due=2027-01-15")
        out = self.ok("undo")
        self.assertRegex(out, r"undone: \d{4}-\d\d-\d\d \d\d:\d\d  me  Copy: due: Fri Jan 8 -> Fri Jan 15")
        self.assertEqual(self.ends("Copy")["due"], "2027-01-08")
        back = re.search(r"To put it back: (undo) (tx_\w+)\n$", out)
        self.ok(*back.groups())
        self.assertEqual(self.ends("Copy")["due"], "2027-01-15")
        out = self.ok("undo", "--dry-run")
        self.assertIn("would undo", out)
        self.assertNotIn("put it back", out)

    def test_never_another_persons(self):
        self.site()
        self.ok("set", "Copy", "days=6", "--as", "priya-nair")  # as the page signs
        self.ok("set", "Build", "days=9", "--as", "Tom")
        out = self.ok("undo", "--as", "Priya")
        self.assertIn("Priya Nair  Copy: days: 5 -> 6", out)
        self.assertIn("left alone: 1 newer change by Tom Adeyemi", out)
        err = self.no("undo", "--as", "Priya Nair")
        for s in ("No change signed 'Priya Nair'", "by Tom Adeyemi: Build: days: 8 -> 9", "undo tx_"):
            self.assertIn(s, err)
        self.assertIn("Tom Adeyemi  Build", self.ok("undo", re.search("undo (tx_\\w+)", err)[1], "--as", "Priya"))


class History(Plan):
    def test_who_changed_this_date(self):
        self.site()
        self.ok("set", "Go live", "due=2027-02-05", "--as", "Priya")
        self.batch(*({"do": "set", "ref": x, "set": {"due": "2027-02-01"}} for x in ("Copy", "Build", "Go live")))
        for n in range(5):
            self.ok("set", "Go live", "prio=" + ("high" if n % 2 else "low"), "--as", "Tom")
        out = self.ok("get", "Go live")
        self.assertIn("Tom Adeyemi  prio: high -> low", out.split("history:")[1].splitlines()[1])
        self.assertRegex(out, r"and 3 older changes: recent t_\w+\n$")
        out = self.ok("recent", "Go live")
        self.assertRegex(out, r"Priya Nair  Go live: due: Fri Jan 29 -> Fri Feb 5\n")
        self.assertIn("me  Go live: due: Fri Feb 5 -> Mon Feb 1 and 2 more in the same change", out)
        self.assertEqual(len(out.splitlines()), 8)
        self.assertEqual(len(self.ok("recent", "Go live", "-n", "2").splitlines()), 3)
        h = json.loads(self.ok("get", "Go live", "--json"))["history"]
        self.assertEqual([h[-2]["who"], h[-2]["fields"]], ["Priya", {"due": ["2027-01-29", "2027-02-05"]}])
        self.assertEqual(json.loads(self.ok("recent", "Go live", "--json"))[-2]["entries"][0]["was"], {"due": "2027-01-29"})

    def test_project_plan_notes_and_what_was_deleted(self):
        self.site()
        self.ok("note", "Copy", "Client is away", "--as", "Priya")
        self.ok("set", "plan", "holidays=2027-01-18")
        self.assertIn("Copy: note: Client is away", self.ok("recent", "Site"))
        self.assertIn("holidays: ", self.ok("recent", "plan"))
        self.ok("delete", "Build", "--as", "Tom")
        self.assertIn("Tom Adeyemi  Build: deleted", self.ok("recent", "build"))
        self.ok("status", "In review", "kind=doing")
        self.ok("set", "Copy", "status=In review")
        self.assertIn("status: In review", self.ok("get", "Copy"))
        self.assertIn("Nothing here is called", self.no("recent", "Zebra"))

    def test_a_damaged_time_is_still_shown(self):
        self.site()
        with open(os.path.join(self.d, "log", "x.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps({"t": "2027-13-45T99:00:00.000000Z", "w": "李", "tx": "q", "n": 0, "k": "task", "id": self.ends("Copy")["id"], "f": {"days": 3}}) + "\n")
        self.assertIn("2027-13-45 99:00  李  days: 5 -> 3", self.ok("get", "Copy"))


class Repeats(Plan):
    def pair(self, a="monthly", b="monthly"):
        self.batch({"do": "task", "as": "a", "set": {"title": "Report", "every": a, "due": "2027-01-29", "x:Kind": "retainer"}}, {"do": "task", "set": {"title": "Send", "every": b, "due": "2027-01-29", "after": ["$a +1d"], "x:By": "mail"}})
        return self.ends("Report")["id"], self.ends("Send")["id"]

    def last(self, i):
        return next(t for t in json.loads(self.ok("plan", "--json", "--all"))["tasks"] if t["id"] == i)

    def test_the_next_waits_for_the_next(self):
        a, b = self.pair()
        for first, then in ((b, a), (a + "~2", b + "~2")):  # in either order
            self.ok("done", first)
            self.ok("done", then)
        for n, due in ((2, "2027-02-28"), (3, "2027-03-29")):
            t = self.last("%s~%d" % (b, n))
            self.assertEqual([t["after"], t["gap:%s~%d" % (a, n)], t["x:By"], t["due"]], [["%s~%d" % (a, n)], "+1d", "mail", due])
        self.assertEqual(self.last(a + "~3")["x:Kind"], "retainer")
        self.assertIn("waits for: [ ] Report", self.ok("get", b + "~3"))

    def test_another_pace(self):
        a, b = self.pair("monthly", "weekly")
        self.ok("done", b)
        self.assertEqual(self.last(b + "~2")["after"], [a])  # still open, so still waited for
        self.ok("done", a)
        self.assertIn("another pace", self.ok("done", b + "~2"))
        self.assertNotIn("after", self.last(b + "~3"))

    def test_the_end_of_a_series(self):
        a, b = self.pair()
        out = self.ok("done", a)
        self.assertIn("If that was the last one: delete %s~2" % a, out)
        self.assertIn("won't come back", self.ok("delete", a + "~2"))
        self.assertIn("won't come back after this one", self.ok("set", b, "every="))
        self.assertNotIn("comes back", self.ok("done", b))

    def test_export_says_how_often(self):
        self.pair("2w", "monthly")
        self.ok("done", "Report")
        rows = list(csv.DictReader(io.StringIO(self.ok("export"))))
        self.assertEqual([r["Repeats"] for r in rows], ["", "every month", "every 2 weeks"])
        self.ok("task", "Back in", "every=every 2 weeks")
        self.assertEqual(self.ends("Back in")["every"], "2w")

    @unittest.skipUnless(shutil.which("node"), "Node not installed")
    def test_the_page_makes_the_same_next_one(self):
        R, cases, want, links = random.Random(4), [], [], 0
        for _ in range(300):
            ids, day = ["t_%d" % i for i in range(4)], T.num("2027-01-25")

            def f(i):
                d, x = R.choice(ids), {"title": i, "x:Kind": i, "due": R.choice(["2027-01-29", "2027-01-31", "2027-02-10"])}
                if R.random() < .8:
                    x["every"] = R.choice(["1m", "1w"])
                return dict(x, after=[d], **({"gap:" + d: R.choice(["+2d", "start"])} if R.random() < .5 else {})) if R.random() < .7 else x
            events = [{"t": "2026-01-01T00:00:00.%06dZ" % n, "w": "a", "tx": "b%d" % n, "n": 0, "k": "task", "id": i, "f": f(i)} for n, i in enumerate(ids)]
            base, steps, seq = list(events), [], []
            for _ in range(8):
                P = E.Memory(events, day)
                s, done = {"do": R.choice(["done", "done", "done", "delete"]), "ref": R.choice([t["id"] for t in T.live(P.S, "task")] or ids)}, True
                steps.append([day, s])
                try:
                    P.do(s)
                except T.Stop:
                    done = False
                events += P.new if done else []
                S = E.Memory(events, day).S
                links += any("~" in d for x in S.values() for d in x["f"].get("after") or ())
                seq.append(["ok" if done else "stop", {i: x["f"] for i, x in S.items()}])
                day += R.choice([0, 7, 30])
            cases.append({"events": base, "steps": steps})
            want.append(seq)
        r = subprocess.run(["node", "-e", E.JS % json.dumps(E.CORE)], input=json.dumps(cases), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        for c, js, py in zip(cases, json.loads(r.stdout), json.loads(json.dumps(want))):
            self.assertEqual(js, py, c)
        self.assertGreater(links, 300)


class Copy(Plan):
    def test_dates_keep_their_working_days(self):
        self.fern()
        self.ok("copy", "Fern", "Next", "--due", "2028-02-09")  # a Wednesday, where it was a Friday
        t = self.tasks("Next")
        self.assertEqual([t["Launch"]["due"], t["Review"]["due"], t["Deposit"]["start"]], ["2028-02-09", "2028-01-31", "2027-12-30"])  # 7 and 29 working days before
        self.assertEqual([t["Build"].get("start"), t["Build"]["gap:" + t["Deposit"]["id"]]], [None, "+1d"])
        self.assertFalse(any(x["late"] for x in t.values()))

    def test_whole_weeks_keep_the_weekday(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Gala", "due": "2027-12-11"}}, {"do": "task", "set": {"title": "Dinner", "project": "$p", "days": 0, "due": "2027-12-11"}},
                   {"do": "task", "set": {"title": "Auction", "project": "$p", "days": 0, "due": "2027-12-04"}}, {"do": "task", "set": {"title": "Thanks", "project": "$p", "days": 2, "due": "2027-12-17"}})
        self.ok("copy", "Gala", "Next", "--due", "2028-12-09")
        self.assertEqual([x["due"] for x in self.tasks("Next").values()], ["2028-12-09", "2028-12-02", "2028-12-15"])
        self.ok("set", "plan", "holidays=2028-12-15")
        self.ok("copy", "Gala", "Other", "--due", "2028-12-09")
        self.assertEqual(self.tasks("Other")["Thanks"]["due"], "2028-12-14")

    def test_the_old_client_stays_behind(self):
        self.fern()
        self.ok("note", "Build", "They argue a lot")
        out = self.ok("copy", "Fern", "Next", "--start", "2027-03-01")
        for s in ("the notes of 1 task (--keep notes)", "2 fields of your own: Budget, Approval", "1 comment", "1 task with no date can start from Mon Mar 1"):
            self.assertIn(s, out)
        t = self.tasks("Next")["Deposit"]
        self.assertEqual([t.get("notes"), t.get("x:Approval"), t["start"]], [None, None, "2027-03-01"])
        self.ok("copy", "Fern", "Two", "--keep", "notes", "--keep", "budget")
        self.assertEqual([self.tasks("Two")["Deposit"].get(k) for k in ("notes", "x:Approval")], ["Slow payer", None])
        self.assertIn("Budget: 32000", self.ok("get", "Two"))
        self.assertNotIn("left out: the", self.ok("copy", "Fern", "All", "--keep", "all"))
        self.assertIn("no 'Color' to keep. There is: notes, all, Budget, Approval", self.no("copy", "Fern", "X", "--keep", "Color"))
        self.assertIn("not both", self.no("copy", "Fern", "X", "--due", "2028-01-01", "--start", "2027-01-01"))

    def test_repeats_parents_statuses_and_links(self):
        self.ok("status", "In review", "kind=doing")
        self.batch({"do": "project", "as": "p", "set": {"name": "Shop"}}, {"do": "project", "as": "q", "set": {"name": "Other"}}, {"do": "task", "as": "cms", "set": {"title": "CMS", "project": "$q", "days": 3}}, {"do": "task", "as": "old", "set": {"title": "Old", "project": "$q", "days": 3, "status": "done"}},
                   {"do": "task", "as": "w", "set": {"title": "Photo day", "project": "$p", "every": "weekly", "due": "2027-01-07"}}, {"do": "task", "as": "m", "set": {"title": "Invoice", "project": "$p", "every": "monthly", "due": "2027-01-31"}},
                   {"do": "task", "as": "h", "set": {"title": "Pages", "project": "$p"}}, {"do": "task", "set": {"title": "Home", "project": "$p", "parent": "$h", "days": 2, "status": "In review", "after": ["$cms", "$old"]}})
        self.ok("done", "Photo day")
        self.ok("done", "Photo day")
        self.ok("done", "Invoice")
        i = self.ends("Home")["after"][0]
        out = self.ok("copy", "Shop", "Shop 2", "--start", "2027-06-02")
        self.assertIn("copied 4 tasks", out)
        self.assertIn("'Home' for 'CMS (Other)'", out)
        t = self.tasks("Shop 2")
        self.assertEqual(T.date.fromisoformat(t["Photo day"]["due"]).weekday(), 3)
        self.assertEqual(t["Invoice"]["due"][-2:], "30" if t["Invoice"]["due"][5:7] == "06" else "31")
        self.assertEqual([t["Home"]["parent"], t["Home"]["after"], t["Home"]["status"], t["Home"].get("word"), t["Home"].get("start")], [t["Pages"]["id"], [i], "todo", None, None])

    def test_levelings_starts_stay(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Site", "due": "2027-03-05"}}, *({"do": "task", "set": {"title": n, "project": "$p", "days": 5, "owner": "Tom"}} for n in "AB"))
        self.assertIn("saved", self.ok("level", "--apply"))
        out = self.ok("copy", "Site", "Next", "--due", "2027-06-04")
        self.assertIn("1 start set by `level`", out)
        self.assertEqual({t["start"] for t in self.tasks("Next").values()}, {"2027-04-05"})

    def test_what_if_says_who_has_too_much(self):
        self.fern()
        out = self.ok("copy", "Fern", "Next", "--start", "2027-01-04", "--dry-run")
        self.assertRegex(out, r"LOAD    Tom Adeyemi has too much: week of Jan 4, [\d.]+ days of work, 5 days there \([\d.]+ before\).*\nNOTHING SAVED")
        out = self.ok("batch", "--dry-run", stdin=json.dumps([{"do": "task", "set": {"title": "Big", "days": 3, "owner": "Priya"}}]))
        self.assertIn("LOAD    nobody has too much, 6 weeks ahead", out)
        self.assertNotIn("LOAD", self.ok("set", "Build", "days=9", "--dry-run"))


class Move(Plan):
    def dates(self):
        return {k: (t.get("start"), t.get("due"), t["finishes"]) for k, t in self.tasks("Fern").items()}

    def test_a_project_later(self):
        self.fern()
        was = self.dates()
        self.assertIn("NOTHING SAVED", self.ok("move", "Fern", "+3w", "--dry-run"))
        self.assertEqual(self.dates(), was)
        out = self.ok("move", "Fern", "+6w")
        self.assertIn("changed: 1 of 4 open tasks, 1 start moved", out)
        self.assertIn("2 tasks sit at the promised date, and stay there: Review (Fern); Launch (Fern)", out)
        self.assertIn("Launch", out.split("RIPPLE", 1)[1])
        self.assertEqual([self.dates()[x][:2] for x in ("Deposit", "Build", "Launch")], [("2027-02-15", None), (None, None), (None, "2027-02-12")])
        self.assertIn("undone:", self.ok("undo"))
        self.assertEqual(self.dates(), was)
        out = self.ok("move", "Fern", "+3w", "--promises")
        self.assertIn("1 start moved, 2 promised dates moved", out)
        self.assertEqual([self.dates()[x][1] for x in ("Review", "Launch")], ["2027-02-24", "2027-03-05"])
        self.assertIn("due: 2027-03-05", self.ok("get", "Fern"))
        self.assertEqual(self.dates()["Build"][2], "2027-02-08")  # 21 days after Jan 18
        self.ok("move", "Fern", "--promises", "-3w")
        self.assertEqual({k: v[1:] for k, v in self.dates().items()}, {k: v[1:] for k, v in was.items()})

    def test_work_under_way_stays(self):
        self.fern()
        self.ok("set", "Deposit", "status=doing")
        out = self.ok("move", "Fern", "+1w")
        self.assertIn("under way, so the work goes on as it is: Deposit (Fern)", out)
        self.assertEqual(self.dates()["Build"][0], "2027-01-14")  # what it waited for doesn't move, so it has a day of its own

    def test_a_start_that_went_by(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Fern"}}, {"do": "task", "set": {"title": "Old", "project": "$p", "days": 2, "start": "2026-12-01"}}, {"do": "task", "as": "o", "set": {"title": "Odd", "project": "$p", "days": 2, "start": "2027-01-20"}}, {"do": "set", "ref": "$o", "set": {"due": "2027-01-10"}})
        self.ok("move", "Fern", "+1w", "--promises")
        self.assertEqual([self.dates()[x][:2] for x in ("Old", "Odd")], [("2027-01-11", None), ("2027-01-27", "2027-01-17")])

    def test_from_one_person_to_another(self):
        self.fern()
        out = self.ok("move", "Tom", "owner=Lee", "--after", "2027-01-05")
        self.assertIn("left alone, as it starts by Tue Jan 5 or without a date: Deposit (Fern)", out)
        self.assertIn("LOAD", out)
        self.assertEqual([self.tasks("Fern")[x]["owner"] for x in ("Deposit", "Build")], ["Tom Adeyemi", "Lee"])
        self.assertIn("changed: 1 of 1", self.ok("move", "all", "section=Now", "--section", "later", "--project", "Fern"))
        self.assertIn("Nothing open there", self.no("move", "Fern", "+1w", "--section", "Never"))

    def test_refused(self):
        self.fern()
        for a, want in ((("Fern",), "how far"), (("Fern", "+3w", "+2d"), "how far"), (("Fern", "soon"), "isn't a move"), (("Fern", "title=x"), "different for each"), (("Fern", "owner=Tom", "--promises"), "goes with"), (("Fern", "-1w"), "--promises moves"), (("Fern", "+0d"), "isn't a move")):
            self.assertIn(want, self.no("move", *a), a)

    def test_from_the_old_date(self):
        self.site()
        for how, want in (("due+=3w", "2027-02-19"), ("due-=3w", "2027-01-29"), ("due+=1d", "2027-02-01"), ("due-=1d", "2027-01-29"), ("due+=1 calendar day", "2027-01-30")):
            self.assertIn("due moves from", self.ok("set", "Go live", how))
            self.assertEqual(self.ends("Go live")["due"], want, how)
        self.assertIn("counts from today. To move it from its old date, Sat Jan 30: due+=21d", self.ok("set", "Go live", "due=+21d"))
        self.assertIn("no due to move", self.no("set", "Copy", "due+=1w"))
        self.assertIn("isn't a move", self.no("set", "Go live", "due+=friday"))


class Small(Plan):
    def test_names_that_are_alike(self):
        self.fern()
        self.ok("task", "Review", "project=Fern", "--force", "owner=Tom", "status=waiting")
        err = self.no("get", "Review")
        self.assertIn("Review (Fern), Later, due Wed Feb 3, is to do [t_", err)
        self.assertIn("Review (Fern), for Tom Adeyemi, is waiting [t_", err)
        self.assertIn("Build (Fern)", self.ok("get", "Build (Fern)"))

    def test_whoever_reads_stops_listening(self):
        self.fern()
        f = os.path.join(self.tmp.name, "in.csv")
        with open(f, "w", encoding="utf-8") as o:
            o.write("Name,Assignee\n" + "".join("Job %d,Zed\n" % n for n in range(5)))
        for n, c in enumerate((["copy", "Fern", "Next"], ["import", f], ["task", "Last"])):
            p = subprocess.Popen([sys.executable, T.__file__, *c, "--dir", self.d], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            p.stdout.close()
            err = p.stderr.read()
            p.stderr.close()
            self.assertEqual((p.wait(), err), (0, b""), c)
        self.assertIn("Launch", self.ok("plan", "Next"))
        self.assertIn("Job 4", self.ok("find", "Job 4"))


if __name__ == "__main__":
    unittest.main()
