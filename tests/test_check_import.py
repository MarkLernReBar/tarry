"""The third look at moving in: what doubles, what goes missing without a word, and what a hostile file can do. All of it made up."""
import csv, json, os, re, shutil, sys, unittest, zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_tarry
from test_tarry import T
from test_movein import Move

HALL = "Section|Task|Owner|Assignee Email|Start|Due|Blocked by|Status\nPlan|Paint|Ana Ruiz|ana@x.test|2027-01-05|2027-01-08||\nPlan|Tile|Ben Cole, Sam Hill||2027-01-05|2027-01-12|Paint|Doing\nBuild|Lamps|Lena Ott|||||Todo"


class Check(Move):
    def full(self, d=None):
        """Every task in order, with names and places in the list instead of ids, and its forecast."""
        P = T.Plan(d or self.d)
        S, F, xs = P.S, T.forecast(P.S, P.today), T.live(P.S, "task")
        at, out = {x["id"]: n for n, x in enumerate(xs)}, []
        for x in xs:
            f = {("gap:%s" % at.get(k[4:]) if k[:4] == "gap:" else k): v for k, v in x["f"].items()}
            for k, how in (("owner", lambda i: T.label(S[i])), ("project", lambda i: T.label(S[i])), ("parent", at.get), ("after", lambda v: [at.get(i) for i in v]), ("with", lambda v: [[T.label(S[i]), n] for i, n in v])):
                if k in f:
                    f[k] = how(f[k])
            f["word"] = T.word(S, x)
            out.append(dict(f, finish=F[x["id"]]["f"], start_=F[x["id"]]["s"]))
        return out

    def fill(self):
        self.ok("status", "In review", "kind=doing")
        self.ok("status", "Signed off", "kind=done")
        self.ok("project", "Lumen, Inc. - Website")
        self.ok("project", "Hall")
        on = "project=Lumen, Inc. - Website"
        self.ok("task", "Copy, twice", on, "owner=Lena; Sam 50%", "days=5", "section=Plan", "prio=high", "notes=one\ntwo", "x:Budget=1200", "x:Priority=P0", "x:Owner=Dana, on the client's side", "x:Estimate=8")
        self.ok("task", "Plaster", on, "days=3", "status=doing", "begun=2027-01-04", "left=2")
        self.ok("task", "Paint", on, "days=2", "after=Plaster +2 calendar days")
        self.ok("task", "Review", on, "status=in review", "days=1", "after=Paint start +5d; Copy, twice")
        self.ok("task", "Printer", on, "lead=3w", "waiting_on=the printer", "until=2027-02-10", "x:Status=odd")
        self.ok("task", "Weekly", on, "every=2w", "due=2027-01-11", "after=Printer")
        self.ok("done", "Weekly")
        self.ok("task", "Part", on, "parent=Review", "days=0.5", "after=Weekly +1d")
        self.ok("task", "Paint", "project=Hall", "days=0", "due=2027-03-01", "after=Lumen, Inc. - Website / Part")
        self.ok("task", "=SUM(A1)", "project=Hall", "status=signed off", "notes=-dash")
        self.ok("task", "+44 a; b", "project=Hall", "days=1")
        self.ok("task", "Last", "project=Hall", "after=%s -1d" % self.id_of("+44 a; b"))
        self.ok("note", "Plaster", "Mind the damp")

    def id_of(self, title):
        return next(t["id"] for t in T.live(T.Plan(self.d).S, "task") if t["f"]["title"] == title)

    def test_our_own_export_into_an_empty_plan(self):
        self.fill()
        before = self.full()
        for ext in ("csv", "xlsx"):
            p, d = os.path.join(self.tmp.name, "out." + ext), os.path.join(self.tmp.name, ext)
            self.ok("export", "--out", p)
            self.ok("init", d=d)
            out = self.ok("import", p, d=d)
            after = self.full(d)
            self.assertIn("Mind the damp", next(t for t in after if t["title"] == "Plaster").pop("x:Comments"))
            for t in before:
                if t.get("status") == "done":
                    t.pop("every", None)  # the next one has it
            self.assertEqual(before, after)
            self.assertNotIn("on the client", " ".join(T.label(x) for x in T.live(T.Plan(d).S, "person")))
            self.assertNotIn("to look at", out)
            self.assertIn("nothing new", self.ok("import", p, d=d))

    def test_our_own_export_back_into_its_plan(self):
        self.fill()
        self.ok("task", "Loose")
        before = self.full()
        for ext in ("csv", "xlsx"):
            p = os.path.join(self.tmp.name, "out." + ext)
            self.ok("export", "--out", p)
            out = self.ok("import", p)
            self.assertIn("nothing new", out)
            self.assertIn("written by this plan", out)
            self.assertNotIn("to look at", out)
            self.assertEqual(self.full(), before)
        p = os.path.join(self.tmp.name, "out.csv")
        self.ok("export", "--out", p)
        with open(p, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        n, title = rows[0].index("Days"), rows[0].index("Name")
        next(r for r in rows if r[title] == "Plaster")[n] = "9"
        rows.append(["", "By hand"] + [""] * (len(rows[0]) - 2))
        with open(p, "w", encoding="utf-8", newline="") as f:
            csv.writer(f).writerows(rows)
        out = self.ok("import", p)
        self.assertIn("1 task brought in", out)
        self.assertIn("'Plaster': days is not the same here and in the file; left as it is here (the file says 9)", out)
        self.assertEqual(self.full()[:len(before)], before)

    def test_our_export_filled_in_by_hand(self):
        rows = "Task ID|Name|Status|Status Kind|Waiting Until|Days Left|Repeats\nt_abcdefghj|One|Waiting|Waiting|soon|a few|now and then\nt_abcdefghk|Two|Doing|Doing||1.5|every 2 weeks"
        out = self.ok("import", self.put("o.csv", rows))
        self.assertIn("3 things to look at", out)
        self.assertEqual([self.task("One")[k] for k in ("x:Waiting Until", "x:Days Left", "x:Repeats")], ["soon", "a few", "now and then"])
        self.assertEqual((self.task("Two")["left"], self.task("Two")["every"]), (1.5, "2w"))

    def test_repeats_that_wait_for_each_other(self):
        self.ok("task", "Report", "every=2w", "due=2027-01-11")
        self.ok("task", "Brief", "due=2027-01-12")
        self.ok("task", "Invoice", "every=2w", "due=2027-01-13", "after=Report; Brief")
        self.ok("done", "Invoice")  # the next one waits for the next report, which isn't there yet
        p = os.path.join(self.tmp.name, "out.csv")
        self.ok("export", "--out", p)
        out = self.ok("import", p)
        self.assertIn("nothing new", out)
        self.assertNotIn("to look at", out)

    def test_an_update_that_was_undone_comes_in_again(self):
        p = self.put("hall.csv", HALL)
        self.ok("import", p)
        self.put("hall.csv", HALL.replace("2027-01-12", "2027-01-20"))
        for _ in range(2):
            self.assertIn("1 of them changed in the file", self.ok("import", p))
            self.assertEqual(self.task("Tile")["due"], "2027-01-20")
            self.ok("undo")
            self.assertEqual(self.task("Tile")["due"], "2027-01-12")

    def test_two_people_bring_the_same_file_in(self):
        """Each in a copy of the folder, as with git. The logs are put together after."""
        p, other = self.put("hall.csv", HALL), os.path.join(self.tmp.name, "other")
        shutil.copytree(self.d, other)
        self.ok("import", p, "--as", "Al")
        self.ok("import", p, "--as", "Bo", d=other)
        shutil.copy(os.path.join(other, "log", "bo.jsonl"), os.path.join(self.d, "log"))
        self.assertEqual(self.state()[2], ["Ana Ruiz", "Ben Cole", "Lena Ott", "Priya Nair", "Sam Hill", "Tom Adeyemi"])
        self.assertIn("nothing new", self.ok("import", p))
        self.assertEqual(self.task("Tile")["owner"], "Ben Cole")

    def test_people_renamed_or_gone_here(self):
        p = self.put("hall.csv", HALL)
        self.ok("import", p)
        self.ok("set", "Lena Ott", "name=Lena Hale")
        self.ok("delete", "Ben Cole")
        self.assertIn("nothing new", self.ok("import", p))
        self.put("hall.csv", HALL + "\nBuild|Rail|Lena Ott|||||")
        out = self.ok("import", p)
        self.assertIn("read 'Lena Ott' as Lena Hale", out)
        self.assertEqual(self.task("Rail")["owner"], "Lena Hale")

    def test_two_sams(self):
        """A first name that two people have is nobody in particular, wherever in the file it stands, and the same file again changes nothing."""
        p = self.put("p.csv", "Task|Owner|Status\na|Sam|\nb|Sam Hill|\nc|Sam Ortiz|\nd|Sam|")
        self.assertIn("Which Sam?", self.ok("import", p))
        self.assertEqual([self.task(x).get("owner") for x in "abcd"], [None, "Sam Hill", "Sam Ortiz", None])
        self.assertEqual(self.task("a")["x:Owner"], "Sam")
        self.assertIn("nothing new", self.ok("import", p))

    def test_same_name_two_addresses(self):
        p = self.put("p.csv", "Task|Owner|Email|Status\na|Ana Ruiz|ana@x.test|\nb|Ana Ruiz|ana@y.test|\nc|A. Ruiz|ana@x.test|")
        self.ok("import", p)
        S = T.Plan(self.d).S
        who = {t["f"]["title"]: S[t["f"]["owner"]]["f"]["email"] for t in T.live(S, "task")}
        self.assertEqual(who, {"a": "ana@x.test", "b": "ana@y.test", "c": "ana@x.test"})
        self.assertIn("nothing new", self.ok("import", p))

    def test_two_people_once_read_as_one(self):
        """0.4.2 read "Kim & Lee" as one person. The same file now: Kim, and Lee helps."""
        p = self.put("p.csv", "Task|Owner|Status\na|Kim & Lee|\nb|Kim|")
        self.ok("person", "Kim & Lee")
        self.ok("import", p)
        self.assertEqual(self.task("a")["owner"], "Kim")
        self.assertEqual(self.task("b")["owner"], "Kim")

    def test_what_goes_with_a_change_made_here(self):
        p = self.put("hall.csv", HALL)
        self.ok("import", p)
        self.ok("set", "Tile", "status=waiting", "waiting_on=the shop")
        self.ok("set", "Paint", "due=2027-01-06")
        self.put("hall.csv", HALL.replace("Doing", "Done").replace("2027-01-05|2027-01-08", "2027-01-19|2027-01-22"))
        out = self.ok("import", p)
        self.assertNotIn("done_at", self.task("Tile"))  # waiting, and finished on a day
        self.assertEqual((self.task("Paint")["start"], self.task("Paint")["due"]), ("2027-01-05", "2027-01-06"))
        self.assertIn("start after it is due", out)

    def test_a_deleted_project_is_not_made_again_for_a_task_that_moved(self):
        p = self.put("hall.csv", HALL)
        self.ok("import", p)
        self.ok("project", "Other")
        self.ok("set", "Paint", "project=Other")
        self.ok("delete", "hall")
        self.ok("import", p)
        self.assertEqual(self.state()[1], ["Other"])

    def test_completion_days_still_to_come(self):
        """In a plan somebody made by hand, "Completion date" is when it should be finished."""
        out = self.ok("import", self.put("plan.csv", "Task|Owner|Start date|Completion date\nDig|Al|2026-11-02|2026-12-01\nPour|Al|2027-02-01|2027-03-01\nFrame|Bo|2027-03-02|2027-04-01"))
        self.assertIn("days still to come under 'Completion date'", out)
        self.assertEqual([(self.task(t).get("status"), self.task(t).get("due")) for t in ("Dig", "Pour", "Frame")], [(None, "2026-12-01"), (None, "2027-03-01"), (None, "2027-04-01")])
        rows = "\n".join("T%d|2026-12-0%d|Done" % (n, n) for n in range(1, 9))
        out = self.ok("import", self.put("done.csv", "Task|Completed on|Status\n" + rows + "\nTypo|2062-12-01|"))
        self.assertIn("finished on a day still to come, so not counted as finished: Typo", out)
        self.assertEqual((self.task("T1")["done_at"], self.task("Typo").get("status")), ("2026-12-01", None))

    def test_finished_or_not_is_never_silent(self):
        out = self.ok("import", self.put("d.csv", "Task|Done|Owner\na|DONE!|Al\nb|Almost done|Al\nc|no|Al\nd|x|Al"))
        self.assertEqual([self.task(x).get("status") for x in "abcd"], ["done", None, None, "done"])
        self.assertIn("counted as not: Almost done", out)
        out = self.ok("import", self.put("e.csv", "Task|Completed At|Status\ne|2026-12-01|In progress"))
        self.assertIn("though the status says otherwise: 'e' (In progress)", out)
        self.assertEqual(self.task("e")["x:Status"], "In progress")

    def test_a_second_column_for_a_blank_first_one_is_told(self):
        out = self.ok("import", self.put("o.csv", "Task|Assignee|Owner|Status\na|Ana|Boss|\nb||Boss|"))
        self.assertIn("'Owner' for a blank 'Assignee'", out)

    def test_control_characters_from_everywhere(self):
        self.ok("import", self.put("esc.csv", "Name|Section|Owner|Projects|Due|Cost\x1b[31m\nOne\x1b[2J|S\x1b[2J|An\x1b[2Ja|P\x1b]0;x\x07|soo\x1bn|5\n|x\x1b[2J|Zed|||"))
        board = {"name": "Bo\x1bard", "lists": [{"id": "l", "name": "L\x1b[2J"}], "members": [{"id": "m", "fullName": "Zo\x1be"}], "cards": [{"id": "c1", "name": "Card", "idList": "l", "idMembers": ["m"]}],
                 "actions": [{"id": "a", "type": "commentCard", "date": "2026-12-01T10:00:00Z", "data": {"card": {"id": "c1"}, "text": "hi\x1b[2J"}, "memberCreator": {"fullName": "Q\x1b"}}]}
        self.ok("import", self.put("b.json", json.dumps(board).encode()))
        self.assertNotRegex(json.dumps(T.Plan(self.d).events), r"\\u00(?:1b|07)")

    def test_long_text_is_cut_and_said(self):
        out = self.ok("import", self.put("l.csv", "Name|Notes|Spec\nBig|%s|%s" % ("n" * 25000, "s" * 6000)))
        self.assertIn("the end is cut off: the notes of 'Big', Spec of 'Big'", out)

    def test_old_encodings_are_said(self):
        self.assertIn("isn't saved as UTF-8", self.ok("import", self.put("c.csv", "Name;Status\nCaf\u00e9;Done\n".encode("cp1252"))))

    def test_a_document_type_is_refused_wherever_it_is(self):
        ents = "<!DOCTYPE a [<!ENTITY a0 '0123456789'>%s]>" % "".join("<!ENTITY a%d '%s'>" % (i, ("&a%d;" % (i - 1)) * 10) for i in range(1, 6))
        cell = lambda v: '<c t="inlineStr"><is><t>%s</t></is></c>' % v
        body = '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1">%s%s</row><row r="2">%s%s</row></sheetData></worksheet>' % tuple(map(cell, ("Name", "Status", "&a5;", "Done")))
        for data in (ents + body, "<!--" + "x" * 3000 + "-->" + ents + body, ('<?xml version="1.0" encoding="UTF-16"?>' + ents + body).encode("utf-16")):
            p = os.path.join(self.tmp.name, "x.xlsx")
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("xl/worksheets/sheet1.xml", data)
            self.assertIn("not opened", self.no("import", p))

    def test_what_a_client_sees_of_a_plan_that_came_in(self):
        self.fill()
        p, d = os.path.join(self.tmp.name, "out.xlsx"), os.path.join(self.tmp.name, "e")
        self.ok("export", "--out", p)
        self.ok("init", d=d)
        self.ok("import", p, d=d)
        o = os.path.join(self.tmp.name, "v.html")
        self.ok("view", "Lumen", "--outside", "--out", o, d=d)
        with open(o, encoding="utf-8") as f:
            shown = re.search(r"window\.TARRY_VIEW=(.*?)</script>", f.read(), re.S)[1]
        for x in ("Lena", "Sam", "Dana", "1200", "P0", "damp", "printer", "one\\n", "In review", "x:", "SUM", "+2"):
            self.assertNotIn(x, shown)


if __name__ == "__main__":
    unittest.main()
