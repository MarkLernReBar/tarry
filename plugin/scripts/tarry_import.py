"""Brings in an export: Asana (CSV or JSON), monday.com (Excel or CSV), Trello (JSON), Microsoft Planner and Project, Jira, ClickUp, Smartsheet, Notion, or any table with a header row.

Every task gets an id worked out from the export, so bringing the same export in twice changes nothing.
Columns Tarry has no field for are kept on the task as x:<column>.
"""
import csv, hashlib, io, json, os, re, zipfile
from datetime import date, datetime, timedelta
from xml.etree import ElementTree

HEADS = {  # header, folded -> what it means here
    "key": "task id,item id,item id (auto generated),id,issue key,card id", "key2": "issue id", "wbs": "wbs,wbs code,outline number",
    "title": "name,task,task name,title,item,item name,summary,subject,card name,to-do,to do,aufgabe,titel,tarea,nombre,tache,nom,tarefa,nome",
    "section": "section/column,section,group,list,list name,bucket,bucket name,phase,stage,abschnitt,gruppe,seccion,grupo,groupe,secao",
    "owner": "assignee,person,people,owner,assigned to,assignees,responsible,members,who,resource names,resource,verantwortlich,zugewiesen an,responsable,asignado a,assigne a,responsavel", "email": "assignee email,email",
    "start": "start date,start,timeline - start,timeline start,begin,planned start,startdatum,fecha de inicio,date de debut,data de inicio", "start2": "start date text",
    "due": "due date,due,deadline,date,end date,end,timeline - end,timeline end,finish,finish date,target date,due on,timeline,dates,fallig am,falligkeitsdatum,fecha limite,fecha de vencimiento,echeance,date d'echeance,data de vencimento", "due2": "due date text",
    "status": "status,state,progress,estado,statut", "kind": "status kind", "percent": "% complete,percent complete,%", "done_at": "completed at,completed,completed on,completion date,completed date,done date,date completed,date closed,date done,resolved,actual finish",
    "days": "days,duration,effort,estimate,estimated days,size,duration (days)", "lead": "calendar days,lead time", "hours": "estimated time,estimated hours,time estimate,hours", "ms": "time estimated", "seconds": "original estimate", "notes": "notes,description,text,details,long text,card description,task content,beschreibung,descripcion,descricao",
    "project": "projects,project,project name,board,board name,plan name", "parent": "parent task,parent,parent item,parent name,parent id,parent key,parent issue",
    "after": "blocked by (dependencies),blocked by,dependencies,depends on,dependent on,predecessors,predecessor,dependency,waits for,inward issue link (blocks)", "gaps": "blocked by with gaps", "blocks": "blocking (dependencies),blocking,blocks,outward issue link (blocks)", "prio": "priority,importance",
    "skip": "created at,last modified,subitems,creation log,last updated,url,followers,card url,short url,created,updated,last viewed,votes,watchers,watchers id,project type,project key,project lead,project lead id,project description,project url,assignee id,reporter id,creator,creator id,work ratio,"
            "forecast start,forecast finish,created by,created date,completed by,is recurring,late,task link,date created,date created text,date updated,date updated text,date closed text,date done text,subtask ids,time estimated text,time spent text,rolled up time,rolled up time text,parent summary",
}
HOURS = re.compile(r"^(?:est\w*\.?|effort|planned|size|time|remaining)?[ (]*(?:hrs?|hours)\.?\)?$|^(?:est\w*\.?|effort|size|time)\b.*\b(?:hrs?|hours)\b")
FIND = {h: k for k, hs in HEADS.items() for h in hs.split(",")}
DONE = {"done", "complete", "completed", "finished", "closed", "true", "yes", "shipped", "100%", "resolved", "erledigt", "fertig", "hecho", "completado", "termine", "fait", "concluido", "feito"}
ABROAD = {"in arbeit": "doing", "en progreso": "doing", "en curso": "doing", "en cours": "doing", "em andamento": "doing", "in bearbeitung": "doing", "offen": "todo", "pendiente": "todo", "a faire": "todo", "a fazer": "todo"}
BLANK = {"", "-", "--", "na", "n/a", "none", "null", "nan", "[]"}
HIGH = {"high", "critical", "urgent", "critical \u26a0\ufe0f", "highest", "important", "blocker", "p0", "p1"}
UNIT = {"m": 1 / 480, "h": 1 / 8, "d": 1, "w": 5, "o": 20}
SUBITEMS = {"subitems", "unterelemente", "subelementos", "sous-elements", "sous-éléments"}
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


# What a team's own status most likely means, first match wins. "done" is never guessed: a task wrongly closed leaves the forecast without a word. None: it sounds finished, so ask.
KINDS = (("todo", r"^(to|not|no|un(started|assigned|scheduled|planned|sorted))\b|\bready (to start|for (dev\w*|work|design|build))\b|backlog|\bnext\b|planned|queue|\bnew\b|ideas?\b|someday|later|upcoming|selected"),
         ("waiting", r"\bwait|await|pending|\bhold\b|blocked|stuck|paused|needs? (info|input)|\bparked\b"),
         (None, r"done|complete|finish|closed|shipped|released|deployed|delivered|published|launched|\blive\b|approved|accepted|signed|sent$|cancel|won.?t|abandon|archive|reject|duplicate"),
         ("waiting", r"\b(clients?|customers?|vendors?|suppliers?|legal|external|approval)\b"),
         ("doing", r"review|\btest|\bqa\b|\buat\b|progress|working|ongoing|under ?way|design|develop|coding|writing|draft|editing|build|revis|proof|staging|\bready (to|for)\b|verif|\bcheck"))


