import contextlib, io, json, os, shutil, sys, tempfile, unittest
ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import tarry as T
DAY = "2027-01-04"  # a Monday


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = os.path.join(self.tmp.name, "plan")
        self.ok("init", "--name", "Fernhill", "--person", "Priya Nair <priya@f.co>", "--person", "Tom Adeyemi")

    def tearDown(self):
        self.tmp.cleanup()

    def run_(self, *a, stdin=None, day=DAY, d=None):
        out, err, old = io.StringIO(), io.StringIO(), sys.stdin
        sys.stdin = io.StringIO(stdin or "")
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                code = T.main([a[0], "--dir", d or self.d, "--today", day, *a[1:]])
        finally:
            sys.stdin = old
        return code, out.getvalue(), err.getvalue()

    def ok(self, *a, **k):
        code, out, err = self.run_(*a, **k)
        self.assertEqual(code, 0, err)
        return out

    def no(self, *a, **k):
        code, out, err = self.run_(*a, **k)
        self.assertEqual(code, 2, out)
        return err

    def batch(self, *s, **k):
        return self.ok("batch", stdin=json.dumps(s), **k)

    def site(self):
        return self.batch({"do": "project", "as": "p", "set": {"name": "Site", "due": "2027-01-29"}}, {"do": "task", "as": "a", "set": {"title": "Copy", "project": "$p", "owner": "Priya", "days": 5}},
                          {"do": "task", "as": "b", "set": {"title": "Build", "project": "$p", "owner": "Tom", "days": 8, "after": ["$a"]}}, {"do": "task", "as": "c", "set": {"title": "Go live", "project": "$p", "days": 0, "due": "2027-01-29", "after": ["$b"]}})

    def ends(self, title, day=DAY):
        return next(t for t in json.loads(self.ok("plan", "--json", "--all", day=day))["tasks"] if t["title"] == title)


class Forecast(Base):
    def test_chain_weekends_away_holiday(self):
        self.site()
        self.assertEqual([self.ends(x)["finishes"] for x in ("Copy", "Build", "Go live")], ["2027-01-08", "2027-01-20", "2027-01-29"])
        out = self.ok("set", "Tom", "off+=2027-01-11 to 2027-01-15")
        self.assertIn("2 working days to spare (was 7)", out)
        self.assertEqual(self.ends("Build")["finishes"], "2027-01-27")
        out = self.ok("set", "plan", "holidays=2027-01-18,2027-01-19,2027-01-20")
        self.assertIn("NOW LATE", out)
        self.assertEqual(self.ends("Go live")["finishes"], "2027-02-01")

    def test_what_if_saves_nothing(self):
        self.site()
        before = self.ok("plan", "--json")
        self.assertIn("NOTHING SAVED", self.ok("set", "Copy", "days=20", "--dry-run"))
        self.assertEqual(before, self.ok("plan", "--json"))

    def test_time_passes(self):
        self.site()
        self.assertEqual(self.ends("Build", "2027-01-13")["finishes"], "2027-01-29")  # nobody started, so it all slides
        self.assertTrue(self.ends("Go live", "2027-01-20")["late"])
        self.ok("set", "Copy", "status=doing")
        self.ok("set", "Copy", "left=3", day="2027-01-08")
        self.assertEqual(self.ends("Copy", "2027-01-08")["finishes"], "2027-01-12")
        self.assertEqual(self.ends("Copy", "2027-01-14")["finishes"], "2027-01-14")

    def test_waiting_and_parts(self):
        self.batch({"do": "task", "as": "w", "set": {"title": "Contract", "waiting_on": "legal", "until": "fri", "days": 1}}, {"do": "task", "as": "s", "set": {"title": "Sign", "after": ["$w"], "days": 1}},
                   {"do": "task", "as": "h", "set": {"title": "Event", "after": ["$s"]}}, {"do": "task", "set": {"title": "Venue", "parent": "$h", "days": 2}})
        self.assertEqual([self.ends(x)["finishes"] for x in ("Contract", "Sign", "Venue", "Event")], ["2027-01-08", "2027-01-11", "2027-01-13", "2027-01-13"])
        self.assertEqual(self.ends("Contract")["status"], "waiting")
        self.ok("set", "Contract", "status=doing")
        self.assertNotIn("waiting_on", self.ends("Contract"))

    def test_why(self):
        self.site()
        out = self.ok("why", "Site")
        self.assertIn("soonest it could be is Wed Jan 20", out)
        self.assertLess(out.index("Copy:"), out.index("Build:"))

    def test_load(self):
        self.site()
        self.ok("task", "Workshop", "owner=Priya", "days=4", "due=2027-01-08")
        w = json.loads(self.ok("load", "--json"))["Priya Nair"][0]
        self.assertEqual([w["work"], w["room"]], [9.0, 5])


