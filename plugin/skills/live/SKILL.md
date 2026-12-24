---
name: live
description: >
  Puts a Tarry plan on a live private page for the whole team, on phones and computers: today's list, a timeline to drag, a board, who has too much,
  and a box to say what changed. Keeps page and plan in step. Use when the user says "make it live", "share the plan with my team", "I want to see the timeline",
  "open my plan", "put it on my phone", or when the plan they mean lives on a page and not in a folder. Needs Claude artifacts with a database.
---

# Live

The page is a private Claude artifact with its own database, holding the same log as a plan folder. Everyone who opens it sees changes as they happen. For many teams the page is the plan, and no folder is kept.

`T` is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/tarry.py" <command> --dir <plan folder>` (`python` where there is no `python3`, as on Windows). Tool names differ a little between sessions. If there is no way here to publish an artifact with a database, say so, and use `T view` for a picture instead.

## Create it, once

1. Look for one first: an artifact named after their plan.
2. Copy `${CLAUDE_PLUGIN_ROOT}/app/index.html`, `core.js` and `look.css` to your working folder, unchanged. They hold no data.
3. Publish the three as one artifact titled "<Team> plan", then declare what it uses, exactly this, so that someone who can only view the page can't read the plan:
   `{"db": {"rules": [{"path": "", "read": "interact", "write": "interact"}]}, "sample": {}}`
4. Send the plan up, as below. Then list the page's `base` or `log` collection to be sure it arrived.
5. Give them the link. Only they can open it until they share it.

## Every time: down, work, up

**Down.** List both collections, `log` first and then `base`, all pages, saved to files and not shown. The page packs older changes from `log` into `base` by itself, so in the other order you could miss some. Then `T cloud in <files> --slug <artifact id>`. It makes the folder if there isn't one and prints what people changed on the page since last time.

**Work** as in `${CLAUDE_PLUGIN_ROOT}/skills/plan/SKILL.md`.

**Up**, before you finish the reply. Work that isn't sent is lost when the session ends.

1. `T cloud out` prints `write_files`, in batches. Write each batch with the tool that writes database documents from files, one call at a time. If that tool may not read from the plan's folder, copy the files to where it may.
2. Make the `then_delete` calls, if any, only after every write succeeded.
3. `T cloud sent`.

Changes only ever get added, so two people can't overwrite each other's work. If both set the same field, the later one stands, and `recent` shows both. Go down once at the start of a conversation, and again if time has passed or they say they changed something.

## Sharing

The owner shares it from the page itself. Teammates need to be a **Contributor**: Viewers see an empty page by design. Add everyone to the plan as people first; each picks their name at the top right, which gives them their own list and signs their changes. Everyone who can use the page can see the whole plan. Never suggest a public link. For a client, send `T view "<project>" --no-notes`.

## What the page can't do

Reports, imports, copies of projects, moving many tasks at once, statuses of their own (adding or changing one; using them works on the page) and time away run here, not on the page (time away works if they type it in the box). It sends no notifications. Dragging a bar, editing a task or saying what changed shows the effect first. A change that breaks a promise that held, or moves three other tasks or more, waits for Save or Put it back, as does anything said in the box. Until then it is on that person's screen only, not in the log. Closing the page asks first, and then drops it. Finishing a task is never asked about. A change that can't be saved is taken back and offered again with "Try again". If a new version of this plugin changes the page, publish the three files again to the same artifact; the plan stays.
