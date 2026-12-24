"""The live page and the script must give the same answer about every plan. Needs Node; skipped without it."""
import json, os, random, shutil, subprocess, sys, unittest
ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import tarry as T

JS = """const H=require(%s),fs=require('fs');const out=[];for(const x of JSON.parse(fs.readFileSync(0))){const S=H.replay(x.events),F=H.forecast(S,x.today),b=H.brief(S,F,x.today,x.me),T=H.live(S,'task');
const r={state:Object.fromEntries([...S].map(([i,v])=>[i,v.f])),F:Object.fromEntries(F),ends:H.live(S,'project').map(p=>[p.id,...H.projectEnd(S,F,p.id),H.spare(S,F,p),(H.kept(S,F,p)||{}).id||null]),load:[...H.loads(S,F,x.today)].map(([i,w])=>[i,w.map(y=>[y.week,Math.round(y.work*1e9)/1e9,y.room,y.tasks,y.guessed])]),
brief:Object.fromEntries(Object.entries(b).map(([k,v])=>[k,k==='down'?Object.fromEntries(v):v.map(t=>t.id)])),chains:H.live(S,'task').map(t=>H.chain(F,t.id)),loops:H.live(S,'task').map(t=>H.loop(S,t.id)),stages:H.stages(S),stage:H.live(S,'task').map(t=>[H.stage(S,t).id,H.word(S,t)]),next:(x.next||[]).map(n=>H.nextDate(...n)),helpers:T.map(t=>H.helpers(S,t)),undated:[...H.undated(S)].sort(),anytime:[...H.anytime(S,F)].map(([i,y])=>[i,Math.round(y.work*1e9)/1e9,y.tasks]),absent:T.map(t=>H.absent(S,F,t,x.today))};out.push(r)}
console.log(JSON.stringify(out))"""


def node(cases):
    r = subprocess.run(["node", "-e", JS % json.dumps(os.path.join(ROOT, "app", "core.js"))], input=json.dumps(cases), capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout)


def py(x):
    events = sorted([e for e in x["events"] if T.sound(e)], key=lambda e: (e["t"], e["tx"], e["n"]))
    P = T.Plan.__new__(T.Plan)
    P.S, P.today = T.replay(events), x["today"]
    F = T.forecast(P.S, P.today)
    b = T.brief(P, F, x["me"])
    return {"state": {i: v["f"] for i, v in P.S.items()}, "F": F, "ends": [[p["id"], *T.project_end(P.S, F, p["id"]), T.spare(P.S, F, p), (T.kept(P.S, F, p) or {}).get("id")] for p in T.live(P.S, "project")],
            "load": [[i, [[w["week"], round(w["work"], 9), w["room"], w["tasks"], w["guessed"]] for w in ws]] for i, ws in T.loads(P.S, F, P.today).items()],
            "brief": {k: v if k == "down" else [t["id"] for t in v] for k, v in b.items()}, "chains": [T.chain(P.S, F, t["id"]) for t in T.live(P.S, "task")], "loops": [bool(T.loop(P.S, t["id"])) for t in T.live(P.S, "task")],
            "stages": T.stages(P.S), "stage": [[T.stage(P.S, t)["id"], T.word(P.S, t)] for t in T.live(P.S, "task")], "next": [T.next_date(*n) for n in x.get("next", [])],
            "helpers": [T.helpers(P.S, t) for t in T.live(P.S, "task")], "undated": sorted(T.undated(P.S)), "anytime": [[i, round(y["work"], 9), y["tasks"]] for i, y in T.anytime(P.S, F).items()], "absent": [T.absent(P.S, F, t, P.today) for t in T.live(P.S, "task")]}


GAPS = ["+1d", "+2d", "+7d", "+2c", "+10c", "-1d", "-3d", "-2c", "start", "start+1d", "start+5d", "start+3c", "start-2d", "+0d"]


