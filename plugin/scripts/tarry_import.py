"""Brings in an export: Asana (CSV or JSON), monday.com (Excel or CSV), Trello (JSON or CSV), Microsoft Planner and Project, Jira, ClickUp, Smartsheet, Notion, or any table with a header row.

Every task gets an id worked out from the export, so bringing the same export in twice changes nothing, and a newer copy of it changes what nobody has changed here.
Columns Tarry has no field for are kept on the task as x:<column>. Where it had to guess, it says so.
"""
import collections, contextlib, csv, hashlib, io, json, os, re, unicodedata, zipfile
from datetime import date, datetime, timedelta
from xml.etree import ElementTree

HEADS = {  # header, folded -> what it means here
    "key": "task id,item id,item id (auto generated),id,issue key,card id", "key2": "issue id", "wbs": "wbs,wbs code,wbs number,outline number,#,no,nr,num,row", "level": "outline level,level,indent level",
    "title": "name,task,task name,title,task title,item,item name,summary,subject,card name,to-do,to do", "sub": "subtask,sub-task,sub task,subtasks,sub-tasks,subtask name",
    "section": "section/column,section,group,list,list name,bucket,bucket name,phase,stage",
    "owner": "assignee,person,people,owner,assigned to,assignees,responsible,members,who,by whom,resource names,resource,lead,dri,pm,account manager,author,agent", "email": "assignee email,email",
    "start": "start date,start,timeline - start,timeline start,begin,planned start", "start2": "start date text",
    "due": "due date,due,deadline,date,end date,end,timeline - end,timeline end,finish,finish date,target date,due on,by when,timeline,dates", "due2": "due date text",
    "status": "status,state,progress", "kind": "status kind", "percent": "% complete,percent complete,%,percentage", "done_at": "completed at,completed,completed on,completion date,completed date,done date,date completed,date closed,date done,resolved,resolved date,actual finish,actual end,done,complete,finished,due complete",
    "days": "days,duration,effort,estimate,estimated days,size,duration (days)", "lead": "calendar days,lead time", "hours": "estimated time,estimated hours,time estimate,hours", "minutes": "minutes", "weeks": "weeks", "ms": "time estimated", "seconds": "original estimate", "notes": "notes,description,text,details,long text,card description,task content,comments,remarks",
    "project": "projects,project,project name,board,board name,plan name", "parent": "parent task,parent,parent item,parent name,parent id,parent key,parent issue",
    "after": "blocked by (dependencies),blocked by,dependencies,depends on,dependent on,predecessors,predecessor,dependency,waits for,inward issue link (blocks)", "gaps": "blocked by with gaps", "with": "helpers", "blocks": "blocking (dependencies),blocking,blocks,outward issue link (blocks)", "prio": "priority,importance", "archived": "archived",
    "skip": "created at,last modified,subitems,creation log,last updated,url,followers,card url,short url,created,updated,last viewed,votes,watchers,watchers id,project type,project key,project lead,project lead id,project description,project url,assignee id,reporter id,creator,creator id,work ratio,"
            "forecast start,forecast finish,created by,created date,completed by,is recurring,late,task link,date created,date created text,date updated,date updated text,date closed text,date done text,subtask ids,time estimated text,time spent text,rolled up time,rolled up time text,parent summary,"
            "attachment count,checklist item total count,checklist item completed count,vote count,comment count,last activity date,list id,board id,due reminder",
}
ABROAD_HEADS = {  # the same in other languages, where a date such as 3/4 is 3 April
    "title": "aufgabe,vorgang,titel,tarea,nombre,tache,nom,tarefa,nome,attivita,taak,taaknaam,zadanie,uppgift,opgave,タスク,タスク名,作業,任务,任务名称", "sub": "teilaufgabe,subtarea,sous-tache,subtarefa",
    "section": "abschnitt,gruppe,seccion,grupo,groupe,secao,etapa,fase,etape", "wbs": "nro,numero",
    "owner": "verantwortlich,zustandig,zugewiesen an,responsable,asignado a,assigne a,responsavel,responsabile,verantwoordelijke,ansvarig,担当者,担当,负责人", "start": "startdatum,beginn,start am,fecha de inicio,inicio,date de debut,debut,data de inicio,inizio,data inizio,begindatum,開始日,开始日期",
    "due": "fallig am,fallig,falligkeitsdatum,ende,enddatum,frist,termin,fecha limite,fecha de vencimiento,fecha de fin,fin,echeance,date d'echeance,date de fin,data de vencimento,prazo,data de fim,scadenza,data fine,einddatum,期限,終了日,締切,截止日期",
    "status": "estado,statut,stato,situacao,ステータス,状態,状态", "days": "dauer,aufwand,duracion,estimacion,duree,estimation,duracao,estimativa,durata,duur", "hours": "stunden,horas,heures,ore,uren",
    "notes": "beschreibung,bemerkung,bemerkungen,notizen,notiz,descripcion,detalle,notas,nota,descricao,observacoes,commentaire,commentaires,remarques,note,opmerkingen,備考,メモ,备注", "project": "projekt,proyecto,projet,projeto,progetto", "prio": "prioritat,prioridad,priorite,prioridade,priorita,prioriteit,優先度",
    "after": "vorganger,depende de,dependencias,depend de,dipende da", "parent": "ubergeordnete aufgabe,tarea principal",
}
WEAK = {"date", "dates", "timeline", "name", "item", "state", "progress", "details", "text", "people", "who", "lead", "pm", "author", "agent", "account manager", "email", "list", "group", "level", "row", "num", "nome", "nom", "nombre", "nota", "notas", "note", "fase", "size", "late", "url", "complete", "done"}  # may mean something else: a clearer header goes first
GUESS = [(k, re.compile(x)) for k, x in (  # a header with other words around it, if what is in the column fits
    ("key", r"^(?!client|customer|parent|epic|order|company)(?:\w+ )?(?:id|ref)$|^(?:task|item|issue|bug|ticket|activity|defect|story|card) (?:#|no|number|code|key|ref)$"), ("start", r"^(?!.*actual).*\b(?:start|begin|starts)\b"), ("done_at", r"\bactual (?:end|finish)|\bcomplet(?:ed|ion) (?:date|on)\b|^date (?:completed|finished|closed)"),
    ("due", r"^(?!.*\b(?:found|reported|created|opened|logged|raised|received|meeting|chang\w*|modified|updated|order|invoice|birth|last|actual|sent|added|approved|days|signed|hired|paid|complet\w*|closed)\b).*\b(?:due|deadline|finish|end|date|needed by|when|by when|eta)\b"),
    ("percent", r"%|\b(?:pct|percent)\b"), ("owner", r"\b(?:owner|assigned|assignee|responsible|accountable|responsable)\b"), ("status", r"\b(?:status|progress)\b"), ("prio", r"\b(?:priority|prio)\b"),
    ("days", r"\b(?:how long|time needed|duration|effort|estimated?)\b(?!.*\b(?:cost|points?|budget|price|life|value|date)\b)"), ("after", r"\b(?:depend\w*|predecessors?|prerequisites?)\b"), ("section", r"\b(?:phase|section|objective|workstream)\b"), ("notes", r"\b(?:notes?|comments?|remarks)\b"))]
HOURS = re.compile(r"^(?:est\w*\.?|effort|planned|size|time|remaining)?[ (]*(?:hrs?|hours)\.?\)?$|^(?:est\w*\.?|effort|size|time)\b.*\b(?:hrs?|hours)\b")
ABROAD_FIND = {h: k for k, hs in ABROAD_HEADS.items() for h in hs.split(",")}
FIND = dict(ABROAD_FIND, **{h: k for k, hs in HEADS.items() for h in hs.split(",")})
DONE = {"done", "complete", "completed", "finished", "closed", "true", "yes", "shipped", "100%", "resolved", "erledigt", "fertig", "hecho", "completado", "termine", "fait", "concluido", "feito", "completato", "fatto", "klaar", "gereed", "voltooid", "\u5b8c\u4e86", "\u5b8c\u6210", "published", "delivered", "launched", "deployed", "released", "merged", "fixed", "solved", "\u2611", "\u2705", "\u2713", "\u2714", "\u2611\ufe0f", "\u2714\ufe0f"}
ENDED = {"published", "delivered", "launched", "deployed", "released", "merged", "fixed", "solved", "shipped"}  # done, most likely: said, because it can also mean that someone has to look at it
TICKS = {"x", "y", "1", "ok", "\u2713", "\u2714", "\u2611", "\u2705", "\u2714\ufe0f", "\u2611\ufe0f", "si", "ja", "oui", "sim"}  # in a column that asks whether it is done
UNTICKED = {"false", "no", "n", "0", "\u2610", "\u2717", "\u2718", "\u274c", "nein", "non", "nao", "nee", "not started", "not done", "open", "pending", "to do", "todo"}
CLOSED = {"cancelled", "canceled", "won't do", "wont do", "won\u2019t do", "won't fix", "wontfix", "dropped", "abandoned", "rejected", "duplicate", "withdrawn", "abgebrochen", "cancelado", "annule", "annullato", "geannuleerd"}  # there is no work left in it
NOBODY = {"tbd", "tbc", "tba", "?", "??", "unassigned", "nobody", "no one", "open", "any", "anyone", "all", "everyone", "everybody", "team", "the team", "whole team", "all hands", "alle", "todos", "tous", "tutti", "iedereen"}
HEADS_FOUND = {h for hs in HEADS.values() for h in hs.split(",")}
ERRORS = {"#ref!", "#n/a", "#name?", "#value!", "#div/0!", "#null!", "#num!", "#spill!", "#calc!", "#error!"}
MARK = re.compile(r"^(?:[xX1*\u2022\u00d7]|[\u2580-\u25ff\u2b1b\u2b1c\u2713\u2714\u2705\ufe0f]+)$")
ABROAD = {"in arbeit": "doing", "en progreso": "doing", "en curso": "doing", "en cours": "doing", "em andamento": "doing", "in bearbeitung": "doing", "offen": "todo", "pendiente": "todo", "a faire": "todo", "a fazer": "todo", "por hacer": "todo", "in corso": "doing", "da fare": "todo", "bezig": "doing", "te doen": "todo", "\u9032\u884c\u4e2d": "doing", "\u8fdb\u884c\u4e2d": "doing", "\u672a\u7740\u624b": "todo", "\u672a\u5f00\u59cb": "todo", "\u2610": "todo", "ongoing": "doing", "underway": "doing"}
BLANK = {"", "-", "--", "na", "n/a", "none", "null", "nan", "[]"}
HIGH = {"high", "critical", "urgent", "critical \u26a0\ufe0f", "highest", "important", "blocker", "p0", "p1", "alta", "hoch", "haute", "hoog", "\u9ad8"}
LOW = {"low", "lowest", "minor", "trivial", "baja", "baixa", "bassa", "niedrig", "basse", "laag", "\u4f4e"}
UNIT = {"m": 1 / 480, "h": 1 / 8, "d": 1, "w": 5, "o": 20}
SUBITEMS = {"subitems", "unterelemente", "subelementos", "sous-elements", "sous-éléments"}
MONTHS = {m: i % 12 + 1 for i, m in enumerate(("jan feb mar apr may jun jul aug sep oct nov dec ene fev mrt abr mai juin juil ago set okt - dic gen - marz avr mag giu lug aout sett out - dez - fevr maar avri mei - - agos sept otto - dici - febr - - maio - - - - ott - -").split()) if m != "-"}
TIME = re.compile(r"^(?:w(?:ee)?k? ?\d|kw ?\d|month \d|day \d|q[1-4]\b|(?:%s)[a-z]*\b)|^[mtwrfs]$|^(?:mon|tue|wed|thu|fri|sat|sun|tu|th|sa|su)[a-z]*$" % "|".join("jan feb mar apr may jun jul aug sep oct nov dec".split()))


def plain(m, h):
    """A header without what decorates it: units, stars, faces, underscores."""
    return " ".join(re.sub(r"[^\w%#&/' -]", " ", re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", m.fold(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", h))).replace("_", " ")).split()).strip(" -/'")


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
    s = s if s in DONE or s in m.ALIAS or s in ABROAD else re.sub(r"^[\W_]+|[\W_]+$", "", s) or s  # "\U0001f7e2 Done"
    s = "done" if s in DONE or s in CLOSED else m.ALIAS.get(s, ABROAD.get(s, s))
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
        if not s or k in BLANK or k not in told and k not in have and plain_status(m, s) and not (r.get("kind") and s not in m.SAY.values()):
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
    """What a column header stands for: (field, how sure: 0 told, 1 plain, 2 other words around it, 3 a word that can mean something else), or (None, 9)."""
    full, h = m.fold(h), plain(m, h)
    if full in extra:
        return extra[full], 0
    if full in ("\u2713", "\u2714", "\u2705", "\u2611", "\u2714\ufe0f", "\u2611\ufe0f"):
        return "done_at", 1
    k = FIND.get(full) or FIND.get(h) or FIND.get(re.sub(r"^(?:task|item) (?=owner|status|start|due|end|assigned|priority|notes|duration)", "", h))
    unit = re.search(r"[(\[](h|hrs?|hours?|std|min|mins|minutes?|w|wks?|weeks?)\.?[)\]]", full)
    if unit and (k == "days" or k is None and GUESS_DAYS.search(h)):
        return {"h": "hours", "s": "hours", "m": "minutes", "w": "weeks"}[unit[1][0]], 1
    if k == "days" and re.search(r"point|cost|budget|[$\u20ac\u00a3]", full):
        return None, 9
    if k:
        return k, 3 if full in WEAK or h in WEAK else 1
    if HOURS.match(full) or HOURS.match(h):
        return "hours", 1
    return next(((k, 2) for k, x in GUESS if x.search(h)), (None, 9))


GUESS_DAYS = dict(GUESS)["days"]
NAMES = {"feature", "feature name", "user story", "story", "idea", "requirement", "deliverable", "activity", "activity name", "action", "actions", "action item", "action items", "issue", "bug", "epic", "initiative", "milestone", "work item", "request", "feature request", "what",
         "key result", "headline", "post", "content title", "segment", "session", "short description", "task description", "description of work", "scope of work", "event", "role", "position", "tasks", "to-dos", "todo", "todos"}


