/* The plan's arithmetic for the live page: the same log, the same forecast as scripts/tarry.py. tests/test_core.py keeps them equal.
   No page code here, so it also runs under Node. */
;(function (root) {
  'use strict'
  const STATUS = ['todo', 'doing', 'waiting', 'done'], SAY = { todo: 'To do', doing: 'Doing', waiting: 'Waiting', done: 'Done' }
  const OWN = /^status:w_[0-9a-z]{1,40}$/ // a status of the team's own, on the plan: [name, kind, place]. A task in it has the kind in `status` and w_... in `word`
  const FIELDS = {
    plan: { name: 's', week: 'week', holidays: 'days', tz: 's' },
    person: { name: 's', email: 's', role: 's', off: 'ranges', gone: 'd' },
    project: { name: 's', goal: 's', due: 'd', owner: 'id', status: ['active', 'paused', 'done'] },
    task: {
      title: 's', project: 'id', section: 's', status: STATUS, owner: 'id', start: 'd', due: 'd', days: 'n', lead: 'n', left: 'n', left_at: 'd', after: 'ids', parent: 'id',
      prio: ['high', 'low'], every: 'every', ends: 'd', done_at: 'd', begun: 'd', until: 'd', waiting_on: 's', notes: 's', word: 'id', with: 'crew'
    },
    note: { on: 'id', text: 's', said_by: 's', said_at: 'd' }
  }
  const NAME = { project: 'name', person: 'name', task: 'title', plan: 'name', note: 'text' }
  const STAMP = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z$/
  const GAP = /^(start)?(?:([+-]\d{1,3})([dc]))?$/ // field gap:<id>, for a link in after: +2d working days, +2c calendar days, -3d an overlap, start+5d from the other's start
  const FAR = 3660
  class Stop extends Error {}

  const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k)
  const len = (s) => { let n = 0; for (const _ of s) n++; return n } // characters as Python counts them
  function num(s) {
    if (typeof s !== 'string' || !/^\d{4}-\d\d-\d\d$/.test(s) || s < '1970' || s >= '2200') return null
    const n = Date.parse(s + 'T00:00:00Z') / 864e5
    return Number.isInteger(n) && iso(n) === s ? n : null
  }
  function iso(n) { return n == null ? null : new Date(n * 864e5).toISOString().slice(0, 10) }
  const text = (v, n) => typeof v === 'string' && v !== '' && len(v) <= n

  function clean(kind, f, v) {
    if (f === 'deleted') return typeof v === 'boolean'
    if (f.startsWith('x:')) return text(v, 5000)
    if (f.startsWith('gap:')) return kind === 'task' && typeof v === 'string' && v !== '' && GAP.test(v)
    if (kind === 'plan' && OWN.test(f)) return Array.isArray(v) && v.length === 3 && text(v[0], 60) && STATUS.includes(v[1]) && typeof v[2] === 'number' && v[2] >= 0 && v[2] <= 1000
    const ty = own(FIELDS[kind], f) ? FIELDS[kind][f] : null
    if (Array.isArray(ty)) return ty.includes(v)
    if (ty === 's' || ty === 'id') return text(v, 20000)
    if (ty === 'd') return num(v) !== null
    if (ty === 'n') return typeof v === 'number' && v >= 0 && v <= 2000
    if (ty === 'every') return typeof v === 'string' && /^[1-9]\d?[dwm]$/.test(v)
    if (!Array.isArray(v) || !v.length) return false
    if (ty === 'ids') return v.every((x) => typeof x === 'string' && x)
    if (ty === 'days') return v.every((x) => num(x) !== null)
    if (ty === 'week') return v.every((x) => Number.isInteger(x) && x >= 0 && x <= 6)
    if (ty === 'crew') return v.every((x) => Array.isArray(x) && x.length === 2 && typeof x[0] === 'string' && x[0] && typeof x[1] === 'number' && x[1] > 0 && x[1] <= 100) // who helps the owner, and how much of each day: [[person, percent]]
    if (ty === 'ranges') return v.every((x) => Array.isArray(x) && x.length === 2 && num(x[0]) !== null && num(x[1]) !== null && x[0] <= x[1])
    return false
  }
  const plain = (o) => o !== null && typeof o === 'object' && !Array.isArray(o)
  const sound = (e) =>
    plain(e) && typeof e.t === 'string' && STAMP.test(e.t) && ['w', 'tx', 'id'].every((k) => text(e[k], 200)) && Number.isInteger(e.n) && e.n >= 0 && typeof e.k === 'string' && own(FIELDS, e.k) && plain(e.f)

  const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0)
  const order = (a, b) => cmp(a.t, b.t) || cmp(a.tx, b.tx) || a.n - b.n

  /* Everything there is, by id. Remembers what was worked out from it until something changes, so that big plans stay quick. */
  class State extends Map {
    constructor(xs) {
      super()
      this.memo = new Map()
      for (const [i, x] of xs || []) super.set(i, x)
    }
    set(i, x) {
      if (this.memo) this.memo.clear()
      return super.set(i, x)
    }
    once(key, make) {
      if (!this.memo.has(key)) this.memo.set(key, make())
      return this.memo.get(key)
    }
  }
  function apply(x, e) {
    if (x.k !== e.k) return
    x.u = e.t
    const had = x.f.after || []
    const s = e.f.status
    if (own(e.f, 'status') && own(x.f, 'word') && !own(e.f, 'word') && (s === null || STATUS.includes(s)) && (s || 'todo') !== st(x)) delete x.f.word // written by an older page or script, which doesn't know the word is there
    for (const f of Object.keys(e.f)) {
      if (e.f[f] === null) delete x.f[f]
      else if (clean(e.k, f, e.f[f])) x.f[f] = e.f[f]
    }
    // a gap lives and dies with its link: taken off by anybody, in any order, it doesn't come back when the link does
    if (e.k === 'task' && Object.keys(e.f).some((f) => f === 'after' || f.startsWith('gap:')))
      for (const f of gapsIn(x.f)) if (!(x.f.after || []).includes(f.slice(4)) || (!had.includes(f.slice(4)) && !own(e.f, f))) delete x.f[f]
  }
  const gapsIn = (f) => Object.keys(f).filter((k) => k.startsWith('gap:'))
  const birth = (e, pos) => ({ id: e.id, k: e.k, f: {}, t: e.t, u: e.t, by: e.w, pos })

  /* events in, {id: thing} out */
  function replay(events) {
    const seen = new Set(), S = new State()
    for (const e of events.filter(sound).sort(order)) {
      const key = e.tx + ' ' + e.n
      if (seen.has(key)) continue
      seen.add(key)
      let x = S.get(e.id)
      if (!x) S.set(e.id, (x = birth(e, S.size)))
      apply(x, e)
    }
    return S
  }
  const live = (S, kind) => S.once(kind, () => [...S.values()].filter((x) => x.k === kind && !x.f.deleted))
  /* What is live of a kind, by one of its fields: the tasks of each project, the notes on each thing. */
  const grouped = (S, kind, field) =>
    S.once(kind + ' ' + field, () => {
      const out = new Map()
      for (const x of live(S, kind)) out.has(x.f[field]) ? out.get(x.f[field]).push(x) : out.set(x.f[field], [x])
      return out
    })
  const tasksOf = (S, pid) => grouped(S, 'task', 'project').get(pid) || []
  const partsOf = (S, tid) => (grouped(S, 'task', 'parent').get(tid) || []).filter((t) => t.id !== tid)
  const label = (x) => x.f[NAME[x.k]] || '(untitled)'
  const st = (t) => t.f.status || 'todo'
  /* Every status in order: the four, and the team's own among them. The four sit at 1 to 4. */
  const stages = (S) => S.once('stages', () => {
    const p = S.get('plan') && S.get('plan').k === 'plan' ? S.get('plan').f : {}
    return [...STATUS.map((s, n) => ({ id: s, name: SAY[s], kind: s, place: n + 1 })), ...Object.keys(p).filter((f) => f.startsWith('status:')).map((f) => ({ id: f.slice(7), name: p[f][0], kind: p[f][1], place: p[f][2] }))]
      .sort((a, b) => a.place - b.place || !STATUS.includes(a.id) - !STATUS.includes(b.id) || cmp(a.id, b.id))
  })
  /* Where a task stands: the team's own status if its word names one of the right kind, else the plain one. So a word can never contradict the kind. */
  const stage = (S, t) => stages(S).find((s) => s.id === t.f.word && s.kind === st(t)) || stages(S).find((s) => s.id === st(t))
  const word = (S, t) => { const s = stage(S, t); return STATUS.includes(s.id) ? null : s.name }

  const person = (S, i) => { const p = S.get(i); return p && p.k === 'person' && !p.f.deleted ? p : null }
  /* Who else is on a task besides its owner, once each: [[person, percent of the day]]. */
  const helpers = (S, t) => (t.f.with || []).filter(([i], n, xs) => i !== t.f.owner && person(S, i) && xs.findIndex((x) => x[0] === i) === n)
  const onIt = (S, t) => [t.f.owner, ...helpers(S, t).map((x) => x[0])]
  const shares = (S, xs) => xs.map(([i, n]) => (S.get(i) ? label(S.get(i)) : i) + (n === 100 ? '' : ' ' + n + '%'))

  function calendar(S) {
    const p = S.get('plan') && S.get('plan').k === 'plan' ? S.get('plan').f : {}
    const week = new Set(p.week || [0, 1, 2, 3, 4]), closed = new Set((p.holidays || []).map(num)), off = new Map(), gone = new Map()
    for (const x of live(S, 'person')) { off.set(x.id, (x.f.off || []).map((r) => r.map(num))); if (x.f.gone) gone.set(x.id, num(x.f.gone)) }
    const free = (d, who) => week.has((d + 3) % 7) && !closed.has(d) && !(off.get(who) || []).some(([a, b]) => a <= d && d <= b)
    const there = (d, who) => free(d, who) && !(gone.has(who) && d > gone.get(who)) // the forecast doesn't ask this: it takes it that somebody takes the work over
    const step = (d, who, way = 1) => {
      for (let i = 0; i < FAR; i++) {
        if (free(d, who)) return d
        d += way
      }
      return d
    }
    const span = (d, n, who, way = 1) => {
      d = step(d, who, way)
      for (let i = 1; i < n; i++) d = step(d + way, who, way)
      return d
    }
    const count = (a, b, who) => {
      let n = 0
      for (let d = a; d <= Math.min(b, a + FAR); d++) n += free(d, who)
      return n
    }
    return { free, there, gone, step, span, count, week: week.size }
  }

  /* A gap as it is stored: [from the start and not the end, days, by the calendar] */
  function gapOf(g) {
    const m = GAP.exec(g)
    return [!!m[1], Number(m[2] || 0), m[3] === 'c']
  }
  /* The first day a link with a gap lets the next task start. size is 0 for a milestone, which falls on the day the wait ends. Working days are the team's: a gap is nobody's work. */
  function opens(cal, r, g, size) {
    const [head, n, byCal] = gapOf(g)
    let d = head ? r.s : r.f
    if (byCal) d += n
    else if (n > 0) d = head ? cal.span(d, n + 1) : cal.span(d + 1, n)
    else if (n < 0) d = cal.span((head ? d : cal.step(d, undefined, -1)) - 1, -n, undefined, -1)
    return head ? d : d + size
  }
  /* As it is written after a name (+2d, +2 calendar days, start +5d), in words (2 calendar days after Plaster ends), and read back. */
  function gapShort(g) {
    const [head, n, byCal] = gapOf(g), s = (n < 0 ? '' : '+') + n
    return [head ? 'start' : '', n ? (byCal ? s + ' calendar day' + (Math.abs(n) === 1 ? '' : 's') : s + 'd') : ''].filter(Boolean).join(' ')
  }
  function gapSays(g, name) {
    const [head, n, byCal] = gapOf(g), k = Math.abs(n)
    return (n ? k + (byCal ? ' calendar day' : ' working day') + (k === 1 ? '' : 's') + (n > 0 ? ' after ' : ' before ') : 'when ') + name + (head ? ' starts' : ' ends')
  }
  function gapRead(s, week) {
    const m = /^(start)?\s*(?:([+-])\s*(\d+)\s*(calendar\s+|working\s+)?(d|days?|w|weeks?))?$/i.exec(s.trim()), cal = m && /^c/i.test(m[4] || '')
    const n = m && m[3] ? Number(m[3]) * (/^w/i.test(m[5]) ? (cal ? 7 : week) : 1) : 0
    if (!m || n > 999) throw new Stop('"' + s + '" isn\'t a gap: write +2d, +2 calendar days, -3d or start +5d')
    return (m[1] ? 'start' : '') + (n ? m[2] + n + (cal ? 'c' : 'd') : '')
  }
  /* What a task waits for, as change() takes it: ids, each with its gap. */
  const linksOf = (t) => (t.f.after || []).map((d) => (own(t.f, 'gap:' + d) ? d + ' ' + gapShort(t.f['gap:' + d]) : d))

  const forecast = (S, today) => S.once('forecast ' + today, () => both(S, today))
  function both(S, today) {
    const F = pass(S, today, false), soon = pass(S, today, true)
    for (const [i, r] of F) {
      r.soon = soon.get(i).f
      for (const k of ['by', 'at', 'gap']) r[k + '_soon'] = soon.get(i)[k]
    }
    return F
  }
  function children(T) {
    const kids = new Map()
    for (const t of T.values()) {
      const p = t.f.parent
      if (T.has(p) && p !== t.id) kids.has(p) ? kids.get(p).push(t.id) : kids.set(p, [t.id])
    }
    return kids
  }
  const waits = (S) => S.once('waits', () => waited(S))
  function waited(S) {
    const T = new Map(live(S, 'task').map((t) => [t.id, t])), after = new Map(), gaps = new Map() // gaps: by task and id, where there are any; a link met twice has both
    for (const i of T.keys()) {
      const xs = [], seen = new Set()
      let any = false
      for (let j = i; T.has(j) && !seen.has(j); j = T.get(j).f.parent) {
        seen.add(j)
        any = any || gapsIn(T.get(j).f).length > 0
        for (const d of new Set(T.get(j).f.after || [])) if (T.has(d) && d !== i && !xs.includes(d)) xs.push(d)
      }
      after.set(i, xs)
      if (any) gaps.set(i, new Map(xs.map((d) => [d, [...seen].map((j) => T.get(j).f).filter((f) => (f.after || []).includes(d)).map((f) => f['gap:' + d] || '')])))
    }
    return { T, after, gaps, kids: children(T) }
  }
  /* What each task may not start before, and until when it is waiting: its own days, or those of what it is part of. */
  const holds = (S) => S.once('holds', () => held(S))
  function held(S) {
    const { T } = waits(S), out = new Map()
    for (const i of T.keys()) {
      let start = null, until = null
      const seen = new Set()
      for (let j = i; T.has(j) && !seen.has(j); j = T.get(j).f.parent) {
        seen.add(j)
        const f = T.get(j).f, state = st(T.get(j))
        if (state !== 'done' && start === null) start = num(f.start)
        if (state === 'waiting' && num(f.until) !== null) until = Math.max(num(f.until), until || 0)
      }
      out.set(i, [start, until])
    }
    return out
  }
  function pass(S, today, asap) {
    const hold = holds(S), cal = calendar(S), { T, after, gaps, kids } = waits(S), out = new Map(), busy = new Set()
    const needs = (i) => [...after.get(i), ...(kids.get(i) || [])]
    const wanted = new Set([...T.values()].flatMap((t) => t.f.after || [])) // something that others wait for has a place in the plan, even with no date of its own
    const size = new Map(), did = new Map() // days of work in each task with its parts, and how many of them are behind us
    const sum = (ks, of) => ks.reduce((a, k) => a + of(k), 0)
    /* The first day each thing it waits for lets it start: [day, task, gap]. Finished work holds nothing up, but paint still has to dry. */
    function links(i, size) {
      const xs = []
      for (const d of after.get(i)) if (out.has(d)) for (const g of gaps.has(i) ? gaps.get(i).get(d) : ['']) if (g || st(T.get(d)) !== 'done') xs.push([g ? opens(cal, out.get(d), g, size) : out.get(d).f + size, d, g])
      return xs
    }
    /* The same for time that passes by the calendar. The day after finished work is known, and it stays that day; what is only expected can't have let it begin before today. */
    function since(i) {
      const xs = []
      for (const d of after.get(i)) if (out.has(d)) for (const g of gaps.has(i) ? gaps.get(i).get(d) : ['']) {
        const x = g ? opens(cal, out.get(d), g, 1) : out.get(d).f + 1, f = T.get(d).f, over = st(T.get(d)) === 'done'
        const known = over ? num(f.done_at) !== null : st(T.get(d)) === 'doing' && g.startsWith('start')
        xs.push([known ? x : over && !g ? today : Math.max(x, today), d, g])
      }
      return xs
    }
    function work(i) {
      const t = T.get(i).f, who = t.owner, state = t.status || 'todo', due = num(t.due), start = num(t.start)
      const mine = (kids.get(i) || []).filter((k) => out.has(k) && out.get(k).dated), opened = mine.filter((k) => st(T.get(k)) !== 'done')
      const last = opened.length ? opened.reduce((a, b) => (out.get(b).f > out.get(a).f ? b : a)) : null
      const inside = sum(mine, (k) => size.get(k)), behind = sum(mine, (k) => did.get(k)), sized = own(t, 'days') || own(t, 'left') || own(t, 'lead')
      const first = opened.length ? opened.reduce((a, b) => (out.get(b).s < out.get(a).s ? b : a)) : null
      // at: the task that set the first day, a part of it or a link; gap: the gap on that link, or "part"
      const r = { s: null, f: null, why: 'today', by: null, at: null, gap: '', est: sized || last !== null, dated: true }
      if (state === 'done') {
        const f = num(t.done_at) === null ? today : num(t.done_at)
        Object.assign(r, { s: Math.min(num(t.begun) === null ? f : num(t.begun), f), f, why: 'done', eff: 0 })
      } else if (last !== null && !sized) { // a heading for its parts
        Object.assign(r, { s: out.get(first).s, f: Math.max(out.get(last).f, today), why: 'dep', by: last, at: first, gap: 'part', eff: 0 })
        for (const [x, d] of links(i, 0)) if (x > r.f) Object.assign(r, { f: x, by: d })
      } else {
        let n = t.days
        if (n === undefined) n = start !== null && due !== null && start <= due ? Math.max(1, cal.count(start, due, who)) : 1
        const lead = t.lead ? Math.max(1, Math.ceil(t.lead)) : 0 // time that passes by the calendar, whoever is there
        if (state !== 'doing' && own(t, 'left')) n = t.left
        else if (state !== 'doing' && n && behind) n = Math.round(Math.max(0, n - behind) * 1e6) / 1e6
        if (state === 'doing') {
          let s = num(t.begun), f
          if (s === null || s > today) s = today
          if (own(t, 'left')) {
            const b = Math.max(num(t.left_at) === null ? today : num(t.left_at), start || 0)
            f = t.left ? cal.span(b, Math.ceil(t.left), who) : b
            r.eff = t.left
          } else if (lead) {
            f = Math.max(s, start || 0) + lead - 1
            r.eff = 0
          } else if (!own(t, 'days') && due !== null) {
            f = Math.max(due, start || 0)
            r.eff = 1
          } else {
            f = n ? cal.span(Math.max(s, start || 0), Math.ceil(n), who) : Math.max(s, start || 0)
            r.eff = own(t, 'days') ? t.days : 1
          }
          Object.assign(r, { s, f: Math.max(f, lead && !own(t, 'left') ? today : cal.step(today, who)), why: 'begun' })
        } else {
          let s = today, f, [begin, until] = hold.get(i), xs = lead ? since(i) : links(i, n ? 1 : 0), told = null
          if (lead) { // a printer needs nobody here to begin: the time counts from when what it waits for let it, and not from today over and over
            const began = state === 'waiting' ? num(t.begun) : null
            told = state === 'waiting' ? num(t.until) : null
            if (told !== null) until = (hold.get(t.parent) || [null, null])[1] // the day they said it would be here, so its end; only what it is part of can still hold its start
            if (until !== null) until = Math.max(until, today)
            if (began !== null && began <= today) { r.why = 'begun'; s = began; begin = until = null; xs = [] } else if (begin !== null || until !== null || xs.length) s = -1
          }
          if (begin !== null && begin > s) { s = begin; r.why = 'start' }
          if (until !== null && until > s) { s = until; r.why = 'until' }
          for (const [x, d, g] of xs) if (x > s) { s = x; r.why = 'dep'; r.by = d; r.gap = g }
          if (told !== null && r.why !== 'today' && told < s) told = null // it can't even begin by then, so what they said no longer holds
          if (told === null && r.why !== 'begun' && due !== null && start === null && !asap) {
            const b = lead ? cal.step(due - lead + 1, null, -1) : n ? cal.span(due, Math.ceil(n), who, -1) : due
            if (b > s) { s = b; r.why = 'due'; r.by = null; r.gap = '' }
          }
          if (told !== null) { f = Math.max(told, today); s = Math.min(cal.step(s), f); r.why = 'until'; r.by = null; r.gap = '' } else if (lead) {
            if (r.why !== 'begun') s = cal.step(s)
            f = Math.max((r.why === 'begun' ? Math.max(s, start || 0) : s) + lead - 1, today)
          } else if (n) { s = cal.step(s, who); f = cal.span(s, Math.ceil(n), who) } else f = s
          Object.assign(r, { s, f, eff: lead ? 0 : own(t, 'left') ? t.left : own(t, 'days') ? t.days : 1, at: r.by })
        }
        if (last !== null) { // its size is for the whole of it, parts and all: it ends when that is up and every part is done
          if (out.get(first).s < r.s) Object.assign(r, { s: out.get(first).s, at: first, gap: 'part' })
          if (out.get(last).f > r.f) Object.assign(r, { f: out.get(last).f, why: 'dep', by: last })
        }
        if (mine.length) r.eff = Math.max(0, r.eff - (own(t, 'left') ? sum(mine, (k) => size.get(k) - did.get(k)) : inside)) // the parts are counted by themselves, for whoever does them
        if (state === 'doing' && !own(t, 'left')) r.eff = Math.min(r.eff, cal.count(Math.max(r.s, today), r.f, who)) // what is behind us is no work any more
      }
      size.set(i, t.lead ? 0 : own(t, 'days') ? Math.max(t.days, inside) : mine.length ? inside : 1)
      did.set(i, state === 'done' ? size.get(i) : mine.length ? Math.min(size.get(i), behind) : state === 'doing' ? Math.max(0, size.get(i) - cal.count(Math.max(r.s, today), r.f, who)) : 0)
      r.dated = state === 'done' || due !== null || hold.get(i)[0] !== null || r.est || r.why !== 'today' || needs(i).length > 0 || wanted.has(i)
      r.late = due !== null && r.f > due
      out.set(i, r)
    }
    for (const i of [...T.keys()].sort(cmp)) {
      const stack = [i], more = new Map()
      while (stack.length) {
        const j = stack[stack.length - 1]
        if (out.has(j)) { stack.pop(); busy.delete(j); continue }
        busy.add(j)
        if (!more.has(j)) more.set(j, needs(j).values())
        let next
        for (let d; (d = more.get(j).next().value) !== undefined;) if (!out.has(d) && !busy.has(d)) { next = d; break }
        if (next === undefined) work(j)
        else stack.push(next)
      }
    }
    return out
  }

  const openIn = (S, F, pid) => tasksOf(S, pid).filter((t) => st(t) !== 'done' && F.get(t.id).dated)
  function projectEnd(S, F, pid) {
    let best = null
    for (const t of openIn(S, F, pid)) if (!best || F.get(t.id).f > F.get(best).f || (F.get(t.id).f === F.get(best).f && (F.get(t.id).late || !F.get(best).late))) best = t.id
    return [best ? F.get(best).f : null, best]
  }
  /* Everything that comes after a task, however far on. A heading waits for what its parts wait for. An overlap may come before it, so that isn't after it. */
  function behind(S, i) {
    const back = S.once('back', () => {
      const { T, after, kids, gaps } = waits(S), out = new Map(), whole = (j, d) => !gaps.has(j) || gaps.get(j).get(d).some((g) => gapOf(g)[1] >= 0)
      for (const [j, all] of after) { const xs = all.filter((d) => whole(j, d)); for (const d of ['days', 'left', 'lead'].some((k) => own(T.get(j).f, k)) ? xs : [...xs, ...(kids.get(j) || [])]) out.has(d) ? out.get(d).push(j) : out.set(d, [j]) }
      return out
    })
    const seen = new Set(), todo = [i]
    while (todo.length) for (const j of back.get(todo.pop()) || []) if (!seen.has(j)) { seen.add(j); todo.push(j) }
    return seen
  }
  /* The milestone that a project's promise is about, if all that runs past the day is work that waits for it: the dinner is on the day, the thank-you notes come after. Else null. */
  function kept(S, F, p) {
    const due = num(p.f.due), over = due === null ? [] : openIn(S, F, p.id).filter((t) => F.get(t.id).f > due)
    return (over.length && tasksOf(S, p.id).find((t) => { if (t.f.days !== 0 || t.f.lead || num(t.f.due) !== due || F.get(t.id).f > due) return false; const b = behind(S, t.id); return over.every((x) => b.has(x.id)) })) || null
  }
  /* What to put at the top of a page for someone outside: the next day promised to them, unless the project as a whole misses its own. */
  function promise(S, F, p) {
    const [end] = projectEnd(S, F, p.id), due = num(p.f.due)
    if (due !== null && end > due && !kept(S, F, p)) return null
    return openIn(S, F, p.id).filter((t) => t.f.days === 0 && num(t.f.due) !== null).sort((a, b) => num(a.f.due) - num(b.f.due) || F.get(a.id).f - F.get(b.id).f || a.pos - b.pos)[0] || null
  }
  function spare(S, F, p) {
    const due = num(p.f.due), all = openIn(S, F, p.id)
    if (due === null || !all.length) return null
    const event = kept(S, F, p), later = event && behind(S, event.id), xs = event ? all.filter((t) => !later.has(t.id)) : all // what comes after it has no part in the promise
    const end = xs.length ? xs.reduce((m, t) => Math.max(m, F.get(t.id).soon), -Infinity) : due
    return end > due ? due - end : S.once('calendar', () => calendar(S)).count(end + 1, due)
  }
  function chain(F, id) {
    const path = [], end = id && F.get(id).why === 'due' ? '_soon' : ''
    let head = false // it is the first day of this one that counts, not the last
    while (id && !path.includes(id)) {
      path.push(id)
      const r = F.get(id), gap = r['gap' + end]
      id = r[(head ? 'at' : 'by') + end]
      head = id === r['at' + end] && (gap.startsWith('start') || (head && gap === 'part'))
    }
    return path.reverse()
  }
  function paused(S, t) {
    const p = S.get(t.f.project)
    return !!p && (p.f.status === 'paused' || p.f.status === 'done' || !!p.f.deleted)
  }
  function ripple(S0, F0, S1, F1) {
    const moved = [], ends = []
    for (const t of live(S1, 'task')) {
      const a = F0.get(t.id), b = F1.get(t.id)
      if (a && st(t) !== 'done' && st(S0.get(t.id)) !== 'done' && b.dated && a.f !== b.f) moved.push({ id: t.id, from: a.f, to: b.f, late: b.late && !a.late })
    }
    for (const p of live(S1, 'project')) {
      const was = S0.get(p.id), a = was ? projectEnd(S0, F0, p.id)[0] : null, b = projectEnd(S1, F1, p.id)[0], x = was ? spare(S0, F0, was) : null, y = spare(S1, F1, p)
      if (a !== null && b !== null && (a !== b || (y !== null && x !== y))) ends.push({ id: p.id, from: a, to: b, due: num(p.f.due), was: x, spare: y, kept: !!kept(S1, F1, p) })
    }
    return { moved, ends }
  }
  /* Open work that could be done at any time: no date on it, on what it is part of or on its project, no link either way, and not under way.
     The forecast puts it down for today, which says nothing about when it will be done. */
  const undated = (S) => S.once('undated', () => {
    const { T, after } = waits(S), hold = holds(S), wanted = new Set([...after.values()].flat()), out = new Set()
    for (const [i, t] of T) {
      const [begin, until] = hold.get(i), seen = new Set()
      let fixed = after.get(i).length > 0 || begin !== null || until !== null
      for (let j = i; T.has(j) && !seen.has(j) && !fixed; j = T.get(j).f.parent) {
        seen.add(j)
        const p = S.get(T.get(j).f.project)
        fixed = own(T.get(j).f, 'due') || wanted.has(j) || st(T.get(j)) === 'doing' || (!!p && p.k === 'project' && !p.f.deleted && own(p.f, 'due'))
      }
      if (!fixed && st(t) !== 'done') out.add(i)
    }
    return out
  })
  /* The days from today on that a task is worked: its owner's. */
  function worked(cal, r, t, today) {
    const ds = []
    for (let d = Math.max(r.s, today); d <= Math.min(r.f, today + FAR); d++) if (cal.free(d, t.f.owner)) ds.push(d)
    return ds
  }
  /* Per person, the work in undated, which belongs to no week. */
  function anytime(S, F) {
    const out = new Map()
    for (const t of live(S, 'task')) {
      const r = F.get(t.id)
      if (undated(S).has(t.id) && r.dated && r.eff && !paused(S, t))
        for (const [i, n] of [[t.f.owner, 100], ...helpers(S, t)]) {
          if (!person(S, i)) continue
          if (!out.has(i)) out.set(i, { work: 0, tasks: [] })
          out.get(i).work += r.eff * n / 100
          out.get(i).tasks.push(t.id)
        }
    }
    return out
  }
  /* Helpers who are away, or have left, on days this task is worked: [[person, days there, days it is worked]]. The date doesn't move for them, so it has to be said. */
  function absent(S, F, t, today) {
    const r = F.get(t.id), cal = S.once('calendar', () => calendar(S))
    if (st(t) === 'done' || !r.dated || !r.eff || !t.f.with || paused(S, t)) return []
    const ds = worked(cal, r, t, today)
    return helpers(S, t).map(([i]) => [i, ds.filter((d) => cal.there(d, i)).length, ds.length]).filter((x) => x[1] < x[2])
  }
  /* Days of work against days there. A helper has their share of each day the owner works on it and they are there: help that is away is less help, not later help. Work that has no date is in anytime(). */
  function loads(S, F, today, weeks = 6) {
    const cal = calendar(S), mon = today - ((today + 3) % 7), out = new Map()
    for (const p of live(S, 'person'))
      out.set(p.id, Array.from({ length: weeks }, (_, w) => ({ week: mon + 7 * w, work: 0, room: [0, 1, 2, 3, 4, 5, 6].filter((d) => mon + 7 * w + d >= today && cal.there(mon + 7 * w + d, p.id)).length, tasks: [], guessed: 0 })))
    for (const t of live(S, 'task')) {
      const r = F.get(t.id)
      if (st(t) === 'done' || !r.dated || !r.eff || paused(S, t) || undated(S).has(t.id)) continue
      let ds = worked(cal, r, t, today)
      if (!ds.length) ds = [r.f]
      for (const d of ds) {
        const w = Math.floor((d - mon) / 7)
        if (w < 0 || w >= weeks) continue
        for (const [i, n] of [...(out.has(t.f.owner) ? [[t.f.owner, 100]] : []), ...helpers(S, t).filter((x) => cal.there(d, x[0]))]) {
          const x = out.get(i)[w]
          x.work += r.eff / ds.length * n / 100
          if (!x.tasks.includes(t.id)) { x.tasks.push(t.id); x.guessed += !r.est }
        }
      }
    }
    const later = anytime(S, F)
    for (const [i, ws] of out) if (cal.gone.has(i) && cal.gone.get(i) < today && !later.has(i) && !ws.some((w) => w.tasks.length)) out.delete(i) // whoever has left, and left nothing behind, isn't there to be asked
    return out
  }
  function downstream(S, ids) {
    const { after } = waits(S), T = new Map(live(S, 'task').filter((t) => st(t) !== 'done').map((t) => [t.id, t])), back = new Map(), out = new Map()
    const add = (a, b) => (back.has(a) ? back.get(a).push(b) : back.set(a, [b]))
    for (const [i, t] of T) {
      for (const d of after.get(i)) add(d, i)
      if (T.has(t.f.parent)) add(i, t.f.parent)
    }
    for (const i of ids) {
      const seen = new Set(), todo = [i]
      while (todo.length) for (const d of back.get(todo.pop()) || []) if (!seen.has(d) && d !== i) { seen.add(d); todo.push(d) }
      out.set(i, seen.size)
    }
    return out
  }
  function brief(S, F, today, me) {
    const { after, gaps } = waits(S), cal = S.once('calendar', () => calendar(S)), T = live(S, 'task').filter((t) => st(t) !== 'done' && !paused(S, t)), mine = T.filter((t) => !me || onIt(S, t).includes(me))
    const heads = new Set(T.map((t) => t.f.parent))
    // whether a link lets it start today; one counted from a start needs that start to have happened
    const clear = (t, d, g) => { const s = st(S.get(d)); return g ? opens(cal, F.get(d), g, t.f.days === 0 && !t.f.lead ? 0 : 1) <= today && (!gapOf(g)[0] || s === 'doing' || s === 'done') : s === 'done' }
    const ready = (t) => (st(t) === 'todo' || st(t) === 'doing') && !heads.has(t.id) && after.get(t.id).every((d) => (gaps.has(t.id) ? gaps.get(t.id).get(d) : ['']).every((g) => clear(t, d, g)))
    const f = (t) => F.get(t.id), key = (t) => [f(t).late ? 0 : 1, t.f.prio === 'high' ? 0 : 1, undated(S).has(t.id) ? 1 : 0, f(t).f - 2 * down.get(t.id), t.pos]
    const by = (k) => (a, b) => { const x = k(a), y = k(b); for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] - y[i]; return 0 }
    const now = mine.filter((t) => ready(t) && f(t).dated && (f(t).s <= today || st(t) === 'doing')), waiting = mine.filter((t) => st(t) === 'waiting')
    const down = downstream(S, [...now, ...waiting].map((t) => t.id))
    now.sort(by(key))
    const ids = new Set(now.map((t) => t.id)), owned = new Set(live(S, 'project').filter((p) => me && p.f.owner === me).map((p) => p.id))
    const event = (t) => t.f.days === 0 && f(t).dated && f(t).f <= today + 7
    const rest = mine.filter((t) => !ids.has(t.id) && st(t) !== 'waiting')
    return {
      // what whoever runs a project should know, though it isn't theirs to do
      yours: T.filter((t) => owned.has(t.f.project) && t.f.owner !== me && (f(t).late || event(t) || (!person(S, t.f.owner) && t.f.days !== 0))).sort(by((t) => [f(t).late ? 0 : 1, event(t) ? 0 : 1, f(t).s, t.pos])),
      now, down, waiting, late: rest.filter((t) => f(t).late),
      soon: rest.filter((t) => !f(t).late && f(t).dated && f(t).s <= today + 7).sort(by((t) => [f(t).s, t.pos])),
      quiet: mine.filter((t) => st(t) === 'doing' && num(t.u.slice(0, 10)) <= today - 7), loose: mine.filter((t) => !f(t).dated), nobody: me ? [] : T.filter((t) => !person(S, t.f.owner) && t.f.days !== 0)
    }
  }

  /* Tasks that wait for each other. One person can't make a circle, but two at the same moment can. */
  function circle(S) {
    const { T, after, kids } = waits(S), need = new Map(), back = new Map()
    for (const i of T.keys()) {
      const xs = new Set([...after.get(i), ...(kids.get(i) || [])])
      need.set(i, xs.size)
      for (const d of xs) back.has(d) ? back.get(d).push(i) : back.set(d, [i])
    }
    const free = [...need.keys()].filter((i) => !need.get(i))
    for (const d of free) for (const i of back.get(d) || []) { need.set(i, need.get(i) - 1); if (!need.get(i)) free.push(i) }
    return free.length === need.size ? [] : [...need.keys()].filter((i) => need.get(i)).slice(0, 200).filter((i) => loop(S, i))
  }
  function loop(S, start) {
    const at = (i) => { const x = S.get(i); return x && x.k === 'task' && !x.f.deleted ? x : null }, seen = new Set(), todo = [start]
    if (!at(start)) return false
    if ((at(start).f.after || []).includes(start) || at(start).f.parent === start) return true
    while (todo.length) {
      const i = todo.pop()
      const need = partsOf(S, i).map((k) => k.id), up = new Set()
      for (let j = i; at(j) && !up.has(j); j = at(j).f.parent) { // its own links, and those of anything it is part of
        up.add(j)
        for (const d of at(j).f.after || []) if (d !== i && at(d)) need.push(d)
      }
      for (const d of need) {
        if (d === start) return true
        if (!seen.has(d)) { seen.add(d); todo.push(d) }
      }
    }
    return false
  }
  /* The same for a task and everything that is part of it: what a heading waits for, its parts wait for. */
  function knot(S, i) {
    const seen = new Set(), todo = [i]
    while (todo.length) {
      const j = todo.pop()
      if (loop(S, j)) return true
      seen.add(j)
      for (const k of partsOf(S, j)) if (!seen.has(k.id)) todo.push(k.id)
    }
    return false
  }
  /* A repeating task's first id, and which time round this one is. */
  function turn(i) {
    const m = /^([^]+)~(\d{1,9})$/.exec(i)
    return m ? [m[1], parseInt(m[2], 10)] : [i, 1]
  }
  /* The day of the month a repeating task is meant for: one for the 31st goes back to the 31st after a short month. */
  function monthDay(S, t) {
    const date = (d) => new Date(d * 864e5).getUTCDate()
    let [base, n] = turn(t.id), d = num(t.f.due), day = d === null ? null : date(d)
    while (d !== null && n > 1 && date(d + 1) === 1) {
      n--
      const old = S.get(n > 1 ? base + '~' + n : base)
      d = old ? num(old.f.due) : null
      if (d !== null) day = Math.max(day, date(d))
    }
    return day
  }
  /* The latest time round after this one, if there is one. */
  function later(S, i) {
    const [base, n] = turn(i)
    return live(S, 'task').reduce((best, y) => { const [b, m] = turn(y.id); return b === base && m > n && (!best || m > turn(best.id)[1]) ? y : best }, null)
  }
  /* How many more times something that repeats comes back after this one, if it is done today, and the day of the last. */
  function rounds(S, t, today) {
    const day = monthDay(S, t), end = num(t.f.ends)
    let n = 0, last = num(t.f.due), d = last
    for (; n < 5000; n++, last = d) if ((d = nextDate(t.f.every, d, n ? d : today, day)) > end) break
    return [n, last]
  }
  const pace = (v) => { const n = parseInt(v, 10), u = { d: 'day', w: 'week', m: 'month' }[v.slice(-1)]; return 'every ' + (n === 1 ? u : n + ' ' + u + 's') }
  function nextDate(every, due, today, on) {
    const n = parseInt(every, 10), u = every.slice(-1), first = due === null ? today : due
    const a = new Date(first * 864e5), y = a.getUTCFullYear(), m0 = a.getUTCMonth(), day = on || a.getUTCDate()
    for (let k = 1; ; k++) {
      let d
      if (u === 'm') {
        const m = m0 + n * k, last = new Date(Date.UTC(y, m + 1, 0)).getUTCDate()
        d = Date.UTC(y, m, Math.min(day, last)) / 864e5
      } else d = first + n * k * (u === 'w' ? 7 : 1)
      if (d > today) return d
    }
  }

  /* Changes. Each step: {do: task|project|person|set|done|note|delete, ref, on, as, set}. Refs are ids or $names given earlier in the list. */
  const ABC = '23456789abcdefghjkmnpqrstvwxyz'
  function newId(p) {
    const a = new Uint8Array(9)
    root.crypto.getRandomValues(a)
    return p + '_' + [...a].map((x) => ABC[x % 30]).join('')
  }
  /* The time for a change: after all we have seen, unless a clock was far ahead; and always after what was last said about the same things. */
  function stamp(events, made = []) {
    const now = new Date().toISOString().slice(0, 23) + '000Z', soon = new Date(Date.now() + 864e5).toISOString(), ids = new Set(made.map((e) => e.id))
    const last = events.reduce((m, e) => (sound(e) && e.t > m && (e.t <= soon || ids.has(e.id)) ? e.t : m), '')
    if (now > last) return now
    if (Number.isNaN(Date.parse(last.slice(0, 19) + 'Z')) || last > '9999-12-31T23:59:59') { // not a real time, so a damaged line: the next in order will do
      const n = String(BigInt(last.replace(/\D/g, '')) + 1n).padStart(20, '0')
      return n.length > 20 ? last : n.replace(/^(....)(..)(..)(..)(..)(..)(.{6})$/, '$1-$2-$3T$4:$5:$6.$7Z')
    }
    const us = parseInt(last.slice(20, 26), 10) + 1
    return us < 1e6 ? last.slice(0, 20) + String(us).padStart(6, '0') + 'Z' : new Date(Date.parse(last.slice(0, 19) + 'Z') + 1000).toISOString().slice(0, 19) + '.000000Z'
  }
  function change(events, steps, who, today, src) {
    const S0 = replay(events), tx = newId('tx'), made = [], alias = {}, t = stamp(events)
    let S = S0
    const put = (k, id, f) => {
      const e = { t, w: who, tx, n: made.length, k, id, f }
      if (src) e.src = src
      made.push(e)
      if (S === S0) S = new State(S0)
      const old = S.get(id), x = old ? { ...old, f: { ...old.f } } : birth(e, S.size)
      apply(x, e)
      S.set(id, x)
    }
    const at = (r) => {
      const x = S.get(own(alias, r) ? alias[r] : r)
      if (!x || x.f.deleted) throw new Stop('That item is gone: ' + r)
      return x
    }
    /* Helpers as they are written: "Lena, Sam 50%", or a list of the same or of ids. Python's Plan.people */
    function crew(v) {
      const out = new Map(), low = (s) => s.trim().toLowerCase(), ps = live(S, 'person')
      const all = (s) => ps.some((p) => low(label(p)) === low(s.replace(/\s+[\d.]+ ?%\s*$/, ''))) ? [s] : s.split(',') // a comma can be part of a name
      for (const x of Array.isArray(v) ? v : v.split(';').flatMap(all)) {
        if (!x.trim()) continue
        const m = /^(.*\S)\s+(\d+(?:\.\d+)?) ?%$/.exec(x.trim()), r = m ? m[1] : x.trim(), n = m ? Number(m[2]) : 100, i = own(alias, r) ? alias[r] : r
        const hit = person(S, i) ? [person(S, i)] : [(p) => low(label(p)) === low(r), (p) => low(label(p)).split(/\s+/)[0] === low(r)].map((f) => ps.filter(f)).find((xs) => xs.length) || []
        if (hit.length !== 1) throw new Stop(hit.length ? 'Which ' + r + '? ' + hit.map(label).join(' or ') : 'Nobody is called ' + r + ' here')
        if (!(n > 0 && n <= 100)) throw new Stop('A share is from 1% to 100% of the day')
        out.set(hit[0].id, n)
      }
      return [...out]
    }
    function fields(k, given, old, id) {
      const f = {}
      let both = null
      for (const n of Object.keys(given || {})) {
        let v = given[n]
        if (v === '' || v === undefined || (Array.isArray(v) && !v.length)) v = null
        const ty = FIELDS[k][n]
        if (k === 'task' && n === 'word') throw new Stop('Set status to the name of your own status')
        if (k === 'task' && n === 'status' && typeof v === 'string') {
          const low = (x) => x.trim().toLowerCase(), s = stages(S).find((s) => s.id === v) || stages(S).find((s) => low(s.name) === low(v))
          if (!s) throw new Stop('There is no status called ' + v)
          v = s.kind
          f.word = STATUS.includes(s.id) ? null : s.id
        }
        if (v !== null && ty === 'id') v = at(v).id
        if (v !== null && ty === 'crew') v = crew(v)
        if (v !== null && ty === 'ids') { // "id" or "id +2d"; the list says all of it, so a link without a gap has none
          const xs = v.map((x) => { const m = S.has(x) || own(alias, x) ? null : /^(\S+)\s+(.+)$/.exec(x); return m ? [at(m[1]).id, gapRead(m[2], calendar(S).week)] : [at(x).id, ''] })
          v = [...new Set(xs.map((x) => x[0]))]
          for (const [d, g] of xs) f['gap:' + d] = g || f['gap:' + d] || null
        }
        if (v !== null && !clean(k, n, v)) throw new Stop('"' + n + '" can\'t be ' + JSON.stringify(v))
        f[n] = v
      }
      if (k === 'task' && (own(f, 'with') || (own(f, 'owner') && old.with))) { // whoever owns it isn't also helping
        const who = own(f, 'owner') ? f.owner : old.owner, xs = ((own(f, 'with') ? f.with : old.with) || []).filter((x) => x[0] !== who)
        f.with = xs.length ? xs : null
      }
      if (k === 'task') {
        if (f.every && f.until && !own(f, 'status') && !own(f, 'waiting_on')) throw new Stop('until is how long it waits. The last day it can come back is ends')
        if (f.ends && !(own(f, 'every') ? f.every : old.every)) throw new Stop('ends goes with something that repeats')
        if (own(f, 'every') && old.ends && !own(f, 'ends') && !(f.every && old.every)) f.ends = null
        if ((f.waiting_on || f.until) && !own(f, 'status')) f.status = 'waiting'
        if (f.begun && num(f.begun) > today) throw new Stop(f.begun + ' hasn\'t come yet, so it can\'t have begun then')
        if (f.begun && !own(f, 'status') && (old.status || 'todo') === 'todo') f.status = 'doing'
        if (f.left && !own(f, 'status') && (old.status || 'todo') !== 'doing') f.status = 'doing'
        if (own(f, 'left')) f.left_at = f.left === null ? null : iso(today)
        if (f.left === 0) throw new Stop('No work left means it is done')
        if (own(f, 'status') && f.status !== (old.status || 'todo')) {
          if (f.status === 'done') { if (!own(f, 'done_at')) f.done_at = iso(today) } else if (old.done_at) f.done_at = null
          if (f.status === 'doing') {
            if (id && old.lead && old.status !== 'done' && !own(f, 'begun')) { // the time was already being counted, and saying so doesn't start it again
              const r = forecast(S, today).get(id)
              if (r.why !== 'due' && r.s < today && today <= r.s + Math.max(1, Math.ceil(old.lead)) - 1) f.begun = iso(r.s)
            }
            if (!own(f, 'begun') && (!old.begun || (old.status !== 'done' && !own(old, 'left') && !own(f, 'left')))) f.begun = iso(today) // taken up again: the days in between were no work
            if (own(old, 'left') && !own(f, 'left_at')) f.left_at = iso(today)
            if (old.start > iso(today) && !own(f, 'start')) f.start = null // it has started, whatever was planned
          }
          if (old.status === 'waiting') for (const n of ['waiting_on', 'until']) if (!own(f, n)) f[n] = null
        }
        else if (f.done_at && old.status !== 'done') throw new Stop('done_at goes with status done')
        if (f.done_at && num(f.done_at) > today) throw new Stop(f.done_at + ' hasn\'t happened yet, so it can\'t have been finished then')
        if (f.start && f.due && f.start > f.due) throw new Stop('That starts after it is due')
      }
      if (k === 'task' && own(f, 'status')) { // kind and word are always written together, so of two changes at once the later one stands whole
        if (!own(f, 'word')) f.word = (f.status || 'todo') === (old.status || 'todo') && own(old, 'word') ? old.word : null
        if ((stages(S).length > 4 || own(old, 'word')) && (f.status !== (own(old, 'status') ? old.status : null) || f.word !== (own(old, 'word') ? old.word : null))) both = { status: f.status, word: f.word }
      }
      for (const n of Object.keys(f)) if (JSON.stringify(f[n]) === JSON.stringify(own(old, n) ? old[n] : null)) delete f[n]
      return Object.assign(f, both)
    }
    for (const op of steps) {
      let id
      if (op.do === 'task' || op.do === 'project' || op.do === 'person') {
        const f = fields(op.do, op.set, {})
        if (!f[NAME[op.do]]) throw new Stop('A new ' + op.do + ' needs a name')
        id = newId({ task: 't', project: 'pr', person: 'p' }[op.do])
        for (const n of Object.keys(f)) if (f[n] === null) delete f[n]
        put(op.do, id, f)
        if (op.as) alias['$' + String(op.as).replace(/^\$/, '')] = id
      } else if (op.do === 'note') {
        const on = at(op.on)
        if (!text(op.text, 20000)) throw new Stop('A note needs text')
        put('note', newId('n'), { on: on.id, text: op.text })
      } else if (op.do === 'delete') {
        const x = at(op.ref)
        put(x.k, x.id, { deleted: true })
        if (x.k === 'project') for (const y of tasksOf(S, x.id)) put('task', y.id, { deleted: true })
      } else if (op.do === 'set' || op.do === 'done') {
        const x = at(op.ref), was = st(x), f = fields(x.k, op.do === 'done' ? { ...op.set, status: x.k === 'task' && was === 'done' ? stage(S, x).id : 'done' } : op.set, x.f, x.id)
        id = x.id
        if (own(f, NAME[x.k]) && f[NAME[x.k]] === null) throw new Stop('It needs a name')
        if (Object.keys(f).length) put(x.k, id, f)
        const y = S.get(id)
        if (x.k === 'task' && y.f.every && st(y) === 'done' && (was !== 'done' || (op.do === 'set' && op.set && (op.set.ends || op.set.every) && !later(S, id)))) { // done, or it was over and now goes on
          const [base, n] = turn(id), i = base + '~' + (n + 1)
          const old = S.get(i), due = nextDate(y.f.every, num(y.f.due), today - (was === 'done' ? 1 : 0), monthDay(S, y))
          if (y.f.ends && due > num(y.f.ends)) { /* that was the last one */ } else if (!old || old.f.deleted) { // deleted: this one was finished before and that was undone
            const g = {}
            if (old) for (const n of Object.keys(old.f)) g[n] = null
            for (const n of Object.keys(y.f)) if (n.startsWith('x:') || ['title', 'project', 'section', 'owner', 'with', 'days', 'lead', 'every', 'ends', 'notes', 'prio', 'parent'].includes(n)) g[n] = y.f[n]
            const links = new Map()
            for (const d of y.f.after || []) {
              const x = S.get(d), [root, m] = turn(d)
              if (!x || x.k !== 'task' || x.f.deleted) continue
              if (x.f.every === y.f.every) links.set(root + '~' + (m + 1), y.f['gap:' + d]) // the next one of that, there already or not
              else if (st(x) !== 'done') links.set(d, y.f['gap:' + d])
            }
            for (const [d, v] of links) if (v) g['gap:' + d] = v
            if (links.size) g.after = [...links.keys()]
            put('task', i, { ...g, due: iso(due) })
            if (loop(S, i)) put('task', i, { after: null })
          }
        }
      } else throw new Stop('Unknown step: ' + op.do)
      if (id && S.get(id).k === 'task' && knot(S, id) && !knot(S0, id)) throw new Stop('Those would wait for each other forever')
    }
    const now = stamp(events, made)
    for (const e of made) e.t = now
    return { tx, events: made, S }
  }
  /* The log as if tx were undone: without what has been undone, or the undoing. Undoing an undo brings the first change back. */
  function undone(events, tx) {
    const aim = new Map(), gone = new Set(), born = new Map(), log = events.filter(sound).sort(order)
    const off = (y) => { for (let out = true; y; out = !out, y = aim.get(y)) out ? gone.add(y) : gone.delete(y) }
    for (const e of log) {
      if (!born.has(e.id)) born.set(e.id, e.tx)
      if (aim.has(e.tx)) continue
      const y = typeof e.src === 'string' && e.src.startsWith('undo ') && aim.has(e.src.slice(5)) ? e.src.slice(5) : null
      off(y)
      aim.set(e.tx, y)
    }
    off(tx)
    // what a change made keeps its first fields and goes to the bin instead, in case it is restored by hand
    return { born, rest: log.filter((e) => (aim.get(e.tx) ? born.get(e.id) === aim.get(e.tx) && !gone.has(e.tx) : !gone.has(e.tx) || born.get(e.id) === e.tx)) }
  }
  function undo(events, tx, who) {
    const { born, rest } = undone(events, tx)
    const S = replay(events), es = events.filter((e) => e.tx === tx), before = replay(rest), made = [], touched = new Map(), nx = newId('tx'), edge = [...es].sort(order).pop()
    for (const e of es) touched.has(e.id) ? Object.assign(touched.get(e.id), e.f) : touched.set(e.id, { ...e.f })
    for (const [id, fs] of touched) {
      const x = S.get(id), b = before.get(id), f = {}
      if (!x) continue
      if (b && own(fs, 'after') && rest.some((e) => e.id === id && own(e.f, 'after') && order(e, edge) > 0)) { // the list was written again since and stands, so its gaps do too
        for (const n of gapsIn(fs)) if ((x.f.after || []).includes(n.slice(4))) delete fs[n]
      } else if (b && own(fs, 'after')) for (const n of [...gapsIn(b.f), ...gapsIn(x.f)]) fs[n] = null // gaps go and come back with their links
      if (born.get(id) === tx) { if (!x.f.deleted) f.deleted = true } else
        for (const n of Object.keys(fs)) if (JSON.stringify(b.f[n]) !== JSON.stringify(x.f[n])) f[n] = own(b.f, n) ? b.f[n] : null
      if (own(f, 'status') && own(fs, 'word')) f.word = own(b.f, 'word') ? b.f.word : null
      if (Object.keys(f).length) made.push({ t: '', w: who, tx: nx, n: made.length, k: x.k, id, f, src: 'undo ' + tx })
    }
    const t = stamp(events, made), now = made.length ? replay([...events, ...made.map((e) => Object.assign(e, { t }))]) : S
    for (const e of made) if (e.k === 'task' && knot(now, e.id) && !knot(S, e.id)) throw new Stop('Undoing that would make two tasks wait for each other forever. Take one of the links off first')
    return { tx: nx, events: made }
  }

  const api = { gapShort, gapSays, gapRead, linksOf, stamp, STATUS, FIELDS, Stop, State, tasksOf, partsOf, num, iso, sound, replay, live, label, st, stages, stage, word, person, calendar, forecast, projectEnd, kept, promise, spare, chain, paused, ripple, helpers, onIt, shares, undated, anytime, absent, loads, downstream, brief, loop, knot, circle, pace, later, rounds, nextDate, change, undo }
  if (typeof module !== 'undefined' && module.exports) module.exports = api
  else root.Tarry = api
})(typeof globalThis !== 'undefined' ? globalThis : this)