def story(R):
    """A plan nobody would write by hand: loops, junk values, deletions, people away, clocks out of order."""
    today = T.num("2027-01-04") + R.randrange(400)
    day = lambda a=-20, b=50: T.iso(today + R.randrange(a, b))
    people, projects, tasks = ["p_%d" % i for i in range(4)], ["pr_1", "pr_2"], ["t_%02d" % i for i in range(R.randrange(3, 26))]
    es = []

    def put(k, i, f):
        n = len(es)
        es.append({"t": "2027-01-%02dT%02d:00:00.%06dZ" % (R.randrange(1, 5), R.randrange(24), R.randrange(3)), "w": "a", "tx": "x%d" % (n // 2), "n": n, "k": k, "id": i, "f": f})
    put("plan", "plan", {"name": "x", **({"week": R.choice([[0, 1, 2, 3], [6, 0, 1, 2, 3], [2]])} if R.random() < .3 else {}), "holidays": [day(0, 30) for _ in range(3)]})
    words = ["w_a", "w_b", "w_c", "w_d"] if R.random() < .5 else []  # statuses of their own, some of them junk, changed and taken away again
    for _ in range(R.randrange(8) if words else 0):
        ok = [R.choice(["In review", "With client", "\U0001f600" * 60]), R.choice(T.STATUS), R.choice([0, 1, 2, 2.5, 3.25, 7])]
        put("plan", "plan", {"status:" + R.choice(words): R.choice([ok, ok, ok, None, ["x", "zap", 1], ["", "doing", 1], ["y" * 61, "doing", 1], ["x", "doing"], ["x", "doing", -1], "x"]), **({"status:odd": ok} if R.random() < .2 else {})})
    for p in people:
        a = R.randrange(0, 30)
        put("person", p, {"name": p, **({"off": [[T.iso(today + a), T.iso(today + a + R.randrange(9))]]} if R.random() < .5 else {}), **({"gone": day(-10, 40)} if R.random() < .3 else {})})
    for p in projects:
        put("project", p, {"name": p, "due": day(0, 60), "status": R.choice(["active", "active", "paused"]), "owner": R.choice(people)} if R.random() < .6 else {"name": p})
    for _ in range(len(tasks) * 3):
        f = {}
        for k, v in {"title": "T é " + str(R.random()), "project": R.choice(projects), "status": R.choice(T.STATUS), "owner": R.choice(people + ["p_gone"]), "start": day(), "due": day(), "days": R.choice([0, .5, 1, 2.5, 3, 8]), "left": R.choice([1, .5, 4]), "lead": R.choice([0, 1, 7, 10.5, 42]),
                     "left_at": day(-9, 1), "after": R.sample(tasks, R.randrange(1, min(4, len(tasks) + 1))), "parent": R.choice(tasks), "prio": R.choice(["high", "low"]), **({"word": R.choice(words + [None])} if words else {}), "with": [[R.choice(people + ["p_gone", tasks[0]]), R.choice([100, 100, 50, 12.5])] for _ in range(R.randrange(1, 4))], "until": day(), "begun": day(-30, 3), "done_at": day(-30, 1)}.items():
            if R.random() < .3:
                f[k] = v if R.random() < .93 else R.choice([None, 7, "", [], "2027-02-30", True, {"a": 1}, [["p_1", 0]], [["p_1", 101]], [["p_1"]], [["p_1", True]], ["p_1"], -1, "todo ", [1], 1e9])
        for d in (f["after"] if isinstance(f.get("after"), list) else []) + R.sample(tasks, 1):  # gaps with their links, and gaps for links that aren't there
            if R.random() < .4:
                f["gap:%s" % d] = R.choice(GAPS) if R.random() < .93 else R.choice([None, 7, "", "+2", "2d", "start 5d", "+2d\n", "+1234d", ["+2d"]])
        if R.random() < .06:
            f["deleted"] = R.choice([True, False])
        put("task", R.choice(tasks), f)
    if R.random() < .3:  # an event on the day the project is promised for, and work after it
        d, (a, b) = day(0, 40), R.sample(tasks, 2)
        put("project", "pr_1", {"due": d})
        put("task", a, {"title": "Event", "project": "pr_1", "days": 0, "lead": None, "due": d, "start": R.choice([None, d]), "after": None, "status": R.choice(["todo", "todo", "done"]), "done_at": d if T.num(d) <= today else None})
        for t in [b] + [t for t in tasks if t not in (a, b) and R.random() < .8]:
            put("task", t, {"project": "pr_1", "after": [a], "parent": None, "status": "todo"} if R.random() < .7 else {"project": "pr_2"})
        for e in es[-len(tasks) - 2:]:
            e["t"] = "2027-01-05" + e["t"][10:] if e["f"] else e["t"]
    if R.random() < .2:
        es.append(R.choice([None, 5, {"t": "x"}, dict(es[0], k="zzz"), dict(es[0], n=-1), dict(es[0], t="2027-01-01")]))
    return {"events": es, "today": today, "me": R.choice([None] + people), "next": [[R.choice(["1d", "3d", "1w", "2w", "1m", "3m", "12m"]), R.choice([None, today + R.randrange(-90, 90)]), today] for _ in range(6)]}


@unittest.skipUnless(shutil.which("node"), "Node not installed")
class Agree(unittest.TestCase):
    maxDiff = 3000

    def test_random_plans(self):
        R = random.Random(11)
        cases = [story(R) for _ in range(600)]
        loops = events = clocks = 0
        for x, js in zip(cases, node(cases)):
            want = json.loads(json.dumps(py(x)))
            for k in want:
                self.assertEqual(js[k], want[k], k)
            S = T.replay(sorted([e for e in x["events"] if T.sound(e)], key=lambda e: (e["t"], e["tx"], e["n"])))
            self.assertTrue({t["id"] for t in T.live(S, "task") if T.loop(S, t["id"])} <= T.looped(S))
            loops += any(want["loops"])
            events += any(e[4] for e in want["ends"])
            clocks += any(t["f"].get("lead") and T.st(t) in ("todo", "waiting") and want["F"][t["id"]]["s"] < x["today"] for t in T.live(S, "task"))
        self.assertGreater(loops, 20)
        self.assertGreater(events, 20)
        self.assertGreater(clocks, 100)

    def test_page_changes_read_back(self):
        js = """const H=require(%s);const today=H.num('2027-01-04');let ev=[];const go=(s,w='me')=>{const c=H.change(ev,s,w,today);ev.push(...c.events);return c};
        go([{do:'person',as:'a',set:{name:'Ana'}},{do:'project',as:'p',set:{name:'Site',due:'2027-02-01'}},{do:'task',as:'x',set:{title:'One',project:'$p',owner:'$a',days:3}},{do:'task',set:{title:'Two',project:'$p',after:['$x'],every:'1w',due:'2027-01-15'}}]);
        const S=()=>H.replay(ev),id=n=>H.live(S(),'task').find(t=>t.f.title===n).id;const bad=[];
        for(const s of [[{do:'set',ref:id('One'),set:{after:[id('Two')]}}],[{do:'set',ref:'nope',set:{title:'x'}}],[{do:'set',ref:id('One'),set:{due:'2027-02-30'}}],[{do:'zap'}],[{do:'set',ref:id('One'),set:{after:[id('One')]}}]])try{go(s);bad.push(s)}catch(e){if(!(e instanceof H.Stop))throw e}
        const c=go([{do:'done',ref:id('Two')}]);const two=H.live(S(),'task').filter(t=>t.f.title==='Two').map(t=>[t.id.split('~')[1]||'',t.f.status||'',t.f.due]);
        ev.push(...H.undo(ev,c.tx,'me').events);const again=go([{do:'done',ref:id('Two')}]);const thrice=H.live(S(),'task').filter(t=>t.f.title==='Two').map(t=>[t.f.status||'',t.f.due]);ev.push(...H.undo(ev,again.tx,'me').events);const back=H.live(S(),'task').filter(t=>t.f.title==='Two').length;
        console.log(JSON.stringify({thrice,bad,two,back,ev}))""" % json.dumps(os.path.join(ROOT, "app", "core.js"))
        r = subprocess.run(["node", "-e", js], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0, r.stderr)
        o = json.loads(r.stdout)
        self.assertEqual(o["bad"], [])
        self.assertEqual(o["two"], [["", "done", "2027-01-15"], ["2", "", "2027-01-22"]])
        self.assertEqual(o["thrice"], [["done", "2027-01-15"], ["", "2027-01-22"]])
        self.assertEqual(o["back"], 1)
        self.assertTrue(all(T.sound(e) for e in o["ev"]))
        self.assertEqual([e["t"] for e in o["ev"]], sorted(e["t"] for e in o["ev"]))


if __name__ == "__main__":
    unittest.main()