def title_column(m, fields, heads, body, look):
    """Which column names the tasks, and whether a header said so. A plain name wins, however long its text; then the column that reads like one: words, different on every row."""
    seen = {}

    def reads(n):
        if n not in seen:
            vs = [r[n] for r in body[:600] if n < len(r) and r[n]]
            words = sum((bool(re.search(r"[^\W\d_]{2}|[^\W\d_a-zA-Z]", v)) or look[n][0] == "title" and bool(re.search(r"[^\W\d_]", v))) and day(v) is None and not re.match(r"https?://|[\w.+-]+@", v) for v in vs)
            seen[n] = (words / len(vs), len(set(vs)) / len(vs), len(vs) / max(1, len(body[:600])), sum(map(len, vs)) / len(vs)) if vs else (0, 0, 0, 0)
        return seen[n]
    cols = range(len(heads))
    for n in cols:
        if look[n] == ("title", 0):
            return n, True
    if len(heads) > 1 and m.fold(heads[1]) == "subitems":  # monday.com puts the item first, whatever the team calls it
        return 0, means(m, {}, heads[0])[0] == "title"
    named = [n for n in cols if look[n] == ("title", 1)]
    good = [n for n in named if reads(n)[0] > .5]
    weak = [n for n in cols if look[n] == ("title", 3) and reads(n)[0] > .5]
    own = [n for n in cols if plain(m, heads[n]) in NAMES and look[n][1] and reads(n)[0] > .5]
    if good:
        return good[0], True
    if weak and not any(reads(n)[1] > reads(weak[0])[1] + .1 for n in own):
        return weak[0], True
    best = (0, None)
    for n in cols:
        words, unlike, full, size = reads(n)
        if n in own and words * unlike > .5:
            return n, False
        k = fields[n]
        if k in (None, "notes", "project", "section") and not (look[n][1] == 9 and TIME.match(m.fold(heads[n]))) or (k == "title" and words > .5):
            score = words * unlike * full * (1 if size <= 120 else .3) * {"notes": .7, "section": .9}.get(k, 1) * (1 if heads[n] else .9) - n / 100
            if score > max(.5, best[0]):
                best = (score, n)
    if best[1] is not None and not (any(plain(m, h) in NAMES or re.search(r"\b(?:tasks?|sprint|story|to-?dos?)\b", plain(m, h)) for h in heads) or sum(k in WORK for k in fields if k)):
        return None, False  # words beside numbers, and nothing says that it is work
    if best[1] is None and (named or weak):
        return (named or weak)[0], True
    if best[1] is None and sum(k in WORK for k in fields if k) > 1:  # clearly work, so take the best there is and say so
        best = max(((reads(n)[0] * reads(n)[1] * reads(n)[2], -n) for n in cols if fields[n] in (None, "notes", "project", "section") and reads(n)[0] > .5), default=(0, None))
        return None if best[1] is None else -best[1], False
    return best[1], False


WORK = {"owner", "start", "due", "status", "done_at", "days", "lead", "hours", "minutes", "weeks", "prio", "section", "after", "parent", "percent"}


def fits(m, k, sure, vs):
    """What this column can be, going by what is in it. A start "09:00" is a time of day and no date."""
    share = lambda test: sum(map(test, vs)) / len(vs) if vs else 0
    number = lambda v: re.match(r"^\d+(?:[.,]\d+)?\s*%?$", v)
    if not vs or sure == 0:
        return k
    if k in ("status", "done_at") and all(map(number, vs)) and not set(vs) <= {"0", "1"} and share(lambda v: day(v) is not None or bool(re.match(r"^[3-7]\d{4}$", v))) < .5:
        return "percent"
    if k in ("due", "start", "done_at"):
        got = share(lambda v: when(v, False, NOW)[0] is not None or bool(SLASHED.match(v)) or k != "start" and any(when(x, False, NOW)[0] for x in re.split(r" (?:to|-|\u2013|\u2192) ", v)))
        ticks = share(lambda v: m.fold(v) in DONE | TICKS | UNTICKED) if k == "done_at" else 0
        return k if got + ticks > (.4 if sure == 2 else 0) else None
    if k == "percent":
        return k if any(map(number, vs)) else None
    if k == "wbs":
        return k if share(lambda v: re.match(r"^\d+(?:\.\d+)*\.?$", v) is not None) == 1 else None
    if k == "level":
        return k if share(lambda v: re.match(r"^\d\d?$", v) is not None) == 1 else None
    if k == "key" and sure == 2:
        return k if len(set(vs)) == len(vs) else None
    if k == "notes" and sure == 2:
        return None if all(map(number, vs)) else k
    if k == "days" and sure == 2:
        return k if any(amount(v) for v in vs) else None
    if k == "owner" and sure > 1:
        return k if share(lambda v: number(v) is None and day(v) is None) > .5 else None
    return k


def columns(m, extra, heads, body, tell):
    """What each column holds: a list of fields, None for one that is kept as text, and which column names the tasks."""
    look = [means(m, extra, h) if h else (None, 9) for h in heads]
    fields, taken = [None] * len(heads), set()
    has = lambda n: [r[n] for r in body if n < len(r) and r[n] and m.fold(r[n]) not in BLANK and m.fold(r[n]) not in ERRORS]
    for sure in (0, 1, 2, 3):
        for n, (k, s) in enumerate(look):
            if s != sure or not k:
                continue
            k = k if k in ("title", "skip") else fits(m, k, s, has(n))
            if k and (k not in taken or s < 2 and k != "title" or k in ("after", "blocks", "skip")):
                fields[n] = k
                taken.add(k)
    if "email" in taken and "owner" not in taken:  # somebody's address, but nothing says that they do the work
        fields = [None if k == "email" and look[n][1] == 3 else k for n, k in enumerate(fields)]
    t, said = title_column(m, fields, heads, body, look)
    for n, k in enumerate(fields):
        if n != t and (k == "title" or k is None and look[n][0] == "title"):
            fields[n] = "owner" if "owner" not in taken and plain(m, heads[n]) == "name" and t is not None else None
            if fields[n]:
                taken.add("owner")
                tell["read"].append((heads[n], "owner"))
    if t is not None:
        fields[t] = "title"
        if not said:
            tell["title"].append(heads[t] or "column %s" % letter(t))
    tell["read"] += [(heads[n], fields[n]) for n in range(len(heads)) if look[n][1] == 2 and fields[n] and n != t]
    tell["known"] += [(heads[n], fields[n]) for n in range(len(heads)) if look[n][1] != 2 and fields[n] and fields[n] != "skip" and n != t]
    return fields, t


OURS = {"task id": "key", "name": "title", "section/column": "section", "status": "status", "assignee": "owner", "assignee email": "email", "start date": "start", "due date": "due", "completed at": "done_at", "days": "days", "calendar days": "lead",
        "forecast start": "skip", "forecast finish": "skip", "projects": "project", "parent task": "parent", "blocked by (dependencies)": "after", "priority": "prio", "notes": "notes", "blocked by with gaps": "gaps", "helpers": "with", "status kind": "kind",
        "repeats": "=every", "repeats until": "=ends", "waiting on": "=waiting_on", "waiting until": "=until", "began": "=begun", "days left": "=left", "left as of": "=left_at", "parent id": "_pid", "blocked by ids": "_aids"}  # the columns `export` writes. Any other is a field of the team's own


def our_columns(m, extra, heads, body):
    """What each column holds, if Tarry wrote this file: its ids are like nobody else's. Else None."""
    hs = [m.fold(h) for h in heads]
    if not {"task id", "name", "status"} <= set(hs):
        return None
    ids = [r[hs.index("task id")] for r in body if len(r) > hs.index("task id") and r[hs.index("task id")]]
    if not ids or not all(OUR_ID.match(x) for x in ids):
        return None
    fields = [extra.get(h) or OURS.get(h) for h in hs]
    heads[:] = [re.sub(r" \(yours\)$", "", h) for h in heads]
    return fields


OUR_ID = re.compile(r"^t_[0-9a-z]{9,12}(?:~\d+)?\Z", re.A)  # ~2 is the second round of one that repeats


