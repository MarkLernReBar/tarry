"""Spreadsheets as people really keep them. Each shape says what must come out before it is brought in.

The header rows are copied from public templates and exports (Google Sheets, Smartsheet, Notion, Asana, monday.com, Trello, Jira, Online Gantt, Content Marketing Institute); every row under them is made up.
Beside its own expectations, every shape is checked for three things: nothing in the file goes missing without a word, the same file again changes nothing, and nothing falls over.
"""
import csv, io, json, os, re, sys, unittest, zipfile
from xml.sax.saxutils import escape
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_tarry
from test_tarry import T
SHAPES = {}


def shape(name, data, want, says=(), file="plan.csv", loses=(), head=1, change=None, never=()):
    """want: {title: {field: value}}, exactly these tasks. says: patterns the output must hold. loses: cells that may go without a word. head: rows that are header or heading above it."""
    SHAPES[name] = dict(data=data, want=want, says=[says] if isinstance(says, str) else says, file=file, loses=loses, head=head, change=change, never=never)


def table(text, sep="|"):
    return [[c.strip().replace("\\n", "\n") for c in r.split(sep)] for r in text.strip("\n").split("\n")]


def comma(rows, d=",", enc="utf-8"):
    f = io.StringIO(newline="")
    csv.writer(f, delimiter=d).writerows(rows)
    return f.getvalue().encode(enc)


class V:
    """A cell that isn't plain text: date, time or percentage number, a formula with its last answer, an error."""
    def __init__(self, kind, v, shown=None):
        self.kind, self.v, self.shown = kind, v, shown


