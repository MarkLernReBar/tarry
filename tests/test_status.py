"""Statuses of the team's own: each is a kind of the four, and the forecast only ever sees the kind."""
import csv, io, itertools, json, os, random, shutil, subprocess, unittest
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_tarry as B
T = B.T


class Own(B.Base):
    def words(self, *names):
        for n, k in names or (("In review", "doing"), ("With client", "waiting"), ("Ready to ship", "doing")):
            self.ok("status", n, "kind=" + k)

    def order(self):
        return [s["name"] for s in json.loads(self.ok("status", "--json"))]

    def state(self, title):
        t = self.ends(title)
        return t["status"], t.get("word")

    def test_define_rename_move_remove(self):
        self.site()
        self.assertIn("To add your own", self.ok("status"))
        self.words()
        self.assertEqual(self.order(), ["To do", "Doing", "In review", "Ready to ship", "Waiting", "With client", "Done"])
        self.ok("status", "With client", "after=In review")
        self.ok("status", "ready to ship", "before=done", "name=Ready to go")
        self.assertEqual(self.order(), ["To do", "Doing", "In review", "With client", "Waiting", "Ready to go", "Done"])
        self.ok("set", "Copy", "status=in review")
        self.ok("set", "Build", "status=With client")
        self.assertEqual([self.state("Copy"), self.state("Build")], [("doing", "In review"), ("waiting", "With client")])
        self.ok("status", "in review", "name=In QA")  # the task has nothing to rewrite
        self.assertEqual(self.state("Copy"), ("doing", "In QA"))
        self.assertIn("1 task that was in it is now Doing", self.ok("status", "In QA", "--remove"))
        self.assertEqual(self.state("Copy"), ("doing", None))
        self.assertIn("now Ready to go", self.ok("status", "With client", "--remove", "--to", "ready to go"))
        self.assertEqual(self.state("Build"), ("doing", "Ready to go"))
        self.ok("undo")
        self.assertEqual(self.state("Build"), ("waiting", "With client"))
        self.assertIn("With client", self.order())

    def test_refused(self):
        self.site()
        self.words()
        for args, want in ((("Doing", "kind=doing"), "always there"), (("To do", "kind=todo"), "always there"), (("QA",), "needs a kind"), (("QA", "kind=nearly"), "isn't one"), (("In review", "name=With Client"), "already a status"), (("In review", "name=done"), "always there"),
                           (("In review", "after=In review"), "next to itself"), (("Done", "--remove"), "always there"), (("Nope", "--remove"), "status is one of"), (("In review", "--remove", "--to", "In review"), "another one"), (("In review", "color=red"), "takes kind"),
                           (("Q" * 61, "kind=doing"), "60 characters"), (("QA", "kind=doing", "--to", "Doing"), "--to goes with")):
            self.assertIn(want, self.no("status", *args), args)
        self.assertIn("In review", self.no("set", "Copy", "status=in reviw"))
        self.assertIn("Set status", self.no("set", "Copy", "word=x"))

    def test_many_moves_keep_the_order(self):
        names = ["S%d" % n for n in range(12)]
        self.batch(*({"do": "status", "ref": n, "set": {"kind": "doing"}} for n in names))
        want, R = ["To do", "Doing"] + names + ["Waiting", "Done"], random.Random(3)
        steps = []
        for _ in range(400):  # far more than fits between two numbers
            a = R.choice(names)
            b = R.choice([x for x in want if x != a]) if R.random() < .3 else want[1 if want[1] != a else 2]
            side = R.choice(["after", "after", "before"])
            want.remove(a)
            want.insert(want.index(b) + (side == "after"), a)
            steps.append({"do": "status", "ref": a, "set": {side: b}})
        for a, b in (("S1", "S2"), ("S2", "S1")) * 600:  # past the end, for ever
            steps.append({"do": "status", "ref": a, "set": {"after": "Done" if len(steps) == 400 else b}})
        self.batch(*steps)
        for x in ("S1", "S2"):
            want.remove(x)
        self.assertEqual([x for x in self.order() if x not in ("S1", "S2")], want)
        self.assertEqual(self.order()[-2:], ["S1", "S2"])

    def test_kind_changes_take_the_tasks_along(self):
        self.site()
        self.words()
        self.ok("set", "Copy", "status=In review")
        self.ok("status", "In review", "kind=waiting")
        self.assertEqual(self.state("Copy"), ("waiting", "In review"))
        self.ok("undo")
        self.assertEqual(self.state("Copy"), ("doing", "In review"))
        self.ok("status", "In review", "kind=done")
        self.assertEqual((self.state("Copy"), self.ends("Copy")["done_at"]), (("done", "In review"), B.DAY))

    def test_what_changes_the_word(self):
        self.site()
        self.words()
        self.ok("set", "Copy", "status=In review", "left=2")
        self.assertEqual(self.ends("Copy")["begun"], B.DAY)
        self.ok("set", "Copy", "left=1")  # still under way, still in review
        self.assertEqual(self.state("Copy"), ("doing", "In review"))
        self.ok("set", "Copy", "waiting_on=legal")
        self.assertEqual(self.state("Copy"), ("waiting", None))
        self.ok("set", "Copy", "status=With client")
        self.assertIn("With client", self.ok("get", "Copy"))
        self.ok("set", "Copy", "waiting_on=their lawyer")
        self.assertEqual(self.state("Copy"), ("waiting", "With client"))
        self.ok("set", "Copy", "status=waiting")  # the plain one, said outright
        self.assertEqual(self.state("Copy"), ("waiting", None))
        self.words(("Shipped", "done"))
        self.ok("set", "Copy", "status=shipped")
        self.assertIn("already like that", self.ok("done", "Copy"))
        self.assertEqual(self.state("Copy"), ("done", "Shipped"))
        self.ok("task", "Bins", "project=Site", "every=weekly", "due=friday")
        self.assertIn("comes back", self.ok("set", "Bins", "status=Shipped"))
        self.assertNotIn("comes back", self.ok("set", self.ends("Bins")["id"].split("~")[0], "status=done"))

    def test_their_words_win_over_ours(self):
        self.site()
        self.ok("set", "Copy", "status=blocked")
        self.assertEqual(self.state("Copy"), ("waiting", None))
        self.words(("Blocked", "waiting"), ("Backlog", "todo"))
        self.ok("set", "Copy", "status=blocked")
        self.assertEqual(self.state("Copy"), ("waiting", "Blocked"))

    def test_reads(self):
        self.site()
        self.words()
        self.ok("set", "Copy", "status=In review")
        self.ok("set", "Build", "status=With client")
        self.ok("set", "Go live", "status=doing")
        out = self.ok("plan", "--status", "in review")
        self.assertIn("Copy  Priya Nair, In review", out)
        self.assertNotIn("Build ", out)
        out = self.ok("plan", "--status", "doing")  # every status of the kind
        self.assertIn("Copy", out)
        self.assertIn("Go live", out)
        self.assertIn("Nothing is in", self.ok("plan", "--status", "ready to ship"))
        self.assertEqual([t["title"] for t in json.loads(self.ok("plan", "--status", "with client", "--json"))["tasks"]], ["Build"])
        self.assertIn("Build (Site)  Tom Adeyemi, With client", self.ok("today"))
        self.assertNotIn("not written down", self.ok("today"))
        self.assertIn("With client", self.ok("report", "--since", "2027-01-01", day="2027-01-05"))
        self.assertIn("Copy", self.ok("find", "in review"))
        self.assertIn("status=doing, word=In review", self.ok("recent").replace("begun=2027-01-04, ", ""))
        self.assertEqual(json.loads(self.ok("get", "Copy", "--json"))["word"], "In review")
        rows = list(csv.DictReader(io.StringIO(self.ok("export"))))
        self.assertEqual([(r["Status"], r["Status Kind"]) for r in rows], [("In review", "Doing"), ("With client", "Waiting"), ("Doing", "Doing")])

    def test_without_any_nothing_changes(self):
        self.site()
        self.ok("set", "Copy", "status=doing")
        self.ok("done", "Copy")
        for a in (("plan", "--all", "--json"), ("export",), ("recent", "--json"), ("get", "Copy", "--json")):
            out = self.ok(*a)
            for x in ("word", "Status Kind", "statuses"):
                self.assertNotIn(x, out)

    def test_outside_view_keeps_them_in(self):
        self.site()
        self.words()
        self.ok("set", "Copy", "status=With client")
        out = os.path.join(self.tmp.name, "v.html")
        self.ok("view", "Site", "--outside", "--out", out)
        with open(out, encoding="utf-8") as f:
            page = f.read()
        self.assertNotIn('"With client"', page.split("window.TARRY_VIEW=")[1].split("</script>")[0])

    def test_two_people_at_once(self):
        """Every pair of changes made from the same plan, saved in either order: the word and the kind always belong together, and the later change stands whole."""
        self.site()
        self.words(("In review", "doing"), ("Testing", "doing"), ("With client", "waiting"), ("Shipped", "done"))
        moves = [["set", "Copy", "status=" + s] for s in ("todo", "doing", "waiting", "done", "In review", "Testing", "With client", "Shipped")] + [["set", "Copy", "left=2"], ["set", "Copy", "waiting_on=legal"],
                 ["status", "In review", "--remove"], ["status", "In review", "kind=waiting"], ["status", "Testing", "name=QA"], ["undo"]]
        whole = 0
        for start in ("todo", "In review", "With client"):
            base = os.path.join(self.tmp.name, "b" + start)
            shutil.copytree(self.d, base)
            self.ok("set", "Copy", "status=" + start, d=base)
            for a, b in itertools.permutations(moves, 2):
                logs, alone = [], None
                for who, m in (("ana", a), ("ben", b)):
                    d = os.path.join(self.tmp.name, "c")
                    shutil.rmtree(d, True)
                    shutil.copytree(base, d)
                    self.run_(*m, *(() if m == ["undo"] else ("--as", who)), d=d)
                    P = T.Plan(d)
                    logs.append([e for e in P.events])
                    alone = P
                S = T.replay(sorted({(e["tx"], e["n"]): e for x in logs for e in x}.values(), key=lambda e: (e["t"], e["tx"], e["n"])))
                t, u = (next(t for t in T.live(s, "task") if T.label(t) == "Copy") for s in (S, alone.S))
                self.assertEqual(T.stage(S, t)["kind"], T.st(t))
                if a[0] == b[0] == "set" and b[2].startswith("status=") and logs[1][-1]["w"] == "ben":
                    whole += 1
                    self.assertEqual(T.stage(S, t)["id"], T.stage(alone.S, u)["id"], (start, a, b))
        self.assertGreater(whole, 150)

    def test_two_people_add_the_same_one(self):
        logs = []
        for who in ("ana", "ben"):
            d = os.path.join(self.tmp.name, who)
            shutil.copytree(self.d, d)
            self.ok("status", "In review", "kind=doing", "--as", who, d=d)
            self.ok("status", "Only " + who, "kind=doing", "--as", who, d=d)
            logs += [e for e in T.Plan(d).events if e["w"] == who]
        S = T.replay(sorted(T.Plan(self.d).events + logs, key=lambda e: (e["t"], e["tx"], e["n"])))
        self.assertEqual(sorted(s["name"] for s in T.stages(S) if s["id"] not in T.STATUS), ["In review", "Only ana", "Only ben"])

    def test_an_older_page_changes_the_status(self):
        """It writes `status` alone. The word must go, and not come back when the status does."""
        self.site()
        self.words()
        self.ok("set", "Copy", "status=In review")
        i = self.ends("Copy")["id"]
        for n, s in enumerate(("waiting", "doing")):
            with open(os.path.join(self.d, "log", "old.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": "2090-01-0%dT00:00:00.000000Z" % (n + 1), "w": "old", "tx": "old%d" % n, "n": 0, "k": "task", "id": i, "f": {"status": s}}) + "\n")
            self.assertEqual(self.state("Copy"), (s, None))


