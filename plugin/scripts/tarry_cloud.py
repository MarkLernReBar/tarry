"""Keeps a plan's folder and its live page in step. No network here: Claude carries the files.

The page's database holds the same log as the folder:
    log/<tx>      one document per change: {t, w, j}, j being the change's entries as JSON
    base/b00001-k3f9x2   older changes packed together: {j}. The ending is random, so two packers at once can't overwrite each other
Changes are only ever added and each has its own id, so both sides can write at once.
"""
import json, os, re, secrets

PART = 220000  # bytes of entries in one document as it is sent; the database allows 256 KiB
PACK_AT = 400  # recent changes before they are packed together


def _state(root):
    p = os.path.join(root, ".cloud.json")
    if os.path.isfile(p):
        try:
            with open(p, encoding="utf-8") as f:
                s = json.load(f)
            if isinstance(s, dict) and isinstance(s.get("sent"), list) and isinstance(s.get("log"), dict) and isinstance(s.get("base"), int):
                return s
        except ValueError:
            pass
        print("note: .cloud.json was damaged, so this starts again from what the page has. Nothing is lost by it; run `cloud in` before `cloud out`")
    return {"slug": None, "sent": [], "log": {}, "base": 0}


def _save(root, s):
    p = os.path.join(root, ".cloud.json")
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        json.dump(s, f)
    os.replace(p + ".tmp", p)


def _docs(paths):
    """Documents from whatever the database tools saved: one JSON object per line, or one JSON value holding them."""
    for p in paths:
        with open(p, encoding="utf-8") as f:
            text = f.read()
        try:
            todo = [json.loads(text)]
        except ValueError:
            todo = []
            for line in text.splitlines():
                try:
                    todo.append(json.loads(line.strip().rstrip(",")))
                except ValueError:
                    pass
        while todo:
            x = todo.pop()
            if isinstance(x, list):
                todo += x
            elif isinstance(x, str) and x.lstrip()[:1] in "[{":  # a tool result wrapped as text
                try:
                    todo.append(json.loads(x))
                except ValueError:
                    pass
            elif isinstance(x, dict) and isinstance(x.get("data"), dict) and (x.get("id") or x.get("path")):
                yield str(x.get("path") or x["id"]).split("/")[-1], x["data"], x.get("version")
            elif isinstance(x, dict):
                todo += [v for k, v in x.items() if k in ("docs", "documents", "results", "items", "text", "content")]


def _pull(m, root, files, slug):
    s = _state(root)
    s["slug"], s["log"] = slug or s["slug"], {}
    es, bad = [], 0
    for i, d, ver in _docs(files):
        try:
            got = json.loads(d["j"])
            if not isinstance(got, list) or not all(map(m.sound, got)):
                raise ValueError
        except (KeyError, TypeError, ValueError, RecursionError):
            bad += 1
            continue
        es += got
        if re.match(r"b\d+(-\w+)?$", i):
            s["base"] = max(s["base"], int(i[1:].split("-")[0]))
        else:
            s["log"][i] = ver
    if bad:
        print("note: %s on the page could not be read; left there and skipped" % m.many(bad, "document"))
    fresh = not os.path.isdir(os.path.join(root, "log"))
    if fresh and not es:
        raise m.Stop("No plan in those files. Read the 'log' and 'base' collections of the page, all pages, and pass both.")
    os.makedirs(os.path.join(root, "log"), exist_ok=True)
    if fresh:
        for n, text in (("TARRY.md", m.PLAYBOOK), (".gitignore", ".lock\nout/\n.cloud.json\n__pycache__/\n")):
            if not os.path.exists(os.path.join(root, n)):
                with open(os.path.join(root, n), "w", encoding="utf-8") as f:
                    f.write(text)
    P = m.Plan(root)
    have, by = {(e["tx"], e["n"]) for e in P.events}, {}
    for e in es:
        if (e["tx"], e["n"]) not in have:
            have.add((e["tx"], e["n"]))
            by.setdefault(m.slug(e["w"]), []).append(e)
    with m.locked(root):
        for w, xs in by.items():
            m.append(os.path.join(root, "log", w + ".jsonl"), xs)
    s["sent"] = sorted({e["tx"] for e in es})
    s.pop("pending", None)
    _save(root, s)
    new = sorted((e for xs in by.values() for e in xs), key=lambda e: (e["t"], e["n"]))
    print("%s: %s from the page" % ("folder made" if fresh else "folder up to date", m.many(len({e["tx"] for e in new}), "new change")))
    if new and not fresh:
        P = m.Plan(root)
        for e in new[:30]:
            print("  %s %s: %s, %s" % (e["t"][:10], e["w"], m.label(P.S[e["id"]]), ", ".join("%s=%s" % (P.field(f), P.shown(f, v)) for f, v in e["f"].items())))


