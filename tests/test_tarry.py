import contextlib, io, json, os, sys, tempfile, unittest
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
        self.assertIn("2 days to spare (was 9)", out)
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
