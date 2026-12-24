"""Moving in: undo an import and import again, one file with several projects, indented parts, won deals from a sister plugin, and one task for each source. All of it made up."""
import copy, json, os, re, sys, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_tarry
from test_tarry import T
from test_shapes import book, comma, table
import tarry_import as I


class Move(test_tarry.Base):
    def put(self, name, rows):
        p = os.path.join(self.tmp.name, name)
        with open(p, "wb") as f:
            f.write(rows if isinstance(rows, bytes) else comma(table(rows) if isinstance(rows, str) else rows))
        return p

    def state(self):
        """{title: fields with names instead of ids} of what is live, projects and people beside it."""
        S = T.Plan(self.d).S
        name = lambda i: T.label(S[i]) if i in S and not S[i]["f"].get("deleted") else None
        tasks = [dict(t["f"], id=t["id"], **{k: name(t["f"][k]) for k in ("owner", "parent", "project") if k in t["f"]}) for t in T.live(S, "task")]
        return tasks, sorted(T.label(p) for p in T.live(S, "project")), sorted(T.label(p) for p in T.live(S, "person")), [n["f"]["text"] for n in T.live(S, "note")]

    def task(self, title):
        return next(t for t in self.state()[0] if t["title"] == title)


class Again(Move):
    FILE = "Section|Task|Owner|Assignee Email|Due|Blocked by\nPlan|Paint|Ana Ruiz|ana@x.test|2027-01-08|\nPlan|Tile|Ben Cole||2027-01-12|Paint\nBuild|Lamps|Ana Ruiz|ana@x.test||"

    def test_undo_and_again_brings_everything_back(self):
        p = self.put("hall.csv", self.FILE)
        self.ok("import", p)
        before = self.state()
        for _ in range(3):
            self.ok("undo")
            self.assertEqual(self.state()[:2], ([], []))
            self.assertEqual(self.state()[2], ["Priya Nair", "Tom Adeyemi"])
            out = self.ok("import", p)
            self.assertIn("3 tasks brought in", out)
            self.assertIn("3 tasks are back", out)
            self.assertEqual(self.state(), before)  # the same people too, not new ones of the same name
            self.assertIn("nothing new", self.ok("import", p))

    def test_an_undone_undo_is_still_no_deletion(self):
        p = self.put("hall.csv", self.FILE)
        self.ok("import", p)
        before = self.state()
        self.ok("undo")
        for _ in range(2):  # back, and gone once more, by undoing the undoing
            self.ok("undo", T.Plan(self.d).events[-1]["tx"])
        self.assertEqual(self.state()[0], [])
        self.ok("import", p)
        self.assertEqual(self.state(), before)

    def test_what_somebody_deleted_stays_deleted(self):
        p = self.put("hall.csv", self.FILE)
        self.ok("import", p)
        self.ok("delete", "Lamps")
        out = self.ok("import", p)
        self.assertIn("1 task was deleted here on purpose, so not brought back: Lamps. To have one back: restore \"Lamps\"", out)
        self.assertIn("nothing new", out)
        self.ok("undo", next(e["tx"] for e in T.Plan(self.d).events if e.get("src")))  # the import itself
        out = self.ok("import", p)
        self.assertIn("2 tasks brought in, 1 already here, 1 of them deleted here and left deleted", out)
        self.assertEqual(sorted(t["title"] for t in self.state()[0]), ["Paint", "Tile"])
        self.ok("restore", "Lamps")
        self.assertEqual(self.task("Lamps")["owner"], "Ana Ruiz")

    def test_a_deleted_project_stays_deleted_and_comes_back_whole(self):
        p = self.put("hall.csv", self.FILE)
        self.ok("import", p)
        self.ok("delete", "hall")
        out = self.ok("import", p)
        self.assertIn("3 tasks were deleted here on purpose", out)
        self.assertIn('restore "hall", which brings back the project with its tasks', out)
        self.assertEqual(self.state()[:2], ([], []))
        self.ok("restore", "hall")
        self.assertEqual(len(self.state()[0]), 3)
        self.assertIn("nothing new", self.ok("import", p))

    def test_restore_after_an_undone_import_has_its_owners_and_only_its_tasks(self):
        self.ok("import", self.put("two.csv", "Task|Owner|Project\nPaint|Ana Ruiz|Hall\nSing|Ben Cole|Choir"))
        self.ok("undo")
        self.ok("restore", "Hall")
        tasks, projects, people, _ = self.state()
        self.assertEqual([(t["title"], t["owner"]) for t in tasks], [("Paint", "Ana Ruiz")])
        self.assertEqual((projects, "Ana Ruiz" in people, "Ben Cole" in people), (["Hall"], True, False))

    def test_a_person_deleted_on_purpose_is_not_restored(self):
        self.ok("import", self.put("hall.csv", self.FILE))
        self.ok("delete", "Ben Cole")
        self.ok("delete", "hall")
        self.ok("restore", "hall")
        self.assertIsNone(self.task("Tile")["owner"])

    def test_a_mended_file_after_an_undo(self):
        self.ok("import", self.put("hall.csv", self.FILE))
        self.ok("undo")
        self.ok("import", self.put("hall.csv", self.FILE.replace("Ben Cole", "Chi Okafor").replace("2027-01-12", "2027-01-13")))
        self.assertEqual([self.task("Tile")[k] for k in ("owner", "due")], ["Chi Okafor", "2027-01-13"])
        self.assertNotIn("Ben Cole", self.state()[2])

    def test_a_renamed_project_keeps_its_name(self):
        p = self.put("hall.csv", self.FILE)
        self.ok("import", p)
        self.ok("set", "hall", "name=The big hall")
        self.assertIn("nothing new", self.ok("import", p))
        self.assertEqual(self.state()[1], ["The big hall"])

    def test_comments_come_back(self):
        wb = book(("board", table("Board|\nThis month|\nName|Owner|Item ID (auto generated)\nPaint|Ana|9912345678")), ("updates", table("Item ID|Item Name|User|Update Content\n9912345678|Paint|Ana|Use the pale one")))
        p = self.put("b.xlsx", wb)
        self.ok("import", p)
        self.assertEqual(self.state()[3], ["Use the pale one"])
        self.ok("undo")
        self.assertEqual(self.state()[3], [])
        self.assertIn("with 1 comment", self.ok("import", p))
        self.assertEqual(self.state()[3], ["Use the pale one"])

    def test_it_is_saved_before_anything_is_said(self):
        import contextlib, io

        class Shut(io.StringIO):
            def write(self, s):
                raise BrokenPipeError
        with contextlib.redirect_stdout(Shut()):
            T.main(["import", "--dir", self.d, self.put("hall.csv", self.FILE)])
            sys.stdout.close()  # what main put in its place
        self.assertEqual(len(self.state()[0]), 3)


