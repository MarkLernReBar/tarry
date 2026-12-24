"""Where two people's work meets: circles through parts, events and leveling, moving headings, the picture of one project."""
import contextlib, io, json, os, random, re, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import tarry as T

DAY = "2027-01-04"  # a Monday
CORE = json.dumps(os.path.join(ROOT, "app", "core.js"))


def node(js, data):
    r = subprocess.run(["node", "-e", "const H=require(%s);const x=JSON.parse(require('fs').readFileSync(0));%s" % (CORE, js)], input=json.dumps(data), capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


class Case(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.d, True)
        self.t("init", "--name", "X", "--person", "Ana Bo", "--person", "Cy Du")

    def t(self, cmd, *args, steps=None, ok=True):
        o, old = io.StringIO(), sys.stdin
        sys.stdin = io.StringIO(json.dumps(steps))
        try:
            with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o):
                rc = T.main([cmd, "--dir", self.d, "--today", DAY, *args])
        finally:
            sys.stdin = old
        self.assertEqual(rc == 0, ok, o.getvalue())
        return o.getvalue()

    def plan(self):
        return T.Plan(self.d, "a", DAY)

    def ends(self):
        P = self.plan()
        F = T.forecast(P.S, P.today)
        return {T.label(t): T.iso(F[t["id"]]["f"]) for t in T.live(P.S, "task")}


class Circles(Case):
    """A heading's links hold its parts too, so a link on it can close a circle that doesn't pass through it."""

    def setUp(self):
        super().setUp()
        self.t("batch", steps=[{"do": "project", "as": "p", "set": {"name": "P"}}, {"do": "task", "as": "h", "set": {"title": "Phase", "project": "$p"}},
                               {"do": "task", "as": "k", "set": {"title": "Kid", "parent": "$h", "days": 2}}, {"do": "task", "set": {"title": "Order", "project": "$p", "after": ["$k"], "days": 2}}])

    def test_script_refuses(self):
        self.assertIn("wait for each other forever", self.t("set", "Phase", "after=Order", ok=False))
        self.assertNotIn("CIRCLE", self.t("today"))

    def test_undo_and_restore_refuse(self):
        tx = re.search(r"saved (\S+)", self.t("set", "Order", "after="))[1]
        self.t("set", "Phase", "after=Order")
        self.assertIn("forever", self.t("undo", tx, ok=False))
        self.t("set", "Phase", "after=")
        self.t("set", "Order", "after=Phase")
        self.t("delete", "Phase")
        self.t("set", "Kid", "after=Order")
        self.assertIn("forever", self.t("restore", "Phase", ok=False))

    @unittest.skipUnless(shutil.which("node"), "Node not installed")
    def test_page_refuses(self):
        P = self.plan()
        i = {T.label(t): t["id"] for t in T.live(P.S, "task")}
        said = node("try{H.change(x[0],[{do:'set',ref:x[1],set:{after:[x[2]]}}],'me',H.num('%s'));console.log('\"saved\"')}catch(e){console.log(JSON.stringify(e.message))}" % DAY, [P.events, i["Phase"], i["Order"]])
        self.assertIn("forever", said)