def _push(m, root):
    s, P = _state(root), m.Plan(root)
    sent, txs = set(s["sent"]), {}
    for e in P.events:
        txs.setdefault(e["tx"], []).append(e)
    todo = [tx for tx in txs if tx not in sent]
    out = os.path.join(root, "out", "cloud")
    os.makedirs(out, exist_ok=True)
    for n in os.listdir(out):
        os.remove(os.path.join(out, n))
    writes, dels = [], []

    def put(path, data):
        p = os.path.join(os.path.abspath(out), path.replace("/", "__").replace("~", "-") + ".json")
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        writes.append(({"op": "set", "path": path, "file_path": p}, os.path.getsize(p)))
    pack = [tx for tx in s["log"] if tx in txs] if len(s["log"]) + len(todo) > PACK_AT else []
    room = lambda x: len(json.dumps(json.dumps(x, ensure_ascii=False), ensure_ascii=False).encode("utf-8"))  # text inside text, as it travels
    small = lambda tx: room(txs[tx]) <= PART
    if len(todo) > 40 or pack or not all(map(small, todo)):  # a first upload, a big import or a lot of small changes
        part, size, base = [], 0, s["base"]
        for e in [e for tx in dict.fromkeys(pack + todo) for e in txs[tx]] + [None]:
            n = room(e) if e else 0
            if part and (e is None or size + n > PART):
                base += 1
                put("base/b%05d-%s" % (base, secrets.token_hex(4)), {"j": json.dumps(part, ensure_ascii=False, separators=(",", ":"))})
                part, size = [], 0
            part.append(e)
            size += n
        dels = [dict({"op": "delete", "path": "log/" + tx}, **({"ifVersion": s["log"][tx]} if s["log"][tx] else {})) for tx in pack]
    else:
        base = s["base"]
        for tx in todo:
            put("log/" + tx, {"t": txs[tx][0]["t"], "w": txs[tx][0]["w"], "j": json.dumps(txs[tx], ensure_ascii=False, separators=(",", ":"))})
    batches, cur, size = [], [], 0
    for x, n in writes:
        if cur and (len(cur) == 40 or size + n > 850000):
            batches.append(cur)
            cur, size = [], 0
        cur.append(x)
        size += n
    if cur:
        batches.append(cur)
    s["pending"] = {"sent": todo, "base": base, "packed": pack}
    _save(root, s)
    m.dump({"slug": s["slug"], "write_files": batches, "then_delete": [dels[i:i + 40] for i in range(0, len(dels), 40)], "next": "when every write has succeeded: tarry.py cloud sent" if todo else "nothing to send"})


def run(m, a):
    if a.action == "in":
        if not a.files:
            raise m.Stop("cloud in needs the files the page's 'log' and 'base' collections were saved to")
        return _pull(m, a.dir, a.files, a.slug)
    if a.action == "out":
        if a.slug:
            _save(a.dir, dict(_state(a.dir), slug=a.slug))
        return _push(m, a.dir)
    s = _state(a.dir)
    if a.action == "sent":
        p = s.pop("pending", None)
        if not p:
            raise m.Stop("Nothing was waiting to be sent.")
        s["sent"] = sorted(set(s["sent"]) | set(p["sent"]))
        s["base"] = p["base"]
        s["log"] = {k: v for k, v in s["log"].items() if k not in p["packed"]}
        _save(a.dir, s)
        return print("noted: %s on the page" % m.many(len(p["sent"]), "more change is", "more changes are"))
    P = m.Plan(a.dir)
    print("page: %s\nchanges not there yet: %d" % (s["slug"] or "none", len({e["tx"] for e in P.events} - set(s["sent"]))))