ASANA = "Task ID|Name|Section/Column|Assignee|Projects|Parent task\n"


class Several(Move):
    def where(self):
        S = T.Plan(self.d).S
        return {t["f"].get("x:n") or t["id"]: t for t in T.live(S, "task")}

    def nested(self, rows):
        """Rows of (own number, name, project, parent's name, the number of its true parent)."""
        out = [["Task ID", "Name", "Section/Column", "Projects", "Parent task", "n"]] + [["12080000000%05d" % i, t, "Design" if pr else "", pr, up, str(i)] for i, t, pr, up, _ in rows]
        said = self.ok("import", self.put("all.csv", out))
        by = self.where()
        for i, t, pr, up, true in rows:
            got = by[str(i)]["f"]
            self.assertEqual(got.get("parent"), by[str(true)]["id"] if true else None, (i, t))
            root = next(r for r in rows if r[0] == i)
            while root[4]:
                root = next(r for r in rows if r[0] == root[4])
            self.assertEqual(T.label(T.Plan(self.d).S[got["project"]]), root[2], (i, t))
        return said

    def test_parts_go_to_their_own_client_and_so_do_their_parts(self):
        rows, n = [], 0
        for c in ("Larch", "Birch", "Cedar"):
            rows += [(n + 1, "Homepage", c, "", 0), (n + 2, "Draft", "", "Homepage", n + 1), (n + 3, "Words", "", "Draft", n + 2), (n + 4, "Check", "", "Words", n + 3), (n + 5, "Pictures", "", "Homepage", n + 1),
                     (n + 6, "Launch", c, "", 0), (n + 7, "Draft", "", "Launch", n + 6), (n + 8, "Words", "", "Draft", n + 7), (n + 9, "Launch", "", "Launch", n + 6), (n + 10, "Party", "", "Launch", n + 6)]
            n += 10
        self.assertNotIn("nearest one above", self.nested(rows))

    def test_it_says_when_it_can_only_guess(self):
        out = self.ok("import", self.put("all.csv", ASANA + "120800000000001|Homepage|A|Ana|Larch|\n120800000000002|Homepage|A|Ana|Birch|\n120800000000003|Launch|A|Ana|Birch|\n120800000000004|Hero||Ana||Homepage"))
        self.assertIn("each went under the nearest one above it", out)
        self.assertIn("'Hero' under 'Homepage' in Birch", out)
        self.assertEqual(self.task("Hero")["project"], "Birch")

    def test_a_part_with_a_project_of_its_own_finds_the_parent_there(self):
        out = self.ok("import", self.put("all.csv", ASANA + "120800000000001|Homepage|A|Ana|Larch|\n120800000000002|Homepage|A|Ana|Birch|\n120800000000003|Hero||Ana|Larch|Homepage"))
        self.assertNotIn("nearest one above", out)
        S = T.Plan(self.d).S
        hero = next(t for t in T.live(S, "task") if T.label(t) == "Hero")
        self.assertEqual([S[S[hero["f"]["parent"]]["f"]["project"]]["f"]["name"], self.task("Hero")["project"]], ["Larch", "Larch"])

    def test_part_of_a_part_in_a_file_with_one_project(self):
        self.ok("import", self.put("c.csv", [["Task ID", "Name", "Projects", "Parent task"], ["120800000000001", "Homepage", "Lumen, Inc. - Website", ""], ["120800000000002", "Hero", "", "Homepage"], ["120800000000003", "Picture", "", "Hero"]]))
        self.assertEqual({t["project"] for t in self.state()[0]}, {"Lumen, Inc. - Website"})
        self.assertEqual(self.task("Picture")["parent"], "Hero")

    def test_a_circle_of_parents_ends(self):
        self.ok("import", self.put("x.csv", ASANA + "120800000000001|One|||Larch|Two\n120800000000002|Two||||One\n120800000000003|Three||||Three"))
        self.assertEqual(len(self.state()[0]), 3)

    def test_a_task_in_several_projects(self):
        rows = [["Task ID", "Name", "Section/Column", "Projects"], ["120800000000001", "Kickoff", "Start", "Larch"], ["120800000000002", "Shared upgrade", "Build", "Larch, Birch"], ["120800000000003", "Kickoff", "Start", "Birch"], ["120800000000004", "Photos", "Build", "Lumen, Inc."]]
        out = self.ok("import", self.put("all.csv", rows))
        self.assertIn("'Shared upgrade' in Larch (there also in Birch)", out)
        self.assertNotIn("'Photos' in", out)
        self.assertEqual(self.state()[1], ["Birch", "Larch", "Lumen, Inc."])
        self.assertEqual(self.task("Shared upgrade")["x:Projects"], "Larch, Birch")

    def test_a_file_for_each_project_leaves_a_shared_task_where_it_is(self):
        head = [["Task ID", "Name", "Section/Column", "Projects"]]
        a = self.put("larch.csv", head + [["120800000000001", "Kickoff", "Start", "Larch"], ["120800000000002", "Shared upgrade", "Build", "Larch, Birch"]])
        b = self.put("birch.csv", head + [["120800000000003", "Opening", "Start", "Birch"], ["120800000000002", "Shared upgrade", "Later", "Larch, Birch"]])
        self.ok("import", a)
        out = self.ok("import", b)
        self.assertIn("1 task brought in, 1 already here", out)
        self.assertIn("'Shared upgrade' in Larch (there also in Birch)", out)
        for p in (a, b):
            self.assertIn("nothing new", self.ok("import", p))
        self.assertEqual([self.task("Shared upgrade")[k] for k in ("project", "section")], ["Larch", "Build"])


