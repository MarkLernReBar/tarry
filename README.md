# Tarry

Project plans that work out their own dates. A free plugin that lives in Claude. **[What it does and what it doesn't](plugin/README.md)**

![One task dragged later: the project would land seven days after its promise, the four tasks that move are named, and nothing is saved until you say so](plugin/docs/timeline.png)

In Claude Code:

```
/plugin marketplace add MarkLernReBar/tarry
/plugin install tarry@tarry
```

Then say **"plan this project"**. It is a free beta: [what isn't proven yet](plugin/README.md#this-is-a-beta).

| Folder | |
|---|---|
| `plugin` | The plugin. This is all that gets installed |
| `tests` | `python3 -m unittest discover -s tests`. Node adds the check that the page and the script agree; Playwright adds the page itself |
| `tools` | The style source and the script that builds it |

MIT license.
