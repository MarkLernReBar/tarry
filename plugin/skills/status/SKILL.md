---
name: status
description: >
  Writes status updates from what really changed in a Tarry plan, gives each person their list, chases what is stuck, and does it on a schedule. Use when
  the user says "write the status report", "weekly update", "what changed this week", "what should I do today", "what is everyone working on", "prep the
  stand-up", "who do I need to chase", "are we on track", or wants any of these daily or weekly.
---

# Status

`T` is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/tarry.py" <command> --dir <plan folder>` (`python` where there is no `python3`, as on Windows). If the plan lives on a page, bring it down first (tarry:live).

## My day

`T today <name>`. Give the first two or three with the reason each comes first: late, or others are stuck behind it. Then who they are waiting on. Not the whole list. For someone who owns a project it adds *also in your project*: what is late, what has nobody, and milestones within a week. Say those too: nobody else will.

## A status report

`T report "<project>" --since -7d`, with `--no-notes` when it goes outside the team. It compares the plan with itself a week ago, from the log: done, added, dropped, promises that were moved, where the forecast was then and is now, and which promises inside it broke (`NOW LATE`), came back or got worse, even if the project's own finish didn't move. If it says there is *nothing to compare with*, say that the plan is newer than the week, not that nothing changed. Nobody has to remember anything.

Write it for the person who will read it, a client or a boss, in under 150 words:

1. **Will it make the date?** Yes or no, first. A promise that broke inside the project comes first too. If the forecast moved, from when to when, and why, in one sentence.
2. **What got done**, as results, not task names.
3. **What we need from you**: decisions and things waited for, each with a day.
4. **What is next.**

Say it as it is. If the finish moved past the promise, it says so in the first line, even if the week went well. If a promise was quietly moved, mention it to the user before it goes out. No percentages of completion: tasks aren't equal. Say when a forecast rests on sizes nobody gave.
Leave out names and internal notes when it goes outside the team. If they want something to look at with it, `T view "<project>" --outside` writes a page fit for a client. A forecast in a client's hands reads as a promise: give them the dates you would stand behind. Give it as text to send, or a draft in their mail or chat tool if they ask. Never send it yourself.

## Stand-up or check-in

`T today` and `T check`. For each person: what is late or blocking others, and one question that would change the plan. "How much is left on the page design?" is worth asking. "Any updates?" isn't.
Put the answers in as they come (tarry:plan).

## Chasing

`T check` lists what is waiting with no date and what had no news for a week. Draft one short message per person, holding everything you need from them. Say what waits behind it. Leave them as drafts.

## On a schedule

Offer it once the plan is real: a scheduled task, such as weekdays at 8:30 for the day, or Friday afternoon for the report. The task must name where the plan lives. Unattended, you may read, draft and add notes with a source. Don't change a date, size, owner or status that nobody stated.
If connected mail, chat or meeting notes say something finished or slipped, put it in when it is unmistakable, with `--source`, and list it first in the brief so they can undo it.
Report only what needs someone. Nothing changed? One line.