def guess_kind(m, s):
    """(kind, why it can't be told or None) for a status that isn't one of ours."""
    k = next((k for k, rx in KINDS if re.search(rx, m.fold(s))), "")
    return (k, None) if k else ("todo", "sounds finished, so please say" if k is None else "I can't tell what it means")


def plain_status(m, s):
    """todo, doing, waiting or done, if a status is only another word for one of them."""
    s = m.fold(s or "")
    s = "done" if s in DONE else m.ALIAS.get(s, ABROAD.get(s, s))
    return s if s in m.STATUS else None


def own_statuses(m, P, a, rows):
    """The file's own statuses. {folded: {name, n, kind, id if we have it here, new: to be made, told, doubt}}"""
    told, out = {}, {}
    for x in a.kind or ():
        s, _, k = x.rpartition("=")
        k = m.ALIAS.get(m.fold(k), m.fold(k))
        if not s.strip() or k not in m.STATUS:
            raise m.Stop('--kind takes "Their status=todo", doing, waiting or done')
        told[m.fold(s)] = k
    have = {m.fold(s["name"]): s for s in m.stages(P.S) if s["id"] not in m.STATUS}
    for r in rows:
        s = " ".join(m.CONTROL.sub("", str(r.get("status_as") or r.get("status") or "")).split())
        k = m.fold(s)
        if not s or k in BLANK or k not in told and k not in have and plain_status(m, s):
            continue
        if k not in out:
            kind, doubt = guess_kind(m, s)
            if k in have:
                kind, doubt = have[k]["kind"], None
            elif k in told:
                kind, doubt = told[k], None
            elif plain_status(m, r.get("kind")):  # Tarry wrote this file, and said so
                kind, doubt = plain_status(m, r["kind"]), None
            out[k] = {"name": s, "n": 0, "kind": kind, "doubt": doubt, "id": have[k]["id"] if k in have else None, "new": k not in have and bool(a.statuses or k in told) and len(s) <= 60}
        out[k]["n"] += 1
    lost = [k for k in told if k not in out]
    if lost:
        raise m.Stop("No task in the file has the status '%s'" % "', '".join(lost))
    return out


def means(m, extra, h):
    """What a column header stands for, or None."""
    h = m.fold(h)
    return extra.get(h) or FIND.get(h) or ("hours" if HOURS.match(h) else None)