class Sheets(Move):
    def test_monday_groups_when_empty_rows_are_missing(self):
        head = ["Name", "Subitems", "Owner", "Status", "Effort (hrs)", "Item ID (auto generated)"]
        rows = [["Social"], ["What the team runs"], []]
        for g, group in enumerate(("January", "Spring event", "Backlog")):
            rows += [[group], head]
            for i in range(3):
                rows.append(["Post %d%d" % (g, i), "Draft, Check" if i == 2 else "", "Ana", "Done" if i else "", 4, str(7712340000 + 10 * g + i)])
                if i == 2:
                    rows += [["Subitems", "Name", "Owner", "Status", "Item ID (auto generated)"], ["", "Draft", "Ana", "", str(8812340000 + 10 * g)], ["", "Check", "Ben", "", str(8812340001 + 10 * g)]]
            rows += [["", "", "", "", 12], []]
        for gaps in (False, True):
            for sums in (True, False):
                d = os.path.join(self.tmp.name, "p%d%d" % (gaps, sums))
                self.ok("init", d=d)
                use = [r for r in rows if (r or not gaps) and (sums or r[:1] != [""] or r[1])]
                if gaps:  # the rows are numbered without a hole, so nothing in the file shows that one is missing
                    use = [r for r in use if any(r)]
                out = self.ok("import", self.put("m.xlsx", book(("social", use), gaps=gaps)), d=d)
                S = T.Plan(d).S
                got = [(t["f"].get("section"), T.label(t)) for t in T.live(S, "task") if "parent" not in t["f"]]
                self.assertEqual(sorted(got), sorted((g, "Post %d%d" % (n, i)) for n, g in enumerate(("January", "Spring event", "Backlog")) for i in range(3)), (gaps, sums))
                self.assertEqual(len(T.live(S, "task")), 15)
                self.assertNotIn("no header", out)

    KITCHEN = [["Task", "Owner", "Due"], ["Kitchen", "Ana", "2027-02-01"], ["  Units", "Ana", "2027-01-20"], ["    Order units", "Ben", "2027-01-10"], ["    Fit units", "Ben", "2027-01-19"], ["  Paint", "Ana", "2027-01-28"], ["Garden", "", ""], ["  Turf", "Ben", "2027-03-01"], ["Roof", "Ana", "2027-03-05"]]
    PARTS = {"Kitchen": None, "Units": "Kitchen", "Order units": "Units", "Fit units": "Units", "Paint": "Kitchen", "Garden": None, "Turf": "Garden", "Roof": None}

    def test_parts_shown_by_blanks_in_front(self):
        p = self.put("house.csv", self.KITCHEN)
        out = self.ok("import", p)
        self.assertEqual({t["title"]: t.get("parent") for t in self.state()[0]}, self.PARTS)
        self.assertIn("set in from the left, so read as parts of the task above: 5 rows", out)
        self.assertIn("nothing new", self.ok("import", p))

    def test_parts_shown_by_excels_own_indent(self):
        wb = book(("house", [[c.strip() for c in r] for r in self.KITCHEN]))
        p = os.path.join(self.tmp.name, "house.xlsx")
        import io
        with zipfile.ZipFile(io.BytesIO(wb)) as a, zipfile.ZipFile(p, "w") as b:
            for n in a.namelist():
                x = a.read(n).decode()
                if n.endswith("styles.xml"):
                    x = x.replace('<xf numFmtId="170"/>', '<xf numFmtId="170"/><xf numFmtId="0"><alignment horizontal="left" indent="1"/></xf><xf numFmtId="0"><alignment indent="2"/></xf>')
                if n.endswith("sheet1.xml"):
                    for i, r in enumerate(self.KITCHEN, 1):
                        deep = (len(r[0]) - len(r[0].lstrip())) // 2
                        x = x.replace('<c r="A%d" ' % i, '<c r="A%d" s="%d" ' % (i, 4 + deep)) if deep else x
                b.writestr(n, x)
        self.ok("import", p)
        self.assertEqual({t["title"]: t.get("parent") for t in self.state()[0]}, self.PARTS)

    def test_one_stray_blank_is_no_indent(self):
        out = self.ok("import", self.put("a.csv", [["Task", "Owner"], ["Paint", "Ana"], [" Tile", "Ben"], ["Lamps", "Ben"]]))
        self.assertNotIn("set in", out)
        self.assertFalse([t for t in self.state()[0] if t.get("parent")])