class Events(Case):
    """An event that is on time keeps the project's promise, whatever comes after it. Only what really comes after it."""

    def party(self, *more, due="2027-01-08"):
        self.t("batch", steps=[{"do": "project", "as": "p", "set": {"name": "Party", "due": due}}, {"do": "task", "as": "e", "set": {"title": "Dinner", "project": "$p", "days": 0, "start": due, "due": due}}]
               + [{"do": "task", "set": dict({"project": "$p"}, **x)} for x in more])

    def test_overlap_is_not_after(self):
        self.party({"title": "Tent", "after": ["$e -3d"], "days": 8}, due="2027-01-20")
        self.assertIn("LATE (promised Wed Jan 20)", self.t("plan"))
        P = self.plan()
        if shutil.which("node"):
            self.assertIsNone(node("const S=H.replay(x),F=H.forecast(S,H.num('%s'));console.log(JSON.stringify(H.kept(S,F,H.live(S,'project')[0])))" % DAY, P.events))

    def test_a_gap_is_after(self):
        self.party({"title": "Thanks", "after": ["$e +2d"], "days": 3})
        self.assertIn("in time for the promised", self.t("plan"))

    def test_level_may_move_what_comes_after(self):
        self.party({"title": "Thanks", "after": ["$e"], "days": 4, "owner": "Ana Bo"}, {"title": "Accounts", "after": ["$e"], "days": 5, "owner": "Ana Bo"})
        self.assertIn("Every promise that holds now still holds", self.t("level", "--apply"))
        self.assertIn("in time for the promised", self.t("plan"))
        self.assertNotIn("!", self.t("load").split("Days of work")[0])

    def test_level_still_guards_what_comes_before(self):
        self.party({"title": "Thanks", "after": ["$e"], "days": 4, "owner": "Ana Bo"}, {"title": "Cook", "days": 3, "owner": "Ana Bo"}, {"title": "Shop", "days": 4, "owner": "Ana Bo"})
        self.assertIn("can't be done without breaking a promise. From Mon Jan 4 to Fri Jan 8", self.t("level"))
        self.t("level", "--apply", ok=False)


class Moves(Case):
    def test_headings(self):
        self.t("batch", steps=[{"do": "project", "as": "p", "set": {"name": "P"}}, {"do": "task", "as": "h", "set": {"title": "Design", "project": "$p"}}, {"do": "task", "set": {"title": "Logo", "parent": "$h"}},
                               {"do": "task", "set": {"title": "Build", "project": "$p", "after": ["$h"], "days": 2}}, {"do": "task", "as": "l", "set": {"title": "Permit", "project": "$p", "lead": 5}}, {"do": "task", "set": {"title": "Form", "parent": "$l", "days": 1}}])
        self.t("move", "P", "+3w")
        e = self.ends()
        self.assertEqual([e[x] for x in ("Design", "Build", "Permit")], ["2027-01-25", "2027-01-27", "2027-01-29"])

    def test_what_somebody_outside_has_stays(self):
        self.t("project", "P")
        self.t("task", "Print", "project=P", "lead=3w", "waiting_on=the printer", "until=2027-01-22")
        self.t("task", "Copy", "project=P", "days=2")
        self.assertIn("under way, so the work goes on as it is: Print", self.t("move", "P", "+3w"))
        self.assertEqual(self.ends(), {"Print": "2027-01-22", "Copy": "2027-01-26"})

    def test_everything_lands_three_weeks_later(self):
        R, t0 = random.Random(3), T.num(DAY)
        for n in range(200):
            ids, d = [], tempfile.mkdtemp(dir=self.d)
            os.mkdir(os.path.join(d, "log"))
            P = T.Plan(d, "a", DAY)
            P.do({"do": "project", "set": {"name": "A"}})
            P.save()
            for j in range(R.randrange(2, 7)):
                f = {"title": "S%d" % j, "project": "A"}
                if R.random() < .7:
                    f[R.choice(["days", "days", "lead"])] = R.choice([1, 2, 5])
                if ids and R.random() < .6:
                    f["after"] = [R.choice(ids) + R.choice(["", " +2d", " +3 calendar days", " -1d", " start", " start +2d"])]
                if ids and R.random() < .25:
                    f["parent"] = R.choice(ids)
                if R.random() < .25:
                    f["start"] = T.iso(t0 + 7 * R.randrange(3) + R.randrange(5))
                if n % 2 and R.random() < .3:
                    f["due"] = T.iso(t0 + 7 * R.randrange(1, 5) + R.randrange(5))
                P = T.Plan(d, "a", DAY)
                try:
                    P.do({"do": "task", "set": f})
                except T.Stop:
                    continue
                P.save()
                ids.append(P.new[0]["id"])
            P = T.Plan(d, "a", DAY)
            F0 = T.forecast(P.S, t0)
            if not any(F0[i]["dated"] for i in ids):
                continue
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(T.main(["move", "A", "+3w", "--dir", d, "--today", DAY] + (["--promises"] if n % 2 else [])), 0)
            F1 = T.forecast(T.Plan(d, "a", DAY).S, t0)
            for i in ids:
                if F0[i]["dated"]:
                    self.assertEqual(F1[i]["f"], F0[i]["f"] + 21, (n, P.S[i]["f"]))