def book(*sheets, base1904=False, strict=False, gaps=False):
    """An .xlsx file. A sheet is (name, rows) or (name, rows, merged ranges) or (name, rows, merged ranges, "hidden")."""
    main = "http://purl.oclc.org/ooxml/spreadsheetml/main" if strict else "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    f = io.BytesIO()

    def col(n):
        return (col(n // 26 - 1) if n > 25 else "") + chr(65 + n % 26)

    def cell(i, j, v):
        at = 'r="%s%d"' % (col(j), i)
        if v is None or v == "":
            return ""
        if isinstance(v, bool):
            return '<c %s t="b"><v>%d</v></c>' % (at, v)
        if isinstance(v, (int, float)):
            return "<c %s><v>%r</v></c>" % (at, v)
        if isinstance(v, V):
            if v.kind == "formula":
                return "<c %s%s><f>%s</f>%s</c>" % (at, ' t="str"' if isinstance(v.shown, str) else "", escape(v.v), "" if v.shown is None else "<v>%s</v>" % escape(str(v.shown)))
            if v.kind == "error":
                return '<c %s t="e"><v>%s</v></c>' % (at, v.v)
            return '<c %s s="%d"><v>%r</v></c>' % (at, {"date": 1, "time": 2, "percent": 3, "daymonth": 4}[v.kind], v.v)
        return '<c %s t="inlineStr"><is><t xml:space="preserve">%s</t></is></c>' % (at, escape(v))
    with zipfile.ZipFile(f, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="%s" xmlns:r="%s"><workbookPr%s/><sheets>%s</sheets></workbook>' % (main, rel, ' date1904="1"' if base1904 else "", "".join('<sheet name="%s" sheetId="%d" r:id="rId%d"%s/>' % (escape(s[0]), n, n, ' state="hidden"' if s[3:] else "") for n, s in enumerate(sheets, 1))))
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">%s</Relationships>' % "".join('<Relationship Id="rId%d" Type="%s/worksheet" Target="worksheets/sheet%d.xml"/>' % (n, rel, n) for n in range(1, len(sheets) + 1)))
        z.writestr("xl/styles.xml", '<styleSheet xmlns="%s"><numFmts count="1"><numFmt numFmtId="170" formatCode="d\\ mmm"/></numFmts><cellXfs count="5">%s</cellXfs></styleSheet>' % (main, "".join('<xf numFmtId="%d"/>' % n for n in (0, 14, 20, 9, 170))))
        for n, s in enumerate(sheets, 1):
            body = "".join('<row r="%d">%s</row>' % (i, "".join(cell(i, j, v) for j, v in enumerate(r))) for i, r in enumerate(s[1], 1) if any(r) or not gaps)
            z.writestr("xl/worksheets/sheet%d.xml" % n, '<worksheet xmlns="%s"><sheetData>%s</sheetData>%s</worksheet>' % (main, body, "<mergeCells>%s</mergeCells>" % "".join('<mergeCell ref="%s"/>' % x for x in s[2]) if len(s) > 2 and s[2] else ""))
    return f.getvalue()


def grid(text):
    """Rows for a workbook, with numbers as numbers."""
    return [[int(c) if re.match(r"^\d+$", c) else c for c in r] for r in table(text)]


D = lambda n: V("date", n)  # 46391 is 4 January 2027
ANA, BEN, CHI = "Ana Ruiz", "Ben Cole", "Chi Okafor"

# ---- lists of work
LONG = ["Item %d lets a manager see every open request in one place, so that nobody has to ask for it again and the numbers agree everywhere" % n for n in range(6)]
shape("feature backlog, sentences under Feature", [["Feature", "Surface", "Priority", "Status"]] + [[x, "Screen %d" % n, "P%d" % (n % 3), "Idea"] for n, x in enumerate(LONG)],
      {x: {"prio": "high" if n % 3 < 2 else None, "x:Priority": "P%d" % (n % 3), "x:Surface": "Screen %d" % n, "x:Status": "Idea"} for n, x in enumerate(LONG)}, "came from 'feature'")
shape("bug tracker", table("""
Bug ID|Date Found|Title|Module|Priority|Severity|Environment|Steps to Reproduce|Actual Result|Expected Result|Status|Assigned To|Evidence Link|Resolution Notes
B-1|2026-12-01|Login loops|Auth|High|Major|Prod|1. Open\\n2. Sign in|Loops|Signs in|Open|Ana Ruiz|https://x.test/1|
B-2|2026-12-03|Total is wrong|Billing|Low|Minor|Test|Add two items|3|2|Fixed|Ben Cole||Rounded twice"""),
      {"Login loops": {"owner": ANA, "due": None, "prio": "high", "status": None, "x:Date Found": "2026-12-01"}, "Total is wrong": {"status": "done", "prio": "low", "x:Severity": "Minor"}}, change=("Open", "In progress", "Login loops", "status", "doing"))
shape("bug list, short description", table("""
#| Reported Date| Reported By| Severity [P0-P5]| Status| Assigned To| Short Description| Expected Results| Actual Results| Steps to Reproduce
1|02-01-2027|Chi Okafor|P1|Open|Ana Ruiz|Menu overlaps the logo|Beside it|On top of it|Open on a phone
2|13-01-2027|Chi Okafor|P3|Closed|Ben Cole|Slow search|1s|9s|Search for a"""),
      {"Menu overlaps the logo": {"owner": ANA, "due": None, "x:Reported By": CHI}, "Slow search": {"owner": BEN, "status": "done"}}, "short description")
shape("user stories", table("""
ID|User Story|Acceptance Criteria|Story Points|Sprint|Owner|Status
US-1|As a buyer, I want to save my cart, so that I can finish later|Cart is there after signing in|5|Sprint 3|Ana Ruiz|In progress
US-2|As an admin, I want to export orders, so that I can check them|A CSV downloads|3|Sprint 3|Ben Cole|To do"""),
      {"As a buyer, I want to save my cart, so that I can finish later": {"status": "doing", "days": None, "x:Story Points": "5"}, "As an admin, I want to export orders, so that I can check them": {"owner": BEN}})
shape("sprint backlog, hours in the header", table("""
Title|Status|Assignee|Epic|Estimate (h)|Story Points|Definition of Done
Set up the queue|Done|[Ana]|Core|8|3|Runs on staging
Retry failed jobs|In Progress|[Ben]|Core|12|5|Tested"""), {"Set up the queue": {"days": 1, "status": "done", "owner": "Ana"}, "Retry failed jobs": {"days": 1.5, "status": "doing", "x:Epic": "Core", "x:Story Points": "5"}})
shape("jira template for a sprint", table("""
Issue id|Issue Type|Summary|Epic Name|Epic Link|Description|Priority|Story Points|Status|Assignee|Reporter|Components|Sprint|Labels
1|Epic|Checkout|Checkout||All of it|High||To Do|||Web|Sprint 1|
2|Story|Pay by card||Checkout|Card form|High|5|In Progress|Ana Ruiz|Chi Okafor|Web|Sprint 1|pay"""), {"Checkout": {"prio": "high"}, "Pay by card": {"owner": ANA, "status": "doing", "x:Sprint": "Sprint 1", "x:Reporter": CHI}})
shape("priority as a number or a word", table("""
Task|Priority|Owner
Alpha|1|Ana
Beta|Must have|Ana
Gamma|3|Ana"""), {"Alpha": {"x:Priority": "1"}, "Beta": {"x:Priority": "Must have"}, "Gamma": {"prio": None, "x:Priority": "3"}})
shape("a board drawn as columns", table("""
To Do|In Progress|Done
Write brief|Draw logo|Book room
Call printer||Pay deposit"""), {"Write brief": {"status": None}, "Call printer": {}, "Draw logo": {"status": "doing"}, "Book room": {"status": "done"}, "Pay deposit": {"status": "done"}}, "one column per status")
shape("one column of tasks", table("""
Tasks
Buy cups
Book the van"""), {"Buy cups": {}, "Book the van": {}})
shape("name is a person", table("""
Name|Task|Needed by
Ana Ruiz|Bring chairs|2027-02-01
Ana Ruiz|Bring speakers|2027-02-02
Ben Cole|Print signs|2027-02-01"""), {"Bring chairs": {"owner": ANA, "due": "2027-02-01"}, "Bring speakers": {"owner": ANA}, "Print signs": {"owner": BEN}}, "'Name' as owner")

# ---- events and calendars
shape("run of show", table("""
Spring gala: run of show|||||
|||||
Time|Duration|Segment|Owner|Location|Audio cues|Notes
18:00|0:30|Doors open|Ana Ruiz|Foyer|Playlist A|
18:30|0:10|Welcome|Ben Cole|Main hall|Mic 1|Two minutes at most
18:40|1:20|Dinner|Ana Ruiz|Main hall||"""), {"Doors open": {"x:Time": "18:00", "days": 0.062, "owner": ANA, "project": "Spring gala: run of show"}, "Welcome": {"notes": "Two minutes at most"}, "Dinner": {"x:Location": "Main hall"}}, head=3)
shape("run sheet with clock cells", book(("Run sheet", [["Start", "End", "Activity", "Lead", "Location"], [V("time", 0.375), V("time", 0.4375), "Load in", "Ana Ruiz", "Dock"], [V("time", 0.4375), V("time", 0.5), "Sound check", "Ben Cole", "Hall"]])),
      {"Load in": {"start": None, "due": None, "x:Start": "09:00", "x:End": "10:30", "owner": ANA}, "Sound check": {"x:End": "12:00"}}, file="run.xlsx")
shape("run sheet, minutes in the header", table("""
Start time|Duration (min)|Session|Speaker
09:00|45|Opening|Ana Ruiz
09:45|15|Break|
10:00|45|Panel|Ben Cole
10:45|15|Break|"""), {"Opening": {"days": 0.094, "x:Speaker": ANA, "x:Start time": "09:00"}, "Break": {"days": 0.031}, "Panel": {}, "Break ": {}})
shape("editorial calendar template, mostly empty", table("""
Thanks for checking out this editorial calendar template! Make a copy to edit it.||||||
Publish Date|Author|Headline|Status|Call to Action|Category|Notes
||||||
2/6/2027|Ana Ruiz|Ten ways to save|Draft|Subscribe|How-to|
2/17/2027||||||
2/18/2027|Ben Cole|What we learned|Published||Story|Ran long
2/19/2027||||||"""), {"Ten ways to save": {"due": "2027-02-06", "owner": ANA, "x:Status": "Draft"}, "What we learned": {"due": "2027-02-18", "status": "done"}}, ["'Publish Date' as due", r"no name \(2\)"], head=2)
shape("content calendar by month", table("""
Date|Channel|Post|Asset link|Status
JANUARY||||
2027-01-12|Blog|Year ahead|https://x.test/a|Scheduled
2027-01-19|Email|January news||Idea
FEBRUARY||||
2027-02-02|Blog|Winter tips||Idea"""), {"Year ahead": {"section": "JANUARY", "due": "2027-01-12", "x:Channel": "Blog"}, "January news": {"section": "JANUARY"}, "Winter tips": {"section": "FEBRUARY"}}, "JANUARY")
shape("wedding checklist", table("""
Our wedding|||||
||||||
Done?|Task|Who|Due|Cost|Notes
12 MONTHS BEFORE|||||
TRUE|Set the budget|Ana|6/1/2026|0|
FALSE|Book the venue|Ben|1/31/2027|$4,000|Deposit first
6 MONTHS BEFORE|||||
FALSE|Send invitations|Ana & Ben|3/15/2027||"""), {"Set the budget": {"status": "done", "section": "12 MONTHS BEFORE"}, "Book the venue": {"status": None, "x:Cost": "$4,000", "due": "2027-01-31"}, "Send invitations": {"section": "6 MONTHS BEFORE", "owner": "Ana", "with": ["Ben"]}}, "MONTHS BEFORE", head=3)
shape("a tick for a header", table("""
✓|To-do|Vendor|Deposit paid|Balance due
✓|Book florist|Fern & Co|yes|2027-03-01
|Book band|The Lows|no|2027-04-01
x|Choose rings|||"""), {"Book florist": {"status": "done"}, "Book band": {"status": None, "x:Vendor": "The Lows"}, "Choose rings": {"status": "done"}}, never=["Fern & Co"])
shape("tick boxes in Excel", book(("Checklist", [["Item", "Complete", "Person"], ["Tent", True, "Ana"], ["Lights", False, "Ben"]])), {"Tent": {"status": "done"}, "Lights": {"status": None, "owner": "Ben"}}, file="tick.xlsx")

# ---- building, hiring, goals, clients, meetings
shape("construction schedule", table("""
Activity ID|Activity Name|Trade|Original Duration|Start|Finish|Predecessors|% Complete
A1000|Dig footings|Groundworks|5|04-Jan-27 A|08-Jan-27||100%
A1010|Pour slab|Concrete|3|11-Jan-27|13-Jan-27|A1000|40%
A1020|Frame walls|Carpentry|10|14-Jan-27|27-Jan-27|A1010|0%"""), {"Dig footings": {"status": "done", "start": "2027-01-04", "days": 5}, "Pour slab": {"after": ["Dig footings"], "status": "doing", "due": "2027-01-13"}, "Frame walls": {"after": ["Pour slab"], "days": 10, "x:Trade": "Carpentry"}}, change=("27-Jan-27", "29-Jan-27", "Frame walls", "due", "2027-01-29"))
shape("numbered in a column", table("""
No.|Description of Work|Contractor|Start Date|End Date
1|Site preparation||1/18/2027|1/29/2027
1.1|Clear the site|Ana Ruiz|1/18/2027|1/22/2027
1.2|Set up fencing|Ben Cole|1/25/2027|1/29/2027
2|Foundations||2/1/2027|2/12/2027"""), {"Site preparation": {"parent": None}, "Clear the site": {"parent": "Site preparation"}, "Set up fencing": {"parent": "Site preparation", "due": "2027-01-29"}, "Foundations": {"parent": None}})
shape("numbered in the name", table("""
Task|Owner|Due
1. Plan|Ana|2027-01-15
1.1 Pick a date|Ana|2027-01-08
1.2 Pick a place|Ben|2027-01-15
2. Invite|Ben|2027-02-01"""), {"1. Plan": {"parent": None}, "1.1 Pick a date": {"parent": "1. Plan"}, "1.2 Pick a place": {"parent": "1. Plan"}, "2. Invite": {"parent": None}})
shape("outline level", table("""
Outline Level|ID|Name|Start|Finish|Duration|% Complete|Predecessors|Resource Names|Color|Notes
1|1|Build phase|2027-01-04|2027-01-15|10 days|0|||1|<p></p>
2|2|Walls|2027-01-04|2027-01-08|5 days|0||Ana Ruiz|1|<p></p>
2|3|Roof|2027-01-11|2027-01-15|5 days|0|2FS|Ben Cole|1|<p></p>"""), {"Build phase": {}, "Walls": {"parent": "Build phase"}, "Roof": {"parent": "Build phase", "after": ["Walls"], "days": 5}})
shape("candidates, database headers", table("""
candidate_id|name|email|role_applied|stage|last_stage_change|interview_date|interview_time|recruiter
101|Dana Fox|dana@mail.test|Designer|Phone screen|2026-12-20|2027-01-14|10:00|Ana Ruiz
102|Eli Stone|eli@mail.test|Designer|Applied|2026-12-22|||Ana Ruiz"""), {"Dana Fox": {"section": "Phone screen", "x:email": "dana@mail.test", "due": "2027-01-14"}, "Eli Stone": {"section": "Applied", "due": None}}, "'interview_date' as due", never=["new person: Dana", "new person: Eli"])
shape("open roles", table("""
Role|Department|Hiring Manager|Status|Target start|Salary band
Data analyst|Finance|Ana Ruiz|Interviewing|2027-03-01|B2
Site manager|Operations|Ben Cole|On hold|2027-04-01|C1"""), {"Data analyst": {"x:Hiring Manager": ANA, "x:Status": "Interviewing"}, "Site manager": {"status": "waiting", "x:Department": "Operations"}}, "came from 'role'")
shape("key results", table("""
Quarter|Objective|Key result|Owner|Progress (%)|Confidence (1-10)|Updated
2027-Q1|Grow the list|Reach 5,000 readers|Ana Ruiz|40|7|2027-01-02
2027-Q1|Grow the list|Publish 12 posts|Ben Cole|100|9|2027-01-02"""), {"Reach 5,000 readers": {"section": "Grow the list", "status": "doing", "x:% complete": "40"}, "Publish 12 posts": {"status": "done", "x:Quarter": "2027-Q1"}})
shape("objectives as their own rows", table("""
OKR tracker 2027|||||||
Version: 1.0 | Internal|||||||
|||||||
Objective|Key Result|Owner|Start|Target|Current|Progress %|Status|Notes
Objective 1: Happier customers||||||||
|KR1: Answer in an hour|Ana Ruiz|4|1|2|50%|On track|
|KR2: Score of 60|Ben Cole|40|60|45|25%|At risk|New survey
Objective 2: Steady costs||||||||
|KR3: Cut hosting by a fifth|Ana Ruiz|100|80|100|0%|Not started|"""), {"KR1: Answer in an hour": {"section": "Objective 1: Happier customers", "owner": ANA, "x:Start": "4", "x:Target": "1"}, "KR2: Score of 60": {"section": "Objective 1: Happier customers", "x:Status": "At risk"}, "KR3: Cut hosting by a fifth": {"section": "Objective 2: Steady costs", "start": None}}, head=4)
shape("agency client tracker", table("""
Client|Project|Deliverable|Due Date|Status|Account Manager|Hours
Fernhill|Rebrand|Logo set|2027-01-22|In review|Ana Ruiz|16
Fernhill|Rebrand|Brand guide|2027-02-05|Not started|Ana Ruiz|24
Oakfield|Website|Home page|2027-01-29|In progress|Ben Cole|40"""), {"Logo set": {"project": "Rebrand", "days": 2, "x:Client": "Fernhill", "owner": ANA}, "Brand guide": {"due": "2027-02-05"}, "Home page": {"project": "Website", "days": 5}})
shape("clients, one row each", table("""
Client|Retainer|Owner|Next deadline|Status
Fernhill|$2,000|Ana Ruiz|2027-01-22|Active
Oakfield|$3,500|Ben Cole|2027-01-29|On hold"""), {"Fernhill": {"owner": ANA, "due": "2027-01-22", "status": "doing"}, "Oakfield": {"status": "waiting", "x:Retainer": "$3,500"}}, "came from 'client'")
shape("projects, one row each", table("""
Project|Sponsor|Start|End|Status
Rebrand|Ana Ruiz|2027-01-04|2027-03-01|In progress
New depot|Ben Cole|2027-02-01|2027-06-30|Not started"""), {"Rebrand": {"due": "2027-03-01", "status": "doing"}, "New depot": {"start": "2027-02-01"}}, "came from 'project'")
shape("meeting action log", table("""
Meeting Date|Agenda Item|Action Item|Owner|Due Date|Status
2027-01-02|Budget|Send the new figures|Ana Ruiz|2027-01-09|Open
2027-01-02|Hiring|Write the advert|Ben Cole|2027-01-12|In progress"""), {"Send the new figures": {"due": "2027-01-09", "x:Meeting Date": "2027-01-02", "x:Agenda Item": "Budget"}, "Write the advert": {"status": "doing"}})
shape("action, by whom, by when", table("""
Action|By whom|By when|Done
Order badges|Ana|8 January 2027|y
Check insurance|Ben|15 January 2027|n"""), {"Order badges": {"owner": "Ana", "due": "2027-01-08", "status": "done"}, "Check insurance": {"owner": "Ben", "due": "2027-01-15", "status": None}})

# ---- bar charts drawn in cells
shape("Gantt template of Google Sheets", [["", "GANTT CHART TEMPLATE"], [], ["", "PROJECT TITLE", "", "New depot"], ["", "PROJECT MANAGER", "", "Ana Ruiz"], [], ["", "", "", "", "", "", "", "", "PHASE ONE"],
      ["", "WBS NUMBER", "TASK TITLE", "TASK OWNER", "START DATE", "DUE DATE", "DURATION", "PCT OF TASK COMPLETE", "WEEK 1", "", "", "", "", "WEEK 2", "", "", "", ""], [""] * 8 + list("MTWRF") * 2, ["", "1", "Getting ready"], ["", "1.1", "Charter", "Ana Ruiz", "1/4/27", "1/7/27", "3", "100%"], ["", "1.1.1", "Charter changes", "Ben Cole", "1/7/27", "1/8/27", "1", "100%"], ["", "1.2", "Research", "Chi Okafor", "1/18/27", "1/22/27", "4", "90%"]],
      {"Getting ready": {}, "Charter": {"parent": "Getting ready", "owner": ANA, "status": "done", "days": 3}, "Charter changes": {"parent": "Charter"}, "Research": {"parent": "Getting ready", "due": "2027-01-22", "status": "doing"}}, head=8, loses=["PHASE ONE"])
shape("Gantt, a date for each week", table("""
Task|Owner|2027-01-04|2027-01-11|2027-01-18|2027-01-25
Design|Ana|x|x||
Build|Ben|||x|x
Hand over|Ana||||"""), {"Design": {"start": "2027-01-04", "due": "2027-01-17"}, "Build": {"start": "2027-01-18", "due": "2027-01-31"}, "Hand over": {"due": None}}, "columns")
shape("Gantt, numbered weeks", table("""
Task|Lead|Week 1|Week 2|Week 3|Week 4
Recruit|Ana|█|█||
Train|Ben|||█|"""), {"Recruit": {"x:Marked": "Week 1, Week 2", "due": None, "owner": "Ana"}, "Train": {"x:Marked": "Week 3"}}, "Week 1")
shape("months across, words in the cells", table("""
Workstream|Jan|Feb|Mar
Marketing|Draft plan|Launch|Review
Sales|Hire||Train"""), {"Marketing": {"x:Jan": "Draft plan", "x:Mar": "Review"}, "Sales": {"x:Jan": "Hire"}}, "came from 'workstream'")

# ---- how a sheet is laid out
shape("title and blank rows above, merged banner", book(("Sheet1", [["Fernhill move"], [], ["Updated 3 January 2027"], [], ["", "Task Name *", "Task Owner", "Target Date", "Task Status"], ["", "Pack the office", "Ana Ruiz", D(46401), "In Progress"], ["", "Order boxes", "Ben Cole", D(46394), "Complete"]], ["A1:E1"])),
      {"Pack the office": {"due": "2027-01-14", "status": "doing", "owner": ANA, "section": None, "project": "Fernhill move"}, "Order boxes": {"status": "done"}}, "Updated 3 January 2027", file="move.xlsx", head=5)
shape("merged phase cells", book(("Plan", [["Phase", "Task", "Owner"], ["Design", "Sketch", "Ana"], ["", "Review", "Ben"], ["", "Sign off", "Ana"], ["Build", "Frame", "Ben"], ["", "Paint", "Ana"]], ["A2:A4", "A5:A6"])), {"Sketch": {"section": "Design"}, "Review": {"section": "Design"}, "Sign off": {"section": "Design"}, "Frame": {"section": "Build"}, "Paint": {"section": "Build"}}, file="merged.xlsx")
shape("merged owner cells", book(("Plan", [["Task", "Owner", "Status"], ["Sketch", "Ana Ruiz", "Done"], ["Review", "", ""], ["Frame", "Ben Cole", ""]], ["B2:B3"])), {"Sketch": {"status": "done"}, "Review": {"owner": ANA, "status": None}, "Frame": {"owner": BEN}}, file="merged2.xlsx")
shape("phase written once, as merged cells are saved to CSV", table("""
Phase|Task|Owner|Due
Design|Sketch|Ana|2027-01-08
|Review|Ben|2027-01-11
Build|Frame|Ben|2027-01-20
|Paint|Ana|2027-01-29
|Clean|Ana|2027-01-30"""), {"Sketch": {"section": "Design"}, "Review": {"section": "Design"}, "Frame": {"section": "Build"}, "Paint": {"section": "Build"}, "Clean": {"section": "Build"}}, "blank .*Phase")
shape("a blank section is really blank", table("""
Section|Task|Owner
Design|Sketch|Ana
Design|Review|Ben
|Loose end|Ben
Build|Frame|Ben"""), {"Sketch": {"section": "Design"}, "Review": {"section": "Design"}, "Loose end": {"section": None}, "Frame": {"section": "Build"}})
shape("headings between the tasks", table("""
Task|Owner|Due|Status
Planning|||
Book the hall|Ana|2027-01-15|Done
Choose a menu|Ben|2027-01-20|
On the day|||
Greet guests|Ana|2027-03-01|
Serve lunch|Ben|2027-03-01|"""), {"Book the hall": {"section": "Planning"}, "Choose a menu": {"section": "Planning"}, "Greet guests": {"section": "On the day"}, "Serve lunch": {"section": "On the day"}}, "headings.*Planning")
shape("headings with a colon after a blank row", table("""
Task|Owner|Due
Call the bank|Ana|2027-01-08
||
Kitchen:||
Fit the sink|Ben|2027-01-20
||
Garden:||
Lay turf|Ana|2027-02-20"""), {"Call the bank": {"section": None}, "Fit the sink": {"section": "Kitchen"}, "Lay turf": {"section": "Garden"}}, "headings")
shape("tasks that are only a name", table("""
Task|Owner|Due
Call the bank|Ana|2027-01-08
Buy cups||
Book the van|Ben|2027-01-20
Find a singer||
Say thank you||"""), {"Call the bank": {}, "Buy cups": {}, "Book the van": {}, "Find a singer": {}, "Say thank you": {}})
shape("totals row", table("""
Task|Owner|Days|Cost
Paint|Ana|3|300
Tile|Ben|4|500
Total||7|800
|||"""), {"Paint": {"days": 3}, "Tile": {"days": 4}}, "[Tt]otal")
shape("notes under the table", table("""
Task|Owner|Due
Paint|Ana|2027-01-08
Tile|Ben|2027-01-12
||
Legend: green means paid||"""), {"Paint": {}, "Tile": {}, "Legend: green means paid": {}}, "only a name")
shape("rows with no name", table("""
Task|Owner|Due|Notes
Paint|Ana|2027-01-08|
|Ben|2027-01-12|who does this?
Tile|Ben|2027-01-12|"""), {"Paint": {}, "Tile": {}}, "who does this")
shape("a sheet for each month", book(("January", grid("Task|Owner|Status\nPaint|Ana|Done\nTile|Ben|")), ("February", grid("Task|Owner|Status\nPaint|Ben|\nCarpet|Ana|"))), {"Paint": {"project": "January", "status": "done"}, "Tile": {"project": "January"}, "Paint ": {"project": "February"}, "Carpet": {"project": "February", "owner": "Ana"}}, file="months.xlsx")
shape("instructions, tasks, people, a hidden list", book(("Read me", [["How to use this sheet"], ["Fill in the second tab"]]), ("People", grid("Name|Email|Role\nAna Ruiz|ana@x.test|Lead\nBen Cole|ben@x.test|Site")), ("Tasks", grid("Task|Owner|Due Date\nPaint|Ana|2027-01-08\nTile|Ben|2027-01-12")), ("Lists", grid("Task|Status\nOld one|Done"), [], "hidden")),
      {"Paint": {"due": "2027-01-08"}, "Tile": {}}, ["People", "Lists"], file="tabs.xlsx", loses=["How to use this sheet", "Fill in the second tab", "Ana Ruiz", "ana@x.test", "Lead", "Ben Cole", "ben@x.test", "Site", "Old one"])
shape("two header rows, planned and actual", table("""
||Planned||Actual||
Task|Owner|Start|End|Start|End|Remarks
Paint|Ana|2027-01-04|2027-01-08|2027-01-05||Late start
Tile|Ben|2027-01-11|2027-01-15|||"""), {"Paint": {"start": "2027-01-04", "due": "2027-01-08", "x:Actual Start": "2027-01-05", "notes": "Late start", "status": None}, "Tile": {"due": "2027-01-15"}}, head=2)
shape("two header rows, merged", book(("Plan", [["Task", "Owner", "Schedule", "", "Status"], ["", "", "Start", "Finish", ""], ["Paint", "Ana", D(46391), D(46395), "Done"], ["Tile", "Ben", D(46398), D(46402), ""]], ["A1:A2", "B1:B2", "C1:D1", "E1:E2"])), {"Paint": {"start": "2027-01-04", "due": "2027-01-08", "status": "done"}, "Tile": {"due": "2027-01-15"}}, file="two.xlsx", head=2)
shape("a column with no header", table("""
Task|Owner|Due|
Paint|Ana|2027-01-08|ask about the ladder
Tile|Ben|2027-01-12|"""), {"Paint": {"x:Column D": "ask about the ladder"}, "Tile": {}}, "Column D")
shape("the names have no header", table("""
|Owner|Due|Status
Paint the hall|Ana|2027-01-08|Done
Tile the bath|Ben|2027-01-12|"""), {"Paint the hall": {"status": "done", "owner": "Ana"}, "Tile the bath": {"due": "2027-01-12"}}, "column A")
shape("the header again on every page", table("""
Task|Owner|Due
Paint|Ana|2027-01-08
Task|Owner|Due
Tile|Ben|2027-01-12"""), {"Paint": {}, "Tile": {"owner": "Ben"}}, loses=["Task", "Owner", "Due"])
shape("two tables on one sheet", table("""
Task|Owner|Due
Paint|Ana|2027-01-08
||
Item|Deadline|Assigned to
Tile|2027-01-12|Ben"""), {"Paint": {"owner": "Ana"}, "Tile": {"owner": "Ben", "due": "2027-01-12"}}, loses=["Item", "Deadline", "Assigned to"])
shape("a second table far down the sheet", [["Task", "Owner"]] + [["Job %d" % n, "Ana"] for n in range(60)] + [[], ["Item", "Deadline", "Assigned to"], ["Tile", "2027-01-12", "Ben"]], {**{"Job %d" % n: {"owner": "Ana"} for n in range(60)}, "Tile": {"owner": "Ben", "due": "2027-01-12"}}, loses=["Item", "Deadline", "Assigned to"])
shape("task and subtask columns", table("""
Task|Subtask|Assigned to|Due
Kitchen|Order units|Ana|2027-01-08
|Fit units|Ben|2027-01-20
Garden|||2027-03-01
|Lay turf|Ana|2027-02-20"""), {"Kitchen": {"parent": None}, "Order units": {"parent": "Kitchen", "owner": "Ana"}, "Fit units": {"parent": "Kitchen", "due": "2027-01-20"}, "Garden": {"due": "2027-03-01"}, "Lay turf": {"parent": "Garden"}})
shape("blank rows left out of the file, strict format, old Mac dates", book(("Plan", [["Move house"], [], [], ["Task", "Owner", "Due"], ["Pack", "Ana", D(46391 - 1462)], [], ["Van:"], ["Book van", "Ben", D(46395 - 1462)]]), base1904=True, strict=True, gaps=True), {"Pack": {"due": "2027-01-04"}, "Book van": {"due": "2027-01-08", "section": "Van"}}, file="old.xlsx", head=4)

# ---- owners, dates, sizes, statuses
shape("several owners", [["Task", "Owner"], ["One", "Ana & Ben"], ["Two", "Ana/Ben"], ["Three", "Ana\nBen"], ["Four", "Ana and Ben"], ["Five", "Ben + Chi"], ["Six", "@Chi"]], {**{x: {"owner": "Ana", "with": ["Ben"]} for x in ("One", "Two", "Three", "Four")}, "Five": {"owner": "Ben", "with": ["Chi"]}, "Six": {"owner": "Chi"}})
shape("initials, everyone, nobody", table("""
Task|Who
One|AR
Two|AR/BC
Three|All
Four|TBD
Five|Everyone"""), {"One": {"owner": "AR"}, "Two": {"owner": "AR", "with": ["BC"]}, "Three": {"owner": None, "x:Who": "All"}, "Four": {"owner": None}, "Five": {"owner": None, "x:Who": "Everyone"}}, never=["new person: All", "new person: TBD", "new person: Everyone"])
shape("day first", table("""
Task|Deadline
One|3/4/2027
Two|25/4/2027"""), {"One": {"due": "2027-04-03"}, "Two": {"due": "2027-04-25"}})
shape("day or month first, no telling", table("""
Task|Deadline
One|3/4/2027
Two|5/6/2027"""), {"One": {"due": "2027-03-04"}, "Two": {"due": "2027-05-06"}}, "month/day")
shape("only one reading ends after it starts", table("""
Task|Start|End
One|1/2/2027|10/2/2027
Two|11/2/2027|3/3/2027"""), {"One": {"start": "2027-02-01", "due": "2027-02-10"}, "Two": {"start": "2027-02-11", "due": "2027-03-03"}}, "day/month")
shape("both orders in one file", table("""
Task|Deadline
One|13/01/2027
Two|01/25/2027
Three|03/04/2027"""), {"One": {"due": "2027-01-13"}, "Two": {"due": "2027-01-25"}, "Three": {}}, "both")
shape("no year", table("""
Task|Due
One|4 Mar
Two|12-Jan
Three|Feb 2
Four|20 Dec"""), {"One": {"due": "2027-03-04"}, "Two": {"due": "2027-01-12"}, "Three": {"due": "2027-02-02"}, "Four": {"due": "2026-12-20"}}, "no year|without a year")
shape("dates that aren't days", table("""
Task|Due|Owner
One|ASAP|Ana
Two|TBD|Ana
Three|Q1|Ana
Four|week of 12 Jan|Ana
Five|2027-01-12|Ana
Six|mid March|Ana"""), {"One": {"due": None, "x:due": "ASAP"}, "Two": {"due": None}, "Three": {"due": None, "x:due": "Q1"}, "Four": {"due": None, "x:due": "week of 12 Jan"}, "Five": {"due": "2027-01-12"}, "Six": {"x:due": "mid March"}}, "ASAP")
shape("Excel day numbers in a CSV", table("""
Task|Due|Budget
One|46391|46391
Two|46395|500"""), {"One": {"due": "2027-01-04", "x:Budget": "46391"}, "Two": {"due": "2027-01-08"}}, "day number")
shape("every way to write a day", table("""
Task|Due
One|2027-03-04
Two|Thursday, March 4, 2027
Three|4 March 2027
Four|Thu 4-Mar-27
Five|2027/3/4
Six|2027-03-04T00:00:00Z
Seven|March 4th, 2027
Eight|4 Mar '27"""), {x: {"due": "2027-03-04"} for x in "One Two Three Four Five Six Seven Eight".split()})
shape("dates with a time", table("""
Task|Due
One|2027-03-04 14:30
Two|2027-03-05 09:00"""), {"One": {"due": "2027-03-04", "x:due": "2027-03-04 14:30"}, "Two": {"due": "2027-03-05"}})
shape("sizes in words", table("""
Task|Duration
One|3 days
Two|2-3d
Three|1.5h
Four|~2 weeks
Five|1 wk
Six|half a day
Seven|2 days 4h"""), {"One": {"days": 3}, "Two": {"days": None, "x:Size": "2-3d"}, "Three": {"days": 0.188}, "Four": {"days": 10}, "Five": {"days": 5}, "Six": {"x:Size": "half a day"}, "Seven": {"days": 2.5}})
shape("T-shirt sizes", table("""
Task|Size
One|XS
Two|M
Three|XL"""), {"One": {"x:Size": "XS", "days": None}, "Two": {"x:Size": "M"}, "Three": {}})
shape("a number that may not be days", table("""
Task|Effort
One|3
Two|8"""), {"One": {"days": 3}, "Two": {"days": 8}}, "'Effort'.*days")
shape("statuses with a face", table("""
Task|Status
One|✅ Done
Two|🟡 In progress
Three|🔴 Blocked
Four|⚪ Not started
Five|🚀 Shipping soon"""), {"One": {"status": "done"}, "Two": {"status": "doing"}, "Three": {"status": "waiting"}, "Four": {"status": None}, "Five": {"status": None, "x:Status": "🚀 Shipping soon"}}, "Shipping soon")
shape("statuses of their own", table("""
Task|Status|Owner
One|Cancelled|Ana
Two|Won't do|Ana
Three|With legal|Ana
Four|Delivered|Ana"""), {"One": {"status": "done", "x:Status": "Cancelled"}, "Two": {"status": "done", "x:Status": "Won't do"}, "Three": {"status": None, "x:Status": "With legal"}, "Four": {"status": "done"}}, ["With legal", "Cancelled"])
shape("percent as text", table("""
Task|% Done|Owner
One|100%|Ana
Two|35%|Ana
Three|0%|Ana"""), {"One": {"status": "done"}, "Two": {"status": "doing", "x:% complete": "35"}, "Three": {"status": None}})
shape("percent as Excel holds it", book(("Plan", [["Task", "% Complete"], ["One", V("percent", 1)], ["Two", V("percent", 0.35)], ["Three", V("percent", 0)]])), {"One": {"status": "done"}, "Two": {"status": "doing", "x:% complete": "35"}, "Three": {"status": None}}, file="pct.xlsx", loses=["0%"])
shape("percent as a fraction in a CSV", table("""
Task|% Complete
One|1
Two|0.5
Three|0"""), {"One": {"status": "done"}, "Two": {"status": "doing", "x:% complete": "50"}, "Three": {"status": None}}, loses=["1", "0.5", "0"])
shape("days without a year in Excel", book(("Plan", [["Task", "When"], ["One", V("daymonth", 46391)], ["Two", 46395]])), {"One": {"due": "2027-01-04"}, "Two": {"due": "2027-01-08"}}, file="dm.xlsx")

shape("no word says what the other columns are", table("""
Deliverable|Ana|Ben
Spec|R|A
Build|A|R"""), {"Spec": {"x:Ana": "R"}, "Build": {"x:Ben": "R"}})
shape("a total with a word after it", table("""
Task|Hours|Cost
Paint|8|$90
Total station survey|4|$50
Total hours|12|$140"""), {"Paint": {"days": 1}, "Total station survey": {}}, "Total hours")
shape("stars for priority", table("""
Task|Priority|Status
Paint|\u2605\u2605\u2605|50%
Tile|High \U0001f525|100%"""), {"Paint": {"x:Priority": "\u2605\u2605\u2605", "status": "doing"}, "Tile": {"prio": "high", "status": "done"}}, loses=["High \U0001f525"])
shape("a stretch of days without a year", table("""
Task|Dates
Paint|Jan 8 - Jan 12
Tile|8-12 Jan"""), {"Paint": {"start": "2027-01-08", "due": "2027-01-12"}, "Tile": {"due": None, "x:due": "8-12 Jan"}}, "8-12 Jan")
shape("last name first, or two people", table("""
Task|Assigned to
Paint|Nair, Priya
Tile|Cole, Ben"""), {"Paint": {"owner": "Nair", "with": ["Priya"]}, "Tile": {"owner": "Cole"}}, "two people")

# ---- how a file is written
ROWS = [["Task", "Owner", "Due", "Notes"], ["Café repaint", "Zoë Núñez", "2027-01-08", "£300 – half now"], ["Tiles", "Ana", "2027-01-12", ""]]
CAFE = {"Café repaint": {"owner": "Zoë Núñez", "notes": "£300 – half now"}, "Tiles": {"due": "2027-01-12"}}
shape("semicolons under a title with commas", ("Plan for spring, summer, autumn, winter;;;\r\n" + comma(ROWS, ";").decode()).encode(), CAFE, head=2)
shape("tabs", comma(ROWS, "\t"), CAFE)
shape("UTF-16, as Excel's Unicode text", comma(ROWS, "\t", "utf-16"), CAFE, file="plan.txt")
shape("UTF-16 with nothing to say so", comma(ROWS, ",", "utf-16-le"), CAFE)
shape("Windows-1252", comma(ROWS, ";", "cp1252"), CAFE)
shape("UTF-8 with a mark, and sep=", b"\xef\xbb\xbfsep=;\r\n" + comma(ROWS, ";"), CAFE)
shape("commas in the notes of a semicolon file", comma([["Aufgabe", "Notiz"], ["Eins", "a, b, c, d, e"], ["Zwei", "f, g, h, i, j"]], ";"), {"Eins": {"x:Notiz": None, "notes": "a, b, c, d, e"}, "Zwei": {}})
shape("line breaks inside cells", [["Task\nname", "Due\ndate", "Notes"], ["Paint\nthe hall", "2027-01-08", "one\ntwo"], ["Tile", "2027-01-12", ""]], {"Paint the hall": {"due": "2027-01-08", "notes": "one\ntwo"}, "Tile": {}})
shape("formulas and errors in Excel", book(("Plan", [["Task", "Owner", "Due", "Days"], ["Paint", V("formula", "A9", "Ana"), V("formula", "D1+4", 46395), V("error", "#REF!")], [V("formula", 'HYPERLINK("https://x.test","Tile")', "Tile"), V("error", "#N/A"), V("formula", "D1+9"), 2]])), {"Paint": {"owner": "Ana", "due": "2027-01-08", "days": None}, "Tile": {"owner": None, "due": None, "days": 2}}, ["#REF!|#N/A", "never been worked out|not been worked out"], file="f.xlsx")
shape("errors in a CSV", table("""
Task|Owner|Due|Cost
Paint|#N/A|#REF!|#DIV/0!
Tile|Ana|2027-01-12|=SUM(D2:D3)"""), {"Paint": {"owner": None, "due": None}, "Tile": {"x:Cost": "=SUM(D2:D3)"}}, "#REF!|#N/A", never=["new person: #N/A"])
shape("headers with capitals, stars and units", table("""
TASK NAME *|ASSIGNED TO:|DUE DATE (MM/DD/YYYY)|EST. HOURS|% DONE
Paint|Ana|01/08/2027|8|
Tile|Ben|01/12/2027|4|50"""), {"Paint": {"due": "2027-01-08", "days": 1, "owner": "Ana"}, "Tile": {"days": 0.5, "status": "doing"}})

# ---- other languages
shape("German", comma(table("""
Vorgang|Verantwortlich|Beginn|Ende|Dauer|Status|Bemerkung
Entwurf|Jörg|04.01.2027|08.01.2027|5 Tage|Erledigt|
Prüfung|Käthe|11.01.2027|12. März 2027|3 Tage|In Arbeit|mit Büro"""), ";", "cp1252"), {"Entwurf": {"start": "2027-01-04", "due": "2027-01-08", "days": 5, "status": "done"}, "Prüfung": {"due": "2027-03-12", "status": "doing", "owner": "Käthe", "notes": "mit Büro"}})
shape("French", comma(table("""
Tâche|Responsable|Date de début|Date de fin|Statut|Commentaires
Écrire|Zoé|04/01/2027|08/01/2027|Terminé|
Relire|Luc|11/01/2027|15 février 2027|En cours|à deux"""), ";"), {"Écrire": {"start": "2027-01-04", "due": "2027-01-08", "status": "done"}, "Relire": {"due": "2027-02-15", "status": "doing", "notes": "à deux"}})
shape("Spanish template", table("""
Etapa|Tarea|Responsable|Fecha límite|Estado|Dependencia o nota
Antes|Reservar sede|Inés|05/02/2027|Hecho|
Antes|Abrir inscripción|Raúl|12/02/2027|En curso|Reservar sede
Durante|Recibir equipos|Inés|01/03/2027|Pendiente|hablar con prensa"""), {"Reservar sede": {"section": "Antes", "due": "2027-02-05", "status": "done"}, "Abrir inscripción": {"due": "2027-02-12", "status": "doing"}, "Recibir equipos": {"section": "Durante", "x:Dependencia o nota": "hablar con prensa"}})
shape("Spanish task database", table("""
Tarea|ID|Estado|Responsable|Apoyo|Área|Fase|Semana|Fecha límite|Prioridad|Estimación (h)|Detalle
Medir|T-001|Hecho|Inés|Raúl|Campo|F1|S1|2027-01-08|Alta|8|dos veces
Dibujar|T-002|Por hacer|Raúl||Taller|F1|S2|2027-01-15|Baja|16|"""), {"Medir": {"status": "done", "prio": "high", "days": 1, "section": "F1"}, "Dibujar": {"prio": "low", "days": 2, "status": None}})
shape("Portuguese", table("""
Tarefa|Responsável|Início|Prazo|Situação
Pintar|João|04/01/2027|22/01/2027|Concluído
Lixar|Rita|05/01/2027|25/01/2027|Em andamento"""), {"Pintar": {"due": "2027-01-22", "status": "done", "start": "2027-01-04"}, "Lixar": {"status": "doing"}})
shape("Italian and Dutch words", table("""
Attività|Responsabile|Scadenza|Stato
Dipingere|Gino|15 marzo 2027|Completato
Pulire|Gino|20 marzo 2027|In corso"""), {"Dipingere": {"due": "2027-03-15", "status": "done", "owner": "Gino"}, "Pulire": {"status": "doing"}})
shape("Dutch", table("""
Taak|Verantwoordelijke|Deadline|Status
Schilderen|Joost|15 maart 2027|Klaar
Poetsen|Joost|20 mei 2027|Bezig"""), {"Schilderen": {"due": "2027-03-15", "status": "done", "owner": "Joost"}, "Poetsen": {"due": "2027-05-20", "status": "doing"}})
shape("Japanese", comma(table("""
タスク|担当者|開始日|期限|ステータス|備考
設計|佐藤|2027/1/4|2027年1月8日|完了|
実装|鈴木|2027/1/11|2027年1月29日|進行中|急ぎ"""), ",", "utf-8-sig"), {"設計": {"owner": "佐藤", "due": "2027-01-08", "status": "done"}, "実装": {"start": "2027-01-11", "status": "doing", "notes": "急ぎ"}})

# ---- what the other tools write
ASANA = "Task ID|Created At|Completed At|Last Modified|Name|Section/Column|Assignee|Assignee Email|Start Date|Due Date|Tags|Notes|Projects|Parent task|Blocked By (Dependencies)|Blocking (Dependencies)|Priority|Task Progress|Estimate (Story Points)"
shape("Asana, with fields of their own", table(ASANA + """
1200000000000001|2026-12-01||2026-12-20|Draft the plan|Ready|Ana Ruiz|ana@x.test||2027-01-08|core, web|Two pages|Spring launch|||1200000000000002|High|In Progress|3
1200000000000002|2026-12-01||2026-12-20|Agree the plan|Ready|Ben Cole|ben@x.test|2027-01-11|2027-01-15|||Spring launch, Board||1200000000000001||Medium|Not Started|5
1200000000000003|2026-12-01|2026-12-19|2026-12-20|Pick a room|Done||||||x|Spring launch|Agree the plan|||Low|Done|1""".rstrip()), {"Draft the plan": {"project": "Spring launch", "x:Tags": "core, web", "owner": ANA, "section": "Ready", "days": None, "x:Estimate (Story Points)": "3", "status": "doing"}, "Agree the plan": {"after": ["Draft the plan"], "due": "2027-01-15"}, "Pick a room": {"parent": "Agree the plan", "done_at": "2026-12-19", "prio": "low"}}, loses=["2026-12-01", "2026-12-20"], change=("2027-01-15", "2027-01-22", "Agree the plan", "due", "2027-01-22"))
shape("Asana, older, ids gone", table("""
Task ID|Created At|Completed At|Last Modified|Name|Section/Column|Assignee|Assignee Email|Start Date|Due Date|Tags|Notes|Projects|Parent Task
|2026-12-01||2026-12-20|Draft the plan|(no section)|Ana Ruiz|ana@x.test|||||Spring launch|
|2026-12-01||2026-12-20|Agree the plan|(no section)|Ana Ruiz|ana@x.test|||||Spring launch|Draft the plan"""), {"Draft the plan": {"section": None}, "Agree the plan": {"parent": "Draft the plan"}}, loses=["2026-12-01", "2026-12-20", "(no section)"])
shape("monday.com, items called something else", table("""
Kitchen & bath|||||||||
Fernhill refit|||||||||
Label SKU|Subitems|Customer Name|Priority|Date|Timeline - Start|Timeline - End|Designer|Design Status|Item ID (auto generated)
KB-10||Oakfield|High|2027-01-20|4/1/2027|20/1/2027|Ana Ruiz|Working on it|5550001111
KB-11||Fernhill|Low|2027-02-20|4/2/2027|20/2/2027|Ben Cole|Done|5550002222
||||2027-01-20 to 2027-02-20|4/1/2027|20/2/2027|||"""), {"KB-10": {"x:Customer Name": "Oakfield", "start": "2027-01-04", "status": "doing", "section": "Fernhill refit", "project": "Kitchen & bath"}, "KB-11": {"status": "done", "due": "2027-02-20"}}, "label sku", head=3, loses=["2027-01-20 to 2027-02-20"])
shape("monday.com, groups and subitems", table("""
Broadview refit|||||||||||
What this board\\nis for|||||||||||
|||||||||||
Before start|||||||||||
Name|Subitems|PM|Task Status|Target Date|Priority|Notes|Files|Timeline - Start|Timeline - End|Key Personnel|link to the template
Site survey|||Complete||||||||Ana Ruiz
|||||||||||
Phase 1: Design|||||||||||
Name|Subitems|PM|Task Status|Target Date|Priority|Notes|Files|Timeline - Start|Timeline - End|Key Personnel|link to the template
Drawings|Plan, Elevation||Not started||||https://x.test/a|||Ben Cole|
Subitems|Name|People|Status|Target Date|Notes|Priority|Email Template|Files|||
|Plan||Not started||||||||
|Elevation||Done||||||||"""), {"Site survey": {"section": "Before start", "status": "done", "project": "Broadview refit"}, "Drawings": {"section": "Phase 1: Design", "x:Files": "https://x.test/a"}, "Plan": {"parent": "Drawings"}, "Elevation": {"parent": "Drawings", "status": "done"}}, head=5, loses=["Phase 1: Design", "What this board\nis for", "Plan, Elevation"] + "Name|Subitems|PM|Task Status|Target Date|Priority|Notes|Files|Timeline - Start|Timeline - End|Key Personnel|link to the template|People|Status|Email Template".split("|"))
shape("Trello CSV", table("""
Card ID|Card Name|Card URL|Card Description|Labels|Members|Due Date|Attachment Count|Attachment Links|Checklist Item Total Count|Checklist Item Completed Count|Vote Count|Comment Count|Last Activity Date|List ID|List Name|Board ID|Board Name|Archived|Start Date|Due Complete|Due Reminder
65a0000000000000000000a1|Write copy|https://trello.test/c/1|Two pages|blue|anaruiz|2027-01-08T12:00:00.000Z|0||0|0|0|0|2026-12-20T12:00:00.000Z|65a0000000000000000000b1|Doing|65a0000000000000000000c1|Spring|false||false|
65a0000000000000000000a2|Take photos|https://trello.test/c/2||||2027-01-02T12:00:00.000Z|0||0|0|0|0|2026-12-20T12:00:00.000Z|65a0000000000000000000b1|Doing|65a0000000000000000000c1|Spring|false||true|
65a0000000000000000000a3|Old idea|https://trello.test/c/3||||||0|0|0|0|0|2026-12-20T12:00:00.000Z|65a0000000000000000000b1|Doing|65a0000000000000000000c1|Spring|true||false|"""), {"Write copy": {"section": "Doing", "project": "Spring", "due": "2027-01-08", "notes": "Two pages", "status": "doing"}, "Take photos": {"status": "done"}}, "archived",
      loses=["https://trello.test/c/1", "https://trello.test/c/2", "https://trello.test/c/3", "2026-12-20T12:00:00.000Z", "65a0000000000000000000b1", "65a0000000000000000000c1", "65a0000000000000000000a1", "65a0000000000000000000a2", "65a0000000000000000000a3", "0"])


# ---------------------------------------------------------------- the checks

QUIET = set(T.ALIAS) | set(T.STATUS) | set("""- █ true false yes no y n x ✓ high medium low none 0% 100% open hecho en curso pendiente por hacer erledigt in arbeit termine en cours concluido em andamento alta baja completato in corso klaar bezig
published fixed delivered 完了 進行中 not started""".split()) | {"in arbeit", "en curso", "en cours", "em andamento", "in corso", "por hacer", "✅ done", "🟡 in progress", "🔴 blocked", "⚪ not started", "with legal"}
DATEISH = re.compile(r"^\d{4}[-/]\d|^\d{1,2}[-/. ]+(?:\d{1,2}|[^\W\d]{3,}\.?)(?:[-/. ]+'?\d{2,4}(?: A)?)?$|^(?:[A-Z][a-z]+,? )?[A-Z][a-z]{2,8} \d|^Thu |^\d{4}年|^4639[15]$")


def cells(data):
    """Every cell of a shape as text, with the row it is on."""
    rows = data if isinstance(data, list) else []
    return [(n, str(c)) for n, r in enumerate(rows) for c in r if str(c).strip()]


class Shapes(test_tarry.Base):
    def bring(self, s, data=None, d=None):
        data = s["data"] if data is None else data
        p = os.path.join(self.tmp.name, s["file"])
        with open(p, "wb") as f:
            f.write(comma(data) if isinstance(data, list) else data)
        return self.ok("import", p, d=d)

    def tasks(self, d):
        S = T.Plan(d).S
        name = lambda i: T.label(S[i]) if i in S else None
        out = {}
        for t in sorted(T.live(S, "task"), key=lambda t: t["pos"]):
            f = dict(t["f"])
            f.update({k: name(f[k]) for k in ("owner", "parent", "project") if k in f}, **({"after": [name(i) for i in f["after"]]} if "after" in f else {}))
            f.update({"with": [name(i) for i, _ in f["with"]]} if "with" in f else {})
            k = f["title"]
            while k in out:  # a second one of the same name is "Name "
                k += " "
            out[k] = f
        return out, " ".join(T.fold(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)) for x in S.values() for v in x["f"].values())

    def check(self, s, d):
        bad = []
        self.ok("init", d=d)
        out = self.bring(s, d=d)
        got, blob = self.tasks(d)
        if set(got) != set(s["want"]):
            bad.append("tasks: %s" % "; ".join(filter(None, ("missing %s" % sorted(set(s["want"]) - set(got)) if set(s["want"]) - set(got) else "", "not asked for %s" % sorted(set(got) - set(s["want"])) if set(got) - set(s["want"]) else ""))))
        for t, fs in s["want"].items():
            for k, v in fs.items():
                if t in got and got[t].get(k) != v:
                    bad.append("%s: %s is %r, not %r" % (t, k, got[t].get(k), v))
        bad += ["doesn't say %r" % x for x in s["says"] if not re.search(x, out)] + ["says %r" % x for x in s["never"] if x in out]
        blob += " " + T.fold(out)
        for n, c in cells(s["data"]):  # nothing goes missing without a word
            c = c.strip()
            if n >= s["head"] and c not in s["loses"] and T.fold(c).rstrip(": ") not in blob and T.fold(c) not in QUIET and not DATEISH.match(c) and not re.match(r"^[\d.,~]+ ?(?:%|d|h|days?|weeks?|wk|Tage|min|days 4h)?$|^\d+:\d\d$|^\d+FS$", c) and not all(T.fold(x) in blob for x in re.split(r"[/&+\n;,@\[\]]| and ", c)):
                bad.append("%r is gone and nothing said so" % c)
        again = self.bring(s, d=d)
        if "nothing new" not in again:
            bad.append("the same file again changes something: %s" % again.strip().split("\n")[0])
        if s["change"]:
            old, new, t, k, v = s["change"]
            self.bring(s, [[new if c == old else c for c in r] for r in s["data"]], d)
            now = self.tasks(d)[0]
            if now.get(t, {}).get(k) != v or len(now) != len(got):
                bad.append("changed in the file, not here: %s" % (now.get(t, {}).get(k),))
        return bad


def one(name):
    def test(self):
        self.assertEqual(self.check(SHAPES[name], os.path.join(self.tmp.name, "p")), [])
    test.__doc__ = name
    return test


for _name in SHAPES:
    setattr(Shapes, "test_" + re.sub(r"\W+", "_", _name), one(_name))

class Again(test_tarry.Base):
    def put(self, name, rows):
        p = os.path.join(self.tmp.name, name)
        with open(p, "wb") as f:
            f.write(rows if isinstance(rows, bytes) else comma(table(rows)))
        return p

    def test_a_changed_file_updates_what_nobody_touched_here(self):
        head = "Section|Task|Owner|Due|Status|Notes\n"
        self.ok("import", self.put("a.csv", head + "Plan|Paint|Ana|2027-01-08||pale\nPlan|Tile|Ben|2027-01-12||\nPlan|Carpet|Ben|2027-01-15||\nPlan|Lamps|Ben|2027-01-16||"))
        self.ok("set", "Tile", "due=2027-01-20")
        self.ok("set", "Paint", "days=3")
        self.ok("delete", "Lamps")
        out = self.ok("import", self.put("a.csv", head + "Build|Paint|Chi|2027-01-09|Done|\nPlan|Tile|Ana|2027-01-13||\nPlan|Lamps|Ana|2027-01-16||\nPlan|Doors|Ana|2027-01-19||"))
        self.assertIn("1 task brought in, 3 already here, 2 of them changed in the file and updated", out)
        self.assertIn("'Tile': due was changed here and in the file; left as it is here (the file says 2027-01-13)", out)
        self.assertIn("1 task from an earlier copy of this file, not in it now, left as they are: Carpet", out)
        t = {x["title"]: x for x in json.loads(self.ok("plan", "--all", "--json"))["tasks"]}
        self.assertEqual([t["Paint"].get(k) for k in ("section", "owner", "due", "status", "days", "notes")], ["Build", "Chi", "2027-01-09", "done", 3, None])
        self.assertEqual([t["Tile"][k] for k in ("owner", "due")], ["Ana", "2027-01-20"])
        self.assertEqual(sorted(t), ["Carpet", "Doors", "Paint", "Tile"])
        self.ok("undo")
        self.assertEqual(self.ends("Paint")["due"], "2027-01-08")

    def test_done_without_a_day_stays_done_on_the_same_day(self):
        p = self.put("a.csv", "Task|Status\nPaint|Done\nTile|")
        self.ok("import", p)
        self.assertIn("nothing new", self.ok("import", p, day="2027-01-06"))
        self.assertEqual(self.ends("Paint")["done_at"], test_tarry.DAY)

    def test_two_files_that_both_number_from_one(self):
        self.ok("import", self.put("a.csv", "ID|Task|Owner\n1|Paint|Ana\n2|Tile|Ben"))
        self.assertIn("2 tasks brought in", self.ok("import", self.put("b.csv", "ID|Task|Owner\n1|Sing|Ana\n2|Dance|Ben")))
        self.assertIn("1 of them changed", self.ok("import", self.put("a.csv", "ID|Task|Owner\n1|Paint the hall|Ana\n2|Tile|Ben")))
        self.assertEqual(sorted(T.label(t) for t in T.live(T.Plan(self.d).S, "task")), ["Dance", "Paint the hall", "Sing", "Tile"])

    def test_what_it_cannot_read_it_says(self):
        self.assertIn("turned on its side", self.no("import", self.put("a.csv", "Task|Paint|Tile\nOwner|Ana|Ben\nDue|2027-01-08|2027-01-09")))
        self.assertIn("No header? Put one in", self.no("import", self.put("b.csv", "Buy flowers|Ana|3/4/2027\nBook band|Ben|3/9/2027")))
        p = self.put("c.csv", "Chore|Mon|Tue\nDishes|Ana|Ben\nBins||Ana")
        self.no("import", p)
        self.assertIn("2 tasks brought in", self.ok("import", p, "--map", "Chore=title"))

    def test_thousands_of_rows(self):
        import time
        rows = [["ID", "Task", "Owner", "Due", "Status", "Depends on"]] + [["T-%d" % n, "Job %d" % n, "Ana", "2027-%02d-%02d" % (n % 12 + 1, n % 28 + 1), "", "T-%d" % (n - 1) if n % 5 else ""] for n in range(1, 4001)]
        p, t0 = self.put("big.csv", comma(rows)), time.time()
        self.assertIn("4000 tasks brought in", self.ok("import", p))
        self.assertIn("nothing new", self.ok("import", p))
        self.assertLess(time.time() - t0, 30)

    def test_trello_comments_and_archived_cards(self):
        d = {"name": "Spring", "lists": [{"id": "l1", "name": "Doing"}, {"id": "l2", "name": "Old", "closed": True}], "members": [{"id": "m1", "fullName": "Ana Ruiz"}], "checklists": [{"idCard": "c1", "checkItems": [{"id": "i1", "name": "Proof", "state": "complete"}]}],
             "cards": [{"id": "c1", "name": "Copy", "idList": "l1", "idMembers": ["m1"], "due": "2027-01-08T12:00:00.000Z"}, {"id": "c2", "name": "Gone", "idList": "l1", "closed": True}, {"id": "c3", "name": "In an old list", "idList": "l2"}],
             "actions": [{"id": "a1", "type": "commentCard", "date": "2026-12-20T10:00:00.000Z", "memberCreator": {"fullName": "Ana Ruiz"}, "data": {"text": "Nearly there", "card": {"id": "c1"}}}, {"id": "a2", "type": "updateCard", "data": {"card": {"id": "c1"}}}]}
        p = self.put("t.json", json.dumps(d).encode())
        out = self.ok("import", p)
        self.assertIn("2 tasks brought in, with 1 comment", out)
        self.assertIn("2 tasks archived there, left out: Gone, In an old list", out)
        self.assertIn("nothing new", self.ok("import", p))

    def test_columns_in_any_order_under_any_title(self):
        """Real headers in any mix and order: every named row is a task, its name is right, and every word of it is kept or spoken of."""
        import random
        words = "amber birch cedar delta ember fjord grove heron inlet jetty knoll lotus maple north otter pearl quartz ridge slate thorn".split()
        some = lambda R, n: " ".join(R.choice(words) for _ in range(n))
        day = lambda R: "2027-%02d-%02d" % (R.randrange(1, 13), R.randrange(1, 29))
        title = ["Task", "Task Name", "Feature", "Action Item", "TASK TITLE", "To-do", "Deliverable", "Activity Name", "Aufgabe", "Tarea", "User Story", "Headline"]
        rest = {"owner": (["Owner", "Assigned To", "Who", "TASK OWNER", "Responsable"], lambda R: R.choice(["Ana Ruiz", "Ben Cole", "Chi & Dev"])), "due": (["Due Date", "Deadline", "End Date", "Target Date", "Fecha l\u00edmite"], day), "start": (["Start", "Start Date"], day),
                "status": (["Status", "Task Status", "Estado"], lambda R: R.choice(["Done", "In progress", "Zigzag 7"])), "size": (["Duration", "Effort", "Estimate (h)"], lambda R: R.choice(["3", "2 days", "XL"])), "a": (["Location"], lambda R: some(R, 2)), "b": (["Vendor"], lambda R: some(R, 1)),
                "c": (["Budget", "Cost"], lambda R: "$%d" % R.randrange(9000)), "d": (["Comments", "Notes", "Remarks"], lambda R: some(R, 9)), "e": ([""], lambda R: some(R, 2)), "f": (["Date Found", "Reported Date"], day), "g": (["Priority"], lambda R: R.choice(["P1", "Low", "Soon"]))}
        for seed in range(120):
            R = random.Random(seed)
            cols = [(R.choice(title), None)] + [(R.choice(h), make) for h, make in (rest[k] for k in sorted(R.sample(sorted(rest), R.randrange(2, 9)) + ["owner"], key=str))]
            cols = list(dict((h, (h, x)) for h, x in cols).values())
            R.shuffle(cols)
            want, rows = [], [["Plan for %s" % some(R, 2)], []] * R.randrange(2) + [[h for h, _ in cols]]
            for n in range(R.randrange(4, 12)):
                want.append("%s %d" % (some(R, 3).capitalize(), n))
                rows.append([want[-1] if x is None else x(R) if R.random() < .8 or h in ("Owner", "Who") else "" for h, x in cols])
                if sum(map(bool, rows[-1])) == 1:
                    rows[-1] = [c or ("Eve" if h in rest["owner"][0] else "") for c, (h, _) in zip(rows[-1], cols)]
            d = os.path.join(self.tmp.name, "r%d" % seed)
            self.ok("init", d=d)
            p = self.put("r%d.csv" % seed, comma(rows, R.choice(",;\t")))
            out = self.ok("import", p, d=d)
            S = T.Plan(d).S
            self.assertEqual(sorted(T.label(t) for t in T.live(S, "task")), sorted(want), (seed, rows[:4]))
            blob = T.fold(out + json.dumps([x["f"] for x in S.values()], ensure_ascii=False))
            for r in rows:
                for c in r if r and r[0] != cols[0][0] else ():
                    self.assertTrue(T.fold(c) in blob or c in ("Done", "In progress", "3", "2 days", "Low", "Chi & Dev"), (seed, c))
            self.assertIn("nothing new", self.ok("import", p, d=d))


if __name__ == "__main__":
    unittest.main()