DEAL = {"format": "handoff/1", "from": "ichabod", "at": "2027-01-03T18:00:00Z", "made_up": {"x": 1}, "deals": [
    {"id": "d1", "link": "horseman:deal_1", "name": "Depot refit", "account": "Larch Freight", "status": "won", "stage": "signed", "amount": 41000, "currency": "USD", "close": "2027-01-18", "owner": "Sam Ortiz", "owner_email": "sam@example.com", "colour": "red",
     "people": [{"name": "Dana Reyes", "email": "dana@example.com", "role": "Operations lead"}], "facts": {"problem": "Quotes take two days", "go_live": "before Easter"}, "because": {"facts.problem": {"text": "It takes us two days", "who": "Dana Reyes", "source": "ichabod:call_31"}},
     "log": [{"id": "ichabod:call_%d" % n, "kind": "call", "at": "2026-12-%02dT15:00:00Z" % n, "text": "Talk %d" % n} for n in range(20, 28)],
     "tasks": [{"id": "ichabod:call_31/1", "title": "Send the invoice for $41,000", "due": "2027-01-22", "owner": "Sam Ortiz"}, {"id": "ichabod:call_31/2", "title": "List the sites", "due": "2027-01-08", "owner": "Dana Reyes"}, {"id": "ichabod:call_31/3", "title": "Sign", "done": "2026-12-30"}, {"id": "ichabod:call_31/4", "title": "Walk the depot"}]},
    {"id": "d2", "name": "Yard lights", "account": "Birch Ltd", "status": "open", "amount": 5}, {"id": "d3", "name": "Fence", "status": "lost"}, {"name": "Gate"}]}


