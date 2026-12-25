# Tarry

**Project plans that work out their own dates.** Free, and it lives in Claude.

Asana and monday.com can shift linked dates. Tarry works them out. Here a due date is a promise, and the finish is arithmetic: the size of the work, what waits for what, who is away. Change one thing and it tells you what else moves, and which promise just broke.

> "Here's the proposal. Plan it."
>
> "Design needs three more days, and Tom is off the week of the 18th."
>
> "Why is launch late? What would get it back?"
>
> "Write Friday's update for the client."

![One task dragged later: the project would land seven days after its promise, the four tasks that move are named, and nothing is saved until you say so](docs/timeline.png)

## What it does

- **Tells you what a delay costs, when it happens.** Every change says which tasks move, where the project lands now and how much room is left.
- **Knows why.** Ask why a date is what it is and get the exact chain behind it, and what else has no room.
- **What-ifs.** Try a change, see the damage, save nothing. On the page, a bar you drag shows where everything after it would land. A small change is saved when you let go, with Undo. One that breaks a promise or moves three other tasks waits for Save or Put it back.
- **Sees too much work coming, and finds a way out.** Days of work against days there, per person, per week, with time off and holidays counted, and with the work of everyone who helps. Work that has no date stands apart, so a backlog doesn't hide who is overloaded. Ask and it says what to do first and what to start later so that every promise holds, or that it can't be done and which breaks cost least.
- **Counts other people's time properly.** A printer's three weeks pass whether or not your team is in. Someone leaving shows up as the work that has nobody.
- **Writes the status report from the record.** Where the forecast stood last week, where it is now, what got done, which promise was quietly moved. It is as true as what was marked done. A page for the client leaves out your people, notes and sizes.
- **One live page for the team.** Today's list, a timeline you drag, by mouse, finger or keys, a board, workload, and a box to say what changed. It works on a phone, and everyone sees changes as they happen.
- **More than one person on a task.** One owner, and helpers with a share of their day. Their work counts in the workload.
- **Your words.** Your own statuses, each with a column. Links with days between, or an overlap.
- **Repeats that know when to stop.** "Every Monday until we open", or "six times". No reminders left over from a project that ended.
- **Remembers who changed what.** Every task has its history, and anything can be undone.
- **Moves in.** Asana, monday.com, Trello, Jira, ClickUp, Notion, Smartsheet, Microsoft Planner and Project, or any spreadsheet. And out again, as an Excel file, CSV or plain text.

## Install

In Claude Code:

```
/plugin marketplace add MarkLernReBar/tarry
/plugin install tarry@tarry
```

It needs Python 3.8 or later and nothing else. Then say **"plan this project"** with whatever you have, or **"import my Asana export"**.

| Skill | For |
|---|---|
| `start` | A first plan from a brief, notes or a sentence |
| `plan` | Every day: add, change, what-if, why, undo |
| `status` | My day, status reports, chasing, all on a schedule if you want |
| `import` | Moving in from Asana, monday.com, Trello or a spreadsheet, a project from a deal won in Horseman CRM or Ichabod, and out |
| `live` | The team's page |
| `grow` | Notifications, forms, time tracking: the right tool, tied in |

## This is a beta

It works on made-up projects, by the author's tests and by a Claude that had never seen it. Nobody has run a real project on it yet. In particular, these are not proven:

- **A file exported from a real account.** The import follows the headers those tools write, tested with made-up rows in a hundred layouts, and it read the right number of tasks from 39 files in those layouts found in public code. One real feature backlog, a plain CSV, has come in whole. Nobody has moved a live account yet. Rehearse first (Claude does), keep your export, and run both side by side for a week before you cancel anything: a newer copy of the same export updates what changed.
- **Two people on the live page from two accounts.** Tested with two copies of the page passing each other's changes.
- **The box on the page** where you say what changed, with Claude answering for real, and a status note running on a schedule by itself.
- **A whole session on Windows.** The scripts pass every test on Windows, macOS and Linux, but nobody has used it with Claude on Windows yet.

If something breaks, [open an issue](https://github.com/MarkLernReBar/tarry/issues) with what you said and what came back. Leave out anything private.

## How it works

A plan is a folder of text you own, or a private live page in your Claude account, or both kept in step. Every change is one line in a log that is only ever added to. That gives you history, undo, and two people working at once without a server. The forecast is worked out from the log each time by a script, not by an AI's sense of dates, and the page and the script are tested against each other to give the same answer.

## What it doesn't do

- **No notifications of its own.** A scheduled brief in Claude can do that job, or a connector for your chat tool.
- **No per-person permissions.** Everyone who can use the plan sees all of it.
- **Your own statuses are each a kind of four**: to do, doing, waiting, done. "In review" can be a kind of doing, with a column of its own on the board. The forecast only knows the four. An import offers to bring yours along.
- **A task has one owner**, and as many helpers as you like, each with a share of the day. The dates follow the owner's days. A helper's work is counted, but it doesn't make the task shorter: only a new size does. If a helper is away for part of it, Tarry says so and leaves the date.
- **A link says when a task may start**: after another ends or starts, with days between or an overlap. It can't say that two must finish together.
- **It doesn't move work around by itself** when someone has too much. The forecast lets one person's tasks run side by side, so the dates alone don't show it; the workload does. It proposes later starts and sets them only when you say so. Who else could take a task is a suggestion: it doesn't know who can do what.
- **A forecast is as good as its sizes.** A task without one counts as a day, and it says how many do.
- **The plugin is free; a team page may not be.** The live page needs a Claude plan that can publish artifacts with a database. Teammates who change things on it need to be Contributors, which [Anthropic's help page](https://support.claude.com/en/articles/9547008-share-artifacts) offers on Team and Enterprise plans.

## Your data

The scripts make no network connections, read no passwords and send nothing anywhere. There is no Tarry server or account. What Claude reads from your plan goes to Claude, as with anything you show it. The live page and its data sit in your Claude account.

MIT license. Libre Caslon Condensed and Instrument Sans are included under the SIL Open Font License. Not affiliated with any of the products named here.
