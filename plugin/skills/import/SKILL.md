---
name: import
description: >
  Moves projects into Tarry from Asana, monday.com, Trello, Jira, ClickUp, Notion, Smartsheet, Microsoft Planner or Project, or any spreadsheet, turns won deals from Horseman CRM or Ichabod into projects, and gets data back out. Use when the user
  says "move off Asana", "replace Monday", "import my board", "here's my export", "load this spreadsheet of tasks", "bring in my Trello", "we won the deal, make the project", "export the plan", "give me this as a spreadsheet".
---

# Import

`T` is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/tarry.py" <command> --dir <plan folder>` (`python` where there is no `python3`, as on Windows). No plan yet: `T init --name "<Team>"` first.

## Get the export

| From | How |
|---|---|
| Asana | In the project: the arrow by its name, Export/Print, CSV. One file per project: a part names its task only by title, and two projects often share one |
| monday.com | In the board: the three dots, More actions, Export board to Excel. Tick subitems, and updates to keep the comments |
| Trello | Board menu, Print, export, and share, Export as JSON (it has the comments; the CSV of a Premium board works too, without them) |
| Jira, ClickUp, Notion, Smartsheet, Planner, Project | Their CSV or Excel export, as it comes. Their own headers are understood, durations such as `5 days` and `2h 30m` too |
| Anything else | CSV or Excel with a header row, as they keep it: a title above the table, headings or totals between the tasks, merged cells, a sheet for each month and bars drawn in cells are all understood |

Menus move; if theirs looks different, look it up. If the tool's connector is on, you can read the tasks through it instead: save what it returns to files and turn it into a CSV with the headers
`Name, Section, Assignee, Assignee Email, Start Date, Due Date, Status, Completed At, Days, Projects, Parent task, Blocked By (Dependencies), Notes`. Only read from it.

## Bring it in

1. Rehearse: `T import <file> --dry-run`. Read all of what it says. A column it didn't understand: `--map "Its header=due"`; a size in hours is `--map "Its header=hours"`. It says what it assumed (which column names the tasks, `read 'Lead' as owner`, headings, how 3/4 was read, a year nobody wrote) and what it left out: check each against the file, and show the user the ones you can't settle. A column read wrongly: `--map "Its header=x:Its header"` keeps it as text. Everything under one project: `--project "Name"`.
   Statuses of their own: the rehearsal lists each with the kind it would count as. Show them that list and ask, above all about any that *sounds finished*: words such as Shipped or Published count as done, and it says so; for the rest it never assumes one is. Then `--statuses` brings them along, and `--kind "With client=waiting"` puts one right. Common words such as Backlog or Stuck become To do or Waiting; `--kind "Backlog=todo"` keeps one as its own. If their Asana sections are the steps: `--map "Section/Column=status" --statuses`. Without any of this they are kept as text, and count as to do unless the rest of the row says more, such as a percentage.
2. Run it without `--dry-run`. One undo takes it all back out, and importing again brings it all back. The same file again adds nothing. What somebody deleted here stays deleted, and it says how many and how to restore them. A newer copy, under the same file name, updates what changed in it; where the plan was changed too, the plan stays and it says so; a task that has gone from the file is named, not deleted. Without an id column a task is known by its name, so one renamed since comes in as new. A column of completion days that are still to come is read as promised days, and it says so.
3. Check the counts against theirs. Dates such as 3/4 read the wrong way round: `--dates day/month`. Pass on two lines if they appear: tasks *in several projects there* (here a task has one; the others are kept as text), and parts put *under the nearest one above* because several tasks share that name. Say what didn't come: attachments, automations and forms are not in these exports, and neither are comments, except monday.com's updates and the latest ones in Trello's JSON, which arrive as notes. Archived Trello cards are left out and named. A cancelled task counts as done, and keeps its word. A link that went round in a circle is left out and named: ask which way it really goes. Several names in one owner cell: the first owns the task and the rest help (`with`), full days unless the file gives a share. Links from Project and Smartsheet keep their gap, overlap or start to start (`3FS+2 days`, `7FS-1d`, `5SS`, `12FS+3 edays`), in whole days. A link that says when two things must finish (`FF`, `SF`) is named and left out: ask what it was for. Columns with no field here are kept on each task as `x:`, and so is a priority such as P0 or P1: both count as high here, `x:Priority` has theirs. So are dates that aren't a day (ASAP, Q1), a size such as 2-3d or XL, and an owner such as All or TBD: go through them with the user.

## A deal was won

Horseman CRM and Ichabod write deals to one JSON file (`"format": "handoff/1"`). Offer it when a deal is won, or when they hand you such a file: "Shall I start the project?" From Horseman: `crm.py handoff out --won 7d --out deals.json`.

1. `T import deals.json --dry-run`, and show them what it would make: a project for each won deal, its open promises as the first tasks, and a note with the facts, the customer's people and the last few talks. Open and lost deals are counted and left out.
2. Run it on a yes. The deal's link stays on the project, so the same file again, or a newer one, adds only what is new. If a project of that name is there already it asks: `--project "Its name"` ties the deal to it.
3. **Ask what was promised, and by when.** It sets no deadline. The day the deal closes is only the day work can start. If a fact speaks of a date it shows you; set `due` once they confirm it. Ask too who runs it: the seller isn't made its owner.
4. Then size and link the work as for any plan (tarry:plan). The promises made while selling are seldom all of it. Tasks with an owner on the customer's side have nobody here: ask whether to put `waiting_on`. Someone who *asked not to be contacted* is named each time: don't draft to them, or make a task to reach them; ask who else at the customer it could be.

The amount is not brought in, and sums are taken out of names, which a client can see. The note may repeat a sum somebody said: for a client, only `view --outside`, or `report --no-notes`.

## Make it worth the move

An export has due dates but rarely sizes or links, so the forecast can only repeat the dates back. Do this in the same sitting, for the one or two projects that matter most:

1. Look at what the old tool couldn't know. A launch or a deadline is a moment, not a day's work: `days=0`. A task with parts and a size of its own: the size is for the whole, and the parts are inside it. A part with a date holds its parent until that date; `why` says so.
2. `T check` shows what is missing. Propose links ("Build waits for design, right?") and sizes for the open tasks, as one list. Write what they confirm.
3. Then `T why "<project>"` and `T load`. This is the moment they see something their old tool may never have told them. Lead with it.
4. Old rubbish: offer to mark finished projects done and to delete tasks long past due that nobody owns. Show the list first.

Tell them to run both side by side for a week before cancelling, and to keep the export file.

## Out

`T export --out plan.xlsx` writes an Excel file of every task, with status, size, forecast and comments, for someone who doesn't use this. `--out plan.csv` has the same with Asana's column names, for other tools. `T export "<project>" --out ...` writes one project. The folder itself is plain text and stays theirs.

Brought into an empty plan, that file gives the same tasks: links and gaps, helpers, statuses, repeats, parts, waiting. It holds tasks only: a project's own promise, owner and notes, and people's time off, stay in the folder. Comments come back as text. Brought back into the plan it came from it adds no doubles and overwrites nothing: it lists what differs, and new rows come in as tasks. Ask which of the differences to write.