class Writing(Base):
    def test_stops(self):
        self.site()
        for a, word in ((("set", "Copy", "after=Go live"), "forever"), (("set", "Copy", "after=Copy"), "forever"), (("set", "Copy", "due=05/06/2027"), "sure of"), (("set", "Copy", "budget=3"), "x:budget"), (("set", "Copy", "ownr=Tom"), "owner"),
                        (("task", "copy", "project=Site"), "already"), (("set", "Nope", "days=1"), "called"), (("set", "Copy", "status=nearly"), "one of"), (("set", "Copy", "start=2027-02-02", "due=2027-02-01"), "after it is due"), (("done", "Copy", "--at", "2027-03-01"), "hasn't happened"),
                        (("set", "Tom", "off=2027-01-09 to 2027-01-05"), "ends before"), (("set", "Copy", "days=lots"), "number"), (("set", "Copy", "title="), "needs")):
            self.assertIn(word, self.no(*a), a)
        self.assertEqual(len(T.Plan(self.d).events), 7)

    def test_batch_is_all_or_nothing(self):
        self.no("batch", stdin=json.dumps([{"do": "task", "set": {"title": "A"}}, {"do": "set", "ref": "zzz", "set": {}}]))
        self.assertIn("Nothing planned", self.ok("plan"))
        self.no("batch", stdin="{oops")

    def test_people(self):
        self.ok("task", "One", "owner=priya")
        self.assertIn("new person: Ana", self.ok("task", "Two", "owner=Ana"))
        self.ok("task", "Three", "owner=Ana Ruiz")
        self.assertIn("Ana Ruiz", self.ok("load"))
        self.assertEqual(len(json.loads(self.ok("load", "--json"))), 3)
        self.ok("person", "Priya Shah")
        self.assertIn("Which priya", self.no("task", "Four", "owner=priya"))

    def test_recurring_and_undo(self):
        self.ok("task", "Standup note", "every=weekly", "due=2027-01-04")
        self.assertIn("due Mon Jan 11", self.ok("done", "standup note"))
        self.ok("undo")
        self.assertEqual([t["due"] for t in json.loads(self.ok("plan", "--json", "--all"))["tasks"]], ["2027-01-04"])
        self.assertEqual(T.iso(T.next_date("1m", T.num("2027-01-31"), T.num("2027-02-28"))), "2027-03-31")

    def test_undo_keeps_what_came_later(self):
        self.site()
        tx = self.ok("set", "Copy", "days=9", "due=2027-01-15").split("saved ")[1].strip()
        self.ok("set", "Copy", "days=7")
        self.ok("undo", tx)
        self.assertEqual((self.ends("Copy")["days"], self.ends("Copy").get("due")), (7, None))
        self.ok("undo")

    def test_delete_restore(self):
        self.site()
        i = self.ends("Copy")["id"]
        self.ok("delete", "Site")
        self.assertIn("Nothing planned", self.ok("plan"))
        self.ok("undo")
        self.assertEqual(self.ends("Build")["finishes"], "2027-01-20")
        self.ok("delete", "Copy")
        self.assertEqual(self.ends("Build")["starts"], DAY)
        self.ok("restore", i)
        self.assertEqual(self.ends("Build")["finishes"], "2027-01-20")

    def test_two_people_at_once(self):
        self.site()
        a, b = T.Plan(self.d, "priya", DAY), T.Plan(self.d, "tom", DAY)
        a.do({"do": "set", "ref": "Copy", "set": {"days": 3}})
        b.do({"do": "set", "ref": "Copy", "set": {"section": "Words"}})
        a.save(), b.save()
        t = self.ends("Copy")
        self.assertEqual((t["days"], t["section"]), (3, "Words"))

    def test_damaged_log(self):
        self.site()
        with open(os.path.join(self.d, "log", "me.jsonl"), "ab") as f:
            f.write(b'{"t":"2027\n\xff\xfe junk\n[1,2]\n{"torn": tr')
        self.ok("task", "After the crash")
        self.assertIn("could not be read", self.ok("check"))
        self.assertEqual(self.ends("After the crash")["title"], "After the crash")

    def test_copy(self):
        self.site()
        self.ok("copy", "Site", "Site two", "--due", "2027-06-30")
        t = [t for t in json.loads(self.ok("plan", "Site two", "--json"))["tasks"]]
        self.assertEqual([len(t), t[2]["due"], t[1]["after"][0] == t[0]["id"]], [3, "2027-06-30", True])

    def test_report(self):
        """The plan a week ago is worked out as it was then."""
        self.site()
        p = os.path.join(self.d, "log", "me.jsonl")
        with open(p, encoding="utf-8") as f:
            old = f.read().replace('"t":"20', '"t":"20').splitlines()
        with open(p, "w", encoding="utf-8") as f:
            f.write("".join(json.dumps(dict(json.loads(x), t="2027-01-04T09:00:00.%06dZ" % n)) + "\n" for n, x in enumerate(old)))
        es = [("t", "Copy", {"status": "done", "done_at": "2027-01-08"}), ("t", "Build", {"days": 14}), ("t", "Go live", {"due": "2027-02-05"})]
        S = T.Plan(self.d).S
        ids = {T.label(x): i for i, x in S.items()}
        with open(p, "a", encoding="utf-8") as f:
            for n, (_, name, v) in enumerate(es):
                f.write(json.dumps({"t": "2027-01-08T09:00:00.%06dZ" % n, "w": "me", "tx": "z%d" % n, "n": 0, "k": "task", "id": ids[name], "f": v}) + "\n")
        out = self.ok("report", "Site", "--since", "2027-01-04", day="2027-01-11")
        for s in ("was going to finish Fri Jan 29; now Fri Feb 5", "done since (1)", "promise moved: Go live, 2027-01-29 -> 2027-02-05"):
            self.assertIn(s, out)

    def test_view_and_export_are_safe(self):
        self.site()
        self.ok("task", "</script><script>alert(1)</script>", "notes=secret plan")
        self.ok("task", "=HYPERLINK(1)")
        self.ok("view", "--no-notes")
        with open(os.path.join(self.d, "out", "plan.html"), encoding="utf-8") as f:
            h = f.read()
        self.assertNotIn("<script>alert", h)
        self.assertNotIn("secret plan", h)
        self.assertNotIn("priya@f.co", h)
        self.assertNotIn('href="look.css"', h)
        self.assertIn("'=HYPERLINK", self.ok("export"))