class Undo(Case):
    def test_a_link_somebody_kept_keeps_its_gap(self):
        """Ana links with a gap, Cy adds another link, Ana undoes hers: the list Cy wrote stands, and with it the gap."""
        self.t("project", "P")
        for x in "ABC":
            self.t("task", x, "project=P", "days=3")
        tx = re.search(r"saved (\S+)", self.t("set", "C", "after=A +2d", "--as", "Ana"))[1]
        self.t("set", "C", "after+=B -1d", "--as", "Cy")
        events, before = self.plan().events, self.ends()
        self.assertIn("not undone", self.t("undo", "--as", "Ana"))
        self.assertEqual(self.ends(), before)
        if shutil.which("node"):
            self.assertEqual(node("console.log(JSON.stringify(H.undo(x[0],x[1],'me').events))", [events, tx]), [])
        self.t("undo", "--as", "Cy")
        self.assertIn("after: A +2d", self.t("plan"))


class Copies(Case):
    def test_parts_of_a_promised_task_wait_for_the_new_start(self):
        self.t("batch", steps=[{"do": "project", "as": "p", "set": {"name": "P"}}, {"do": "task", "as": "h", "set": {"title": "Design", "project": "$p", "due": "2027-01-15"}}, {"do": "task", "set": {"title": "Logo", "parent": "$h", "days": 2, "owner": "Ana Bo"}}])
        self.t("copy", "P", "Q", "--start", "2027-02-01")
        P = self.plan()
        F = T.forecast(P.S, P.today)
        self.assertEqual({T.label(t): T.iso(F[t["id"]]["s"]) for t in T.live(P.S, "task") if t["f"].get("start")}, {"Logo": "2027-02-01"})


class Picture(Case):
    @unittest.skipUnless(shutil.which("node"), "Node not installed")
    def test_view_of_one_project_has_the_plans_dates(self):
        """It waits for work in another project, which waits for a third."""
        self.t("batch", steps=[{"do": "project", "as": p, "set": {"name": p}} for p in "abc"] + [{"do": "task", "as": "x", "set": {"title": "Root", "project": "$a", "days": 10}}, {"do": "task", "as": "y", "set": {"title": "Mid", "project": "$b", "days": 5, "after": ["$x"]}},
                               {"do": "task", "set": {"title": "End", "project": "$c", "days": 2, "after": ["$y"]}}, {"do": "task", "set": {"title": "Unrelated", "project": "$a"}}])
        out = os.path.join(self.d, "v.html")
        self.t("view", "c", "--out", out)
        with open(out, encoding="utf-8") as f:
            v = json.loads(re.search(r"window.TARRY_VIEW=(.*?)</script>", f.read(), re.S)[1])
        page = node("const S=H.replay(x.events),F=H.forecast(S,H.num(x.today));console.log(JSON.stringify(Object.fromEntries(H.live(S,'task').map(t=>[H.label(t),H.iso(F.get(t.id).f)]))))", v)
        self.assertEqual(page, {k: d for k, d in self.ends().items() if k != "Unrelated"})
        self.t("view", "c", "--outside", "--out", out)
        with open(out, encoding="utf-8") as f:
            self.assertNotIn('"Mid"', f.read())


if __name__ == "__main__":
    unittest.main()