def _cells(z, name, strings, dates):
    """Rows of one worksheet as lists of text."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    for row in ElementTree.fromstring(z.read(name)).iter(ns + "row"):
        out = []
        for c in row.iter(ns + "c"):
            ref, k = re.match(r"[A-Z]*", c.get("r") or "")[0], 0
            for ch in ref:
                k = k * 26 + ord(ch) - 64
            while ref and len(out) < min(k, 400) - 1:
                out.append("")
            v, t = c.find(ns + "v"), c.get("t")
            s = "" if v is None or v.text is None else v.text
            if t == "s" and s:
                s = strings[int(s)]
            elif t == "inlineStr":
                s = "".join(x.text or "" for x in c.iter(ns + "t"))
            elif t is None and s and int(c.get("s") or 0) in dates:
                try:
                    s = (datetime(1899, 12, 30) + timedelta(float(s))).date().isoformat()
                except (ValueError, OverflowError):
                    pass
            out.append(s.strip())
        yield out


def xlsx(m, path):
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    try:
        z = zipfile.ZipFile(path)
        if sum(i.file_size for i in z.infolist()) > 300e6:
            raise m.Stop("That workbook is too big to open safely")
        for i in z.infolist():
            if i.filename.endswith(".xml") and b"<!DOCTYPE" in z.read(i)[:2000]:
                raise m.Stop("That workbook holds something a spreadsheet never does; not opened")
        strings = ["".join(t.text or "" for t in si.iter(ns + "t")) for si in ElementTree.fromstring(z.read("xl/sharedStrings.xml")).iter(ns + "si")] if "xl/sharedStrings.xml" in z.namelist() else []
        dates = set()
        if "xl/styles.xml" in z.namelist():
            st = ElementTree.fromstring(z.read("xl/styles.xml"))
            own = {int(f.get("numFmtId")) for f in st.iter(ns + "numFmt") if re.search(r"[dy]", re.sub(r'"[^"]*"|\[[^\]]*\]', "", f.get("formatCode") or "").lower())}
            xfs = st.find(ns + "cellXfs")
            dates = {i for i, x in enumerate(xfs if xfs is not None else ()) if int(x.get("numFmtId") or 0) in own | set(range(14, 18)) | {22}}
        names = [x for x in z.namelist() if re.match(r"xl/worksheets/[^/]+\.xml$", x)]
        return [list(_cells(z, n, strings, dates)) for n in sorted(names, key=lambda x: (int((re.findall(r"\d+", x) or [0])[-1]), x))]
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, IndexError, ValueError, RuntimeError, NotImplementedError) as e:
        raise m.Stop("That Excel file couldn't be read (%s). Save it as CSV and try that." % e)


def day(s, dmy=False):
    """A date from an export, or None."""
    s = re.sub(r"(?i)^(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*,? ", "", str(s or "").strip())  # "Mon 10/16/17 8:00 AM", "Thursday, January 15th 2026"
    s = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", s)
    if re.match(r"^\d{13}$|^\d{10}$", s):  # seconds or milliseconds since 1970
        return (date(1970, 1, 1) + timedelta(int(s) // (86400000 if len(s) == 13 else 86400))).isoformat()
    year = lambda y: int(y) + (2000 if len(y) == 2 else 0)
    a = re.match(r"^(\d{4})[-/](\d{1,2})[-/](\d{1,2})", s)
    b = SLASHED.match(s)
    c = re.match(r"^(\d{1,2})[ /.-]+([A-Za-z]{3})[a-z]*,?[ /-](\d{4}|\d\d)\b", s)
    d = re.match(r"^([A-Za-z]{3})[a-z]* (\d{1,2}),? (\d{4})", s)
    try:
        if a:
            return date(int(a[1]), int(a[2]), int(a[3])).isoformat()
        if b:
            return (date(year(b[3]), int(b[2]), int(b[1])) if dmy else date(year(b[3]), int(b[1]), int(b[2]))).isoformat()
        if c and c[2].lower() in MONTHS:
            return date(year(c[3]), MONTHS[c[2].lower()], int(c[1])).isoformat()
        if d and d[1].lower() in MONTHS:
            return date(int(d[3]), MONTHS[d[1].lower()], int(d[2])).isoformat()
    except ValueError:
        pass
    return None


SLASHED = re.compile(r"^(?:[A-Za-z]{3,9},? )?(\d{1,2})[/.](\d{1,2})[/.](\d{4}|\d\d)(?!\d)")


def amount(s, unit="d"):
    """(days of work, calendar days) from "3", "5 days", "2h 30m", "1.5w" or "45 edays", or None. A bare number is in the unit given."""
    s = str(s or "").strip().lower().rstrip("?").strip()
    if re.match(r"^\d+(?:[.,]\d+)?$", s):
        return float(s.replace(",", ".")) * UNIT[unit], None
    bits = re.findall(r"(\d+(?:\.\d+)?) ?(e?)(minutes?|mins?|months?|mons?|mo|m|hours?|hrs?|h|days?|d|weeks?|wks?|w)\b", s)
    if not bits or re.sub(r"[\s,]", "", s) != "".join("".join(b) for b in bits):
        return None
    if bits[0][1]:
        return None, sum(float(n) * {"h": 1 / 24, "d": 1, "w": 7}.get(u[0], 0) for n, _, u in bits)
    return sum(float(n) * UNIT["o" if u.startswith("mo") else u[0]] for n, _, u in bits), None


def link_gap(kind, s, size):
    """(gap as Tarry stores it, what was lost in words or None) from the "+2 days" of "3FS+2 days", as Project and Smartsheet write it. e is time by the calendar: "+3 edays", "+e3d". A share, "+50%", is of the size of the one before."""
    head = "start" if kind == "SS" else ""
    m = re.match(r"^([+-]) ?(e?)(\d.*)$", (s or "").strip().lower())
    n = amount(re.sub(r"^([\d.]+ ?)", r"\1e", m[3]) if m[2] else m[3]) if m else None
    if not s:
        return head, None
    share = re.match(r"^[+-] ?(\d+(?:\.\d+)?) ?%$", s.strip())
    if share and amount(size):
        n = [v and v * float(share[1]) / 100 for v in amount(size)]
        m = [None, s.strip()[0]]
    x, by = (None, "") if n is None else (n[0], "d") if n[0] is not None else (n[1], "c")
    if x is None or x > 999 or not x and re.search("[1-9]", s):
        return head, "the gap of %s isn't one I can read, so it isn't kept" % s.strip()
    d = int(-(-x // 1)) if m[1] == "+" else int(x // 1)  # whole days, and never sooner than they said
    return head + ("%s%d%s" % (m[1], d, by) if d else ""), None if d == x and not share else "the gap of %s is counted in whole days, as %s%d" % (s.strip(), m[1], d) + (", and won't follow when the size changes" if share else "")


def whole(x):
    return int(x) if x == int(x) else round(x, 3)


def tables(m, rows, extra, board):
    """Rows under their headers. Copes with monday.com's layout: board name, then per group a title, a header row and items, with subitem tables in between."""
    heads, sub, group, last, out = None, None, None, None, []
    look = lambda r: [means(m, extra, h) for h in r]
    at, lists = 0, False  # which line under the header this is, for tools that link by line number; ClickUp calls a project a list

    def header(r):
        if heads and m.fold(r[0]) not in SUBITEMS:  # monday.com repeats its headers; a task called "To do" under a parent called "Parent" is no header
            old = {m.fold(h) for h in heads if h}
            return m.fold(r[0]) == m.fold(heads[0]) and 2 * sum(m.fold(x) in old for x in r if x) > len(old)
        k = look(r)
        return "title" in k and len(set(filter(None, k))) >= 2 and len([x for x in r if x]) >= 2
    plain = None
    for r in rows:
        full = [x for x in r if x]
        if not full:
            sub = None
            continue
        if header(r):
            if m.fold(r[0]) in SUBITEMS and heads:
                sub = r
            else:
                heads, sub, at, lists = r, None, 0, "space name" in map(m.fold, r)
                if plain is not None and out == [] and board is None:
                    board = plain[0] if len(plain) > 1 else None
                group = plain[-1] if plain else None
                plain = None
            continue
        if heads is None or (len(full) == 1 and r[0] and len([h for h in heads if h]) > 2 and sub is None and any(x for x in out)):
            plain = (plain or []) + [full[0]] if heads is None else [full[0]]
            if heads is None:
                continue
            # one cell under a header: a group title if a header follows, else a task with nothing but a name
            out.append({"title": full[0], "_maybe": True, "_group": group, "_board": board})
            continue
        plain, at = None, at + 1
        row = {"_group": group, "_board": board, "_line": at}
        for h, v in zip(sub if sub and not r[0] else heads, r):
            if h and v:
                k = means(m, extra, h) or "x:" + h.strip()[:60]
                k = "project" if lists and m.fold(h) == "list name" else k
                if k in ("after", "blocks") and k in row:  # Jira writes the header once for every link
                    row[k] += ";" + v
                elif k not in row:
                    row[k] = v
                elif k != "skip":  # two columns for one thing: the first is used, the other is kept
                    row["x:" + h.strip()[:60]] = v
        if sub and not r[0]:
            row["_under"] = last
        elif row.get("title"):
            last = row
        if row.get("title"):
            out.append(row)
    # group titles that were read as tasks: they name the group of what comes after
    groups = {x["_group"] for x in out if not x.get("_maybe")}
    return [x for x in out if not (x.get("_maybe") and x["title"] in groups)]