class Moving(Base):
    def put(self, name, text):
        p = os.path.join(self.tmp.name, name)
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        return p

    def test_asana_csv(self):
        p = self.put("a.csv", 'Task ID,Created At,Completed At,Last Modified,Name,Section/Column,Assignee,Assignee Email,Start Date,Due Date,Tags,Notes,Projects,Parent task,Blocked By (Dependencies),Blocking (Dependencies),Budget\n'
                     '1,,2026-12-20,,Kickoff,Plan,Priya Nair,priya@f.co,,2026-12-18,,,Spring,,,,\n2,,,,"Write, edit, approve",Plan,Lena,lena@f.co,2027-01-04,2027-01-08,,"a\nb",Spring,,Kickoff,,1200\n3,,,,Design,Make,Tom Adeyemi,tom@f.co,,2027-01-15,,,Spring,,"Write, edit, approve, Kickoff",,\n4,,,,Mobile,Make,,,,,,,,Design,,,\n')
        self.ok("import", p)
        self.assertIn("4 already here", self.ok("import", p))
        t = self.ends("Mobile")
        self.assertEqual((t["starts"], T.label(T.Plan(self.d).S[t["project"]])), ("2027-01-11", "Spring"))
        self.assertEqual((self.ends("Write, edit, approve")["x:Budget"], self.ends("Kickoff")["done_at"]), ("1200", "2026-12-20"))
        self.assertEqual(len(T.live(T.Plan(self.d).S, "person")), 3)

    def test_odd_tables(self):
        self.ok("import", self.put("b.csv", "Task;Who;Deadline;State\nÉcrire;Zoé;13/01/2027;Stuck\nRelire;Zoé;02/02/2027;Finished\nBad;Zoé;soon;\n"))
        self.assertEqual((self.ends("Écrire")["due"], self.ends("Écrire")["status"], self.ends("Relire")["status"], self.ends("Bad")["x:due"]), ("2027-01-13", "waiting", "done", "soon"))
        self.no("import", self.put("c.csv", "a,b\n1,2\n"))
        self.no("import", self.put("d.xlsx", "not a workbook"))
        self.no("import", self.put("e.json", "{"))
        self.ok("import", self.put("f.csv", "Name,Depends on,Days\nA,B,1\nB,A,1\n"))
        self.assertFalse(any(T.loop(T.Plan(self.d).S, t["id"]) for t in T.live(T.Plan(self.d).S, "task")))

    def test_monday_workbook_as_it_writes_it(self):
        """Its real layout: a note beside the board name, an item's subitems named in a cell, totals rows, and comments on a second sheet."""
        head = ["Name", "Subitems", "Owner", "Status", "Timeline - Start", "Timeline - End", "Dependent On", "Budget", "Item ID (auto generated)"]
        board = [["Launch", None, "This spreadsheet was created using monday.com"], ["What the board is for", None, "Try it free"], [], ["Now"], head,
                 ["Venue", "Book, Deposit", "Ana Ruiz, Ben Cole", "Working on it", "2027-01-04", "2027-01-08", None, 500, "91"],
                 ["Subitems", "Name", "Owner", "Status", "Date", "Item ID (auto generated)"], [None, "Book", "Ana Ruiz", "Done", "2027-01-05", "911"], [None, "Deposit", "Ben Cole", None, "2027-01-06", "912"],
                 ["Invites", None, "Ben Cole", "Stuck", None, "2027-01-15", "Venue", 250, "92"], [None, None, None, None, "2027-01-04", "2027-01-15", None, 750], [], ["Next"], head, ["Go live", None, None, None, None, "2027-01-20", "Invites, Venue", None, "93"]]
        says = [["Launch", "Updates"], ["Item ID", "Item Name", "Content Type", "User", "Created At", "Update Content", "Likes Count", "Asset IDs", "Post ID", "Parent Post ID"],
                ["91", "Venue", "Update", "Ana Ruiz", "12/August/2026  01:14:59 PM", "Deposit due Friday", 0, None, "51"]]
        people = [["Name", "Email"], ["Ana Ruiz", "ana@acme.test"]]
        p = self.book("m.xlsx", board, says, people)
        self.assertIn("5 tasks brought in, with 1 comment", self.ok("import", p))
        S = T.Plan(self.d).S
        self.assertEqual(sorted(T.label(t) for t in T.live(S, "task")), ["Book", "Deposit", "Go live", "Invites", "Venue"])
        self.assertEqual([(n["f"]["said_by"], n["f"]["said_at"], n["f"]["text"]) for n in T.live(S, "note")], [("Ana Ruiz", "2026-08-12", "Deposit due Friday")])
        self.assertEqual((self.ends("Go live")["section"], self.ends("Invites")["section"]), ("Next", "Now"))
        self.assertIn("nothing new", self.ok("import", p))

    def test_asana_columns_as_it_writes_them(self):
        """A section called To do, a task called Parent, a task in two projects, and one that waits for what it is part of."""
        head = "Task ID,Created At,Completed At,Last Modified,Name,Section/Column,Assignee,Assignee Email,Start Date,Due Date,Tags,Notes,Projects,Parent task,Blocked By (Dependencies),Blocking (Dependencies),Stage\n"
        self.ok("import", self.put("a.csv", head + '1,,,,Parent,To do,Anna Alfa,anna@acme.test,,2027-02-01,,,"Marketing,Launch, phase 2",,,,Plan\n2,,2026-12-03,,Child,To do,,,,,,,"Launch, phase 2",Parent,,,Build\n3,,,,Grandchild,To do,,,,,,,"Launch, phase 2",Child,1,,Plan\n'))
        S = T.Plan(self.d).S
        self.assertEqual([T.label(p) for p in T.live(S, "project")], ["Launch, phase 2"])
        self.assertEqual(len(T.live(S, "task")), 3)
        self.assertFalse(T.looped(S))

    def test_import_always_ends(self):
        """Any tangle of parents and links comes in, without circles."""
        import random
        for seed in range(60):
            R, n = random.Random(seed), 9
            rows = "".join("%d,T%d,%s,%s\n" % (i, i, R.choice(["", "T%d" % R.randrange(n)]), '"%s"' % ",".join(str(R.randrange(n)) for _ in range(R.randrange(3)))) for i in range(n))
            self.ok("import", self.put("r%d.csv" % seed, "Task ID,Name,Parent task,Blocked by\n" + rows), "--project", "P%d" % seed, d=os.path.join(self.tmp.name, "r%d" % seed) if self.ok("init", d=os.path.join(self.tmp.name, "r%d" % seed)) else None)
            S = T.Plan(os.path.join(self.tmp.name, "r%d" % seed)).S
            self.assertFalse(any(T.loop(S, t["id"]) for t in T.live(S, "task")), seed)
            self.assertEqual(len(T.live(S, "task")), n)

    def book(self, name, *sheets):
        import zipfile
        p = os.path.join(self.tmp.name, name)
        with zipfile.ZipFile(p, "w") as z:
            for n, rows in enumerate(sheets, 1):
                cell = lambda i, j, v: "" if v is None else '<c r="%s%d" t="inlineStr"><is><t>%s</t></is></c>' % (chr(65 + j), i, v)
                z.writestr("xl/worksheets/sheet%d.xml" % n, '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>%s</sheetData></worksheet>' % "".join('<row r="%d">%s</row>' % (i, "".join(cell(i, j, v) for j, v in enumerate(r))) for i, r in enumerate(rows, 1)))
        return p

    def test_back_from_the_bin_by_name(self):
        self.site()
        self.ok("delete", "Copy")
        self.ok("restore", "copy")
        self.ok("delete", "Build")
        self.ok("delete", "Site")
        self.assertIn("nothing", self.no("restore", "Sight").lower())
        self.ok("restore", "Site")
        self.assertEqual(sorted(t["title"] for t in json.loads(self.ok("plan", "--json"))["tasks"]), ["Copy", "Go live"])

    def test_a_task_promised_after_its_project(self):
        self.site()
        self.assertIn("note: Site itself is still promised for Fri Jan 29", self.ok("set", "Go live", "due=2027-02-05"))
        self.assertNotIn("note:", self.ok("set", "Go live", "due=2027-01-28"))

    def test_waiting_for_an_outsider_needs_no_size(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Cafe"}}, {"do": "task", "as": "w", "set": {"title": "Permit", "project": "$p", "owner": "Tom", "status": "waiting", "waiting_on": "the city", "until": "2027-02-01"}},
                   {"do": "task", "set": {"title": "Open", "project": "$p", "days": 0, "after": ["$w"]}})
        self.assertNotIn("no size", self.ok("check") + self.ok("plan"))
        self.assertNotIn("no owner", self.ok("check"))

    def test_calendar_time_passes_when_the_team_is_away(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Book", "due": "2027-02-26"}}, {"do": "task", "as": "f", "set": {"title": "Files", "project": "$p", "owner": "Tom", "days": 2}},
                   {"do": "task", "as": "r", "set": {"title": "Printer", "project": "$p", "owner": "Tom", "lead": "3w", "after": ["$f"]}}, {"do": "task", "set": {"title": "Launch", "project": "$p", "days": 0, "after": ["$r"]}})
        self.assertEqual(self.ends("Printer")["finishes"], "2027-01-26")
        self.ok("set", "plan", "holidays=2027-01-11 to 2027-01-15")
        self.assertEqual((self.ends("Printer")["finishes"], self.ends("Launch")["finishes"]), ("2027-01-26", "2027-01-26"))
        self.assertIn("3w or", self.no("set", "Printer", "lead=soon").replace("2w", "3w or"))

    def test_resuming_later(self):
        """So many days left, and not before a day, or not until an answer comes."""
        self.site()
        self.ok("set", "Copy", "left=3", "start=2027-01-11")
        self.assertEqual(self.ends("Copy")["finishes"], "2027-01-13")
        self.ok("set", "Copy", "status=waiting", "waiting_on=the client", "until=2027-01-18", "left=2")
        self.assertEqual(self.ends("Copy")["finishes"], "2027-01-19")

    def test_why_names_a_date_that_only_sits_there(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Shop", "due": "2027-01-15"}}, {"do": "task", "as": "c", "set": {"title": "Checkout", "project": "$p", "due": "2027-01-20"}}, {"do": "task", "set": {"title": "Launch", "project": "$p", "days": 0, "due": "2027-01-15", "after": ["$c"]}})
        out = self.ok("why", "Shop")
        self.assertIn("Launch finishes Wed Jan 20 because", out)
        self.assertIn("'Checkout' sits at its promised date but could be done sooner", out)

    def test_someone_leaves(self):
        self.site()
        self.assertIn("need someone; until then the forecast assumes a replacement at the same pace: Build", self.ok("set", "Tom", "gone=2027-01-15"))
        self.assertIn("LEAVING: Tom Adeyemi", self.ok("today"))
        self.assertIn("still with Tom Adeyemi after their last day", self.ok("check"))
        self.ok("set", "Build", "owner=Priya")
        self.assertNotIn("LEAVING", self.ok("today"))

    def test_what_leaves_the_house(self):
        self.site()
        self.ok("note", "Build", "INTERNAL: undercharging")
        self.assertNotIn("INTERNAL", self.ok("report", "Site", "--since", "-7d", "--no-notes"))
        p = os.path.join(self.tmp.name, "c.html")
        self.no("view", "--outside", "--out", p)
        self.ok("set", "Copy", "x:Budget=900", "notes=private words")
        self.ok("view", "Site", "--outside", "--out", p)
        with open(p, encoding="utf-8") as f:
            sent = f.read().split("window.TARRY_VIEW=")[1].split("</script>")[0]
        for x in ("Priya", "Tom", "INTERNAL", "private words", "900", "Fernhill", "priya@"):
            self.assertNotIn(x, sent)
        self.assertIn("Go live", sent)

    def test_excel_out_and_back(self):
        self.site()
        self.ok("set", "Copy", "notes==1+1 <b>", "x:Status=In review")
        self.ok("note", "Copy", "Nearly there")
        c, x, d2 = os.path.join(self.tmp.name, "o.csv"), os.path.join(self.tmp.name, "o.xlsx"), os.path.join(self.tmp.name, "two")
        self.ok("export", "--out", c)
        with open(c, encoding="utf-8-sig", newline="") as f:
            rows = list(__import__("csv").reader(f))
        self.assertEqual(len(set(rows[0])), len(rows[0]))
        self.assertNotIn("'", rows[1] + rows[2])
        self.assertIn("'=1+1 <b>", rows[1])
        self.ok("export", "--out", x)
        self.ok("init", d=d2)
        self.ok("import", x, d=d2)
        a, b = (sorted((t["title"], t["finishes"], t.get("days"), t.get("notes")) for t in json.loads(self.ok("plan", "--json", d=d))["tasks"]) for d in (self.d, d2))
        self.assertEqual(a, b)

    def test_two_people_make_a_circle(self):
        """Each half is fine alone. Together it is said out loud, and everything about those tasks can still be changed."""
        self.ok("batch", stdin='[{"do":"project","as":"p","set":{"name":"Site"}},{"do":"task","set":{"title":"Copy","project":"$p"}},{"do":"task","set":{"title":"Photos","project":"$p"}}]')
        two = os.path.join(self.tmp.name, "two")
        shutil.copytree(self.d, two)
        self.ok("set", "Copy", "after=Photos", "--as", "ana")
        self.ok("set", "Photos", "after=Copy", "--as", "ben", d=two)
        shutil.copy(os.path.join(two, "log", "ben.jsonl"), os.path.join(self.d, "log"))
        self.assertIn("CIRCLE: 'Copy' and 'Photos'", self.ok("today"))
        self.ok("set", "Copy", "days=4")
        self.ok("set", "Copy", "after=")
        self.assertNotIn("CIRCLE", self.ok("today"))

    def test_export_comes_back(self):
        self.site()
        p = os.path.join(self.tmp.name, "out.csv")
        self.ok("export", "--out", p)
        d2 = os.path.join(self.tmp.name, "two")
        self.ok("init", d=d2)
        self.ok("import", p, d=d2)
        a, b = (sorted((t["title"], t["finishes"], t.get("days")) for t in json.loads(self.ok("plan", "--json", d=d))["tasks"]) for d in (self.d, d2))
        self.assertEqual(a, b)

    def test_cloud_round_trip(self):
        self.site()
        o = json.loads(self.ok("cloud", "out", "--slug", "abc"))
        docs = []

        def send(o):
            for b in o["write_files"]:
                for w in b:
                    with open(w["file_path"], encoding="utf-8") as f:
                        docs.append(json.dumps({"id": w["path"].split("/")[1], "data": json.load(f), "version": 1}))
            self.ok("cloud", "sent")
        send(o)
        d2 = os.path.join(self.tmp.name, "two")
        self.ok("cloud", "in", self.put("x", '{"count": 2}\n' + "\n".join(docs) + "\nreminder"), "--slug", "abc", d=d2)
        self.assertEqual(self.ok("plan", d=d2), self.ok("plan"))
        self.ok("set", "Copy", "days=2", d=d2)
        n = len(docs)
        d1, self.d = self.d, d2
        send(json.loads(self.ok("cloud", "out")))
        self.d = d1
        self.assertEqual(len(docs), n + 1)
        self.assertIn("days=2", self.ok("cloud", "in", self.put("y", "\n".join(docs))))
        self.assertEqual(json.loads(self.ok("cloud", "out"))["write_files"], [])
        self.no("cloud", "in", self.put("z", "{}"), d=os.path.join(self.tmp.name, "three"))

    def test_cloud_packs(self):
        import tarry_cloud
        old, tarry_cloud.PACK_AT = tarry_cloud.PACK_AT, 3
        try:
            self.site()
            docs = {}
            for i in range(8):
                self.ok("task", "T%d" % i)
                o = json.loads(self.ok("cloud", "out"))
                for w in [w for b in o["write_files"] for w in b]:
                    with open(w["file_path"], encoding="utf-8") as f:
                        docs[w["path"]] = json.load(f)
                for w in [w for b in o["then_delete"] for w in b]:
                    del docs[w["path"]]
                self.ok("cloud", "sent")
                self.ok("cloud", "in", self.put("p", json.dumps([{"id": k.split("/")[1], "data": v, "version": 1} for k, v in docs.items()])))
            self.assertLess(len(docs), 8)
            d2 = os.path.join(self.tmp.name, "two")
            self.ok("cloud", "in", os.path.join(self.tmp.name, "p"), d=d2)
            self.assertEqual(self.ok("plan", d=d2), self.ok("plan"))
        finally:
            tarry_cloud.PACK_AT = old


if __name__ == "__main__":
    unittest.main()
