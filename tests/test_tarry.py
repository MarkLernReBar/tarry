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
        self.assertIn("'Checkout' is put on its promised date but could be done sooner", out)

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
        self.ok("set", "Copy", "x:Budget=90412", "notes=private words")
        self.ok("view", "Site", "--outside", "--out", p)
        with open(p, encoding="utf-8") as f:
            sent = f.read().split("window.TARRY_VIEW=")[1].split("</script>")[0]
        for x in ("Priya", "Tom", "INTERNAL", "private words", "90412", "Fernhill", "priya@"):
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


class Sturdy(Base):
    """What a real year of use does to a plan: crashes, crowds, size, odd files."""

    def test_the_film(self):
        """The launch film's story, with the plan it shows."""
        self.batch({"do": "project", "as": "p", "set": {"name": "Website", "due": "2027-01-29"}}, {"do": "task", "as": "a", "set": {"title": "Client review", "project": "$p", "days": 2, "start": "2027-01-13"}}, {"do": "task", "as": "b", "set": {"title": "Build", "project": "$p", "days": 8, "after": ["$a"]}},
                   {"do": "task", "as": "c", "set": {"title": "Testing", "project": "$p", "days": 2, "after": ["$b"]}}, {"do": "task", "set": {"title": "Go live", "project": "$p", "days": 0, "due": "2027-01-29", "after": ["$c"]}})
        out = self.ok("set", "Client review", "start=2027-01-19")
        self.assertIn("5 days after the promised", out)
        self.assertEqual([self.ends(x)["finishes"] for x in ("Build", "Testing", "Go live")], ["2027-02-01", "2027-02-03", "2027-02-03"])
        self.assertIn("Go live: Wed Feb 3 -> Fri Jan 29", self.ok("set", "Build", "days=4", "--dry-run"))
        why = self.ok("why", "Go live")
        self.assertLess(why.index("Client review"), why.index("Build"))
        self.assertIn("can't start before Tue Jan 19", why)

    def test_parts_are_inside_their_task(self):
        self.batch({"do": "project", "as": "p", "set": {"name": "Site"}}, {"do": "task", "as": "d", "set": {"title": "Design", "project": "$p", "owner": "Tom", "days": 5}},
                   {"do": "task", "as": "h", "set": {"title": "Home", "parent": "$d", "owner": "Priya", "days": 3}}, {"do": "task", "set": {"title": "Inner", "parent": "$d", "owner": "Priya", "days": 2, "after": ["$h"]}})
        self.assertEqual(self.ends("Design")["finishes"], "2027-01-08")
        load = json.loads(self.ok("load", "--json"))
        self.assertEqual([load["Priya Nair"][0]["work"], load["Tom Adeyemi"][0]["work"]], [5, 0])
        self.ok("done", "Home", day="2027-01-06")
        self.assertEqual(self.ends("Design", "2027-01-07")["finishes"], "2027-01-08")  # two of five days are left, not five
        self.ok("set", "Inner", "days=6")
        self.assertEqual(self.ends("Design", "2027-01-07")["finishes"], self.ends("Inner", "2027-01-07")["finishes"])
        self.assertIn("Inner", self.ok("why", "Design", day="2027-01-07"))
        self.assertNotIn("Design", self.ok("plan", day="2027-01-07").split("no size")[0].split("\n")[0])

    def test_undone_and_done_again_comes_back(self):
        self.ok("task", "Note", "every=weekly", "due=monday", "owner=Priya")
        for _ in range(3):
            self.assertIn("comes back", self.ok("done", "Note"))
            self.assertIn("deleted task", self.ok("undo"))
        self.ok("done", "Note")
        self.assertEqual([t["due"] for t in json.loads(self.ok("plan", "--json"))["tasks"] if t["status"] == "todo"], ["2027-01-11"])

    def test_empty_and_projectless(self):
        self.assertIn("Nothing planned", self.ok("plan"))
        self.ok("task", "Loose")
        self.assertIn("No project\n  [ ] Loose", self.ok("plan"))
        for c in ("today", "load", "check", "report", "recent", "export"):
            self.ok(c)

    def test_a_failed_save_leaves_the_log_whole(self):
        self.site()
        log = os.path.join(self.d, "log", "me.jsonl")
        whole = lambda: contextlib.closing(open(log, "rb"))
        with whole() as f:
            before = f.read()
        real = os.fsync
        os.fsync = lambda f: (_ for _ in ()).throw(OSError(28, "No space left on device"))
        try:
            self.assertIn("Nothing was saved", self.no("task", "Lost"))
        finally:
            os.fsync = real
        with whole() as f:
            self.assertEqual(f.read(), before)
        with open(log, "ab") as f:  # the power went while a line was being written
            f.write(b'{"t":"2027-01-04T0')
        self.ok("task", "After the crash")
        self.assertIn("After the crash", self.ok("find", "crash"))
        self.assertIn("1 line in log/", self.ok("check"))

    def test_a_crowd(self):
        """Eight at once, same person, same file: every change is there."""
        import subprocess
        run = "import sys;sys.path.insert(0,%r);import tarry as T\nfor i in range(12): T.main(['task','--dir',%r,'Job %%s %%d'%%(sys.argv[1],i)])" % (os.path.join(ROOT, "scripts"), self.d)
        ps = [subprocess.Popen([sys.executable, "-c", run, str(n)], stdout=subprocess.DEVNULL) for n in range(8)]
        self.assertEqual([p.wait() for p in ps], [0] * 8)
        self.assertEqual(len(json.loads(self.ok("plan", "--json"))["tasks"]), 96)
        self.assertNotIn("could not be read", self.ok("check"))

    def test_big(self):
        """Five thousand linked tasks. Generous limits: this is here to catch work that grows with the square of the plan."""
        import time
        p = os.path.join(self.tmp.name, "big.csv")
        with open(p, "w", encoding="utf-8") as f:
            f.write("Task ID,Name,Assignee,Due Date,Projects,Blocked By (Dependencies),Days\n" + "".join("%d,Task %d,P %d,2027-0%d-10,Project %d,%s,%d\n" % (10 ** 15 + i, i, i % 30, i % 9 + 1, i // 50, "Task %d" % (i - 1) if i % 50 else "", i % 4) for i in range(5000)))
        for c in (["import", p], ["today"], ["plan"], ["report"], ["load"], ["check"], ["set", "Task 70", "days=9"], ["undo"]):
            t = time.time()
            self.ok(*c)
            self.assertLess(time.time() - t, 12, c[0])

    def test_two_folders_tidy_one_page(self):
        """Both pack the same recent changes at the same moment. Neither pack may land on the other."""
        self.site()
        docs = os.path.join(self.tmp.name, "docs.json")
        self.ok("cloud", "out", "--slug", "s")

        def up(d):
            out = {}
            for w in [w for b in json.loads(self.ok("cloud", "out", d=d))["write_files"] for w in b]:
                with open(w["file_path"], encoding="utf-8") as f:
                    out[w["path"]] = json.load(f)
            return out
        page, folders = up(self.d), []
        for n in "ab":
            with open(docs, "w", encoding="utf-8") as f:
                json.dump([{"path": p, "data": x, "version": "1"} for p, x in page.items()], f)
            d = os.path.join(self.tmp.name, n)
            self.ok("cloud", "in", docs, "--slug", "s", d=d)
            for i in range(42):
                self.ok("task", "%s %d" % (n, i), d=d)
            folders.append(d)
        writes = [up(d) for d in folders]
        self.assertTrue(all(p.startswith("base/") for w in writes for p in w))
        self.assertFalse(set(writes[0]) & set(writes[1]))
        for w in writes:
            page.update(w)
        with open(docs, "w", encoding="utf-8") as f:
            json.dump([{"path": p, "data": x, "version": "1"} for p, x in page.items()], f)
        with open(os.path.join(self.d, "log", "a.jsonl"), "wb") as f:
            f.write(b'{"torn')
        self.ok("cloud", "in", docs, "--slug", "s")
        self.assertEqual(len(json.loads(self.ok("plan", "--json"))["tasks"]), 87)
        with open(os.path.join(self.d, ".cloud.json"), "w") as f:
            f.write('{"slug": "s", "se')
        self.assertIn("damaged", self.ok("cloud", "status"))

    def test_what_a_field_takes(self):
        self.site()
        self.assertIn("takes one value", self.no("batch", stdin='[{"do":"task","set":{"title":["a"]}}]'))
        self.assertIn("needs a name", self.no("set", "Build", "x:=1"))
        self.assertIn("from 1 to 52", self.no("load", "--weeks", "0"))
        self.assertIn("needs `on`", self.no("batch", stdin='[{"do":"note","text":"a"}]'))
        self.ok("task", "Two\nlines \x1b[31mred", "x:Budget=5k")
        self.assertIn("Two lines [31mred", self.ok("find", "budget"))
        self.assertIn("can't be used", self.no("export", "--out", os.path.join(self.tmp.name, "no", "such", "x.csv")))

    def test_json_everywhere(self):
        self.site()
        for c in (["today"], ["plan"], ["get", "Build"], ["why", "Site"], ["load"], ["find", "copy"], ["check"], ["recent"], ["report"]):
            json.loads(self.ok(*c, "--json"))
        self.assertEqual([x["title"] for x in json.loads(self.ok("why", "Site", "--json"))["chain"]][-1], "Go live")


class Layouts(Base):
    """Made-up rows under the headers these tools really write."""

    def bring(self, text, name="x.csv"):
        p = os.path.join(self.tmp.name, name)
        with open(p, "wb") as f:
            f.write(text if isinstance(text, bytes) else text.encode())
        out = self.ok("import", p)
        self.assertIn("nothing new", self.ok("import", p))
        return out, {t["title"]: t for t in json.loads(self.ok("plan", "--all", "--json"))["tasks"]}

    def test_planner(self):
        _, t = self.bring("Task ID,Task Name,Bucket Name,Progress,Priority,Assigned To,Created By,Created Date,Start Date,Due Date,Is Recurring,Late,Completed Date,Completed By,Completed Checklist Items,Checklist Items,Labels,Description\n"
                          "A1,One,Next,Not started,Important,ben.ode@f.test;chi@f.test,x,3/2/2027,3/2/2027,24/2/2027,false,false,,,,,,Read me\nA2,Two,Now,Completed,Low,Ana,x,3/2/2027,,4/3/2027,false,false,5/12/2026,Ana,,,,\n")
        self.assertEqual([t["One"][k] for k in ("section", "prio", "start", "due", "notes", "owner")], ["Next", "high", "2027-02-03", "2027-02-24", "Read me", "Ben Ode"])
        self.assertEqual([t["Two"]["status"], t["Two"]["done_at"]], ["done", "2026-12-05"])

    def test_clickup(self):
        _, t = self.bring('Task ID,Task Custom ID,Task Name,Task Content,Status,Date Created,Due Date,Due Date Text,Start Date,Start Date Text,Parent ID,Assignees,Priority,List Name,Folder Name,Space Name,Time Estimated,Time Estimated Text\n'
                          'a1,,Billing,Build it,in progress,1,1800000000000,"Friday, January 15th 2027",1799366400000,"1/8/27, 12:00 am",,"[max@f.test, Pat Example]",high,Sprint,Web,Product,57600000,16h\na2,,Tests,,to do,1,,,,,a1,[],normal,Sprint,Web,Product,,\n')
        self.assertEqual([t["Billing"][k] for k in ("due", "start", "days", "status", "owner", "with")], ["2027-01-15", "2027-01-08", 2, "doing", "Max", [{"name": "Pat Example", "share": 100}]])
        self.assertEqual([t["Tests"]["parent"], t["Tests"].get("owner")], [t["Billing"]["id"], None])
        self.assertIn("Sprint", self.ok("plan"))

    def test_jira(self):
        out, t = self.bring("Summary,Issue key,Issue id,Issue Type,Status,Project key,Project name,Priority,Assignee,Created,Updated,Resolved,Due date,Description,Original estimate,Inward issue link (Blocks),Inward issue link (Blocks),Parent\n"
                            "Design,WEB-1,10001,Story,Done,WEB,Website,Highest,Ana,1,1,20/Dec/26 1:00 PM,15/Jan/27 12:00 AM,d,144000,,,\nPhotos,WEB-3,10003,Task,To Do,WEB,Website,Medium,Ana,1,1,,,d,,,,\nBuild,WEB-2,10002,Story,In Review,WEB,Website,Medium,Ben,1,1,,29/Jan/27 12:00 AM,d,28800,WEB-1,WEB-3,\nPart,WEB-4,10004,Sub-task,To Do,WEB,Website,Low,Ben,1,1,,,d,,,,10002\n")
        self.assertEqual([t["Design"]["done_at"], t["Design"]["days"], t["Build"]["due"], t["Build"]["days"]], ["2026-12-20", 5, "2027-01-29", 1])
        self.assertEqual(t["Build"]["after"], [t["Design"]["id"], t["Photos"]["id"]])
        self.assertEqual(t["Part"]["parent"], t["Build"]["id"])
        self.assertIn("In Review", out)

    def test_project_and_smartsheet(self):
        out, t = self.bring(",,WBS,Task Name,Duration,Start,Finish,Predecessors,% Complete,Resource Names\n1,,1,Works,75 days,Mon 1/4/27 8:00 AM,Fri 4/16/27 5:00 PM,,0%,\n2,,1.1,Level,10 days,Mon 1/4/27 8:00 AM,Fri 1/15/27 5:00 PM,,100%,Ana[50%];Ben\n"
                            '3,,1.2,Mark,3 days,Mon 1/18/27 8:00 AM,Wed 1/20/27 5:00 PM,2,30%,Ben\n4,,1.3,Wall,2 wks,Thu 1/21/27 8:00 AM,Wed 2/3/27 5:00 PM,3FS+2 days,0%,\n5,,1.4,Curing,20 edays,Thu 2/4/27 8:00 AM,Wed 2/24/27 5:00 PM,"4,3SS",0%,\n')
        self.assertEqual([t[x]["status"] for x in ("Level", "Mark", "Wall")], ["done", "doing", "todo"])
        self.assertEqual([t["Wall"]["days"], t["Curing"]["lead"], t["Level"]["owner"]], [10, 20, "Ana"])
        self.assertEqual([t["Wall"]["after"], t["Curing"]["after"], t["Wall"]["parent"]], [[t["Mark"]["id"]], [t["Wall"]["id"], t["Mark"]["id"]], t["Works"]["id"]])
        self.assertEqual([t["Wall"]["gap:" + t["Mark"]["id"]], t["Curing"]["gap:" + t["Mark"]["id"]]], ["+2d", "start"])
        self.ok("export", "--out", os.path.join(self.tmp.name, "back.xlsx"))  # and out, and in again somewhere else
        d = os.path.join(self.tmp.name, "other")
        self.ok("init", d=d)
        self.ok("import", os.path.join(self.tmp.name, "back.xlsx"), d=d)
        again = {x["title"]: x for x in json.loads(self.ok("plan", "--all", "--json", d=d))["tasks"]}
        for k in ("days", "lead", "status", "due", "finishes", "owner"):
            self.assertEqual({n: x.get(k) for n, x in again.items()}, {n: x.get(k) for n, x in t.items()}, k)

    def test_notion_and_other_words(self):
        _, t = self.bring("Task name,Status,Assignee,Due,Priority,Parent task,Blocked by,Effort\nWebsite,In progress,Ana,\"January 29, 2027\",High,,,Large\nCopy,Not started,Ana,\"January 11, 2027 \u2192 January 15, 2027\",Low,Website (https://www.notion.so/W-a),,\nBuild,Not started,Ana,,P7,Website (https://www.notion.so/W-a),Copy (https://www.notion.so/C-b),\n")
        self.assertEqual([t["Website"]["due"], t["Copy"]["start"], t["Copy"]["due"], t["Website"]["x:Size"], t["Build"]["x:Priority"]], ["2027-01-29", "2027-01-11", "2027-01-15", "Large", "P7"])
        self.assertEqual([t["Build"]["after"], t["Build"]["parent"]], [[t["Copy"]["id"]], t["Website"]["id"]])
        _, t = self.bring("Aufgabe;Status;F\u00e4llig am;Verantwortlich\nEntwurf;Erledigt;15.01.2027;J\u00f6rg\nBau;In Arbeit;31.01.2027;J\u00f6rg\n", "de.csv")
        self.assertEqual([t["Entwurf"]["status"], t["Bau"]["status"], t["Bau"]["due"], t["Bau"]["owner"]], ["done", "doing", "2027-01-31", "J\u00f6rg"])

    def test_a_backlog_nobody_named(self):
        """A feature list with no "name" column, and priorities of its own."""
        out, t = self.bring("ID,Area,Feature,Description,Priority,Status,Effort,Size\n" + "".join("F-%d,%s,%s,Longer words about it %d,%s,Backlog,%s,2\n" % x for x in ((1, "Billing", "Refunds", 1, "P0", "M"), (2, "Billing", "Invoices by email", 2, "P1", "L"), (3, "Search", "Saved searches", 3, "P2", "S"), (4, "Search", "Typo tolerance", 4, "Low", "S"))))
        self.assertIn("came from 'feature'", out)
        self.assertEqual([(t[x].get("prio"), t[x].get("x:Priority")) for x in ("Refunds", "Invoices by email", "Saved searches", "Typo tolerance")], [("high", "P0"), ("high", "P1"), (None, "P2"), ("low", None)])
        self.assertEqual([t["Refunds"]["x:Area"], t["Refunds"]["notes"], t["Refunds"]["x:Size"]], ["Billing", "Longer words about it 1", "2"])
        _, t = self.bring("Ref,Capability,Owner,Priority\n1,Export to PDF,Ana,P1\n2,Dark theme,Ben,P0\n", "b.csv")
        self.assertEqual(t["Dark theme"]["x:Priority"], "P0")
        long = ["Item %d lets a manager %s, so that nobody has to ask for it again and the numbers agree." % (n, "see every open request in one place " * (3 + n % 12)) for n in range(52)]  # whole sentences under a plain header, short text beside them
        self.assertGreater(sorted(map(len, long))[26], 170)
        out, t = self.bring("Feature,Surface,Priority,Status\n" + "".join('"%s",Screen %d of the app,P%d,Idea\n' % (x, n, n % 3) for n, x in enumerate(long)), "c.csv")
        self.assertIn("came from 'feature'", out)
        self.assertTrue(set(x.replace("  ", " ") for x in long) <= set(t))
        self.assertEqual(t[long[1].replace("  ", " ")]["x:Surface"], "Screen 1 of the app")

    def test_ids_a_spreadsheet_rounded(self):
        _, t = self.bring("Task ID,Name,Section/Column,Projects,Blocked By (Dependencies)\n1.20871E+15,One,Ready,Back,\n1.20871E+15,Two,Ready,Back,One\n")
        self.assertEqual(t["Two"]["after"], [t["One"]["id"]])

    def test_not_a_table(self):
        for n, x in (("a.csv", b""), ("b.csv", bytes(range(256)) * 9), ("c.xls", b"\xd0\xcf\x11\xe0 old"), ("d.xlsx", b"PK no"), ("e.json", b'{"cards":[1],"lists":[]}'), ("f.json", b"[1,2"), ("g.json", b'{"a":1}')):
            p = os.path.join(self.tmp.name, n)
            with open(p, "wb") as f:
                f.write(x)
            self.no("import", p)


class SmallThings(Base):
    """What a new customer tripped over in five weeks of use."""

    def dates(self, k):
        P = T.Plan(self.d, today=DAY)
        F = T.forecast(P.S, P.today)
        return {t["f"]["title"]: t["f"].get("due") if k == "due" else F[t["id"]][k] for t in T.live(P.S, "task")}

    def test_two_more_days(self):
        self.ok("task", "Oak counter", "days=6")
        self.assertIn("days goes from 6 to 8", self.ok("set", "Oak counter", "days+=2"))
        self.ok("set", "Oak counter", "status=doing", "left=3")
        self.assertIn("left goes from 3 to 5", self.ok("set", "Oak counter", "days+=2"))
        self.assertIn("left goes from 5 to 4", self.ok("set", "Oak counter", "left-=1"))
        self.assertIn("days=2", self.no("set", "Oak counter", "days-=30"))
        self.ok("task", "No size")
        self.assertIn("days=5", self.no("set", "No size", "days+=1"))

    def test_both_promises_in_one_batch(self):
        self.ok("project", "Bakery", "due=2027-03-12")
        self.ok("task", "Opening", "project=Bakery", "days=0", "due=2027-03-12")
        steps = [{"do": "set", "ref": "Opening", "set": {"due": "+=2w"}}, {"do": "set", "ref": "Bakery", "set": {"due+": "2w"}}]
        self.assertNotIn("still promised", self.ok("batch", stdin=json.dumps(steps)))
        self.assertIn("Bakery itself is still promised for Fri Mar 26", self.ok("set", "Opening", "due+=1w"))

    def test_move_leaves_the_council_and_the_calendar(self):
        self.ok("project", "Bakery", "due=2027-03-12")
        self.ok("task", "Form", "project=Bakery", "days=1")
        self.ok("done", "Form")
        self.ok("task", "Council", "project=Bakery", "lead=42", "after=Form")
        self.ok("task", "Permit", "project=Bakery", "lead=42", "status=waiting", "begun=2027-01-04")
        self.ok("task", "Site check", "project=Bakery", "every=weekly", "due=2027-01-11")
        self.ok("task", "Paint", "project=Bakery", "days=5")
        before = self.dates("f")
        out = self.ok("move", "Bakery", "+2w", "--promises")
        self.assertIn("comes back by the calendar: Site check", out)
        self.assertIn("under way", out)
        after = self.dates("f")
        for x in ("Council", "Permit", "Site check"):
            self.assertEqual(before[x], after[x], x)
        self.assertGreater(after["Paint"], before["Paint"])

    def test_a_person_who_hands_over_still_owns_the_project(self):
        self.ok("project", "Bakery", "owner=Rob")
        self.ok("task", "Drawings", "project=Bakery", "owner=Rob")
        self.assertIn("Rob still owns the project itself: Bakery", self.ok("move", "Rob", "owner=Femi"))

    def test_a_job_sheet_in_day_and_month(self):
        p = os.path.join(self.tmp.name, "jobs.csv")
        with open(p, "w") as f:
            f.write("What,Who,How long,Where its at,When\nTile,Rob,3 days,nearly,08/01/2027\nCook,Ann,2 weeks,not yet,12/03/2027\n")
        out = self.ok("import", p, "--dry-run")
        self.assertIn("'How long' as days", out)
        self.assertIn("not used for the plan: Where its at", out)
        self.assertIn("--dates day/month", out)
        self.assertNotIn("were read as", self.ok("import", p, "--dates", "day/month").replace("read as days", ""))
        due = self.dates("due")
        self.assertEqual(due, {"Tile": "2027-01-08", "Cook": "2027-03-12"})

    def test_the_import_says_what_it_did(self):
        """A backlog with a percentage beside words of its own, twelve columns, and a plan that an older version had read less of."""
        own = ["Area", "Risk", "Goal", "Proof", "Team", "Wave", "Surface", "Reason"]
        p = os.path.join(self.tmp.name, "backlog.csv")
        with open(p, "w") as f:
            f.write(",".join(["Feature", "Priority", "Percent Complete", "Execution Status"] + own) + "\n")
            for n in range(6):
                f.write(",".join(["A whole sentence about feature %d" % n, "P1", "0%" if n % 2 else "40%", "Not touched" if n % 2 else "Partly there"] + ["%s%d" % (x, n) for x in own]) + "\n")
        with_text = self.ok("import", p, "--map", "Execution Status=x:Execution Status")
        for x in own:
            self.assertIn(x, with_text.split("kept as text beside")[1].split("\n")[0])
        self.assertIn("'Percent Complete' as percent done", with_text)
        self.assertIn("'Priority' as priority", with_text)
        out = self.ok("import", p)
        self.assertIn("6 of them the same as before", out)
        self.assertNotIn("changed in the file", out)
        self.assertIn("Counted as to do: Not touched. Counted as doing, by what else their rows say, such as a percentage: Partly there", out)
        with open(p) as f:
            text = f.read()
        with open(p, "w") as f:
            f.write(text.replace("Partly there", "Half built"))
        self.assertIn("3 of them changed in the file and updated", self.ok("import", p))


class ComesBack(Base):
    """Something that repeats, and when it stops."""

    def rounds(self):
        return [(t["f"].get("due"), T.st(t)) for t in T.live(T.Plan(self.d, today=DAY).S, "task") if t["f"]["title"] == "Site check"]

    def test_it_stops(self):
        out = self.ok("task", "Site check", "every=weekly", "due=2027-01-04", "ends=2027-01-20")
        self.ok("done", "Site check")
        out = self.ok("done", "Site check", day="2027-01-11")
        self.assertIn("until Wed Jan 20", out)
        out = self.ok("done", "Site check", day="2027-01-18")
        self.assertIn("that was the last one", out)
        self.assertEqual(self.rounds(), [("2027-01-04", "done"), ("2027-01-11", "done"), ("2027-01-18", "done")])
        last = [t["id"] for t in T.live(T.Plan(self.d).S, "task")][-1]
        self.assertIn("due Mon Jan 25", self.ok("set", last, "ends=2027-02-01", day="2027-01-19"))
        self.assertEqual(self.rounds()[-1], ("2027-01-25", "todo"))
        self.ok("undo")
        self.assertEqual(len(self.rounds()), 3)

    def test_so_many_times(self):
        self.ok("task", "Site check", "every=monthly", "due=2027-01-31", "ends=4 times")
        t = [t for t in T.live(T.Plan(self.d).S, "task")][0]
        self.assertEqual(t["f"]["ends"], "2027-04-30")
        self.assertIn("this one is the last", self.ok("set", "Site check", "ends=1 time"))
        self.assertIn("2 more after this one, the last due", self.ok("set", "Site check", "ends=3x"))
        self.assertIn("1 is the fewest", self.no("set", "Site check", "ends=0 times"))
        self.assertIn("how often and the first date", self.no("task", "No date", "ends=3 times"))

    def test_what_it_is_not(self):
        self.assertIn("ends=2027-03-12", self.no("task", "Site check", "every=weekly", "due=2027-01-04", "until=2027-03-12"))
        self.assertIn("Say how often", self.no("task", "Paint", "ends=2027-03-12"))
        self.ok("task", "Site check", "every=weekly", "due=2027-01-04", "ends=2027-03-12")
        self.ok("set", "Site check", "every=")
        self.assertNotIn("ends", [t for t in T.live(T.Plan(self.d).S, "task")][0]["f"])

    def test_the_opening_moves(self):
        self.ok("project", "Bakery", "due=2027-03-12")
        self.ok("task", "Opening", "project=Bakery", "days=0", "due=2027-03-12")
        self.ok("task", "Site check", "project=Bakery", "every=weekly", "due=2027-01-04", "ends=2027-03-12")
        self.assertIn("still comes back until Fri Mar 12", self.ok("move", "Bakery", "+2w", "--promises"))
        self.ok("undo")
        out = self.ok("batch", stdin=json.dumps([{"do": "set", "ref": x, "set": {"due+" if x != "Site check" else "ends+": "2w"}} for x in ("Bakery", "Opening", "Site check")]))
        self.assertNotIn("still comes back", out)

    def test_past_the_promise(self):
        self.ok("project", "Bakery", "due=2027-01-08")
        self.ok("task", "Site check", "project=Bakery", "every=weekly", "due=2027-01-04")
        self.assertIn("after Bakery is promised", self.ok("done", "Site check"))

    def test_out_and_in_and_again(self):
        self.ok("project", "Bakery", "due=2027-03-12")
        self.ok("task", "Site check", "project=Bakery", "every=weekly", "due=2027-01-04", "ends=2027-03-12")
        self.assertIn("every week until Fri Mar 12", self.ok("get", "Site check"))
        p, d = os.path.join(self.tmp.name, "e.csv"), os.path.join(self.tmp.name, "two")
        self.ok("export", "--out", p)
        self.ok("init", "--name", "Two", d=d)
        self.ok("import", p, d=d)
        t = T.live(T.Plan(d).S, "task")[0]["f"]
        self.assertEqual((t["every"], t["ends"]), ("1w", "2027-03-12"))
        self.ok("copy", "Bakery", "Dentist", "--due", "2027-04-09")
        self.assertEqual([t["f"]["ends"] for t in T.live(T.Plan(self.d).S, "task")], ["2027-03-12", "2027-04-09"])

    def test_a_promise_on_a_day_nobody_works(self):
        self.ok("project", "Bakery", "due=2027-03-26")
        self.assertIn("'Bakery', Fri Mar 26, a holiday", self.ok("set", "plan", "holidays+=2027-03-26"))
        self.assertIn("'Party', Sat Mar 13.", self.ok("task", "Party", "project=Bakery", "due=2027-03-13"))
        self.assertNotIn("nobody works", self.ok("set", "Party", "owner=Tom"))
        self.assertNotIn("nobody works", self.ok("task", "Paint", "project=Bakery", "due=2027-03-12"))

    def test_one_project_in_a_file(self):
        self.ok("project", "Bakery")
        self.ok("project", "Empty")
        self.ok("task", "Paint", "project=Bakery")
        self.ok("task", "Elsewhere")
        out = self.ok("export", "Bakery")
        self.assertIn("Paint", out)
        self.assertNotIn("Elsewhere", out)
        self.assertIn("Elsewhere", self.ok("export"))
        self.assertIn("nothing in Empty", self.no("export", "Empty"))

    def test_the_report_says_a_late_one_once(self):
        self.ok("project", "Bakery")
        self.ok("task", "Tiles", "project=Bakery", "waiting_on=Alice", "due=2027-01-05")
        out = self.ok("report", "--since", "2027-01-04", day="2027-01-12")
        self.assertEqual(sum(x.startswith("    ") and "Tiles" in x for x in out.splitlines()), 1)

    def test_counts_that_change_say_so(self):
        self.ok("project", "Show", "due=2027-02-12")
        self.assertIn("5 more after this one", self.ok("task", "Fitting", "project=Show", "every=weekly", "due=2027-01-07", "ends=6 times"))
        self.assertIn("4 more after this one", self.ok("set", "Fitting", "due+=1w"))
        self.assertIn("2 more after this one", self.ok("set", "Fitting", "every=2w"))
        self.assertIn("Show is promised", self.ok("set", "Fitting", "ends=2027-06-30"))
        self.ok("task", "Clips", "every=daily", "due=2027-01-04", "ends=2027-01-08")
        self.assertIn("3 more after this one", self.ok("set", "Clips", "ends=2027-01-11", day="2027-01-08"))
        self.assertIn("past the year 2199", self.no("task", "Forever", "every=99m", "due=2027-01-08", "ends=999 times"))

    def test_two_at_once_and_going_on(self):
        self.ok("task", "Site check", "every=weekly", "due=2027-01-04", "ends=2027-01-04")
        self.ok("done", "Site check")
        first = T.live(T.Plan(self.d).S, "task")[0]["id"]
        b = T.Plan(self.d, today=DAY)  # somebody else's later day, written before they saw it was done
        b.put("task", first, {"ends": "2027-01-18"})
        b.save()
        self.assertIn("due Mon Jan 11", self.ok("set", first, "ends=2027-01-18"))
        self.assertIn("The latest is %s~2" % first, self.ok("set", first, "ends=2027-01-25"))
        self.assertIn("is still there as well", self.ok("set", first, "status=todo"))

    def test_taken_up_again_today_is_not_too_late(self):
        self.ok("task", "Clips", "every=weekly", "due=2027-01-05", "ends=2027-01-05")
        self.ok("done", "Clips", day="2027-01-05")
        i = T.live(T.Plan(self.d).S, "task")[0]["id"]
        self.assertIn("due today", self.ok("set", i, "ends=2027-01-31", day="2027-01-12"))

    def test_a_copy_has_as_many(self):
        self.ok("project", "Show", "due=2027-03-12")
        self.ok("task", "Fitting", "project=Show", "every=weekly", "due=2027-01-06", "ends=6 times")
        self.ok("task", "Rent", "project=Show", "every=monthly", "due=2027-01-31", "ends=3 times")
        self.ok("task", "Rehearse", "project=Show", "every=weekly", "due=2027-01-05", "ends=2027-01-19")
        self.ok("done", "Rehearse")
        self.ok("set", "Rehearse", "ends=2027-03-12")
        self.ok("copy", "Show", "Next", "--due", "2027-04-08")
        P = T.Plan(self.d, today=DAY)
        got = {t["f"]["title"]: t for t in T.tasks_of(P.S, P.find("Next", ("project",))["id"])}
        self.assertEqual([T.rounds(P.S, got[x], 0)[0] for x in ("Fitting", "Rent")], [5, 2])
        self.assertEqual(got["Rehearse"]["f"]["ends"], "2027-04-08")

    def test_nothing_noisy(self):
        self.ok("task", "Water plants", "every=weekly", "due=2027-01-04", "ends=2027-03-12")
        self.ok("task", "Pay tax", "due=2027-03-12")
        self.assertNotIn("still comes back", self.ok("set", "Pay tax", "due=2027-03-15"))
        self.ok("task", "Backup", "every=daily", "due=2027-01-08")
        self.assertNotIn("nobody works", self.ok("done", "Backup", day="2027-01-08"))

    def test_the_report_keeps_who_is_waited_for(self):
        self.ok("project", "Shop")
        for n in range(24):
            self.ok("task", "Task %d" % n, "project=Shop", "due=2027-01-05", *(["waiting_on=Al"] if n > 21 else []))
        self.assertEqual(self.ok("report", "--since", "2027-01-04", day="2027-01-20").count("waiting on Al"), 2)


if __name__ == "__main__":
    unittest.main()