class Deals(Move):
    def file(self, d, name="deals.json"):
        return self.put(name, json.dumps(d).encode())

    def events(self):
        return len(T.Plan(self.d).events)

    def test_the_file_horseman_writes(self):
        """The shape its own command wrote, made-up deal: someone who asked to be left alone, and the day it had been expected."""
        d = {"format": "handoff/1", "from": "horseman", "at": "2027-01-04T20:46:31Z", "deals": [{"link": "horseman:deal_2k", "name": "Hartley rollout", "account": "Hartley Haulage", "status": "won", "stage": "won",
             "amount": 26000, "currency": "USD", "close": "2027-01-04", "owner": "Ana Ruiz", "facts": {"close_date": "2026-12-22", "problem": "Phoned in by hand"},
             "people": [{"name": "Dana Reyes", "email": "dana@hartleyhaulage.example"}, {"name": "Lou Finch", "do_not_contact": True, "role": "Fleet Manager"}],
             "tasks": [{"id": "horseman:task_h4", "title": "Send the one-pager", "due": "2027-01-08", "owner": "Ana Ruiz"}]}]}
        p = self.file(d)
        out = self.ok("import", p)
        self.assertIn("nobody should write to: Lou Finch", out)
        note = self.state()[3][0]
        note = note if isinstance(note, str) else json.dumps(note)
        self.assertIn("Lou Finch, Fleet Manager, asked not to be contacted", note)
        self.assertNotIn("close_date", note)
        again = self.ok("import", p)
        self.assertIn("nobody should write to: Lou Finch", again)
        self.assertIn("nothing new", again)

    def test_a_won_deal_becomes_a_project_once(self):
        p, n = self.file(DEAL), self.events()
        dry = self.ok("import", p, "--dry-run")
        self.assertEqual(self.events(), n)
        for x in ("1 new project, 3 new tasks", "left out, because they aren't won: 1 open, 1 lost, 1 without a status", "new project: Depot refit (Larch Freight)", "new task: Walk the depot", "left out, done already: 1 task", "NOTHING SAVED"):
            self.assertIn(x, dry)
        self.assertEqual(dry.replace("NOTHING SAVED: this was a rehearsal\n", ""), re.sub("saved tx_.*\n", "", self.ok("import", p)))
        tasks, projects, people, notes = self.state()
        self.assertEqual((projects, len(tasks), len(notes)), (["Depot refit (Larch Freight)"], 3, 1))
        self.assertEqual(people, ["Priya Nair", "Sam Ortiz", "Tom Adeyemi"])  # the customer's people are not on the team
        S = T.Plan(self.d).S
        pr = T.live(S, "project")[0]["f"]
        self.assertEqual((pr["x:Deal"], pr["x:Deal id"], pr["x:Work can start"]), ("horseman:deal_1", "ichabod:d1", "2027-01-18"))
        self.assertFalse({"due", "owner"} & set(pr))
        n = self.events()
        self.assertIn("nothing new", self.ok("import", p))
        self.assertEqual(self.events(), n)

    def test_no_deadline_is_made_up_and_the_close_is_only_a_start(self):
        out = self.ok("import", self.file(DEAL))
        self.assertRegex(out, r"no deadline was given for Depot refit \(Larch Freight\), though the deal says go_live: before Easter\. What was promised\? Then: set pr_\w+ due=")
        t = {t["title"]: t for t in self.state()[0]}
        self.assertEqual((t["Walk the depot"].get("due"), t["Walk the depot"]["start"]), (None, "2027-01-18"))
        self.assertEqual((t["List the sites"]["due"], t["List the sites"].get("start")), ("2027-01-08", None))  # promised before the close: not held back by it
        self.assertEqual((t["List the sites"].get("owner"), t["List the sites"]["x:Owner"]), (None, "Dana Reyes, on the client's side"))
        self.ok("set", "Depot refit", "due=2027-03-01")
        out = self.ok("import", self.file(DEAL))
        self.assertNotIn("no deadline", out)
        self.assertIn("nothing new", out)

    def test_the_note_says_where_it_came_from(self):
        self.ok("import", self.file(DEAL))
        note = self.state()[3][0]
        for x in ("From the deal, by ichabod, 2027-01-03", '- problem: Quotes take two days ("It takes us two days", Dana Reyes, ichabod:call_31)', "- Dana Reyes, Operations lead", "- 2026-12-27 call: Talk 27 (ichabod:call_27)"):
            self.assertIn(x, note)
        self.assertEqual(note.count("Talk"), 5)
        self.assertNotIn("41", note.replace("ichabod", ""))
        self.assertNotIn("dana@", note)

    def test_no_money_and_no_customer_on_the_page_for_a_client(self):
        d = copy.deepcopy(DEAL)
        d["deals"][0].update(name="Depot refit, 41k")
        d["deals"][0]["facts"]["budget"] = "41,000 at most"
        self.ok("import", self.file(d))
        self.assertEqual(self.task("Send the invoice for (sum)")["notes"], "Send the invoice for $41,000")
        out = os.path.join(self.tmp.name, "v.html")
        self.ok("view", "Depot refit", "--outside", "--out", out)
        with open(out, encoding="utf-8") as f:
            h = f.read()
        data = h[h.index("window.TARRY_VIEW="):h.index("</script>", h.index("window.TARRY_VIEW="))]
        self.assertIn("Walk the depot", data)
        for x in ("41,000", "41000", "41k", "Dana", "Sam Ortiz", "horseman:", "Quotes take"):
            self.assertNotIn(x, data)

    def test_sums_in_a_name(self):
        for text, amount, want in (("Pay 10,000 EUR deposit", 0, "Pay (sum) deposit"), ("Send $41,000, then call.", 0, "Send (sum), then call."), ("Order 41 trucks", 41000, "Order 41 trucks"), ("Plan 2027", 2027, "Plan 2027"), ("Bill 41 000 for 40 sites", 41000, "Bill (sum) for 40 sites"),
                                   ("Pay \u00a35k by 5 May", 0, "Pay (sum) by 5 May"), ("Seat 410000", 41000, "Seat 410000"), ("Ring 555-0100", 100, "Ring 555-0100")):
            self.assertEqual(I.no_money(text, amount, "USD"), want)

    def test_a_newer_file_adds_and_never_doubles_or_clears(self):
        self.ok("import", self.file(DEAL))
        self.ok("set", "List the sites", "due=2027-01-11")
        self.ok("set", "Depot refit", "name=Larch depot")
        d = copy.deepcopy(DEAL)
        x = d["deals"][0]
        d["from"], d["at"] = "horseman", "2027-01-05T09:00:00Z"  # the CRM sends the same deal, and knows less about it
        x.update(id="deal_1", name="Depot refit and yard", close="2027-01-25")
        x["facts"] = {"approver": "Lee Park, CFO"}
        del x["people"], x["because"]
        x["log"] = x["log"][-1:] + [{"id": "horseman:act_1", "kind": "note", "at": "2027-01-04T12:00:00Z", "text": "Signed"}]
        x["tasks"] = [{"id": "ichabod:call_31/1", "title": "Send the invoice for $41,000", "due": "2027-01-26", "owner": "Sam Ortiz"}, {"id": "ichabod:call_31/2", "title": "List the sites", "due": "2027-01-09", "owner": "Dana Reyes"}, {"id": "ichabod:call_31/4", "title": "Walk the depot", "done": "2027-01-03"}, {"id": "horseman:act_2", "title": "Book the lift"}]
        out = self.ok("import", self.file(d, "newer.json"))
        self.assertIn("0 new projects, 1 new task", out)
        self.assertRegex(out, "'Send the invoice for \\(sum\\)': due was 2027-01-22, now 2027-01-26")
        self.assertIn("'List the sites': due was changed here and in the file; left as it is here, 2027-01-11 (the file says 2027-01-09)", out)
        tasks, projects, _, notes = self.state()
        self.assertEqual((projects, len(tasks), len(notes)), (["Larch depot"], 4, 2))
        self.assertEqual(self.task("Walk the depot")["status"], "done")
        self.assertIn("approver: Lee Park, CFO", notes[1])
        self.assertIn("Signed", notes[1])
        for x in ("Talk", "Dana"):  # said before
            self.assertNotIn(x, notes[1])
        for p in ("newer.json", "deals.json", "newer.json"):  # and in any order after that no second project, task or note
            self.ok("import", os.path.join(self.tmp.name, p))
            self.assertEqual([len(z) for z in self.state()], [4, 1, 3, 2])

    def test_a_link_that_came_later(self):
        d = copy.deepcopy(DEAL)
        del d["deals"][0]["link"]
        self.ok("import", self.file(d))
        self.ok("import", self.file(DEAL))
        f = T.live(T.Plan(self.d).S, "project")[0]["f"]
        self.assertEqual((f["x:Deal"], f["x:Deal id"]), ("horseman:deal_1", "ichabod:d1"))
        self.assertIn("nothing new", self.ok("import", self.file(d)))  # known by its own id, and keeps the link
        d = copy.deepcopy(DEAL)
        d["from"] = "horseman"
        del d["deals"][0]["id"]
        self.assertIn("nothing new", self.ok("import", self.file(d)))

    def test_only_a_name(self):
        d = {"format": "handoff/1", "deals": [{"name": "Fence", "status": "Won"}]}
        self.ok("import", self.file(d))
        self.assertIn("nothing new", self.ok("import", self.file(d)))
        self.assertEqual(self.state()[1], ["Fence"])

    def test_a_project_of_that_name_is_asked_about(self):
        self.ok("project", "Depot refit")
        out = self.ok("import", self.file(DEAL))
        self.assertIn("isn't tied to a deal. The same thing?", out)
        self.assertIn("nothing new", out)
        self.assertIn("tied to: Depot refit", self.ok("import", self.file(DEAL), "--project", "Depot refit"))
        self.assertEqual((self.state()[1], len(self.state()[0])), (["Depot refit"], 3))
        self.assertIn("nothing new", self.ok("import", self.file(DEAL)))

    def test_two_deals_of_one_name(self):
        d = copy.deepcopy(DEAL)
        d["deals"] = [{"link": "horseman:a", "name": "Renewal", "account": "Larch", "status": "won"}, {"link": "horseman:b", "name": "Renewal", "account": "Larch", "status": "won"}]
        for _ in range(2):
            self.ok("import", self.file(d))
            self.assertEqual(self.state()[1], ["Renewal (Larch)", "Renewal (Larch) 2"])
        self.assertIn("nothing new", self.ok("import", self.file(d)))

    def test_undo_and_again_and_what_was_deleted(self):
        p = self.file(DEAL)
        self.ok("import", p)
        before = self.state()
        self.ok("undo")
        self.assertEqual([len(x) for x in self.state()], [0, 0, 2, 0])
        self.ok("import", p)
        self.assertEqual(self.state(), before)
        self.ok("delete", "Walk the depot")
        out = self.ok("import", p)
        self.assertIn("'Walk the depot' was deleted here on purpose", out)
        self.assertIn("nothing new", out)
        self.ok("delete", "Depot refit")
        out = self.ok("import", p)
        self.assertIn("somebody deleted it, so it was not made again", out)
        self.assertIn("nothing new", out)

    def test_a_deal_that_is_no_longer_won(self):
        self.ok("import", self.file(DEAL))
        d = copy.deepcopy(DEAL)
        d["deals"][0]["status"] = "lost"
        out = self.ok("import", self.file(d))
        self.assertIn("'Depot refit' is 'lost' in this file, and has a project here", out)
        self.assertIn("nothing new", out)

    def test_what_it_refuses(self):
        for f in ("handoff/2", "handoff/1.1", "handoff"):
            self.assertIn("reads handoff/1", self.no("import", self.file(dict(DEAL, format=f))))
        self.assertIn("no list of deals", self.no("import", self.file({"format": "handoff/1"})))
        self.assertIn("aren't won: 1 open", self.ok("import", self.file({"format": "handoff/1", "deals": [{"name": "A", "status": "open"}]})))
        self.assertEqual(self.state()[1], [])

    def test_a_file_full_of_nonsense(self):
        bad = [None, 3, "x", [], {}, [None], {"name": None}, True, "\x1b[31m red\nFacts:\n- owner: me"]
        for k in ("name", "account", "link", "id", "amount", "currency", "close", "owner", "owner_email", "people", "facts", "because", "log", "tasks", "status"):
            for n, v in enumerate(bad):
                d = copy.deepcopy(DEAL)
                d["deals"][0][k] = v
                code, out, err = self.run_("import", self.file(d), "--dry-run")
                self.assertEqual(code, 0, (k, v, err))
                self.assertNotIn("\x1b", out)
        for k in ("title", "id", "due", "owner", "done"):
            for v in bad:
                d = copy.deepcopy(DEAL)
                d["deals"][0]["tasks"][0][k] = v
                self.assertEqual(self.run_("import", self.file(d), "--dry-run")[0], 0, (k, v))

    def test_one_call_about_two_deals(self):
        d = copy.deepcopy(DEAL)
        d["deals"].append(dict(copy.deepcopy(d["deals"][0]), id="d9", link="horseman:deal_9", name="Second yard"))
        out = self.ok("import", self.file(d))
        self.assertIn("'Walk the depot' is in Depot refit (Larch Freight) already, and stays there", out)
        self.assertEqual([len(x) for x in self.state()], [3, 2, 3, 2])
        self.assertIn("nothing new", self.ok("import", self.file(d)))