NAMES = {"feature", "feature name", "user story", "story", "idea", "requirement", "deliverable", "activity", "action", "action item", "issue", "bug", "epic", "initiative", "milestone", "work item", "request", "feature request", "what"}


def name_column(m, rows, extra):
    """No column is called a name: the one that reads like one, or None. A header that says so wins, however long its text. Among the rest: short text, different on every row, beside something we do know."""
    for at, heads in enumerate(rows[:6]):
        known = [means(m, extra, h) for h in heads]
        if len([h for h in heads if h]) < 2 or not any(known):
            continue
        body, best = [r for r in rows[at + 1:] if any(r)], (0, None)
        for n, h in enumerate(heads):
            vs = [r[n] for r in body if n < len(r) and r[n]]
            if not h or known[n] not in (None, "notes") or not vs:
                continue
            words = sum(bool(re.search(r"[^\W\d_]{2}", v)) and day(v) is None and not re.match(r"https?://", v) for v in vs) / len(body)
            score, size = words * len(set(vs)) / len(vs), sum(map(len, vs)) / len(vs)
            if m.fold(h) in NAMES and score > .5:
                return h
            score = score * (1 if size <= 120 else .3) * (.7 if known[n] else 1) - n / 100
            if score > max(.6, best[0]):
                best = (score, h)
        return best[1]
    return None


def workbook(m, sheets, extra):
    """Every sheet that holds tasks. monday.com puts the comments on a sheet of their own, one row each."""
    out, says, skipped = [], [], 0
    for n, rows in enumerate(sheets):
        at = next((i for i, r in enumerate(rows[:5]) if {"item id", "update content"} <= {m.fold(x) for x in r}), None)
        if at is not None:
            cols = [m.fold(h) for h in rows[at]]
            for r in rows[at + 1:]:
                u = {h: v for h, v in zip(cols, r) if v}
                if u.get("item id") and u.get("update content"):
                    says.append(u)
            continue
        xs = tables(m, rows, extra, None)
        if n and xs and not any(x.get(k) for x in xs for k in ("due", "start", "status", "days", "hours", "done_at", "_under", "after")):
            skipped += 1  # a list of people or a lookup, not work
            continue
        out += xs
    return out, says, skipped


def home_project(rows):
    """The project the export was made from. Asana lists every project a task is in, in any order, and names can hold commas: the one all rows share is it."""
    xs = {str(r["project"]).strip() for r in rows if r.get("project")}
    tight = lambda x: "," + re.sub(r", +", ",", x) + ","
    shared = [x for x in xs if all(tight(x) in tight(y) for y in xs)]
    return max(shared, key=len) if shared else None


def trello(m, d):
    lists = {x.get("id"): x for x in d.get("lists") or []}
    who = {x.get("id"): x.get("fullName") or x.get("username") for x in d.get("members") or []}
    checks = {}
    for c in d.get("checklists") or []:
        checks.setdefault(c.get("idCard"), []).append(c)
    out = []
    for c in d.get("cards") or []:
        li = lists.get(c.get("idList"), {})
        if c.get("closed") or li.get("closed"):
            continue
        r = {"key": c.get("id"), "title": c.get("name") or "(untitled)", "_group": li.get("name"), "_board": d.get("name"), "notes": c.get("desc"), "due": c.get("due"), "start": c.get("start"),
             "owner": ", ".join(filter(None, (who.get(i) for i in c.get("idMembers") or []))), "status": "done" if c.get("dueComplete") or m.fold(li.get("name", "")) in DONE else m.fold(li.get("name", "")), "status_as": li.get("name")}
        if c.get("labels"):
            r["x:Labels"] = ", ".join(x.get("name") or x.get("color") or "" for x in c["labels"])
        out.append(r)
        for ch in checks.get(c.get("id"), []):
            for it in ch.get("checkItems") or []:
                out.append({"key": it.get("id"), "title": it.get("name") or "(untitled)", "_group": li.get("name"), "_board": d.get("name"), "_under": r, "due": it.get("due"), "status": "done" if it.get("state") == "complete" else ""})
    return out