class Import(B.Base):
    ROWS = "Name,Status,Due date\nCopy,In review,2027-01-10\nBrief,Done,2027-01-02\nBuild,With client,2027-01-20\nPhotos,Working on it,2027-01-20\nAds,Published,2027-01-21\nBlog,Icebox,2027-01-21\n"

    def put(self, text, name="board.csv"):
        p = os.path.join(self.tmp.name, name)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    def got(self):
        return {t["title"]: (t["status"], t.get("word"), t.get("x:Status")) for t in json.loads(self.ok("plan", "--all", "--json"))["tasks"]}

    def test_offered_then_kept(self):
        p = self.put(self.ROWS)
        out = self.ok("import", p, "--dry-run")
        for x in ("--statuses would keep 'In review' as doing (1 task)", "'With client' as waiting", "'Published' as to do (1 task: sounds finished, so please say)", "'Icebox' as to do (1 task: I can't tell"):
            self.assertIn(x, out)
        out = self.ok("import", p, "--statuses", "--kind", "Published=done")
        self.assertIn("'Published' as done (1 task)", out)
        self.assertEqual(self.got(), {"Copy": ("doing", "In review", None), "Brief": ("done", None, None), "Build": ("waiting", "With client", None), "Photos": ("doing", None, None), "Ads": ("done", "Published", None), "Blog": ("todo", "Icebox", None)})
        self.ok("import", self.put("Name,Status,Due\nMore,in review,2027-01-10\n", "two.csv"))  # known by now
        self.assertEqual(self.got()["More"][:2], ("doing", "In review"))
        self.assertIn("nothing new", self.ok("import", p, "--statuses"))

    def test_as_before_when_not_asked(self):
        self.ok("import", self.put(self.ROWS))
        self.assertEqual(self.got()["Copy"], ("todo", None, "In review"))
        self.assertEqual(len(json.loads(self.ok("status", "--json"))), 4)

    def test_never_guesses_done(self):
        import tarry_import as I
        for s in ("Done?", "Almost done", "Not done", "Deployed", "Delivered to client", "Approved", "Client approved", "Cancelled", "Won't do", "Ready to ship", "Waiting to be published", "To be released", "Incomplete", "Signed off", "Live", "Archived", "Launch"):
            self.assertNotEqual(I.guess_kind(T, s)[0], "done", s)
        for s, k in (("In review", "doing"), ("Under review", "doing"), ("Client review", "waiting"), ("With client", "waiting"), ("Ready to ship", "doing"), ("Ready to start", "todo"), ("Not approved yet", "todo"), ("QA", "doing"), ("Backlog", "todo"), ("Awaiting sign-off", "waiting"), ("Unit testing", "doing"), ("To be released", "todo")):
            self.assertEqual(I.guess_kind(T, s), (k, None), s)
        for s in ("Deployed", "Approved", "Cancelled", "Live", "Almost done", "Purple"):
            self.assertTrue(I.guess_kind(T, s)[1], s)

    def test_finished_beats_the_column(self):
        p = self.put("Task ID,Completed At,Name,Section/Column,Due Date,Projects\n1,,Copy,In review,2027-01-10,Site\n2,2026-12-20,Brief,In review,2027-01-10,Site\n3,,Build,With client,2027-01-10,Site\n4,,Test,To do,2027-01-10,Site\n", "asana.csv")
        self.assertIn("look like steps", self.ok("import", p, "--dry-run"))
        self.ok("import", p, "--map", "Section/Column=status", "--statuses")
        self.assertEqual(self.got(), {"Copy": ("doing", "In review", None), "Brief": ("done", None, "In review"), "Build": ("waiting", "With client", None), "Test": ("todo", None, None)})

    def test_trello_lists(self):
        cards = [{"id": "c%d" % n, "name": x, "idList": li, "dueComplete": x == "Four"} for n, (x, li) in enumerate((("One", "a"), ("Two", "b"), ("Three", "c"), ("Four", "a")))]
        p = self.put(json.dumps({"name": "Board", "lists": [{"id": "a", "name": "In Review"}, {"id": "b", "name": "Done"}, {"id": "c", "name": "Doing"}], "cards": cards}), "b.json")
        self.ok("import", p, "--statuses")
        self.assertEqual({k: v[:2] for k, v in self.got().items()}, {"One": ("doing", "In Review"), "Two": ("done", None), "Three": ("doing", None), "Four": ("done", None)})

    def test_out_and_in_again(self):
        self.ok("import", self.put(self.ROWS), "--statuses", "--kind", "In review=waiting", "--kind", "Published=done")
        want, p = self.got(), os.path.join(self.tmp.name, "out.xlsx")
        self.ok("export", "--out", p)
        self.d = os.path.join(self.tmp.name, "again")
        self.ok("init", "--name", "Again")
        self.ok("import", p, "--statuses")
        self.assertEqual(self.got(), want)

    def test_refused(self):
        p = self.put(self.ROWS)
        self.assertIn("--kind takes", self.no("import", p, "--kind", "In review=nearly"))
        self.assertIn("No task in the file", self.no("import", p, "--kind", "Inreview=doing"))