class Source(test_tarry.Base):
    def test_one_task_for_each_source(self):
        self.ok("task", "Fix the sign", "--source", "tally-9")
        err = self.no("task", "Mend the sign", "--source", "tally-9")
        self.assertIn("tally-9 has come in already: Fix the sign", err)
        two = lambda *xs, **k: json.dumps([{"do": "task", "source": s, "set": {"title": t}} for t, s in xs])
        self.assertIn("step 2: tally-9 has come in already", self.no("batch", stdin=two(("New one", "tally-10"), ("Again", "tally-9"))))
        self.assertIn("step 2: tally-11 has come in already", self.no("batch", stdin=two(("One", "tally-11"), ("Two", "tally-11"))))
        self.ok("batch", stdin=two(("One", "tally-11"), ("Two", "tally-12")))
        self.ok("done", "Fix the sign")
        self.assertIn(", done.", self.no("task", "Third", "--source", "tally-9"))
        self.ok("delete", "One")
        self.assertIn(", deleted since.", self.no("task", "Fourth", "--source", "tally-11"))
        self.ok("task", "On purpose", "--source", "tally-9", "--force")
        self.ok("task", "Undone", "--source", "tally-13")
        self.ok("undo")
        self.ok("task", "Undone and sent again", "--source", "tally-13")

    def test_where_many_came_from(self):
        for s in ("Kickoff on 5 May", "standup-2027-01-05", "https://docs.test/d/19", "kickoff"):
            self.ok("task", "First from " + s, "--source", s)
            self.ok("task", "Second from " + s, "--source", s)

    def test_a_deals_task_counts_too(self):
        p = os.path.join(self.tmp.name, "d.json")
        with open(p, "w") as f:
            json.dump(DEAL, f)
        self.ok("import", p)
        self.assertIn("has come in already: Walk the depot", self.no("task", "Walk it", "--source", "ichabod:call_31/4"))


if __name__ == "__main__":
    unittest.main()