def asana(m, xs):
    out, by = [], {}

    def walk(t, up):
        mem = (t.get("memberships") or [{}])[0]
        a = t.get("assignee") or {}
        r = {"key": t.get("gid"), "title": t.get("name") or "(untitled)", "_group": (mem.get("section") or {}).get("name") or (up or {}).get("_group"), "_board": (mem.get("project") or (t.get("projects") or [{}])[0] or {}).get("name") or (up or {}).get("_board"), "owner": a.get("name"), "email": a.get("email"),
             "start": t.get("start_on"), "due": t.get("due_on") or t.get("due_at"), "done_at": t.get("completed_at"), "status": "done" if t.get("completed") else "", "notes": t.get("notes"), "_needs": [x.get("gid") for x in t.get("dependencies") or []]}
        for c in t.get("custom_fields") or []:
            if c.get("display_value"):
                k = FIND.get(m.fold(c.get("name")))
                r["x:" + str(c["name"])[:60] if k not in ("prio", "status") or r.get(k) else k] = str(c["display_value"])
        if up:
            r["_under"] = up
        out.append(r)
        by[t.get("gid")] = r
        for s in t.get("subtasks") or []:
            walk(s, r)
    for t in xs:
        walk(t, None)
    return out


def rows_of(m, path, extra):
    try:
        return _rows_of(m, path, extra)
    except (KeyError, TypeError, AttributeError, csv.Error, RecursionError) as e:
        raise m.Stop("That file isn't laid out like an export I know (%s: %s). Save it as a CSV with a header row and try that." % (type(e).__name__, e))


