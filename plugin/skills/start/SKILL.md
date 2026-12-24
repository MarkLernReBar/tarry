---
name: start
description: >
  Makes a first project plan from whatever there is: a brief, a proposal, meeting notes, an email thread, a list, or a sentence. Use when
  the user says "plan this project", "make a timeline for", "what would it take to launch by March", "turn these notes into a plan",
  "break this down", "set up Tarry", "I need a project tracker", or has just installed Tarry. To move from Asana, monday.com, Trello or a spreadsheet use tarry:import.
---

# Start

The aim: within one reply they see their own project laid out, and learn something they didn't know, such as that the date they promised doesn't fit. Don't interview them.

1. **Read what they gave.** A document, notes, a thread, a sentence. If their mail, drive or meeting notes are connected and they name the project, look there. Only a name and nothing to read? Ask one question: what has to be true for it to be finished, and by when?
2. **Draft the plan.** 6 to 20 tasks, each something one person finishes and can call done. "Website" is a project; "Write the room copy" is a task. Name tasks with a verb or a thing delivered. Add approvals and other people's turnaround as tasks of their own: that is where time goes.
   - Link what really can't start before something else. Don't chain everything: false links make a plan late on paper.
   - Owners only when named or obvious. Leave the rest empty.
   - A supplier's or an authority's turnaround ("the printer needs 3 weeks") is `lead=3w`, not `days`: it passes whether or not your team works. Link it to the task that sends the work off, so the count has a day to begin.
   - An event (a dinner, a launch day, a move) is a milestone on its day: `days=0`, with both `start` and `due` on that day. Work after it (thank-you notes, clean-up) waits for it with `after`. Then the project's `due` can be the day of the event, and nothing is called late for running on after it.
   - Dates somebody promised go in `due`. Don't give every task a due date: the forecast places them.
   - Sizes: use theirs. Where they gave none, put in your own guess so there is a forecast at all, and mark each with a note, "Size is Claude's guess". This is the one place where you guess before asking.
3. **Write it** to a folder that lasts: one they connected or are working in, as `plan/`. `T` is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/tarry.py" <command> --dir <folder>` (`python` where there is no `python3`, as on Windows):
   `T init --name "<Team>" --person "Priya Nair <priya@acme.com>" --person ... --tz America/New_York`, then one `batch` as in `${CLAUDE_PLUGIN_ROOT}/skills/plan/SKILL.md`. Add public holidays that fall inside the plan only if you know where they are.
4. **Look before you talk:** `T check`, `T why "<project>"`, `T load`. Fix what is your mistake.
5. **Show it.** In this order, short:
   - When it lands against what was promised, and the chain that decides it: "It lands 24 February, 12 days after the date in the proposal. Copy, review and build decide that; photography has a week of room."
   - The two or three things that surprised you: someone with two weeks of work in one, a task nobody owns, an approval with no date.
   - The sizes you guessed, as one list to correct.
   - The picture: a live page if artifacts with a database can be published here (tarry:live), otherwise `T view`.
   Then ask one thing: "Which of these is wrong?" and put their answer in.
6. **Keep it.** If the folder doesn't outlast this chat, say so in the same reply and offer the live page or a connected folder. Write what you learned about how they work (usual sizes, who approves) in `TARRY.md`.

End by offering one next step: tarry:live for the team, or a weekly status note (tarry:status).