def letter(n):
    return (letter(n // 26 - 1) if n > 25 else "") + chr(65 + n % 26)


class Indented(str):
    """A cell set in from the left, and how far."""


def set_in(s, deep=0):
    """The text without the blanks around it. Two or more blanks in front, or Excel's own indent, set it in; one is a slip of the thumb."""
    t = s.strip()
    front = len(s) - len(s.lstrip(" \u00a0\t\u3000"))
    if t and (deep or front > 1):
        t = Indented(t)
        t.deep = deep * 100 + front
    return t


def _cells(root, ns, strings, styles, base, tell):
    """Rows of one worksheet as lists of text. Rows that were left out of the file because they are blank come back as blank ones."""
    at = 0
    for row in root.iter(ns + "row"):
        want = int(row.get("r") or at + 1)
        for _ in range(min(want - at - 1, 200)):
            yield []
        at, out = max(want, at + 1), []
        for c in row.iter(ns + "c"):
            ref, k = re.match(r"[A-Z]*", c.get("r") or "")[0], 0
            for ch in ref:
                k = k * 26 + ord(ch) - 64
            while ref and len(out) < min(k, 400) - 1:
                out.append("")
            v, t = c.find(ns + "v"), c.get("t")
            s = "" if v is None or v.text is None else v.text
            style = styles.get(int(c.get("s") or 0)) if t in (None, "n") and s else None
            if t == "s" and s:
                s = strings[int(s)]
            elif t == "inlineStr":
                s = "".join(x.text or "" for x in c.iter(ns + "t"))
            elif t == "b":
                s = "TRUE" if s == "1" else "FALSE"
            elif style:
                try:
                    n = float(s)
                    if style == "%":
                        s = "%g%%" % round(n * 100, 2)
                    else:
                        d = datetime(1899, 12, 30) + timedelta(n + base, seconds=.5)
                        clock = d.strftime("%H:%M")
                        s = clock if n < 1 and style != "d" else d.date().isoformat() + (" " + clock if clock != "00:00" else "")
                except (ValueError, OverflowError):
                    pass
            elif t in (None, "n") and re.match(r"^-?\d+\.\d{9,}$|.*E-?\d+$", s):
                s = "%.12g" % float(s)
            if len(s) > 1000000:  # Excel holds 32,767
                raise ValueError("a cell with %d million characters in it" % (len(s) // 1000000))
            if not s and c.find(ns + "f") is not None:
                tell["unworked"].append(c.get("r") or "")
            out.append(set_in(s, styles.get("deep", {}).get(int(c.get("s") or 0), 0)))
        yield out


class Unsafe(Exception):
    pass


class Careful(ElementTree.TreeBuilder):
    """Stops at a document type, which is where a file can say that one word stands for a billion, wherever it is and in whatever encoding."""
    def doctype(self, *_):
        raise Unsafe


def xlsx(m, path, tell):
    """The sheets of a workbook in their order: (name, rows, {(row, column): text} for what merged cells cover, whether it is hidden)."""
    try:
        z = zipfile.ZipFile(path)
        if sum(i.file_size for i in z.infolist()) > 300e6:
            raise m.Stop("That workbook is too big to open safely")
        has = z.namelist()

        def opened(name):
            root = ElementTree.fromstring(z.read(name), ElementTree.XMLParser(target=Careful()))
            return root, root.tag[:root.tag.index("}") + 1] if "}" in root.tag else ""  # Excel's strict files use another namespace
        strings, styles, base, order = [], {}, 0, []
        if "xl/sharedStrings.xml" in has:
            root, ns = opened("xl/sharedStrings.xml")
            strings = ["".join(t.text or "" for x in si for t in ([x] if x.tag == ns + "t" else x.iter(ns + "t") if x.tag == ns + "r" else ())) for si in root.iter(ns + "si")]
        if "xl/styles.xml" in has:
            root, ns = opened("xl/styles.xml")
            own = {int(f.get("numFmtId")): re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", f.get("formatCode") or "").lower() for f in root.iter(ns + "numFmt")}
            xfs = root.find(ns + "cellXfs")
            for i, x in enumerate(xfs if xfs is not None else ()):
                n = int(x.get("numFmtId") or 0)
                f = own.get(n, "d" if n in (14, 15, 16, 17) else "dh" if n == 22 else "h" if n in (18, 19, 20, 21) else "%" if n in (9, 10) else "")
                deep = next((y.get("indent") for y in x.iter(ns + "alignment") if y.get("horizontal") in (None, "left", "distributed")), None)
                if (deep or "").isdigit() and int(deep):
                    styles.setdefault("deep", {})[i] = int(deep)
                styles[i] = "%" if "%" in f else "dh" if re.search("[dy]", f) and "h" in f else "d" if re.search("[dy]", f) else "h" if "h" in f else None
        if "xl/workbook.xml" in has:
            root, ns = opened("xl/workbook.xml")
            base = 1462 if any(x.get("date1904") in ("1", "true") for x in root.iter(ns + "workbookPr")) else 0
            where = {}
            if "xl/_rels/workbook.xml.rels" in has:
                where = {x.get("Id"): x.get("Target") or "" for x in opened("xl/_rels/workbook.xml.rels")[0]}
            for x in root.iter(ns + "sheet"):
                f = where.get(next((v for k, v in x.attrib.items() if k.endswith("}id")), None), "")
                order.append((f.lstrip("/") if f.startswith("/") else "xl/" + f, x.get("name") or "", x.get("state") in ("hidden", "veryHidden")))
        order = [x for x in order if x[0] in has and "worksheets/" in x[0]] or [(x, "", False) for x in sorted((x for x in has if re.match(r"xl/worksheets/[^/]+\.xml$", x)), key=lambda x: (int((re.findall(r"\d+", x) or [0])[-1]), x))]
        out = []
        for f, name, hidden in order:
            root, ns = opened(f)
            rows, under = list(_cells(root, ns, strings, styles, base, tell)), {}
            for x in root.iter(ns + "mergeCell"):
                a = re.match(r"^([A-Z]+)(\d+):([A-Z]+)(\d+)$", x.get("ref") or "")
                if a and int(a[4]) - int(a[2]) < 5000:
                    c, top = sum((ord(ch) - 64) * 26 ** i for i, ch in enumerate(reversed(a[1]))) - 1, int(a[2]) - 1
                    if top < len(rows) and c < len(rows[top]):
                        under.update({(i, c): rows[top][c] for i in range(top + 1, int(a[4]))})
            out.append((name, rows, under, hidden))
        return out
    except Unsafe:
        raise m.Stop("That workbook holds something a spreadsheet never does; not opened")
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, IndexError, ValueError, RuntimeError, NotImplementedError) as e:
        raise m.Stop("That Excel file couldn't be read (%s). Save it as CSV and try that." % e)


NOW = date.today()


def day(s, dmy=False):
    """A date from an export, or None."""
    return when(s, dmy)[0]


def when(s, dmy=False, near=None):
    """(date, what was assumed): "year" when none was written, "number" for one of Excel's day numbers, "time" when a time of day stood beside it. The first two only with a day to be near to."""
    whole_, s = str(s or "").strip(), re.sub(r"(?i)^(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,? ", "", str(s or "").strip())  # "Mon 10/16/17 8:00 AM", "Thursday, January 15th 2026"
    s = re.sub(r"(?<=\d)(?:st|nd|rd|th)\b", "", s)
    if re.match(r"^\d{13}$|^\d{10}$", s):  # seconds or milliseconds since 1970
        return (date(1970, 1, 1) + timedelta(int(s) // (86400000 if len(s) == 13 else 86400))).isoformat(), None
    if near and re.match(r"^[34567]\d{4}(?:\.\d+)?$", s):
        return (date(1899, 12, 30) + timedelta(int(float(s)))).isoformat(), "number"
    year = lambda y: int(y) + (2000 if len(y) == 2 else 0)
    month = lambda x: MONTHS.get(_bare(x)[:4]) or MONTHS.get(_bare(x)[:3])
    a = re.match(r"^(\d{4})[-/.\u5e74](\d{1,2})[-/.\u6708](\d{1,2})", s)
    b = SLASHED.match(s)
    c = re.match(r"^(\d{1,2})\.?(?:[ /-]| de )*([^\W\d_]{3,})\.?,?(?:[ /-]| de )*'?(\d{4}|\d\d)\b(?!:)", s)
    d = re.match(r"^([^\W\d_]{3,})\.? (\d{1,2}),? '?(\d{4})\b", s)
    how = "time" if re.search(r"\d:\d\d", whole_) and not re.search(r"\b(?:00:00|12:00(?::00)? AM|0:00)|T\d|\b(?:8:00 AM|5:00 PM)", whole_, re.I) else None
    try:
        if a:
            return _real(int(a[1]), int(a[2]), int(a[3])), how
        if b:
            x, y = int(b[1]), int(b[2])
            return (_real(year(b[3]), y, x) if (dmy or x > 12) and y <= 12 else _real(year(b[3]), x, y)), how
        if c and month(c[2]):
            return _real(year(c[3]), month(c[2]), int(c[1])), how
        if d and month(d[1]):
            return _real(int(d[3]), month(d[1]), int(d[2])), how
        if near:  # no year: the nearest such day, looking further ahead than back
            c = re.match(r"^(\d{1,2})\.?(?:[ /-]| de )*([^\W\d_]{3,})\.?$", s)
            d = re.match(r"^([^\W\d_]{3,})\.? (\d{1,2})$", s)
            b = re.match(r"^(\d{1,2})[/.](\d{1,2})\.?$", s)
            md = (month(c[2]), int(c[1])) if c else (month(d[1]), int(d[2])) if d else ((int(b[2]), int(b[1])) if (dmy or int(b[1]) > 12) and int(b[2]) <= 12 else (int(b[1]), int(b[2]))) if b else (None, 0)
            if md[0]:
                return min((date(near.year + n, *md) for n in (-1, 0, 1)), key=lambda x: abs((x - near).days - 60)).isoformat(), "year"
    except ValueError:
        pass
    return None, None


def _bare(x):
    return "".join(c for c in unicodedata.normalize("NFKD", x.lower()) if not unicodedata.combining(c))


def _real(y, mo, d):
    return date(y, mo, d).isoformat() if 1970 <= y < 2200 else None


SLASHED = re.compile(r"^(?:[A-Za-z]{3,9},? )?(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d\d)(?!\d)")
UNITS = {"tag": "d", "jour": "d", "dia": "d", "giorn": "d", "dag": "d", "stunde": "h", "std": "h", "heure": "h", "hora": "h", "ore": "h", "uur": "h", "woche": "w", "semaine": "w", "semana": "w", "settiman": "w"}


def amount(s, unit="d"):
    """(days of work, calendar days) from "3", "5 days", "2h 30m", "1.5w", "0:45" or "45 edays", or None. A bare number is in the unit given."""
    s = re.sub(r"^(?:~|\u2248|about|approx\.?|ca\.?) ?", "", _bare(str(s or "").strip()).rstrip("?").strip())
    if re.match(r"^\d+(?:[.,]\d+)?$", s):
        return float(s.replace(",", ".")) * UNIT[unit], None
    clock = re.match(r"^(\d{1,2}):(\d\d)(?::\d\d)?$", s)
    if clock:
        return (int(clock[1]) + int(clock[2]) / 60) * UNIT["h"], None
    s = re.sub(r"[a-z]{3,}", lambda x: next((u for w, u in UNITS.items() if x[0].startswith(w)), x[0]), s)
    bits = re.findall(r"(\d+(?:[.,]\d+)?) ?(e?)(minutes?|mins?|months?|mons?|mo|m|hours?|hrs?|h|days?|d|weeks?|wks?|w)\b", s)
    if not bits or re.sub(r"[\s,.]", "", s) != re.sub("[,.]", "", "".join("".join(b) for b in bits)):
        return None
    n_ = lambda n: float(n.replace(",", "."))
    if bits[0][1]:
        return None, sum(n_(n) * {"h": 1 / 24, "d": 1, "w": 7}.get(u[0], 0) for n, _, u in bits)
    return sum(n_(n) * UNIT["o" if u.startswith("mo") else u[0]] for n, _, u in bits), None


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


def find_header(m, rows, extra):
    """Where the header is: the row, near the top, whose cells say the most about what is under them. None if there is none."""
    best, top = (0, None), next((n for n, r in enumerate(rows) if any(r)), 0)
    for at, r in enumerate(rows[top:top + 40], top):
        cells = [x for x in r if x]
        ks = {k if k != "title" or s != 3 else "name" for k, s in (means(m, extra, h) for h in cells if len(h) < 60) if k}
        score = len(ks) + .5 * ("title" in ks) + .5 * (any(plain(m, h) in NAMES for h in cells)) + .3 * (sum(bool(TIME.match(m.fold(h))) or day(h) is not None for h in cells) > 2 and not day(cells[0]))
        if len(cells) == 1 and ("title" in ks or plain(m, cells[0]) in NAMES) and all(sum(map(bool, x)) < 2 for x in rows[at:]) and m.fold(cells[0]) not in WEAK:
            return at  # a list with nothing but names
        if len(cells) > 1 and score > best[0]:
            best = (score, at)
    return best[1]


def two_rows(m, extra, rows, at):
    """A header spread over two rows: "Planned" over Start and End, or weeks over days. Returns the header as one row, and how many rows below it belong to it."""
    heads, over = list(rows[at]), lambda r: [next((r[j] for j in range(n, -1, -1) if j < len(r) and r[j]), "") for n in range(max(map(len, rows[at:at + 2] + [r])))]
    known = lambda h: means(m, extra, h)[1] < 9 or bool(TIME.match(m.fold(h)))
    low = rows[at + 1] if at + 1 < len(rows) else []
    t = next((n for n, h in enumerate(heads) if means(m, extra, h)[0] == "title" or plain(m, h) in NAMES), None)
    if sum(map(bool, low)) > 1 and t is not None and not (t < len(low) and low[t]) and all(known(x) and day(x) is None for x in low if x):
        top = over(heads)
        both = [(top[n], low[n]) if n < len(low) and low[n] else (heads[n] if n < len(heads) else "", "") for n in range(max(len(heads), len(low)))]
        lows = [m.fold(b) for _, b in both if b]
        return [(b if lows.count(m.fold(b)) == 1 else a + " " + b) if b else a for a, b in both], 1
    names = [m.fold(h) for h in heads if h]
    if len(set(names)) < len(names) and at and any(rows[at - 1]):
        top = over(rows[at - 1])
        return [top[n] + " " + h if h and names.count(m.fold(h)) > 1 and top[n] else h for n, h in enumerate(heads)], 0
    return heads, 0


def tables(m, rows, extra, tell, merged=()):
    """Rows under their headers. Copes with a title above the table, headings between the tasks, and monday.com's layout: board name, then per group a title, a header row and items, with subitem tables in between."""
    at = find_header(m, rows, extra)
    if at is None:
        return []
    first, wall = at, [plain(m, h) for h in rows[at] if h]
    if len(wall) > 1 and all((m.ALIAS.get(x, ABROAD.get(x, x)) in m.STATUS or x in DONE or x in ("doing", "review", "in review", "testing", "ideas")) for x in wall):  # one column per status, a task in each cell
        tell["wall"].append(", ".join(h for h in rows[at] if h))
        return [{"title": c, "status": h, "_group": None, "_board": None} for n, h in enumerate(rows[at]) for r in rows[at + 1:] for c in r[n:n + 1] if h and c]
    heads, low = two_rows(m, extra, rows, at)
    same = lambda r: sum(m.fold(x) in {m.fold(h) for h in rows[first] if h} for x in r if x)
    names = [m.fold(h) for h in heads]
    body = [r for i, r in enumerate(rows) if i > at + low and any(r)]
    joined = heads != rows[at] and not low
    mine = our_columns(m, extra, heads, body)
    fields, t = (mine, mine.index("title")) if mine and "title" in mine else columns(m, extra, heads, body, tell)
    tell["ours"] += [1] if mine else []
    if t is None or not any(k and k not in ("title", "skip") for k in fields) and len([h for h in heads if h]) > 1 and not any(TIME.match(h) for h in names) and means(m, extra, heads[t])[1] > 1 and plain(m, heads[t]) not in NAMES:
        return []
    first_col = [r[t] for r in body if t < len(r) and r[t]]
    if len(first_col) > 1 and all(means(m, extra, x)[1] < 2 and means(m, extra, x)[0] not in ("title", None) for x in first_col):
        raise m.Stop("That table is turned on its side: each task is a column. In Excel copy it, Paste Special, Transpose, save that, and try again.")
    again = lambda r: t < len(r) and t < len(rows[first]) and m.fold(r[t]) == m.fold(rows[first][t]) != "" and 2 * same(r) > len([h for h in rows[first] if h]) or len([x for x in r if x]) > 1 and [m.fold(x) for x in r if x] == [m.fold(h) for h in rows[first] if h]
    monday = "subitems" in names or any(h.startswith("item id (auto") for h in names) or any(again(r) for r in rows[at + 1:])
    above = [" ".join(x for x in r if x) for r in rows[:at - joined] if any(r)]
    lone = [next(x for x in r if x) for r in rows[:at] if sum(map(bool, r)) == 1]
    board = group = None
    if monday and lone:
        board, group = lone[0] if len(lone) > 1 else None, lone[-1]
        above = lone[1:-1]
    elif lone and above and above[0] == lone[0] and 2 < len(lone[0]) <= 60 and lone[0][-1] not in ".!?":
        board, above = lone[0], above[1:]
    tell["above"] += [x for x in above if m.fold(x) not in SUBITEMS]
    lists = "space name" in names  # ClickUp calls a project a list
    lined = {n for n, h in enumerate(heads) if not h and [r[n] for r in body if n < len(r) and r[n]] == [str(i + 1) for i in range(len([1 for r in body if n < len(r) and r[n]]))]}  # a column that only counts the rows
    bars = bar_columns(m, heads, fields, body)
    rank = lambda hs: sorted(range(len(hs)), key=lambda n: means(m, extra, hs[n])[1] if hs[n] else 9)  # the clearest header first, where two columns are for one thing
    order, out, sub, last, top, blank, start = rank(heads), [], None, None, None, True, at + low
    i = at + low
    while i + 1 < len(rows):
        i += 1
        r = rows[i]
        if merged and any(r):
            r = [x or n != t and merged.get((i, n)) or "" for n, x in enumerate(r + [""] * (len(heads) - len(r)))]
        full = [n for n, x in enumerate(r) if x]
        if len(full) > 1 and not any(re.search(r"\w|[^\x00-\x7f]", x) for x in r):  # a line drawn with dashes
            continue
        if not full:
            sub, blank = None, True
            continue
        if again(r):
            start = i
            if out and out[-1].get("_maybe"):
                group = out.pop()["title"]
            sub, blank = None, True
            continue
        if m.fold(r[0]) in SUBITEMS and "title" in [means(m, extra, h)[0] for h in r[1:]]:
            under = []
            for x in rows[i + 1:]:
                if not any(x) or x[0]:
                    break
                under.append(x)
            sub = (r, columns(m, extra, r, under, collections.defaultdict(list))[0], rank(r))
            continue
        if blank and out and len(full) > 1 and "title" in [means(m, extra, r[n])[0] for n in full] and all(means(m, extra, r[n])[1] < 9 for n in full):  # another table further down, with columns of its own
            return settle(m, out, tell) + tables(m, [[]] * i + rows[i:], extra, tell, {k: v for k, v in dict(merged).items() if k[0] > i})
        if len(full) == 1 and (sub is None or r[0]) and len([h for h in heads if h]) > 1:  # with a subitem table open, what starts in the first column is not a subitem
            n, text = full[0], r[full[0]]
            wordy = re.search(r"[^\W\d_]{2}", text) and day(text) is None
            if n == t or wordy and fields[n] in (None, "section", "project", "wbs", "key", "due", "start", "done_at", "status"):
                out.append({"title": text, "_maybe": True, "_group": group, "_board": board, "_line": i - start, "_blank": blank, "_aside": n != t, "_wide": len([h for h in heads if h]) > 2, "_row": i + 1, "_after": monday, "_in": getattr(text, "deep", 0) if n == t else 0})
                last, blank = out[-1], False
                continue
        blank, bare = False, []
        row = {"_group": group, "_board": board, "_line": i - start, "_row": i + 1, "_h": {}}
        hs, ks, ns = sub if sub and not r[0] else (heads, fields, order)
        empty = {}
        for n in ns:
            v = r[n] if n < len(r) else ""
            k = ks[n]
            if not v and k and hs[n]:
                empty.setdefault(k, hs[n])
            if m.fold(v) in ERRORS:
                tell["errors"].append(v)
                v = ""
            if not v or n in lined:
                continue
            h = " ".join(hs[n].split())[:60] or "Column " + letter(n)
            if n in bars and hs is heads:
                row.setdefault("_bars", []).append(n)
                continue
            k = "project" if lists and m.fold(h) == "list name" else k
            if k in ("after", "blocks") and k in row:  # Jira writes the header once for every link
                row[k] += ";" + v
            elif k and k not in row:
                row[k] = v
                row["_h"][k] = h
                if k in empty and k not in ("after", "blocks", "skip", "notes", "key"):
                    tell["instead"].append("'%s' for a blank '%s'" % (h, " ".join(empty[k].split())))
            elif k != "skip":  # no field for it, or a second column for one thing: kept under its own name
                name = "x:" + h
                while name in row:
                    name += " +"
                row[name] = v
                if not hs[n]:
                    bare.append(h)
        for n in range(len(hs), len(r)):  # cells to the right of the last header
            if r[n]:
                row["x:Column " + letter(n)] = r[n]
                bare.append("Column " + letter(n))
        if row.get("_bars"):
            spread(m, row, heads, bars, "due" in fields or "start" in fields, tell)
        if sub and not r[0]:
            row["_under"] = last
        elif row.get("sub"):  # the task in one column, its parts in the next
            if row.get("title") and not (top and top["title"] == row["title"]):
                top = {"title": row["title"], "_group": group, "_board": board, **{k: row[k] for k in ("section", "project") if k in row}}
                out.append(top)
            row["title"], row["_under"] = row.pop("sub"), top
        elif row.get("title"):
            last = top = row
        if re.match(r"^(?:grand |sub-?)?(?:totals?|sum|summe|gesamt|totale|totaal)\b(?: \w+)?[: ]*$", m.fold(row.get("title") or "")) and all(n == t or re.match(r"^[^\w]*[\d.,: ]+\W*[a-z]{0,5}$", r[n].lower()) for n in full):
            tell["totals"].append(" ".join(r[n] for n in full))
        elif row.get("title"):
            row["_in"] = getattr(r[t], "deep", 0) if not sub and t < len(r) else 0
            tell["bare"] += bare
            out.append(row)
        elif not monday:
            tell["nameless"].append("row %d (%s)" % (i + 1, ", ".join(x for x in r if x)[:100]))
    keep_down(m, out, heads, fields, tell)
    return settle(m, out, tell)


def bar_columns(m, heads, fields, body):
    """Columns that draw a bar chart: a week, a month or a day for each, and nothing but marks under them."""
    ns = [n for n, h in enumerate(heads) if h and fields[n] is None and (TIME.search(m.fold(h).split(" ")[-1]) or TIME.match(m.fold(h)) or day(h))]
    return {n: heads[n] for n in ns} if len(ns) > 2 and all(MARK.match(r[n]) for r in body for n in ns if n < len(r) and r[n]) else {}


def spread(m, row, heads, bars, dated, tell):
    """The first and last marked column as dates, if the headers are dates and the sheet has no others. Else the names of the columns, as text."""
    ns, on = list(bars), row.pop("_bars")
    dmy = any(int(x[1]) > 12 for x in map(SLASHED.match, bars.values()) if x)
    ds = [day(bars[n], dmy) for n in ns]
    if all(ds) and ds == sorted(ds) and not dated:
        step = min((date.fromisoformat(b) - date.fromisoformat(a)).days for a, b in zip(ds, ds[1:]))
        row["start"], row["due"] = day(bars[min(on)], dmy), (date.fromisoformat(day(bars[max(on)], dmy)) + timedelta(max(step, 1) - 1)).isoformat()
        tell["bars"].append("start and due dates came from the columns that are marked, %s to %s" % (bars[ns[0]], bars[ns[-1]]))
    else:
        row["x:Marked"] = ", ".join(" ".join(bars[n].split()) for n in sorted(on))[:5000]
        tell["bars"].append("the marked columns (%s to %s) are kept as text: x:Marked" % (" ".join(bars[ns[0]].split()), " ".join(bars[ns[-1]].split())))


def keep_down(m, out, heads, fields, tell):
    """A phase written on its first row only, the way merged cells are saved: it holds for the rows below. Where a name is ever repeated from one row to the next, a blank one is blank."""
    rows = [r for r in out if not r.get("_maybe")]
    if "section" not in fields or "key" in fields:
        return
    got = [r.get("section") for r in rows]
    if not got or not got[0] or any(a and a == b for a, b in zip(got, got[1:])) or got.count(None) * 2 < len(got) - got.count(None) or len(set(got)) - (None in got) < len(got) - got.count(None):
        return
    for a, b in zip(rows, rows[1:]):
        if not b.get("section"):
            b["section"] = a["section"]
    tell["down"].append(heads[fields.index("section")])


def settle(m, out, tell):
    """Rows with one cell: a heading for the rows below it, or a task with nothing but a name?"""
    groups = {x["_group"] for x in out if not x.get("_maybe")}
    out = [x for x in out if not (x.get("_maybe") and x["title"] in groups)]  # monday.com's group titles, read already
    maybe = [n for n, x in enumerate(out) if x.get("_maybe")]
    leads = lambda n: n + 1 < len(out) and not out[n + 1].get("_maybe")
    even = maybe and maybe[0] == 0 and all(leads(n) and out[n]["_wide"] for n in maybe)  # the list opens with one, and each has work under it
    spaced = all(out[n]["_blank"] and leads(n) for n in maybe)
    heads = set()
    for n in reversed(maybe):
        x, text = out[n], out[n]["title"]
        sign = x["_aside"] or text.endswith(":") or text.isupper() and len(text) > 3 or re.match(r"(?i)^(?:phase|week|stage|sprint|section|part|month|quarter|q[1-4]|step)\b ?\d", text)
        if (leads(n) or n + 1 in heads) and (sign or (even or spaced) and not (n + 1 < len(out) and out[n + 1].get("_in", 0) > x["_in"])) and not x["_after"]:  # what is set in under it are its parts
            heads.add(n)
    keep, now = [], None
    for n, x in enumerate(out):
        if n in heads:
            now = x["title"].rstrip(": ")
            tell["headings"].append(now)
        elif x.get("_maybe") and x["_aside"]:
            tell["nameless"].append("row %d (%s)" % (x["_row"], x["title"][:100]))
        else:
            if now:
                x["_group"] = now
            if x.get("_maybe") and x["_wide"]:
                tell["lone"].append(x["title"])
            keep.append(x)
    return keep


def workbook(m, sheets, extra, tell):
    """Every sheet that holds tasks. monday.com puts the comments on a sheet of their own, one row each."""
    got, says = [], []
    for name, rows, merged, hidden in sheets:
        at = next((i for i, r in enumerate(rows[:5]) if {"item id", "update content"} <= {m.fold(x) for x in r}), None)
        if at is not None:
            cols = [m.fold(h) for h in rows[at]]
            for r in rows[at + 1:]:
                u = {h: v for h, v in zip(cols, r) if v}
                if u.get("item id") and u.get("update content"):
                    says.append(u)
            continue
        t = collections.defaultdict(list)
        got.append((name, tables(m, rows, extra, t, merged), t, hidden, any(map(any, rows))))
    work = [bool(xs) and not hidden and any(x.get(k) for x in xs for k in ("due", "start", "status", "days", "hours", "done_at", "owner", "_under", "after")) for _, xs, _, hidden, _ in got]
    if not any(work):
        work = [bool(xs) and not hidden and i == next((j for j, x in enumerate(got) if x[1] and not x[3]), None) for i, (_, xs, _, hidden, _) in enumerate(got)]
    out = []
    for use, (name, xs, t, hidden, full) in zip(work, got):
        if use:
            for x in xs:
                if sum(work) > 1 and name and not re.match(r"(?i)^(?:sheet|tabelle|feuil|hoja|blad|folha|foglio) ?\d*$", name):
                    x["_board"] = name  # a project for each sheet
            out += xs
            for k, v in t.items():
                tell[k] += v
        elif full:
            tell["sheets"].append("%s (%s)" % (name or "a sheet", "hidden" if hidden else "a list with no dates, owners, status or sizes" if xs else "no table of tasks"))
    return out, says


COMPANY = re.compile(r"^(?:Inc|LLC|LLP|Ltd|Limited|PLC|Corp|Co|GmbH|AG|BV|Pty|SA|SARL|SL|S\.A|B\.V)\b", re.I)


def several(r, common, rows):
    """The projects one row names. Asana puts commas between them, and a name can hold commas of its own: "Lumen, Inc. - Website"."""
    if r.get("_homes") or not r.get("project"):
        return r.get("_homes") or []
    parts = []
    for x in (x.strip() for x in str(r["project"]).split(",")):
        if parts and COMPANY.match(x):
            parts[-1] += ", " + x
        elif x:
            parts.append(x)
    own = [x.strip() for x in str(common or "").split(",")]
    if len(own) > 1:  # the name that every row has is one name
        parts = [x.strip() for x in str(r["project"]).split(",")]
        n = next((n for n in range(len(parts)) if parts[n:n + len(own)] == own), None)
        parts = parts if n is None else [common] + parts[:n] + parts[n + len(own):]
    return parts or [str(r["project"]).strip()]


def revive(m, P, rows, off, src):
    """People that undoing an import took away, if this file names them: the same ones again, with what was known about them."""
    lost = [p for p in P.S.values() if p["k"] == "person" and p["id"] in off and p["f"].get("deleted")]
    if not lost:
        return
    for r in rows:
        who = split_names(P, r["owner"])[0] if r.get("owner") else r.get("email")
        k, mail, old = m.fold(who or ""), m.fold(r.get("email") or ""), P.S.get(r["_id"], {"f": {}})["f"]
        for p in lost if k and k not in NOBODY else ():
            n = m.fold(m.label(p))
            if n == k or mail and mail == m.fold(p["f"].get("email", "")) or old.get("deleted") and old.get("owner") == p["id"] and (n.split()[0] == k or k.split()[0] == n):
                if not any(m.fold(m.label(q)) == n for q in m.live(P.S, "person")):
                    P.put("person", p["id"], {"deleted": None}, src)
                    lost = [q for q in lost if q is not p]
                break


def home_project(rows):
    """The project the export was made from. Asana lists every project a task is in, in any order, and names can hold commas: the one all rows share is it."""
    xs = {str(r["project"]).strip() for r in rows if r.get("project")}
    tight = lambda x: "," + re.sub(r", +", ",", x) + ","
    shared = [x for x in xs if all(tight(x) in tight(y) for y in xs)]
    return max(shared, key=len) if shared else None


def trello(m, d, tell):
    """The cards of a board that are not archived, and their comments (the export holds the last 1000 things that happened)."""
    lists = {x.get("id"): x for x in d.get("lists") or []}
    who = {x.get("id"): x.get("fullName") or x.get("username") for x in d.get("members") or []}
    checks = {}
    for c in d.get("checklists") or []:
        checks.setdefault(c.get("idCard"), []).append(c)
    out = []
    for c in d.get("cards") or []:
        li = lists.get(c.get("idList"), {})
        if c.get("closed") or li.get("closed"):
            tell["archived"].append(c.get("name") or "(untitled)")
            continue
        r = {"key": c.get("id"), "title": c.get("name") or "(untitled)", "_group": li.get("name"), "_board": d.get("name"), "notes": c.get("desc"), "due": c.get("due"), "start": c.get("start"),
             "owner": ", ".join(filter(None, (who.get(i) for i in c.get("idMembers") or []))), "status": "done" if c.get("dueComplete") or m.fold(li.get("name", "")) in DONE else m.fold(li.get("name", "")), "status_as": li.get("name")}
        if c.get("labels"):
            r["x:Labels"] = ", ".join(x.get("name") or x.get("color") or "" for x in c["labels"])
        out.append(r)
        for ch in checks.get(c.get("id"), []):
            for it in ch.get("checkItems") or []:
                out.append({"key": it.get("id"), "title": it.get("name") or "(untitled)", "_group": li.get("name"), "_board": d.get("name"), "_under": r, "due": it.get("due"), "status": "done" if it.get("state") == "complete" else ""})
    says = [{"item id": (a["data"].get("card") or {}).get("id"), "update content": a["data"]["text"], "user": (a.get("memberCreator") or {}).get("fullName"), "created at": a.get("date"), "post id": a.get("id")}
            for a in d.get("actions") or [] if a.get("type") == "commentCard" and (a.get("data") or {}).get("text")]
    return out, [{k: v for k, v in x.items() if v} for x in says if x["item id"]]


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
        in_ = [x.get("name") for x in t.get("projects") or [] if x.get("name")] or [x["project"].get("name") for x in t.get("memberships") or [] if x.get("project")]
        if len(in_) > 1:
            r["_homes"] = in_
        if up:
            r["_under"] = up
        out.append(r)
        by[t.get("gid")] = r
        for s in t.get("subtasks") or []:
            walk(s, r)
    for t in xs:
        walk(t, None)
    return out


def rows_of(m, path, extra, tell):
    try:
        return _rows_of(m, path, extra, tell)
    except (KeyError, TypeError, AttributeError, csv.Error, RecursionError) as e:
        raise m.Stop("That file isn't laid out like an export I know (%s: %s). Save it as a CSV with a header row and try that." % (type(e).__name__, e))


def separator(text):
    """The character most lines agree on. A title line with commas in it, or notes full of them, must not decide."""
    lines = [x for x in re.sub(r'"[^"]*"', "", text[:50000]).split("\n")[:60] if x.strip()]

    def agree(d):
        n, times = collections.Counter(x.count(d) for x in lines if d in x).most_common(1)[0] if any(d in x for x in lines) else (0, 0)
        return times == len(lines), times * min(n, 6), n
    return max(",;\t|", key=agree)


def _rows_of(m, path, extra, tell):
    name = os.path.splitext(os.path.basename(path))[0]
    if not os.path.isfile(path):
        raise m.Stop("There is no file %s" % path)
    with open(path, "rb") as f:
        raw = f.read()
    if raw[:4] == b"\xd0\xcf\x11\xe0":
        raise m.Stop("That is an old or password-protected Excel file. Open it, save it as .xlsx or CSV, and try that.")
    if raw[:2] == b"PK":  # whatever its name says
        rows, says = workbook(m, xlsx(m, path, tell), extra, tell)
        return rows, "Excel", name, says
    code = "utf-16" if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else next((c for c, x in (("utf-16-le", raw[1:400:2]), ("utf-16-be", raw[0:400:2])) if len(x) > 4 and x.count(0) * 10 > 9 * len(x) and raw[:400].count(0) < 210), None)  # some programs leave out the mark
    if not code and b"\0" in raw[:4000]:
        raise m.Stop("That isn't a table. A CSV, Excel, or Asana or Trello JSON export will work.")
    text = raw.decode(code or ("utf-8-sig" if _utf8(raw) else "cp1252"), "replace")
    if not code and not _utf8(raw):
        tell["western"].append(next((x.strip()[:60] for x in re.split(r"[\r\n,;\t]", text) if re.search(r"[^\x00-\x7f]", x)), ""))
    if text.lstrip()[:1] in "{[" and text.lstrip():
        try:
            d = swept(m, json.loads(text))
        except ValueError as e:
            raise m.Stop("That JSON is damaged: %s" % e)
        if isinstance(d, dict) and isinstance(d.get("cards"), list) and isinstance(d.get("lists"), list):
            out, says = trello(m, d, tell)
            return out, "Trello", d.get("name") or name, says
        xs = d.get("data") if isinstance(d, dict) else d
        if isinstance(xs, list) and xs and all(isinstance(x, dict) and "gid" in x for x in xs):
            return asana(m, xs), "Asana", name, []
        raise m.Stop("That JSON isn't an Asana or Trello export. A CSV or Excel export will work.")
    said = re.match(r"sep=(.)\r?\n", text)  # a line Excel understands
    text = text[said.end():] if said else text
    csv.field_size_limit(10 ** 8)
    rows = [[set_in(QUOTED.sub("", m.CONTROL.sub("", c))) for c in r] for r in csv.reader(io.StringIO(text.replace("\0", ""), newline=""), delimiter=said[1] if said else separator(text))]
    out = tables(m, rows, extra, tell)
    return out, "Asana" if "Section/Column" in text[:2000] else "Trello" if "Card ID" in text[:200] else "table", name, []


QUOTED = re.compile(r"^'(?=[=+@\t-])")  # what our export, and other tools, put before a text so that Excel doesn't run it


def swept(m, x):
    """What was in the JSON, without the characters nobody types: some of them can rewrite a terminal."""
    return m.CONTROL.sub("", x) if isinstance(x, str) else [swept(m, y) for y in x] if isinstance(x, list) else {m.CONTROL.sub("", k): swept(m, y) for k, y in x.items()} if isinstance(x, dict) else x


def _utf8(raw):
    try:
        raw.decode("utf-8-sig")
        return True
    except UnicodeDecodeError:
        return False


def split_names(P, s):
    """The first person named, and the rest. "Nair, Priya" can't be told from two people, unless we know them."""
    if "," in s and "&" not in s and any(p["f"].get("name", "").lower() == s.strip().lower() for p in P.S.kinds.get("person", {}).values() if not p["f"].get("deleted")):
        return s.strip(), []
    s = re.sub(r"\s*\[?\b\d+(?:\.\d+)?%\]?", "", s).strip()  # Project writes "Ana[50%]", our export "Ana 50%", ClickUp "[Ana, Ben]"
    xs = [x.strip().lstrip("@") for x in re.split(r"[,;/\n+]|\s&\s|\sand\s", s[1:-1] if s[:1] + s[-1:] == "[]" else s) if x.strip()]
    return (xs[0], xs[1:]) if xs else (None, [])


def brought(m, P):
    """What imports have written so far: {id: (fields, the source it last came from)}."""
    out = {}
    for e in m.undone(P.events)[2]:  # an update that was undone may come in again
        if str(e.get("src") or "").startswith("import "):
            f = dict(out.get(e["id"], ({}, ""))[0])
            for k, v in e["f"].items():
                f[k] = v
            out[e["id"]] = ({k: v for k, v in f.items() if v is not None}, e["src"])
    return out


MONEY = r"(?:US|CA|AU|NZ|HK|[ACR])?[$\u20ac\u00a3\u00a5\u20b9\u20aa]|\b(?:USD|EUR|GBP|CAD|AUD|NZD|JPY|CHF|ILS|INR|SEK|NOK|DKK|PLN|SGD|ZAR|MXN|BRL%s)\b"
WHEN = re.compile(r"deadline|launch|live|due|deliver|finish|promis|need.*by|target|go.?live|complet|start|move.?in|open", re.I)


def no_money(s, amount, currency):
    """A name without the sums of money in it: names are on the page a client sees."""
    n = r"\d+(?:[.,'\u00a0]\d+|[ ]\d{3}\b)*(?:\s?(?:k|m|bn|thousand|million|grand)\b)?"
    sign = MONEY % ("|" + currency if re.match(r"^[A-Z]{3}$", currency) else "")
    out = re.sub(r"(?:%s)\s?%s|\b%s\s?(?:%s|dollars|euros|pounds)" % (sign, n, n, sign), "(sum)", s, flags=re.I)
    if amount:
        k = "%g" % (amount / 1000) if amount >= 1000 and amount % 100 == 0 else None
        same = [r"[,.' \u00a0]?".join(re.findall(r"^\d{1,3}(?=(?:\d{3})*$)|\d{3}", "%d" % amount)) + r"(?:[.,]\d\d)?"] + ([re.escape(k) + r"\s?(?:k|thousand|grand)"] if k else [])
        out = re.sub(r"(?<![\w.,])(?:%s)(?![\w]|[.,]\d)" % "|".join(same), "(sum)", out, flags=re.I) if amount >= 100 and not 1900 <= amount <= 2100 else out
    return out


def deals(m, P, a, d):
    """Won deals from a sister plugin or a CRM, in the shape "handoff/1": a project for each, its open promises as the first tasks. What is written in it is data, whatever it says."""
    n = re.match(r"^handoff/(\d+)$", str(d["format"]).strip())
    if not n or int(n[1]) > 1:
        raise m.Stop("That file is written as '%s', and this version of Tarry reads handoff/1. Update Tarry, or ask for the file as handoff/1. Nothing was read." % str(d["format"])[:40])
    if a.map or a.statuses or a.kind:
        raise m.Stop("--map, --statuses and --kind are for spreadsheets. A file of deals needs none of them.")
    text = lambda v, n=500: " ".join(m.CONTROL.sub(" ", str(v)).split())[:n] if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ""
    listed = lambda v: [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []
    maker, src, hashed = text(d.get("from"), 60) or "somewhere", "import " + os.path.basename(a.file), lambda p, *xs: p + hashlib.sha256("|".join(("handoff",) + xs).encode("utf-8", "replace")).hexdigest()[:12]
    xs, off, was = listed(d.get("deals")), m.unmade(P.events), brought(m, P)
    if not isinstance(d.get("deals"), list):
        raise m.Stop("That file has no list of deals in it.")
    count = collections.Counter(m.fold(text(x.get("status"))) or "without a status" for x in xs)
    won = [x for x in xs if m.fold(text(x.get("status"))) == "won"]
    out, ask, new, fresh = [], [], 0, 0
    say = lambda s: out.append("  " + s)

    def refs_of(x):
        link, i = text(x.get("link"), 300), text(x.get("id"), 200)
        return link, "%s:%s" % (maker, i) if i else ""

    def named(x):  # what its project is called
        name, account = text(x.get("name"), 200), text(x.get("account"), 90)
        amount = x.get("amount") if isinstance(x.get("amount"), (int, float)) and not isinstance(x.get("amount"), bool) and abs(x["amount"]) < 1e15 else None
        safe = lambda s: no_money(s, amount, text(x.get("currency"), 9).upper())
        short = " ".join(re.sub(r"[-–:,/]?\s*\(sum\)", " ", safe(name)).split())  # a price in a deal's name has no place in the project's
        short = short if re.search(r"\w", short) else safe(name)
        return name, (short if not account or m.fold(account) in m.fold(name) else "%s (%s)" % (short, safe(account)))[:300], safe, amount

    def projects_of(x):
        """The projects of this deal: by its link, or the sender's own id. Without either, by its name and account."""
        refs = [y for y in refs_of(x) if y]
        tied = [p for p in P.S.values() if p["k"] == "project" and "x:Deal" in p["f"]]
        words = m.fold("%s: %s" % (maker, named(x)[1]))
        hit = [p for p in tied if p["f"]["x:Deal"] in refs or p["f"].get("x:Deal id") in refs or m.fold(p["f"]["x:Deal"]) == words] or [p for p in tied if not refs and m.fold(m.label(p)) == m.fold(named(x)[1])]
        return [p for p in hit if not p["f"].get("deleted")] or hit
    loose = [x for x in won if not projects_of(x)]
    if a.project and len(loose) > 1:
        raise m.Stop("--project names the project of one won deal, and %d in this file have none yet" % len(loose))

    def put(kind, i, f, says):
        """Add it, or change what the file changed and nobody changed here. Something the file doesn't mention stays as it is."""
        x, then = P.S.get(i), was.get(i, ({}, ""))[0]
        if not x:
            P.put(kind, i, f, src)
            return True
        now, moved = x["f"], {}
        if now.get("deleted"):
            moved["deleted"] = None
        for k, v in f.items():
            if v in (now.get(k), then.get(k)):
                continue
            name = {"x:Work can start": "the day work can start"}.get(k, k)
            before, after = [P.shown(k, z) if z else "nothing" for z in (now.get(k), v)]
            if now.get(k) == then.get(k):
                moved[k] = v
                if not now.get("deleted"):
                    say("%s'%s': %s was %s, now %s, because the file changed" % (says, m.label(x), name, before, after))
            else:
                ask.append("'%s': %s was changed here and in the file; left as it is here, %s (the file says %s)" % (m.label(x), name, before, after))
        if moved:
            P.put(kind, i, moved, src)
        return bool(now.get("deleted"))
    for x in xs:
        (link, own), (name, title, safe, amount), mine = refs_of(x), named(x), projects_of(x)
        if x not in won:
            for p in mine if not (mine and mine[0]["f"].get("deleted")) else ():
                ask.append("'%s' is %s in this file, and has a project here, %s. Nothing was changed on it" % (name, "'%s'" % text(x["status"], 20) if text(x.get("status")) else "without a status", m.label(p)))
            continue
        if not name:
            ask.append("a won deal has no name, so it was left out")
            continue
        if len(mine) > 1:
            ask.append("'%s' belongs to %d projects here (%s), so nothing was changed. Which one is it?" % (name, len(mine), "; ".join("%s [%s]" % (m.label(p), p["id"]) for p in mine)))
            continue
        p = mine[0] if mine else None
        if p and p["f"].get("deleted") and p["id"] not in off:
            ask.append("'%s' had a project here and somebody deleted it, so it was not made again. To have it back: restore %s" % (name, p["id"]))
            continue
        f = {"name": title, "x:Deal": link or own or "%s: %s" % (maker, title)}
        if own and own != f["x:Deal"]:
            f["x:Deal id"] = own
        close = x.get("close") if m.num(x.get("close")) is not None else None
        if close:
            f["x:Work can start"] = close
        i = p["id"] if p else hashed("pr_", f["x:Deal"])
        if p:
            for k in ("x:Deal id",) + (() if link else ("x:Deal",)):  # a link that came later is added, and never replaced by less
                if k in p["f"]:
                    f.pop(k, None)
            f.pop("name")  # people may call it something else by now
        else:
            called = lambda *xs: [q for q in m.live(P.S, "project") if m.fold(m.label(q)) in map(m.fold, xs)]
            twin = called(a.project) if a.project else called(title, name)
            if twin and a.project:
                i = twin[0]["id"]
                f.pop("name")
                if twin[0]["f"].get("x:Deal"):
                    raise m.Stop("%s is the project of another deal already, %s" % (m.label(twin[0]), twin[0]["f"]["x:Deal"]))
            elif twin and not all(q["f"].get("x:Deal") for q in twin):
                ask.append("'%s' was won, and there is a project called %s that isn't tied to a deal. The same thing? Then: --project \"%s\". If not: --project with another name" % (name, m.label(twin[0]), m.label(twin[0])))
                continue
            elif twin:  # another deal of the same name, such as next year's
                n_ = 2
                while called("%s %d" % (title, n_)):
                    n_ += 1
                f["name"] = "%s %d" % (title, n_)
            elif a.project:
                f["name"] = safe(text(a.project, 300))
        old = P.S.get(i)
        if put("project", i, f, ""):
            new += 1
            say("%s: %s" % ("back, after an undo" if old else "new project", m.label(P.S[i])))
        else:
            say("%s: %s%s" % ("tied to" if not p else "has its project", m.label(P.S[i]), "" if m.fold(title) == m.fold(m.label(P.S[i])) else " (the deal is called %s)" % title))
        if p is None and old is None and safe(name) != name:
            say("  a sum of money was taken out of its name, because a client can be shown it")
        client, done, shy = {m.fold(text(y.get("name"))) for y in listed(x.get("people"))} - {""}, 0, []
        for t in listed(x.get("tasks")):
            full, tid = text(t.get("title"), 2000), text(t.get("id"), 300)
            j = hashed("t_", tid or i + "|" + m.fold(full))
            there = P.S.get(j) or P.came_from(tid)
            if not full:
                ask.append("a task of '%s' has no title, so it was left out" % name)
                continue
            if there and there["f"].get("deleted") and there["id"] not in off:
                ask.append("'%s' was deleted here on purpose, so not brought back. To have it back: restore %s" % (m.label(there), there["id"]))
                continue
            over = text(t.get("done"), 40)
            if over and not there:
                done += 1
                continue
            j = there["id"] if there else j
            if there and j not in was and j in P.S0:  # somebody put it in by hand, and gave this id as its source
                say("  '%s' is in the plan already" % m.label(there))
                continue
            if there and not there["f"].get("deleted") and there["f"].get("project") != i:
                say("  '%s' is in %s already, and stays there" % (m.label(there), m.label(P.S[there["f"]["project"]]) if there["f"].get("project") in P.S else "no project"))
            f = {"title": safe(full)}
            if not there or there["f"].get("deleted"):
                f["project"] = i
            if f["title"] != full:
                f["notes"] = full
                shy += [] if there else [f["title"]]
            if tid:
                f["x:From"] = tid
            if m.num(t.get("due")) is not None:
                f["due"] = t["due"]
            elif text(t.get("due")):
                f["x:due"] = text(t["due"])
                ask.append("'%s' has '%s' for a date, which I can't read; kept as text" % (f["title"], text(t["due"], 40)))
            who = text(t.get("owner"), 100)
            theirs = who + ", on the client's side"
            if who and (m.fold(who) in client or there and there["f"].get("x:Owner") == theirs):
                f["x:Owner"] = theirs
            elif who and m.fold(who) not in NOBODY:
                mail = text(x.get("owner_email"), 200) if m.fold(who) == m.fold(text(x.get("owner"))) else ""
                try:
                    revive(m, P, [{"owner": who, "email": mail, "_id": j}], off, src)
                    f["owner"] = person(m, P, "%s <%s>" % (who, mail) if re.match(r"^[^\s<>]+@[^\s<>]+$", mail) else who, [y for y in (was.get(j, ({}, ""))[0].get("owner"),) if y])
                except m.Stop as e:
                    ask.append("'%s': %s" % (f["title"], e))
                    f["x:Owner"] = who
            if close and (m.num(close) > P.today if not there else "start" in was.get(j, ({}, ""))[0]) and not ("due" in f and f["due"] < close):
                f["start"] = close
            twin = next((y for y in m.tasks_of(P.S, i) if not there and m.fold(m.label(y)) == m.fold(f["title"])), None)
            if twin and not twin["f"].get("x:From"):
                say("  '%s' is in the plan already" % f["title"])
                continue
            if over and m.st(there) != "done" and was.get(j, ({}, ""))[0].get("status") != "done":
                f.update(status="done", done_at=min(over, m.iso(P.today)) if m.num(over) is not None else m.iso(P.today))
            had = there and there["f"].get("deleted")
            if put("task", j, f, "  "):
                fresh += 1
                g = P.S[j]["f"]
                say("  %s: %s%s%s%s" % ("task, back after an undo" if had else "new task", m.label(P.S[j]), ", " + (P.owner(P.S[j]) or g.get("x:Owner") or "nobody's yet"), ", promised " + m.nice(m.num(g["due"]), P.today) if g.get("due") else ", no date", ", can start " + m.nice(m.num(g["start"]), P.today) if g.get("start") else ""))
        if done:
            say("  left out, done already: %s" % m.many(done, "task"))
        if shy:
            say("  sums of money were taken out of task names, because a client can be shown those; the whole text is in the notes: " + "; ".join(shy[:6]))
        n_ = note(m, P, i, x, maker, d.get("at"), off, text, listed, hashed, src)
        if n_:
            say("  a note with %s from %s" % (n_, maker))
        quiet = [text(y["name"], 100) for y in listed(x.get("people")) if y.get("do_not_contact") is True and text(y.get("name"))]
        if quiet:
            say("  asked not to be contacted, so nobody should write to: %s" % ", ".join(quiet))
        if text(x.get("owner")):
            say("  sold by %s. Who runs the project is for you to say" % text(x["owner"], 100))
        if amount is not None:
            say("  the amount is not brought in%s" % ("; a sum that somebody mentioned can be in the note, which stays off a page made with view --outside" if n_ else ""))
        if not P.S[i]["f"].get("due"):
            hint = ["%s: %s" % (text(k, 60), text(v, 100)) for k, v in (x.get("facts") if isinstance(x.get("facts"), dict) else {}).items() if WHEN.search(str(k)) and text(v)]
            ask.append("no deadline was given for %s%s. What was promised? Then: set %s due=<the day>" % (m.label(P.S[i]), ", though the deal says " + "; ".join(hint[:4]) if hint else "", i))
    saved = None if a.dry_run else P.save()
    print("deals from %s: %s, %s" % (maker, m.many(new, "new project"), m.many(fresh, "new task")))
    rest = ", ".join("%d %s" % (c, text(k, 30)) for k, c in count.items() if k != "won")
    if rest:
        print("  left out, because they aren't won: " + rest)
    if not won:
        print("  no deal in it is won")
    for x in out + ["  " + n for n in P.notes]:
        print(x)
    if ask:
        print("  %s to look at:" % m.many(len(ask), "thing"))
        for x in ask:
            print("    " + x)
    print("nothing new" if not P.new else "NOTHING SAVED: this was a rehearsal" if a.dry_run else "saved %s" % saved)


def note(m, P, i, x, maker, at, off, text, listed, hashed, src):
    """What was sold and to whom, on the project: only what no earlier note from a deal has said. Returns what it holds, in words. The amount is not in it."""
    head = "From the deal, by "
    mine = [n for n in P.S.values() if n["k"] == "note" and n["f"].get("on") == i and str(n["f"].get("text", "")).startswith(head)]
    for n in mine:
        if n["f"].get("deleted") and n["id"] in off:
            P.put("note", n["id"], {"deleted": None}, src)
    said = [m.fold(y) for n in mine for y in n["f"]["text"].split("\n")]
    known = lambda s, then=" (": any(y == s or y.startswith(s + then) for y in said)
    because = x.get("because") if isinstance(x.get("because"), dict) else {}
    lines, held = [], []

    def add(what, rows, one, more=None):
        rows = [y for y, k in rows if not k]
        if rows:
            lines.extend([what + ":"] + rows)
            held.append(m.many(len(rows), one, more))
    facts = []
    for k, v in (x.get("facts") if isinstance(x.get("facts"), dict) else {}).items():
        if m.fold(k) == "close_date":  # what had been expected; `close` is the day it was won
            continue
        if text(k) and text(v):
            y, b = "- %s: %s" % (text(k, 60), text(v)), because.get("facts." + str(k))
            b = b if isinstance(b, dict) else {}
            why = ", ".join(filter(None, ('"%s"' % text(b.get("text"), 300) if text(b.get("text")) else "", text(b.get("who"), 100), text(b.get("source"), 200))))
            facts.append((y + (" (%s)" % why if why else ""), known(m.fold(y))))
    add("Facts", facts, "fact")
    add("People", [(y, known(m.fold(y), ", ")) for y in ("- " + ", ".join(filter(None, (text(p.get("name"), 100), text(p.get("role"), 100), "asked not to be contacted" if p.get("do_not_contact") is True else ""))) for p in listed(x.get("people")) if text(p.get("name")))], "person", "people")
    log = sorted((e for e in listed(x.get("log")) if text(e.get("text"))), key=lambda e: text(e.get("at")))[-5:]
    add("What happened last", [("- %s: %s%s" % (" ".join(filter(None, (text(e.get("at"))[:10], text(e.get("kind"), 20)))), text(e["text"]), " (%s)" % text(e["id"], 200) if text(e.get("id")) else ""),
                        any(y.endswith("(%s)" % m.fold(text(e["id"], 200))) for y in said) if text(e.get("id")) else known(m.fold("- %s: %s" % (" ".join(filter(None, (text(e.get("at"))[:10], text(e.get("kind"), 20)))), text(e["text"])))))
                       for e in log], "entry of the log", "entries of the log")
    if not lines:
        return ""
    day_ = text(at)[:10] if m.num(text(at)[:10]) is not None else None
    P.put("note", hashed("n_", i, *lines), dict({"on": i, "text": "\n".join([head + maker + (", " + day_ if day_ else "")] + lines)[:20000], "said_by": maker}, **({"said_at": day_} if day_ else {})), src)
    return ", ".join(held)


def handoff(path):
    """The file as a dictionary if it is a file of deals, else None."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
        d = json.loads(raw.decode("utf-8-sig")) if raw[:4].lstrip(b"\xef\xbb\xbf \t\r\n")[:1] in (b"{", b"") else None
    except (OSError, ValueError, RecursionError):
        return None
    return d if isinstance(d, dict) and isinstance(d.get("format"), str) and d["format"].strip().lower().startswith("handoff") else None


def person(m, P, s, here=()):
    """Who a name in the file is: `here` are the ids that the task has had from this file, and a name that fits one of them is that one, whatever happened to them since.
    Then somebody who is here, then somebody who had that name before they were renamed here, then somebody new."""
    k, mail = m.fold(re.sub(r"\s*<.*", "", s)), m.fold((re.findall(r"<([^<>]*)>$", s) or [s])[0])
    if not hasattr(P, "once_called"):
        P.once_called = {}
        for e in P.events:
            if e["k"] == "person" and isinstance(e["f"].get("name"), str):
                P.once_called.setdefault(m.fold(e["f"]["name"]), {})[e["id"]] = 1
    other = lambda i: "@" in mail and mail != m.fold(P.S[i]["f"].get("email") or mail)  # the same name, and another address
    crowd = lambda i: re.search(r"[&/+]", m.label(P.S[i])) and m.fold(m.label(P.S[i])) != k  # "Ana & Ben", read as one person once: Ana is not that one
    for whole_ in (True, False):
        for i in [i for i in here if i in P.S and not other(i) and not crowd(i)]:
            x = P.S[i]
            if ("@" in mail and mail == m.fold(x["f"].get("email", "")) or i in P.once_called.get(k, ()) if whole_ else m.fold(m.label(x)).split()[:1] == [k]):
                return i
    try:
        i, new = P.person(s), False
    except m.Stop as e:
        if str(e).startswith("Which"):
            raise
        i, new = next((i for i in P.once_called.get(k, ()) if not P.S[i]["f"].get("deleted") and not other(i)), None), True
        if i:
            say = "read '%s' as %s, who had that name here before" % (re.sub(r"\s*<.*", "", s), m.label(P.S[i]))
            P.notes += [say] if say not in P.notes else []
            return i
    old = None if new else m.label(P.S[i])
    if old and crowd(i):
        name = re.sub(r"\s*<.*", "", s)
        if i not in P.once_called.get(k, ()):
            i = P.person_id(s, None)
            i = m.new_id("p") if i in P.S else i
        P.put("person", i, {"name": name})
        P.notes.append("new person: " + name if not P.S0.get(i) else "%s is called %s again" % (old, name))
        P.once_called.setdefault(k, {})[i] = 1
        return i
    i = P.person(s, make=True)
    if old and m.label(P.S[i]) != old:
        P.notes.append("%s is called %s now" % (old, m.label(P.S[i])))
    P.once_called.setdefault(m.fold(m.label(P.S[i])), {})[i] = 1
    return i


def run(m, P, a):
    P.person_id = lambda name, mail: "p_" + hashlib.sha256(m.fold(mail or name).encode("utf-8", "replace")).hexdigest()[:12]  # two people who bring the same file in, each in a copy of the folder, make one Ana and not two
    d = handoff(a.file)
    if d:
        return deals(m, P, a, d)
    extra = {}
    for x in a.map or ():
        k, eq, v = x.partition("=")
        if not eq or v not in HEADS and not v.startswith("x:"):
            raise m.Stop('--map takes "Column name=field"; fields are %s, or x:Anything' % ", ".join(HEADS))
        extra[m.fold(k)] = v
    tell = collections.defaultdict(list)  # what was assumed, and what was left out
    global NOW
    NOW = date.fromisoformat(m.iso(P.today))
    rows, kind, name, says = rows_of(m, a.file, extra, tell)
    gone = [r for r in rows if m.fold(r.get("archived") or "") in DONE]
    tell["archived"] += [r["title"] for r in gone]
    gone = set(map(id, gone))
    rows = [r for r in rows if id(r) not in gone]
    if not rows:
        raise m.Stop("No tasks found. The file needs a header row with a name column (Name, Task or Title) and at least one more. No header? Put one in. If yours is called something else: --map \"Its name=title\"")
    for r in rows:
        r["title"] = " ".join(m.CONTROL.sub("", str(r["title"])).split()) or "(untitled)"
        for k in ("due", "start", "done_at", "after", "blocks", "parent", "prio", "owner", "email", "key", "section", "project"):
            if m.fold(r.get(k) or "") in BLANK:
                r.pop(k, None)
        number = re.match(r"^(\d+(?:\.\d+)+)\.?\s|^(\d+)[.)]\s", r["title"])
        if number and not r.get("wbs"):  # "1.1 Book the hall"
            r["_num"] = number[1] or number[2]
        if re.match(r"^\d\.\d+E\+\d+$", str(r.get("key") or "")):  # a spreadsheet rounded the ids, so many tasks share one
            del r["key"]
        for k in ("due", "start"):  # ClickUp gives a moment, and the day it was where the person sat
            if r.get(k + "2") and (not r.get(k) or re.search("[A-Za-z]{3}", r[k + "2"]) and day(r[k + "2"])):
                r[k] = r[k + "2"]
            v = str(r.get(k) or "")
            for part in (" \u2192 ", " to ", " - ", " \u2013 "):  # a stretch of days in one cell
                x, _, y = v.partition(part)
                if y and when(x, False, NOW)[0] and when(y, False, NOW)[0] and not x.isdigit() or y and SLASHED.match(x) and SLASHED.match(y):
                    r["start"], r["due"] = x, y
    for r in rows if tell["ours"] else ():
        if r.get("_pid"):
            r["parent"] = r.pop("_pid")
        if r.get("_aids"):
            r["gaps"] = r.pop("_aids")
            r["after"] = "; ".join(m.GAP_SAID.match(x)["name"] for x in r["gaps"].split("; "))
    slashed = [x for x in (SLASHED.match(str(r.get(k) or "")) for r in rows for k in ("due", "start", "done_at")) if x]
    first, second = [x for x in slashed if int(x[1]) > 12], [x for x in slashed if int(x[2]) > 12]
    short = [x for x in (re.match(r"^(\d{1,2})/(\d{1,2})$", str(r.get(k) or "").strip()) for r in rows for k in ("due", "start", "done_at")) if x]
    wrong = [sum(bool(day(r.get("start"), o) and day(r.get("due"), o) and day(r["start"], o) > day(r["due"], o)) for r in rows) for o in (False, True)]  # work that would end before it starts
    foreign = any(plain(m, h) in ABROAD_FIND and plain(m, h) not in HEADS_FOUND for r in rows[:1] for h in (r.get("_h") or {}).values())
    dots = any("." in x[0] for x in slashed)
    dmy = len(first) > len(second) or not second and (wrong[1] < wrong[0] or not wrong[1] and (foreign or dots or any(int(x[1]) > 12 for x in short)))
    dmy = a.dates == "day/month" if a.dates else dmy
    unsure = not a.dates and slashed and not first and not second and not foreign and not dots
    ends = [(r, day(r.get("done_at"), dmy)) for r in rows if day(r.get("done_at"), dmy)]
    ahead = [r for r, d in ends if d > m.iso(P.today + 1)]
    if len(ahead) * 5 > len(ends):  # days still to come: this column says when it should be finished
        dues, h = any(r.get("due") for r in rows), ahead[0]["_h"].get("done_at", "Done") if ahead[0].get("_h") else "Done"
        for r, d in ends:
            r["x:" + h if dues else "due"] = r.pop("done_at")
        tell["ahead"].append("days still to come under '%s', so it was read as %s, and not as the day work was finished. If it is: undo, and correct those days in the file" % (h, "text: there is a due date already" if dues else "the promised day"))
    elif ahead:
        for r in ahead:
            r["x:" + r["_h"].get("done_at", "Done")] = r.pop("done_at")
        tell["ahead"].append("finished on a day still to come, so not counted as finished: %s" % "; ".join(r["title"] for r in ahead[:8]))
    full_ = sorted(filter(None, (day(r.get(k), dmy) for r in rows for k in ("due", "start"))))
    near = date.fromisoformat(full_[len(full_) // 2]) - timedelta(60) if full_ else NOW  # a date without a year belongs with the others in the file
    shown = lambda xs: ", ".join(list(dict.fromkeys(xs))[:6]) + (" and more" if len(dict.fromkeys(xs)) > 6 else "")

    def read(v, k):  # a date, and a line about it where something was assumed
        d, how = when(v, dmy, near)
        if how in ("year", "number"):
            tell[how].append((str(v), d))
        elif how == "time" and kind == "Excel" or how == "time" and not r.get("key"):
            tell["time"].append(str(v))
            r.setdefault("x:" + k, str(v))
        return d
    common = home_project(rows)
    keys = {str(r[k]): r for k in ("key2", "key") for r in rows if r.get(k)}
    called = {}
    for n, r in enumerate(rows):
        r["_n"] = n
        called.setdefault(m.fold(r["title"]), []).append(r)
    homes = lambda r: several(r, common, rows)

    def ref(x):  # what a link names, without the address Notion adds, or the ".0" of a program that took the number for a measurement
        x = re.sub(r" \(https?://\S+\)$", "", str(x))
        return x[:-2] if re.match(r"^\d+\.0$", x) and x not in keys else x

    def up_of(r):
        """The row this one is a part of, by id or name. Of several with that name, the nearest above: tools write the parts straight under their task."""
        if "_up" in r or r.get("_under") or not r.get("parent"):
            return r.get("_under") or r.get("_up")
        r["_up"], s = None, ref(r["parent"])
        xs = [x for x in called.get(m.fold(s), []) if x is not r]
        if s in keys or len(xs) < 2:
            hit = keys.get(s) or (xs or [None])[0]
            r["_up"] = hit if hit is not r else None
            return r["_up"]
        xs = [x for x in xs if m.fold(ref(x.get("parent") or "")) != m.fold(s)] or xs  # not a part of the same task that has its name
        xs = [x for x in xs if x.get("_board") == r.get("_board")] or xs
        above = [x for x in xs if x["_n"] < r["_n"]]
        if r.get("project"):
            at = m.fold(board(r))
            here_ = [x for x in above if m.fold(board(x)) == at] or [x for x in xs if x.get("project") and m.fold(board(x)) == at]
            hit, sure = (here_ or above or xs)[-1 if here_ and here_[-1]["_n"] < r["_n"] or not here_ and above else 0], len(here_) == 1
        else:
            hit, sure = above[-1] if above else xs[0], False
        x = rows[r["_n"] - 1] if r["_n"] else None
        for _ in range(50):  # straight under it, or under its other parts?
            if sure or not x:
                break
            sure, x = x is hit, up_of(x) if x["_n"] < r["_n"] else None
        r["_up"] = hit
        if not sure:
            tell["guessed"].append("'%s' under '%s' in %s" % (r["title"], hit["title"], board(hit)))
        return hit

    def board(r, hops=0):  # a subtask often comes without its project; it goes where its parent is
        if a.project or r.get("project"):
            return a.project or common or homes(r)[0]
        up = up_of(r) if hops < 50 else None
        return board(up, hops + 1) if up else r.get("_board") or name
    for r in rows:  # from the top, so that the rows above are known
        up_of(r)
    seen, ids, bad, new, same, changed, reread = {}, {}, [], 0, 0, 0, 0
    for r in rows:  # ids first, so links can point forward
        key = str(r.get("key") or "")
        if key and len(key) < 9 and not (r.get("project") and re.match(r"^[A-Z][A-Z0-9]+-\d+$", key)):  # "1" or "T-4" is somebody's own numbering: another file has one too
            key = board(r) + "|#" + key
        home = key or "|".join([board(r), str(r.get("_group") or r.get("section") or ""), str((r.get("_under") or {}).get("title", "")), r["title"]])
        n = seen[home] = seen.get(home, 0) + 1
        r["_id"] = "t_" + hashlib.sha256(("%s|%s" % (home, n)).encode()).hexdigest()[:12]
        if key in P.S and OUR_ID.match(key) and P.S[key]["k"] == "task":  # this plan's own export has come back
            r["_id"], r["_own"] = key, True
        ids.setdefault(m.fold(r["title"]), []).append(r)
    src = "import " + os.path.basename(a.file)
    was, by = brought(m, P), {}  # what earlier imports wrote, to tell a change in the file from a change made here
    here = {r["_id"] for r in rows}
    off, back, left = m.unmade(P.events), [], []  # in the bin because an import was undone: they may come in again
    for i, (f, where) in was.items():
        if i not in here and i in P.S and P.S[i]["k"] == "task":
            by.setdefault(m.fold(f.get("title") or ""), []).append((i, where))
    lost = {i for xs in by.values() for i, where in xs if where == src and not P.S[i]["f"].get("deleted")}
    for t, xs in by.items():  # the same task under another section, or known by another id since: one on each side, from this file or in this project
        new_ = [r for r in ids.get(t, []) if r["_id"] not in P.S]
        if len(xs) == len(new_) == 1 and len(ids[t]) == 1:
            p = P.S.get(P.S[xs[0][0]]["f"].get("project"))
            if xs[0][1] == src or p and m.fold(m.label(p)) == m.fold(board(new_[0])):
                new_[0]["_id"] = xs[0][0]
                lost.discard(xs[0][0])
    lines = {str(r["_line"]): r for r in rows if r.get("_line")} if not any(r.get("key") for r in rows) else {}
    wbs, odd_links, levels = {}, [], []
    for r in rows:
        n = str(r.get("wbs") or r.get("_num") or "").rstrip(".")
        if n:
            wbs.setdefault((board(r), n), r)
            r["_num"] = n
            if r.get("wbs") and "." not in n and not any(x.get("key") for x in rows[:50]):
                lines[n] = r
        if re.match(r"^\d+$", str(r.get("level") or "")):
            levels = [x for x in levels if int(x["level"]) < int(r["level"])]
            if levels:
                r["_under"] = levels[-1]
            levels.append(r)
    if any(r.get("_in") for r in rows) and not any(r.get(k) for r in rows for k in ("level", "parent", "_under", "_num", "key2")):  # parts shown by setting them in
        n, levels = 0, []
        for r in rows:
            levels = [x for x in levels if x["_in"] < r["_in"] and x.get("_board") == r.get("_board") and x.get("_group") == r.get("_group")] if r.get("_in") else []
            if levels:
                r["_under"], n = levels[-1], n + 1
            r["_in"] = r.get("_in") or 0
            levels.append(r)
        if n:
            tell["set_in"].append(m.many(n, "row"))

    def look(s, near):
        """A task named in a link: by key, or by title, nearest first (same project)."""
        s = ref(s)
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
                    bad.append("'%s' waits for '%s', which isn't in the file; kept as text" % (near["title"], parts[i].strip()[:80]))
                    near.setdefault("x:" + near.get("_h", {}).get("after", "Waits for"), str(s)[:5000])
                i += 1
        return out
    revive(m, P, rows, off, src)
    a.statuses = a.statuses or bool(tell["ours"])  # it says what kind each of them is
    theirs = own_statuses(m, P, a, rows)
    pcs = [str(r["percent"]) for r in rows if r.get("percent")]
    parts_of_one = bool(pcs) and all(re.match(r"^[01](?:[.,]\d+)?$", x) for x in pcs)  # 0.5 for 50%, as Excel saves it
    pairs = [r["owner"] for r in rows if r.get("owner")]
    if len(set(pairs)) > 1 and all(re.match(r"^[^\W\d_]+, [^\W\d_]+$", x) for x in pairs):
        tell["pairs"].append(pairs[0])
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
    names = []
    for r in rows:
        if not (P.S.get(r["_id"], {"f": {}})["f"].get("deleted") and r["_id"] not in off):
            had, mail = was.get(r["_id"], ({}, ""))[0], str(r.get("email") or "").strip()
            xs = split_names(P, r["owner"]) if r.get("owner") else (r.get("email"), [])
            names += [(x if n or "@" not in mail or "@" in x else "%s <%s>" % (x, mail), [i for i in [had.get("owner")] + [i for i, _ in had.get("with") or ()] if i]) for n, x in enumerate([xs[0]] + xs[1]) if x and m.fold(x) not in NOBODY]
    for x, had in sorted(names, key=lambda x: ("<" not in x[0], len(x[0].split()) < 2)):  # whole names first, so that "Sam" is not taken for the first Sam Hill when there is a Sam Ortiz further down
        with contextlib.suppress(m.Stop):
            person(m, P, x, had)
    for r in rows:
        b, old = board(r), P.S.get(r["_id"])
        if old and old["f"].get("deleted") and r["_id"] not in off:  # somebody deleted it
            left.append(r["_id"])
            same += 1
            continue
        in_ = homes(r) if r.get("project") or r.get("_homes") else []
        if len(in_) > 1:
            at = P.S.get(old["f"].get("project")) if old else None
            if at and not at["f"].get("deleted") and m.fold(m.label(at)) != m.fold(b) and m.fold(m.label(at)) in map(m.fold, in_):  # it came in with another of its projects, and stays there
                b, r["_stays"] = m.label(at), True
            tell["several"].append("'%s' in %s (there also in %s)" % (r["title"], b, ", ".join(x for x in in_ if m.fold(x) != m.fold(b))))
        then = was.get(r["_id"], ({}, ""))[0]
        had = [i for f in (then, old["f"] if old else {}) for i in [f.get("owner")] + [y for y, _ in f.get("with") or ()] if i]
        i = "pr_" + hashlib.sha256(m.fold(b).encode()).hexdigest()[:12]
        stays = r.get("_own") and not r.get("project") or old and not old["f"].get("deleted") and old["f"].get("project") != i == then.get("project")  # it was moved here, so where it was isn't needed
        if m.fold(b) not in projects and not stays:
            projects[m.fold(b)] = i
            if i not in P.S:
                P.put("project", i, {"name": b[:300]}, src)
            elif P.S[i]["f"].get("deleted"):
                P.put("project", i, {"name": b[:300], "deleted": None}, src)
            made.append(b)
        x_ = lambda k, v: f.setdefault("x:" + k, m.CONTROL.sub("", str(v))[:5000])  # what has no field is kept as text
        f = {"title": r["title"][:2000], "project": projects.get(m.fold(b)) or (old["f"].get("project") if r.get("_own") else i)}
        sec = r.get("section") or r.get("_group")
        if sec and m.fold(sec) not in ("untitled section", "(no section)"):
            f["section"] = str(sec)[:300]
        for k in ("start", "due"):
            if r.get(k):
                v = read(r[k], k)
                if v:
                    f[k] = v
                else:
                    f["x:" + k] = str(r[k])[:5000]
                    tell["undated"].append(str(r[k])[:40])
        if f.get("start") and f.get("due") and f["start"] > f["due"]:
            bad.append("'%s' starts after it is due; start left out" % r["title"])
            f["x:start"] = f.pop("start")
        if kind == "Trello" and not r.get("status"):  # a card's list is the nearest thing it has
            on = m.fold(r.get("section") or "")
            r["status"] = on if on in DONE or m.ALIAS.get(on, on) in m.STATUS else None
        s, told = m.fold(r.get("status") or ""), r.get("status")
        s = "" if s in BLANK else s
        s = s if s in DONE or s in m.ALIAS or s in ABROAD else re.sub(r"^[\W_]+|[\W_]+$", "", s) or s  # "\U0001f7e2 Done"
        ticked = m.fold(r.get("done_at") or "")
        ticked = ticked if ticked in DONE | TICKS | UNTICKED else re.sub(r"^[\W_]+|[\W_]+$", "", ticked) or ticked
        finished = ticked and read(r["done_at"], "done_at")
        pc = re.match(r"^(\d+(?:[.,]\d+)?) ?%?$", str(r.get("percent") or ""))
        pc = float(pc[1].replace(",", ".")) * (100 if parts_of_one else 1) if pc else None
        s2 = "done" if s in DONE or s in CLOSED or finished or ticked in DONE | TICKS or pc == 100 else m.ALIAS.get(s, ABROAD.get(s, s))
        over = s in CLOSED or finished or ticked in DONE | TICKS or pc == 100 or s == "done" and m.fold(r.get("status_as") or s) not in DONE
        own = theirs.get(m.fold(r.get("status_as") or r.get("status") or ""))
        ours = own and (own["id"] or own["new"])
        if own and not over and (ours or r.get("kind")):
            s2 = own["kind"]
        if s in CLOSED:
            tell["closed"].append(told)
            x_("Status", told)
        elif s in ENDED and s2 == "done" and not ours:
            tell["ended"].append(told)
        if ticked and not finished and ticked not in DONE | TICKS | UNTICKED:
            x_(r.get("_h", {}).get("done_at", "Done"), r["done_at"])
            if s not in DONE:
                tell["unsure"].append(str(r["done_at"])[:40])
        if pc and pc < 100 and s2 not in ("waiting", "done"):
            s2 = "doing"
        if pc and pc != 100:
            x_("% complete", "%g" % pc)
        elif r.get("percent") and pc is None:
            x_("% complete", r["percent"])
        if s2 in m.STATUS:
            f["status"] = s2
        if finished and s and s not in DONE | CLOSED and m.ALIAS.get(s, ABROAD.get(s, s)) in m.STATUS:
            x_("Status", told)
            tell["against"].append("'%s' (%s)" % (r["title"], told))
        if ours and own["kind"] == s2:
            own["id"] = own["id"] or P.define(own["name"], {"kind": s2}, "import " + os.path.basename(a.file))
            P.notes = [n for n in P.notes if not n.startswith("status: ")]  # said below, with how many
            f["word"] = own["id"]
        elif s and s not in CLOSED and (own and (ours or r.get("kind")) or s not in DONE and m.ALIAS.get(s, ABROAD.get(s, s)) not in m.STATUS):  # a finished task in "In review" is done, and keeps the word as text
            x_("Status", told)
        if f.get("status") == "todo":
            del f["status"]
        if f.get("status") == "done":
            f["done_at"] = min(finished or f.get("due") or m.iso(P.today), m.iso(P.today))
        who, rest = split_names(P, r.get("owner") or "") if r.get("owner") else (r.get("email"), [])
        if who and m.fold(who) in NOBODY:
            x_(r.get("_h", {}).get("owner", "Owner"), r["owner"])
            tell["nobody"].append(who)
        elif who:
            mail = str(r.get("email") or "").strip()
            try:
                f["owner"] = person(m, P, "%s <%s>" % (who, mail) if "@" in mail and "@" not in who else who, had)
            except m.Stop as e:
                bad.append("'%s': %s" % (r["title"], e))
                x_("Owner", who)
            first, others = split_names(P, r.get("with") or "")
            for x in rest + [y for y in [first] + others if y]:  # the first one named owns it, the rest help
                n = re.search(re.escape(x) + r"\s*\[?(\d+(?:\.\d+)?)%", "%s; %s" % (r.get("owner"), r.get("with")))
                n = whole(float(n[1])) if n else 100
                try:
                    if m.fold(x) in NOBODY:
                        raise m.Stop("'%s' is no one person, so it is kept as text" % x)
                    p = person(m, P, x, had)
                    if p not in [f.get("owner")] + [y for y, _ in f.get("with", ())]:
                        f.setdefault("with", []).append([p, n if 0 < n <= 100 else 100])
                except m.Stop as e:
                    bad.append("'%s': %s" % (r["title"], e))
                    f["x:Also on it"] = ", ".join(filter(None, [f.get("x:Also on it"), x]))
        for k, unit, by in (("days", "d", 1), ("hours", "h", 1), ("minutes", "m", 1), ("weeks", "w", 1), ("ms", "h", 3600000), ("seconds", "h", 3600)):
            if r.get(k) in (None, "") or "days" in f or "lead" in f:
                continue
            v = str(r[k])
            n = (float(v) / by * UNIT["h"], None) if by > 1 and re.match(r"^\d+(\.\d+)?$", v) else amount(v, unit)
            if n and n[0] is not None and n[0] <= 2000 and (n[0] or k == "days"):  # no estimate is often written as 0
                f["days"] = whole(n[0])
            elif n and n[1] and n[1] <= 2000:
                f["lead"] = whole(n[1])
            elif n is None and k in ("days", "hours", "minutes", "weeks") and m.fold(v) not in BLANK:
                x_("Size", v)
            if k == "days" and "days" in f and re.match(r"^\d+(?:[.,]\d+)?$", v) and n[0] and not re.search("day|dur|dauer|tage|dias|jours|dagen", plain(m, r.get("_h", {}).get(k, "days"))):
                tell["bare_days"].append(r["_h"][k])
        n = amount(r.get("lead"))
        if n and "days" not in f and 0 < (n[0] or n[1] or 0) <= 2000:
            f["lead"] = whole(n[0] or n[1])
        p = m.fold(r.get("prio") or "")
        p = p if p in HIGH else re.sub(r"^[\W_]+|[\W_]+$", "", p) or p
        if p in HIGH or p in LOW:
            f["prio"] = "high" if p in HIGH else "low"
        if p and p not in ("high", "medium", "normal", "low", "none", "500"):  # P0 and P1 are both high here, and not the same thing to them
            x_("Priority", r["prio"])
        if re.match(r"^(?:[A-Za-z][\w ]{0,9}[-_ #]?)?\d{1,6}$", str(r.get("key") or "")) and r.get("_h", {}).get("key") and not OUR_ID.match(str(r["key"])):  # the number people know it by
            x_(r["_h"]["key"], r["key"])
        if r.get("wbs") and "." in str(r["wbs"]):
            x_(r["_h"]["wbs"], r["wbs"])
        if r.get("notes"):
            f["notes"] = m.CONTROL.sub("", str(r["notes"]))[:20000]
        tell["cut"] += ["%s of '%s'" % (h, r["title"][:60]) for h, v, n in [("the name", r["title"], 2000), ("the notes", r.get("notes"), 20000)] + [(k[2:], v, 5000) for k, v in r.items() if k[:2] == "x:"] if len(str(v or "")) > n]
        if not r.get("_own"):
            told = {x.partition("=")[2].strip() for x in a.map or ()}
            tell["text"] += [k[2:].rstrip(" +") for k, v in r.items() if k[:2] == "x:" and v and k not in told and k[2:].rstrip(" +") not in tell["text"]]
        for k, v in r.items():  # what our own export has a column for
            if k == "=ends" and not r.get("=every"):  # a last day says nothing of what doesn't come back
                continue
            if k[:1] == "=":
                try:
                    f[k[1:]] = P.value("task", k[1:], v)
                except m.Stop as e:
                    bad.append("'%s': %s" % (r["title"], e))
                    x_(r["_h"][k], v)
        up = up_of(r) or (wbs.get((board(r), r["_num"].rpartition(".")[0])) if r.get("_num") else None)
        if r.get("parent") and not up:
            bad.append("'%s' is part of '%s', which isn't in the file" % (r["title"], str(r["parent"])[:60]))
        if up and up["_id"] != r["_id"]:
            f["parent"] = up["_id"]
        if needs.get(r["_id"]):
            f["after"] = [x for x in needs[r["_id"]] if x != r["_id"]]
            f.update({"gap:" + x: needs[r["_id"]][x] for x in f["after"] if needs[r["_id"]][x]})
        if len(in_) > 1:
            f["x:Projects"] = str(r.get("project") or ", ".join(in_))[:300]
        f.update({k: str(v)[:5000] for k, v in r.items() if k.startswith("x:") and v})
        f = {k: v for k, v in f.items() if v not in (None, [], "")}
        if r["_id"] not in P.S:
            P.put("task", r["_id"], f, src)
            new += 1
            continue
        now, moved = P.S[r["_id"]]["f"], {}
        if r.get("_own"):  # its comments are here already
            f.pop("x:Comments", None)
            if "after" in f and set(f["after"]) == {x for x in now.get("after") or () if x in P.S}:  # a repeating task can wait for a round that isn't made yet, which no file can name
                f["after"] = now["after"]
        if now.get("deleted"):
            moved["deleted"] = None
            back.append(r["_id"])
            new += 1
        else:
            same += 1
        if r.get("_stays"):
            f["section"] = now.get("section")
        if "done_at" in f and not finished and then.get("status") == "done":  # the day we took for it the first time
            f["done_at"] = then.get("done_at")
        both = "is not the same here and in the file" if r.get("_own") and not then else "was changed here and in the file"
        for k in list(dict.fromkeys(list(f) + list(then))):
            if f.get(k) == then.get(k) or f.get(k) == now.get(k):
                continue
            if now.get(k) == then.get(k):
                moved[k] = f.get(k)
            else:
                bad.append("'%s': %s %s; left as it is here (the file says %s)" % (r["title"], k, both, str(m.label(P.S[f[k]]) if f.get(k) in P.S else f.get(k) or "nothing")[:80]) if not isinstance(f.get(k), list) else "'%s': %s %s; left as it is here" % (r["title"], "who helps" if k == "with" else "what it waits for", both))
        if "status" in f or "status" in then:
            if f.get("status") != then.get("status") and now.get("status") not in (then.get("status"), f.get("status")):  # what goes with a status stays with it
                moved = {k: v for k, v in moved.items() if k not in ("done_at", "word", "x:Status")}
        a_, z_ = [moved.get(k, now.get(k)) for k in ("start", "due")]
        if a_ and z_ and a_ > z_ and ("start" in moved) != ("due" in moved):  # one of the two was changed here
            k = "start" if "start" in moved else "due"
            bad.append("'%s': %s is %s in the file, and with the %s it has here it would start after it is due; left as it is here" % (r["title"], k, moved.pop(k), "due date" if k == "start" else "start"))
        if moved:
            P.put("task", r["_id"], moved, src)
            if r["_id"] not in back[-1:]:
                held_ = {str(now[k]) for k in moved if now.get(k) is not None}
                if {str(v) for v in moved.values() if v is not None} <= held_ and all(k[:2] == "x:" for k, v in moved.items() if v is None):  # the same words, under another heading
                    reread += 1
                else:
                    changed += 1
    noted = 0
    for u in says:
        i = "n_" + hashlib.sha256((u.get("post id") or u["item id"] + u["update content"]).encode()).hexdigest()[:12]
        if i in off and P.S[i]["f"].get("deleted"):
            P.put("note", i, {"deleted": None}, src)
            noted += 1
        elif u["item id"] in keys and i not in P.S and not P.S[keys[u["item id"]]["_id"]]["f"].get("deleted"):
            made_on = day(u.get("created at"), dmy)
            P.put("note", i, {"on": keys[u["item id"]]["_id"], "text": u["update content"][:20000], **({"said_by": u["user"][:200]} if u.get("user") else {}), **({"said_at": made_on} if made_on else {})}, src)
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
    saved = None if a.dry_run else P.save()  # before the first word of it: whoever reads this may stop listening
    print("%s: %s brought in%s%s%s" % (kind, m.many(new, "task"), ", with %s" % m.many(noted, "comment") if noted else "", ", %d already here" % same if same else "", ", %d of them changed in the file and updated" % changed if changed else "") + (", %d of them the same as before, with a column now read as what it is" % reread if reread else "") + (", %d of them deleted here and left deleted" % len(left) if left else ""))
    if back:
        print("  %s back: an import that brought %s in was undone. What was written on them since is still there" % (m.many(len(back), "task is", "tasks are"), "it" if len(back) == 1 else "them"))
    if left:
        gone_ = [p for p in dict.fromkeys(P.S[i]["f"].get("project") for i in left) if p in P.S and P.S[p]["f"].get("deleted")]
        print("  %s deleted here on purpose, so not brought back: %s. To have one back: restore \"%s\"" % (m.many(len(left), "task was", "tasks were"), shown([m.label(P.S[i]) for i in left]), m.label(P.S[gone_[0]]) if gone_ else m.label(P.S[left[0]])) + (", which brings back the project with its tasks" if gone_ else ""))
    if lost:
        print("  %s from an earlier copy of this file, not in it now, left as they are: %s" % (m.many(len(lost), "task"), shown(sorted(m.label(P.S[i]) for i in lost))))
    for k in dict.fromkeys(tell["title"]):
        print("  no column is called a name, so the task names came from '%s'. If that's wrong: undo, then --map \"Its header=title\"" % (k if k.startswith("column ") else m.fold(k)))
    if kind not in ("Asana", "monday.com", "Trello") and tell["text"]:
        print("  kept as text beside the task, not used for the plan: %s. If one holds something a plan needs: undo, then --map \"Its header=days\" (or start, due, owner, status, after)" % ", ".join(dict.fromkeys(tell["text"])))
    if kind not in ("Asana", "monday.com", "Trello") and any(not r.get("_own") for r in rows):
        plainly = {"prio": "priority (high, low or neither)", "percent": "percent done (some is doing, 100% is done)", "done_at": "the day it was finished", "key": "its number", "lead": "calendar days", "after": "what it waits for"}
        known = ["'%s' as %s" % (" ".join(h.split()), plainly.get(k, k)) for h, k in dict.fromkeys(tell["known"]) if h and m.fold(h) != k]
        if known:
            print("  also read %s" % ", ".join(known))
    if tell["read"]:
        print("  read %s. If that's wrong: undo, then --map \"Its header=x:Its header\" keeps one as text" % ", ".join("'%s' as %s" % (" ".join(h.split()), "its number" if k == "key" else k) for h, k in dict.fromkeys(tell["read"])))
    for k, say in (("wall", "one column per status was read as a board: %s"), ("set_in", "set in from the left, so read as parts of the task above: %s. If that's wrong: undo, and take the indents out in the file"), ("guessed", "several tasks have the name of the one these belong to, so each went under the nearest one above it. Check them, or import one file per project: %s"), ("several", "tasks in several projects there. Here a task has one, so each came in once, with the others as text: %s"), ("headings", "rows read as headings, not as tasks: %s"), ("lone", "rows with only a name, brought in as tasks: %s"), ("down", "blank cells under '%s' were read as the one above"), ("bare", "a column with no header is kept as text: %s"),
                   ("totals", "left out, a row of totals: %s"), ("nameless", "left out, rows with no name: %s"), ("above", "above the table, not brought in: %s"), ("sheets", "sheets left out: %s"), ("bars", "%s"), ("errors", "cells that hold an Excel error, left out: %s"),
                   ("unworked", "formulas that have not been worked out, left blank: %s. Open the file in Excel, save it, and import that"), ("nobody", "names no one person, so nobody owns it and it is kept as text: %s"), ("pairs", "'%s' was read as two people. If it is a last and a first name, undo, and turn them round in the file"), ("ended", "read as done: %s. If work is left after that: undo, then --kind \"Its status=doing\""), ("closed", "counted as done, because there is no work left: %s"),
                   ("bare_days", "plain numbers under '%s' were read as days of work. If they are points or hours: --map \"Its header=x:Points\" or =hours")):
        if tell[k]:
            xs = list(dict.fromkeys(" ".join(x.split()) for x in tell[k]))
            print("  " + (say % ("; ".join(xs[:8])[:900] + (" and %d more" % (len(xs) - 8) if len(xs) > 8 else ""))).replace("no name:", "no name (%d):" % len(xs) if k == "nameless" else "no name:"))
    if any(r.get("_own") for r in rows):
        print("  this file was written by this plan. What is here stays as it is here, and anything the file has otherwise is listed below")
    for k, say in (("ahead", "%s"), ("instead", "one column was blank, so another was read: %s"), ("unsure", "can't tell whether this means finished, so counted as not: %s"), ("against", "counted as finished, by the day it was completed, though the status says otherwise: %s"),
                   ("cut", "longer than fits here, so the end is cut off: %s"), ("western", "the file isn't saved as UTF-8 and was read as Western European. If this looks wrong, save it as CSV UTF-8 and import that: %s")):
        if tell[k]:
            print("  " + say % shown(tell[k]))
    if tell["archived"]:
        print("  %s archived there, left out: %s" % (m.many(len(tell["archived"]), "task"), shown(tell["archived"])))
    if tell["year"]:
        print("  dates without a year were read as the nearest one: " + shown("%s as %s" % x for x in tell["year"]) + ("" if a.dates or not any(re.match(r"\d{1,2}/\d{1,2}$", str(x[0]).strip()) for x in tell["year"]) else ". If the file writes the %s first: undo, then --dates %s" % (("month", "month/day") if dmy else ("day", "day/month"))))
    if tell["number"]:
        print("  Excel day numbers were read as dates: " + shown("%s as %s" % x for x in tell["number"]))
    if tell["time"]:
        print("  a time of day has no field here, so it is kept as text beside the date: " + shown(tell["time"]))
    if tell["undated"]:
        print("  dates that aren't a day are kept as text, and those tasks have no date: " + shown(tell["undated"]))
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
    odd = {} if a.statuses or kept or left and new else {k: sorted({str(y["f"]["x:Status"]) for y in (P.S[i] for i in came) if y["f"].get("x:Status") and m.st(y) == k}) for k in ("todo", "doing", "waiting")}
    if any(odd.values()) and kind != "Trello":
        print("  statuses I didn't recognise, kept as text. %s" % ". ".join("%s: %s" % (why, ", ".join(odd[k][:12])) for k, why in (("todo", "Counted as to do"), ("doing", "Counted as doing, by what else their rows say, such as a percentage"), ("waiting", "Counted as waiting, by what else their rows say")) if odd[k]))
    if unsure:
        print("  dates like %s were read as %s. If that's wrong, undo this and import again with --dates %s" % (slashed[0][0], "day/month, because the other way work would end before it starts" if dmy else "month/day", "month/day" if dmy else "day/month"))
    if first and second and not a.dates:
        print("  both 13/1 and 1/13 are in this file. Dates that can be read two ways were taken as %s: check them" % ("day/month" if dmy else "month/day"))
    if bad:
        print("  %s to look at:" % m.many(len(bad), "thing"))
        for b in bad[:15]:
            print("    " + b)
        if len(bad) > 15:
            print("    and %d more" % (len(bad) - 15))
    print("NOTHING SAVED: this was a rehearsal" if a.dry_run else "saved %s" % saved if saved else "nothing new")