def _rows_of(m, path, extra):
    name = os.path.splitext(os.path.basename(path))[0]
    if not os.path.isfile(path):
        raise m.Stop("There is no file %s" % path)
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:4] == b"\xd0\xcf\x11\xe0":
        raise m.Stop("That is an old or password-protected Excel file. Open it, save it as .xlsx or CSV, and try that.")
    if raw[:2] == b"PK":  # whatever its name says
        sheets = xlsx(m, path)
        rows, says, skipped = workbook(m, sheets, extra)
        guess = None if rows or not sheets else name_column(m, sheets[0], extra)
        if guess:
            extra[m.fold(guess)] = "title"
            rows, says, skipped = workbook(m, sheets, extra)
        return rows, "Excel", name, says, skipped
    if raw[:2] not in (b"\xff\xfe", b"\xfe\xff") and b"\0" in raw[:4000]:
        raise m.Stop("That isn't a table. A CSV, Excel, or Asana or Trello JSON export will work.")
    text = raw.decode("utf-8-sig") if not raw.startswith((b"\xff\xfe", b"\xfe\xff")) and _utf8(raw) else raw.decode("utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else "cp1252", "replace")
    if text.lstrip()[:1] in "{[" and text.lstrip():
        try:
            d = json.loads(text)
        except ValueError as e:
            raise m.Stop("That JSON is damaged: %s" % e)
        if isinstance(d, dict) and isinstance(d.get("cards"), list) and isinstance(d.get("lists"), list):
            return trello(m, d), "Trello", d.get("name") or name, [], 0
        xs = d.get("data") if isinstance(d, dict) else d
        if isinstance(xs, list) and xs and all(isinstance(x, dict) and "gid" in x for x in xs):
            return asana(m, xs), "Asana", name, [], 0
        raise m.Stop("That JSON isn't an Asana or Trello export. A CSV or Excel export will work.")
    said = re.match(r"sep=(.)\r?\n", text)  # a line Excel understands
    text = text[said.end():] if said else text
    top = re.sub(r'"[^"]*"', "", next((x for x in text[:20000].split("\n") if x.strip()), ""))
    d = said[1] if said else max(",;\t|", key=top.count)
    csv.field_size_limit(10 ** 8)
    rows = [[c.strip() for c in r] for r in csv.reader(io.StringIO(text.replace("\0", ""), newline=""), delimiter=d)]
    out = tables(m, rows, extra, None)
    guess = None if out else name_column(m, rows, extra)
    if guess:
        extra[m.fold(guess)] = "title"
        out = tables(m, rows, extra, None)
    return out, "Asana" if any("key" in r and "_group" in r for r in out) and "Section/Column" in text[:2000] else "table", name, [], 0


def _utf8(raw):
    try:
        raw.decode("utf-8-sig")
        return True
    except UnicodeDecodeError:
        return False


def split_names(P, s):
    """The first person named, and the rest. "Nair, Priya" can't be told from two people, unless we know them."""
    s = re.sub(r"\[\d+%\]", "", s).strip()  # Project writes "Ana[50%]", ClickUp "[Ana, Ben]"
    xs = [x.strip() for x in re.split(r"[,;]", s[1:-1] if s[:1] + s[-1:] == "[]" else s) if x.strip()]
    return (xs[0], xs[1:]) if xs else (None, [])


def run(m, P, a):
    extra = {}
    for x in a.map or ():
        k, eq, v = x.partition("=")
        if not eq or v not in HEADS and not v.startswith("x:"):
            raise m.Stop('--map takes "Column name=field"; fields are %s, or x:Anything' % ", ".join(HEADS))
        extra[m.fold(k)] = v
    told = set(extra)
    rows, kind, name, says, skipped = rows_of(m, a.file, extra)
    guessed = [k for k in extra if k not in told]
    if not rows:
        raise m.Stop("No tasks found. The file needs a header row with a name column (Name, Task or Title) and at least one more. If yours is called something else: --map \"Its name=title\"")
    for r in rows:
        r["title"] = " ".join(m.CONTROL.sub("", str(r["title"])).split()) or "(untitled)"
        for k in ("due", "start", "done_at", "after", "blocks", "parent", "prio", "owner", "email", "key"):
            if m.fold(r.get(k) or "") in BLANK:
                r.pop(k, None)
        if re.match(r"^\d\.\d+E\+\d+$", str(r.get("key") or "")):  # a spreadsheet rounded the ids, so many tasks share one
            del r["key"]
        for k in ("due", "start"):  # ClickUp gives a moment, and the day it was where the person sat
            if r.get(k + "2") and (not r.get(k) or re.search("[A-Za-z]{3}", r[k + "2"]) and day(r[k + "2"])):
                r[k] = r[k + "2"]
            v = str(r.get(k) or "")
            for part in (" \u2192 ", " to ", " - ", " \u2013 "):  # a stretch of days in one cell
                x, _, y = v.partition(part)
                if y and day(x) and day(y) or y and SLASHED.match(x) and SLASHED.match(y):
                    r["start"], r["due"] = x, y
    slashed = [SLASHED.match(str(r.get(k) or "")) for r in rows for k in ("due", "start", "done_at")]
    slashed = [x for x in slashed if x]
    dmy = any(int(x[1]) > 12 for x in slashed)
    unsure = slashed and not dmy and not any(int(x[2]) > 12 for x in slashed)
    named = {m.fold(r["title"]): r for r in rows if r.get("project")}

    common = home_project(rows)

    def board(r, hops=0):  # a subtask often comes without its project; it goes where its parent is
        up = r.get("_under") or named.get(m.fold(r.get("parent") or ""))
        return a.project or (r.get("project") and common) or (r.get("project") or "").split(",")[0].strip() or (board(up, hops + 1) if up and up is not r and hops < 9 else None) or r.get("_board") or name
    seen, ids, bad, new, same = {}, {}, [], 0, 0
    for r in rows:  # ids first, so links can point forward
        home = r.get("key") or "|".join([board(r), str(r.get("_group") or r.get("section") or ""), str((r.get("_under") or {}).get("title", "")), r["title"]])
        n = seen[home] = seen.get(home, 0) + 1
        r["_id"] = "t_" + hashlib.sha256(("%s|%s" % (home, n)).encode()).hexdigest()[:12]
        ids.setdefault(m.fold(r["title"]), []).append(r)
    keys = {str(r[k]): r for k in ("key2", "key") for r in rows if r.get(k)}
    lines = {str(r["_line"]): r for r in rows if r.get("_line")} if not any(r.get("key") for r in rows) else {}
    wbs, odd_links = {}, []
    for r in rows:
        if r.get("wbs"):
            wbs.setdefault(str(r["wbs"]), r)

    def look(s, near):
        """A task named in a link: by key, or by title, nearest first (same project)."""
        s = re.sub(r" \(https?://\S+\)$", "", str(s))  # Notion adds the address
        if str(s) in keys:
            return keys[str(s)]
        xs = [x for x in ids.get(m.fold(s), []) if x is not near]
        return next((x for x in xs if board(x) == board(near)), xs[0] if xs else None)

    def links(s, near):
        """Asana separates linked names with commas, and names can hold commas: take the longest run that is a task."""
        parts, out, i = [x for x in re.split(r"[,;\n]", s)], [], 0
        while i < len(parts):
            for j in range(len(parts), i, -1):
                hit = look(",".join(parts[i:j]).strip(), near)
                if hit:
                    out.append((hit, ""))
                    i = j
                    break
            else:
                x = re.match(r"^(\d+)\s*(FS|SS|FF|SF)?\s*([+-].*)?$", parts[i].strip(), re.I)  # Project and Smartsheet: 3, 3FS+2 days, 3SS
                hit = x and (keys.get(x[1]) or lines.get(x[1]))
                if hit and (x[2] or "FS").upper() in ("FS", "SS"):
                    g, lost = link_gap((x[2] or "").upper(), x[3], hit.get("days"))
                    out.append((hit, g))
                    if lost:
                        odd_links.append("'%s' waits for '%s': %s" % (near["title"], hit["title"], lost))
                elif hit:
                    odd_links.append("'%s' has to finish when '%s' %s (%s); Tarry can only say when a task may start, so that link is left out" % (near["title"], hit["title"], "finishes" if x[2].upper() == "FF" else "starts", parts[i].strip()))
                elif parts[i].strip():
                    bad.append("'%s' waits for '%s', which isn't in the file" % (near["title"], parts[i].strip()))
                i += 1
        return out
    theirs = own_statuses(m, P, a, rows)
    projects, made, needs = {m.fold(m.label(p)): p["id"] for p in m.live(P.S, "project")}, [], {}
    for r in rows:
        for x, g in links(r["after"], r) if r.get("after") else []:
            needs.setdefault(r["_id"], {})[x["_id"]] = g
        for x, g in links(r["blocks"], r) if r.get("blocks") else []:
            needs.setdefault(x["_id"], {}).setdefault(r["_id"], g)
        for k in r.get("_needs") or ():
            if str(k) in keys:
                needs.setdefault(r["_id"], {}).setdefault(keys[str(k)]["_id"], "")
        for s in str(r.get("gaps") or "").split("; "):  # our own export: "Plaster +2 calendar days"
            m_ = m.GAP_SAID.match(s)
            x = look(m_["name"], r) if m_ else None
            if x and x["_id"] in needs.get(r["_id"], {}):
                needs[r["_id"]][x["_id"]] = m.gap_stored(m_["head"], m_["sign"], int(m_["n"] or 0), "calendar" in (m_["cal"] or ""))
    for r in rows:
        b = board(r)
        if m.fold(b) not in projects:
            projects[m.fold(b)] = i = "pr_" + hashlib.sha256(m.fold(b).encode()).hexdigest()[:12]
            P.put("project", i, {"name": b[:300]}, "import " + os.path.basename(a.file))
            made.append(b)
        if r["_id"] in P.S:
            same += 1
            continue
        x_ = lambda k, v: f.setdefault("x:" + k, m.CONTROL.sub("", str(v))[:5000])  # what has no field is kept as text
        f = {"title": r["title"][:2000], "project": projects[m.fold(b)]}
        sec = r.get("section") or r.get("_group")
        if sec and m.fold(sec) not in ("untitled section", "(no section)"):
            f["section"] = str(sec)[:300]
        for k in ("start", "due"):
            if r.get(k):
                v = day(r[k], dmy)
                if v:
                    f[k] = v
                else:
                    f["x:" + k] = str(r[k])[:5000]
                    bad.append("'%s': %s '%s' isn't a date; kept as text" % (r["title"], k, str(r[k])[:60]))
        if f.get("start") and f.get("due") and f["start"] > f["due"]:
            bad.append("'%s' starts after it is due; start left out" % r["title"])
            f["x:start"] = f.pop("start")
        s = m.fold(r.get("status") or "")
        pc = re.match(r"^(\d+(?:\.\d+)?) ?%?$", str(r.get("percent") or ""))
        pc = float(pc[1]) if pc else None
        finished = day(r.get("done_at"), dmy) or m.fold(r.get("done_at") or "") in DONE or pc == 100 or s == "done" and m.fold(r.get("status_as") or s) not in DONE
        s2 = "done" if s in DONE or finished else m.ALIAS.get(s, ABROAD.get(s, s))
        own = theirs.get(m.fold(r.get("status_as") or r.get("status") or ""))
        ours = own and (own["id"] or own["new"])
        if own and not finished and (ours or r.get("kind")):
            s2 = own["kind"]
        if pc and pc < 100 and s2 not in ("waiting", "done"):
            s2 = "doing"
        if pc and pc != 100:
            x_("% complete", "%g" % pc)
        if s2 in m.STATUS:
            f["status"] = s2
        if ours and own["kind"] == s2:
            own["id"] = own["id"] or P.define(own["name"], {"kind": s2}, "import " + os.path.basename(a.file))
            P.notes = [n for n in P.notes if not n.startswith("status: ")]  # said below, with how many
            f["word"] = own["id"]
        elif s and (s2 not in m.STATUS or own and (ours or r.get("kind"))):  # a finished task in "In review" is done, and keeps the word as text
            x_("Status", r["status"])
        if f.get("status") == "todo":
            del f["status"]
        if f.get("status") == "done":
            f["done_at"] = min(day(r.get("done_at"), dmy) or f.get("due") or m.iso(P.today), m.iso(P.today))
        who, rest = split_names(P, r.get("owner") or "") if r.get("owner") else (r.get("email"), [])
        if who:
            mail = str(r.get("email") or "").strip()
            try:
                f["owner"] = P.person("%s <%s>" % (who, mail) if "@" in mail and "@" not in who else who, make=True)
            except m.Stop as e:
                bad.append("'%s': %s" % (r["title"], e))
            if rest:
                f["x:Also on it"] = ", ".join(rest)
        for k, unit, by in (("days", "d", 1), ("hours", "h", 1), ("ms", "h", 3600000), ("seconds", "h", 3600)):
            if r.get(k) in (None, "") or "days" in f or "lead" in f:
                continue
            v = str(r[k])
            n = (float(v) / by * UNIT["h"], None) if by > 1 and re.match(r"^\d+(\.\d+)?$", v) else amount(v, unit)
            if n and n[0] is not None and n[0] <= 2000 and (n[0] or k == "days"):  # no estimate is often written as 0
                f["days"] = whole(n[0])
            elif n and n[1] and n[1] <= 2000:
                f["lead"] = whole(n[1])
            elif not n and k == "days":
                x_("Size", v)
        n = amount(r.get("lead"))
        if n and "days" not in f and 0 < (n[0] or n[1] or 0) <= 2000:
            f["lead"] = whole(n[0] or n[1])
        p = m.fold(r.get("prio") or "")
        if p in HIGH or p in ("low", "lowest", "minor", "trivial"):
            f["prio"] = "high" if p in HIGH else "low"
        if p and p not in ("high", "medium", "normal", "low", "none", "500"):  # P0 and P1 are both high here, and not the same thing to them
            x_("Priority", r["prio"])
        if r.get("notes"):
            f["notes"] = m.CONTROL.sub("", str(r["notes"]))[:20000]
        up = r.get("_under") or (look(r["parent"], r) if r.get("parent") else None) or (wbs.get(str(r["wbs"]).rpartition(".")[0]) if r.get("wbs") else None)
        if r.get("parent") and not up:
            bad.append("'%s' is part of '%s', which isn't in the file" % (r["title"], str(r["parent"])[:60]))
        if up and up["_id"] != r["_id"]:
            f["parent"] = up["_id"]
        if needs.get(r["_id"]):
            f["after"] = [x for x in needs[r["_id"]] if x != r["_id"]]
            f.update({"gap:" + x: needs[r["_id"]][x] for x in f["after"] if needs[r["_id"]][x]})
        if r.get("project") and "," in str(r["project"]) and str(r["project"]).strip() != b:
            f["x:Projects"] = str(r["project"])[:300]
        f.update({k: str(v)[:5000] for k, v in r.items() if k.startswith("x:") and v})
        P.put("task", r["_id"], {k: v for k, v in f.items() if v not in (None, [], "")}, "import " + os.path.basename(a.file))
        new += 1
    noted = 0
    for u in says:
        i = "n_" + hashlib.sha256((u.get("post id") or u["item id"] + u["update content"]).encode()).hexdigest()[:12]
        if u["item id"] in keys and i not in P.S:
            when = day(u.get("created at"), dmy)
            P.put("note", i, {"on": keys[u["item id"]]["_id"], "text": u["update content"][:20000], **({"said_by": u["user"][:200]} if u.get("user") else {}), **({"said_at": when} if when else {})}, "import " + os.path.basename(a.file))
            noted += 1
    for i in sorted(m.looped(P.S)):  # an export can hold a circle; one link at a time goes until there is none
        while True:
            ring = m.loop(P.S, i)
            if not ring:
                break
            on = list(dict.fromkeys(ring))
            t, x = next(((P.S[a], b) for a in on for b in P.S[a]["f"].get("after") or () if b in on), (None, None))
            if t:
                P.put("task", t["id"], {"after": [y for y in t["f"]["after"] if y != x] or None})
                bad.append("'%s' waits for '%s' in a circle; that link left out" % (m.label(t), m.label(P.S[x])))
                continue
            # the link was inherited: from a task further up, or it points at one
            t = next((P.S[a] for a in on if P.S[a]["f"].get("after")), None) or next((P.S[a] for a in on if P.S[a]["f"].get("parent")), None)
            cut = "after" if t["f"].get("after") else "parent"
            P.put("task", t["id"], {cut: None})
            bad.append("'%s' is in a circle; its %s left out" % (m.label(t), "links" if cut == "after" else "place under another task"))
    bad += odd_links
    F, came = m.forecast(P.S, P.today), {r["_id"] for r in rows}
    print("%s: %s brought in%s%s" % (kind, m.many(new, "task"), ", with %s" % m.many(noted, "comment") if noted else "", ", %d already here" % same if same else ""))
    for k in guessed:
        print("  no column is called a name, so the task names came from '%s'. If that's wrong: undo, then --map \"Its header=title\"" % k)
    if skipped:
        print("  %s left out: a list with no dates, status or sizes" % m.many(skipped, "sheet"))
    for p in m.live(P.S, "project"):
        if any(t["id"] in came for t in m.tasks_of(P.S, p["id"])):
            print("  " + m.project_line(P, F, p))
    for n in P.notes:
        print("  " + n)
    said = lambda o: "'%s' as %s (%s%s)" % (o["name"], m.SAY[o["kind"]].lower(), m.many(o["n"], "task"), ": " + o["doubt"] if o["doubt"] else "")
    kept, left = [o for o in theirs.values() if o["new"] and o["id"]], [o for o in theirs.values() if not o["id"] and not o["new"] and len(o["name"]) <= 60]
    if kept:
        print("  their statuses kept as yours: %s. If one is wrong: undo, then --kind \"%s=waiting\"" % ("; ".join(map(said, kept)), kept[0]["name"]))
    if left and not a.statuses and len(left) <= 40 and new:
        print("  their own statuses can come along as yours. --statuses would keep %s. To put one right: --kind \"%s=waiting\"" % ("; ".join(map(said, left)), left[0]["name"]))
    steps = {str(r["section"]) for r in rows if r.get("section")} if kind == "Asana" and new and not any(r.get("status") for r in rows) else set()
    if len(steps) > 1 and 2 * sum(bool(plain_status(m, x)) or not guess_kind(m, x)[1] for x in steps) > len(steps):
        print("  the sections (%s) look like steps. To make them statuses: --map \"Section/Column=status\" --statuses" % ", ".join(sorted(steps)[:6]))
    odd = [] if a.statuses or kept else sorted({r["status"] for r in rows if r.get("status") and not r.get("kind") and m.ALIAS.get(m.fold(r["status"]), ABROAD.get(m.fold(r["status"]), m.fold(r["status"]))) not in m.STATUS and m.fold(r["status"]) not in DONE}, key=str)
    if odd and kind != "Trello":
        print("  statuses I didn't recognise, kept as text and counted as to do: " + ", ".join(odd[:12]))
    if unsure:
        print("  dates like %s were read as month/day. If yours are day/month, undo this and save the export with another date format." % slashed[0][0])
    if bad:
        print("  %s to look at:" % m.many(len(bad), "thing"))
        for b in bad[:15]:
            print("    " + b)
        if len(bad) > 15:
            print("    and %d more" % (len(bad) - 15))
    print("NOTHING SAVED: this was a rehearsal" if a.dry_run else "saved %s" % P.save() if P.new else "nothing new")
