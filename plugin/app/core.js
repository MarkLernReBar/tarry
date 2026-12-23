/* The plan's arithmetic for the live page: the same log, the same forecast as scripts/tarry.py. tests/test_core.py keeps them equal.
   No page code here, so it also runs under Node. */
;(function (root) {
  'use strict'
  const STATUS = ['todo', 'doing', 'waiting', 'done']
  const FIELDS = {
    plan: { name: 's', week: 'week', holidays: 'days', tz: 's' },
    person: { name: 's', email: 's', role: 's', off: 'ranges', gone: 'd' },
    project: { name: 's', goal: 's', due: 'd', owner: 'id', status: ['active', 'paused', 'done'] },
    task: {
      title: 's', project: 'id', section: 's', status: STATUS, owner: 'id', start: 'd', due: 'd', days: 'n', lead: 'n', left: 'n', left_at: 'd', after: 'ids', parent: 'id',
      prio: ['high', 'low'], every: 'every', done_at: 'd', begun: 'd', until: 'd', waiting_on: 's', notes: 's'
    },
    note: { on: 'id', text: 's', said_by: 's', said_at: 'd' }
  }
  const NAME = { project: 'name', person: 'name', task: 'title', plan: 'name', note: 'text' }
  const STAMP = /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{6}Z$/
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
    if (ty === 'ranges') return v.every((x) => Array.isArray(x) && x.length === 2 && num(x[0]) !== null && num(x[1]) !== null && x[0] <= x[1])
    return false
  }
  const plain = (o) => o !== null && typeof o === 'object' && !Array.isArray(o)
  const sound = (e) =>
    plain(e) && typeof e.t === 'string' && STAMP.test(e.t) && ['w', 'tx', 'id'].every((k) => text(e[k], 200)) && Number.isInteger(e.n) && e.n >= 0 && typeof e.k === 'string' && own(FIELDS, e.k) && plain(e.f)

  const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0)
  const order = (a, b) => cmp(a.t, b.t) || cmp(a.tx, b.tx) || a.n - b.n

  /* events in, {id: thing} out */
  function replay(events) {
    const seen = new Set(), S = new Map()
    for (const e of events.filter(sound).sort(order)) {
      const key = e.tx + ' ' + e.n
      if (seen.has(key)) continue
      seen.add(key)
      let x = S.get(e.id)
      if (!x) S.set(e.id, (x = { id: e.id, k: e.k, f: {}, t: e.t, u: e.t, by: e.w, pos: S.size }))
      if (x.k !== e.k) continue
      x.u = e.t
      for (const f of Object.keys(e.f)) {
        if (e.f[f] === null) delete x.f[f]
        else if (clean(e.k, f, e.f[f])) x.f[f] = e.f[f]
      }
    }
    return S
  }
  const live = (S, kind) => [...S.values()].filter((x) => x.k === kind && !x.f.deleted)
  const label = (x) => x.f[NAME[x.k]] || '(untitled)'
  const st = (t) => t.f.status || 'todo'

  function calendar(S) {
    const p = S.get('plan') && S.get('plan').k === 'plan' ? S.get('plan').f : {}
    const week = new Set(p.week || [0, 1, 2, 3, 4]), closed = new Set((p.holidays || []).map(num)), off = new Map()
    for (const x of live(S, 'person')) off.set(x.id, (x.f.off || []).map((r) => r.map(num)))
    const free = (d, who) => week.has((d + 3) % 7) && !closed.has(d) && !(off.get(who) || []).some(([a, b]) => a <= d && d <= b)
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
    return { free, step, span, count }
  }

  function forecast(S, today) {
    const F = pass(S, today, false), soon = pass(S, today, true)
    for (const [i, r] of F) {
      r.soon = soon.get(i).f
      r.by_soon = soon.get(i).by
    }
    return F
  }
  function children(T) {
    const kids = new Map()
    for (const t of T.values()) {
      const p = t.f.parent
      if (T.has(p) && p !== t.id) kids.set(p, [...(kids.get(p) || []), t.id])
    }
    return kids
  }
  function waits(S) {
    const T = new Map(live(S, 'task').map((t) => [t.id, t])), after = new Map()
    for (const i of T.keys()) {
      const xs = [], seen = new Set()
      for (let j = i; T.has(j) && !seen.has(j); j = T.get(j).f.parent) {
        seen.add(j)
        for (const d of new Set(T.get(j).f.after || [])) if (T.has(d) && d !== i && !xs.includes(d)) xs.push(d)
      }
      after.set(i, xs)
    }
    return { T, after, kids: children(T) }
  }
  function pass(S, today, asap) {
    const cal = calendar(S), { T, after, kids } = waits(S), out = new Map(), busy = new Set()
    const needs = (i) => [...after.get(i), ...(kids.get(i) || [])]
    const max = (xs) => xs.reduce((a, b) => (b > a ? b : a))
    function work(i) {
      const t = T.get(i).f, who = t.owner, state = t.status || 'todo', due = num(t.due), start = num(t.start)
      const mine = (kids.get(i) || []).filter((k) => out.has(k) && out.get(k).dated), ks = mine.some((k) => st(T.get(k)) !== 'done') ? mine.map((k) => out.get(k)) : []
      const r = { s: null, f: null, why: 'today', by: null, est: own(t, 'days') || own(t, 'left') || own(t, 'lead'), dated: true }
      if (state === 'done') {
        const f = num(t.done_at) === null ? today : num(t.done_at)
        Object.assign(r, { s: Math.min(num(t.begun) === null ? f : num(t.begun), f), f, why: 'done', eff: 0 })
      } else if (ks.length && !own(t, 'days') && !own(t, 'lead')) {
        const last = mine.reduce((a, b) => (out.get(b).f > out.get(a).f ? b : a))
        Object.assign(r, { s: ks.map((k) => k.s).reduce((a, b) => Math.min(a, b)), f: Math.max(max(ks.map((k) => k.f)), today, ...after.get(i).filter((d) => out.has(d) && st(T.get(d)) !== 'done').map((d) => out.get(d).f)), why: 'dep', by: last, eff: 0 })
      } else {
        let n = t.days
        if (n === undefined) n = start !== null && due !== null && start <= due ? Math.max(1, cal.count(start, due, who)) : 1
        const lead = t.lead ? Math.max(1, Math.ceil(t.lead)) : 0 // time that passes by the calendar, whoever is there
        if (state !== 'doing' && own(t, 'left')) n = t.left
        if (state === 'doing') {
          let s = num(t.begun), f
          if (s === null || s > today) s = today
          if (own(t, 'left')) {
            const b = Math.max(num(t.left_at) === null ? today : num(t.left_at), start || 0)
            f = t.left ? cal.span(b, Math.ceil(t.left), who) : b
            r.eff = t.left
          } else if (lead) {
            f = s + lead - 1
            r.eff = 0
          } else if (!own(t, 'days') && due !== null) {
            f = due
            r.eff = 1
          } else {
            f = n ? cal.span(s, Math.ceil(n), who) : s
            r.eff = own(t, 'days') ? t.days : 1
          }
          Object.assign(r, { s, f: Math.max(f, cal.step(today, who)), why: 'begun' })
        } else {
          const gap = n || lead ? 1 : 0
          let s = today, f
          if (start !== null && start > s) { s = start; r.why = 'start' }
          const until = state === 'waiting' ? num(t.until) : null
          if (until !== null && until > s) { s = until; r.why = 'until' }
          for (const d of [...after.get(i), ...mine])
            if (out.has(d) && st(T.get(d)) !== 'done' && out.get(d).f + gap > s) { s = out.get(d).f + gap; r.why = 'dep'; r.by = d }
          if (due !== null && start === null && !asap) {
            const b = lead ? due - lead + 1 : n ? cal.span(due, Math.ceil(n), who, -1) : due
            if (b > s) { s = b; r.why = 'due'; r.by = null }
          }
          if (lead) { s = cal.step(s); f = s + lead - 1 } else if (n) { s = cal.step(s, who); f = cal.span(s, Math.ceil(n), who) } else f = s
          Object.assign(r, { s, f, eff: lead ? 0 : own(t, 'left') ? t.left : own(t, 'days') ? t.days : 1 })
        }
      }
      r.dated = state === 'done' || due !== null || start !== null || r.est || r.why !== 'today' || needs(i).length > 0
      r.late = due !== null && r.f > due
      out.set(i, r)
    }
    for (const i of [...T.keys()].sort(cmp)) {
      const stack = [i]
      while (stack.length) {
        const j = stack[stack.length - 1]
        if (out.has(j)) { stack.pop(); busy.delete(j); continue }
        busy.add(j)
        const next = needs(j).find((d) => !out.has(d) && !busy.has(d))
        if (next === undefined) work(j)
        else stack.push(next)
      }
    }
    const wanted = new Set([...T.values()].flatMap((t) => t.f.after || []))
    for (const [i, r] of out) if (!r.dated) r.dated = wanted.has(i)
    return out
  }

  const openIn = (S, F, pid) => live(S, 'task').filter((t) => t.f.project === pid && st(t) !== 'done' && F.get(t.id).dated)
  function projectEnd(S, F, pid) {
    let best = null
    for (const t of openIn(S, F, pid)) if (!best || F.get(t.id).f > F.get(best).f || (F.get(t.id).f === F.get(best).f && (F.get(t.id).late || !F.get(best).late))) best = t.id
    return [best ? F.get(best).f : null, best]
  }
  function spare(S, F, p) {
    const due = num(p.f.due), xs = openIn(S, F, p.id)
    if (due === null || !xs.length) return null
    const end = xs.reduce((m, t) => Math.max(m, F.get(t.id).soon), -Infinity)
    return end > due ? due - end : calendar(S).count(end + 1, due)
  }
  function chain(F, id) {
    const path = [], by = id && F.get(id).why === 'due' ? 'by_soon' : 'by'
    while (id && !path.includes(id)) { path.push(id); id = F.get(id)[by] }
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
      if (a !== null && b !== null && (a !== b || (x !== null && y !== null && x !== y))) ends.push({ id: p.id, from: a, to: b, due: num(p.f.due), was: x, spare: y })
    }
    return { moved, ends }
  }
  function loads(S, F, today, weeks = 6) {
    const cal = calendar(S), mon = today - ((today + 3) % 7), out = new Map()
    for (const p of live(S, 'person'))
      out.set(p.id, Array.from({ length: weeks }, (_, w) => ({ week: mon + 7 * w, work: 0, room: cal.count(Math.max(today, mon + 7 * w), mon + 7 * w + 6, p.id), tasks: [], guessed: 0 })))
    for (const t of live(S, 'task')) {
      const r = F.get(t.id), ws = out.get(t.f.owner)
      if (!ws || st(t) === 'done' || !r.dated || !r.eff || paused(S, t)) continue
      let ds = []
      for (let d = Math.max(r.s, today); d <= Math.min(r.f, today + FAR); d++) if (cal.free(d, t.f.owner)) ds.push(d)
      if (!ds.length) ds = [r.f]
      for (const d of ds) {
        const w = Math.floor((d - mon) / 7)
        if (w < 0 || w >= weeks) continue
        ws[w].work += r.eff / ds.length
        if (!ws[w].tasks.includes(t.id)) { ws[w].tasks.push(t.id); ws[w].guessed += !r.est }
      }
    }
    return out
  }
  function downstream(S) {
    const { after } = waits(S), T = new Map(live(S, 'task').filter((t) => st(t) !== 'done').map((t) => [t.id, t])), back = new Map(), out = new Map()
    const add = (a, b) => back.set(a, [...(back.get(a) || []), b])
    for (const [i, t] of T) {
      for (const d of after.get(i)) add(d, i)
      if (T.has(t.f.parent)) add(i, t.f.parent)
    }
    for (const i of T.keys()) {
      const seen = new Set(), todo = [i]
      while (todo.length) for (const d of back.get(todo.pop()) || []) if (!seen.has(d) && d !== i) { seen.add(d); todo.push(d) }
      out.set(i, seen.size)
    }
    return out
  }
  function brief(S, F, today, me) {
    const down = downstream(S), { after } = waits(S), T = live(S, 'task').filter((t) => st(t) !== 'done' && !paused(S, t)), mine = T.filter((t) => !me || t.f.owner === me)
    const heads = new Set(T.map((t) => t.f.parent))
    const ready = (t) => (st(t) === 'todo' || st(t) === 'doing') && after.get(t.id).every((i) => st(S.get(i)) === 'done') && !heads.has(t.id)
    const f = (t) => F.get(t.id), key = (t) => [f(t).late ? 0 : 1, t.f.prio === 'high' ? 0 : 1, f(t).f - 2 * down.get(t.id), t.pos]
    const by = (k) => (a, b) => { const x = k(a), y = k(b); for (let i = 0; i < x.length; i++) if (x[i] !== y[i]) return x[i] - y[i]; return 0 }
    const now = mine.filter((t) => ready(t) && f(t).dated && (f(t).s <= today || f(t).late || st(t) === 'doing')).sort(by(key)), ids = new Set(now.map((t) => t.id))
    const rest = mine.filter((t) => !ids.has(t.id) && st(t) !== 'waiting')
    return {
      now, down, waiting: mine.filter((t) => st(t) === 'waiting'), late: rest.filter((t) => f(t).late),
      soon: rest.filter((t) => !f(t).late && f(t).dated && f(t).s <= today + 7).sort(by((t) => [f(t).s, t.pos])),
      quiet: mine.filter((t) => st(t) === 'doing' && num(t.u.slice(0, 10)) <= today - 7), loose: mine.filter((t) => !f(t).dated), nobody: me ? [] : T.filter((t) => !person(S, t.f.owner) && t.f.days !== 0)
    }
  }
  const person = (S, i) => { const p = S.get(i); return p && p.k === 'person' && !p.f.deleted ? p : null }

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
    return free.length === need.size ? [] : [...need.keys()].filter((i) => need.get(i) && loop(S, i))
  }
  function loop(S, start) {
    const { T, after, kids } = waits(S), seen = new Set(), todo = [start]
    if (!T.has(start)) return false
    if ((T.get(start).f.after || []).includes(start) || T.get(start).f.parent === start) return true
    while (todo.length) {
      const i = todo.pop()
      for (const d of [...after.get(i), ...(kids.get(i) || [])]) {
        if (d === start) return true
        if (!seen.has(d)) { seen.add(d); todo.push(d) }
      }
    }
    return false
  }
  function nextDate(every, due, today) {
    const n = parseInt(every, 10), u = every.slice(-1), first = due === null ? today : due
    const a = new Date(first * 864e5), y = a.getUTCFullYear(), m0 = a.getUTCMonth(), day = a.getUTCDate()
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
  function stamp(events) {
    const now = new Date().toISOString().slice(0, 23) + '000Z', last = events.reduce((m, e) => (sound(e) && e.t > m ? e.t : m), '')
    if (now > last || last > new Date(Date.now() + 864e5).toISOString()) return now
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
      S = replay([...events, ...made])
    }
    const at = (r) => {
      const x = S.get(own(alias, r) ? alias[r] : r)
      if (!x || x.f.deleted) throw new Stop('That item is gone: ' + r)
      return x
    }
    function fields(k, given, old) {
      const f = {}
      for (const n of Object.keys(given || {})) {
        let v = given[n]
        if (v === '' || v === undefined || (Array.isArray(v) && !v.length)) v = null
        const ty = FIELDS[k][n]
        if (v !== null && ty === 'id') v = at(v).id
        if (v !== null && ty === 'ids') v = [...new Set(v.map((x) => at(x).id))]
        if (v !== null && !clean(k, n, v)) throw new Stop('"' + n + '" can\'t be ' + JSON.stringify(v))
        f[n] = v
      }
      if (k === 'task') {
        if (f.waiting_on && !own(f, 'status')) f.status = 'waiting'
        if (f.left && !own(f, 'status') && (old.status || 'todo') !== 'doing') f.status = 'doing'
        if (own(f, 'left')) f.left_at = f.left === null ? null : iso(today)
        if (f.left === 0) throw new Stop('No work left means it is done')
        if (own(f, 'status') && f.status !== (old.status || 'todo')) {
          if (f.status === 'done') { if (!own(f, 'done_at')) f.done_at = iso(today) } else if (old.done_at) f.done_at = null
          if (f.status === 'doing' && !old.begun && !own(f, 'begun')) f.begun = iso(today)
          if (old.status === 'waiting') for (const n of ['waiting_on', 'until']) if (!own(f, n)) f[n] = null
        }
        if (f.start && f.due && f.start > f.due) throw new Stop('That starts after it is due')
      }
      for (const n of Object.keys(f)) if (JSON.stringify(f[n]) === JSON.stringify(own(old, n) ? old[n] : null)) delete f[n]
      return f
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
        if (x.k === 'project') for (const y of live(S, 'task')) if (y.f.project === x.id) put('task', y.id, { deleted: true })
      } else if (op.do === 'set' || op.do === 'done') {
        const x = at(op.ref), was = st(x), f = fields(x.k, op.do === 'done' ? { ...op.set, status: 'done' } : op.set, x.f)
        id = x.id
        if (own(f, NAME[x.k]) && f[NAME[x.k]] === null) throw new Stop('It needs a name')
        if (Object.keys(f).length) put(x.k, id, f)
        const y = S.get(id)
        if (x.k === 'task' && f.status === 'done' && was !== 'done' && y.f.every) {
          const [base, n] = id.split('~'), i = base + '~' + (parseInt(n || '1', 10) + 1)
          if (!S.has(i)) {
            const g = {}
            for (const n of ['title', 'project', 'section', 'owner', 'days', 'lead', 'every', 'notes', 'prio', 'parent']) if (own(y.f, n)) g[n] = y.f[n]
            put('task', i, { ...g, due: iso(nextDate(y.f.every, num(y.f.due), today)) })
          }
        }
      } else throw new Stop('Unknown step: ' + op.do)
      if (id && S.get(id).k === 'task' && loop(S, id) && !loop(S0, id)) throw new Stop('Those would wait for each other forever')
    }
    return { tx, events: made, S }
  }
  function undo(events, tx, who) {
    const S = replay(events), es = events.filter((e) => e.tx === tx), before = replay(events.filter((e) => e.tx !== tx)), made = [], t = stamp(events), nx = newId('tx')
    for (const id of new Set(es.map((e) => e.id))) {
      const x = S.get(id), b = before.get(id), f = {}
      if (!x) continue
      if (!b) { if (!x.f.deleted) f.deleted = true } else
        for (const e of es) if (e.id === id) for (const n of Object.keys(e.f)) if (JSON.stringify(b.f[n]) !== JSON.stringify(x.f[n])) f[n] = own(b.f, n) ? b.f[n] : null
      if (Object.keys(f).length) made.push({ t, w: who, tx: nx, n: made.length, k: x.k, id, f, src: 'undo ' + tx })
    }
    return { tx: nx, events: made }
  }

  const api = { STATUS, FIELDS, Stop, num, iso, sound, replay, live, label, st, person, calendar, forecast, projectEnd, spare, chain, paused, ripple, loads, downstream, brief, loop, circle, nextDate, change, undo }
  if (typeof module !== 'undefined' && module.exports) module.exports = api
  else root.Tarry = api
})(typeof globalThis !== 'undefined' ? globalThis : this)