@unittest.skipUnless(shutil.which("node"), "Node not installed")
class Page(B.Base):
    def test_page_and_script_write_the_same(self):
        """The same steps through the page's code and the script's end with the same statuses, words and dates."""
        self.site()
        for n, k in (("In review", "doing"), ("With client", "waiting"), ("Shipped", "done")):
            self.ok("status", n, "kind=" + k)
        P = T.Plan(self.d)
        i, R = self.ends("Copy")["id"], random.Random(5)
        ids = [s["id"] for s in T.stages(P.S)]
        cases = []
        for _ in range(150):
            cases.append([R.choice([{"do": "set", "ref": i, "set": {"status": R.choice(ids + [None])}}, {"do": "set", "ref": i, "set": {"status": R.choice(["in REVIEW", "With client", "todo"]), "days": R.choice([1, 4])}}, {"do": "set", "ref": i, "set": {"left": R.choice([1, 3])}},
                                    {"do": "set", "ref": i, "set": {"waiting_on": R.choice(["x", "y"])}}, {"do": "done", "ref": i}]) for _ in range(5)])
        js = """const H=require(%s),x=JSON.parse(require('fs').readFileSync(0));console.log(JSON.stringify(x.cases.map(c=>{let ev=[...x.events];const f=[];for(const s of c){const r=H.change(ev,[s],'me',x.today);if(r.events.length)f.push(r.events[0].f);ev.push(...r.events)}
        const u=H.undo(ev,ev[ev.length-1].tx,'me');const S=H.replay(ev),t=S.get(x.id);return {f,at:H.stage(S,t).id,put:H.stage(H.replay([...ev,...u.events]),H.replay([...ev,...u.events]).get(x.id)).id}})))""" % json.dumps(os.path.join(B.ROOT, "app", "core.js"))
        r = subprocess.run(["node", "-e", js], input=json.dumps({"events": P.events, "cases": cases, "today": T.num(B.DAY), "id": i}), capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        for c, got in zip(cases, json.loads(r.stdout)):
            f, before = [], None
            P = T.Plan(self.d, None, B.DAY)
            for s in c:
                n, was = len(P.new), T.stage(P.S, P.S[i])["id"]
                P.do(json.loads(json.dumps(s)))
                if len(P.new) > n:
                    f.append(P.new[n]["f"])
                    before = was
            self.assertEqual(got["f"], f, c)
            self.assertEqual(got["at"], T.stage(P.S, P.S[i])["id"])
            self.assertEqual(got["put"], before if before else got["put"], c)


if __name__ == "__main__":
    unittest.main()
