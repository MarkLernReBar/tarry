/* A stand-in for the parts of Claude the live page uses, for tests: a shared database and a scripted Claude. */
module.exports = (events, answers) => `(() => { const logs = new Map(), base = new Map(), subs = { log: [], base: [] }, all = { log: logs, base }; let fail = false, times = 1e9, cached = false
  const ev = ${JSON.stringify(events)}; const by = {}; for (const e of ev) (by[e.tx] = by[e.tx] || []).push(e)
  for (const k in by) logs.set(k, { t: by[k][0].t, w: by[k][0].w, j: JSON.stringify(by[k]) })
  const snap = (n) => ({ docs: [...all[n]].map(([id, d]) => ({ id, exists: true, data: () => d })), metadata: { fromCache: false } })
  const tell = (n) => subs[n].forEach((s) => s.f(snap(n)))
  const guard = () => { if (fail && times-- > 0) throw { code: fail, message: fail } }
  const db = { doc: (p) => { const [n, i] = p.split('/'); return { set: async (d) => { guard(); await 0; if (new TextEncoder().encode(JSON.stringify(d)).length > 262144) throw { code: 'invalid_argument' }; all[n].set(i, d); tell(n) }, delete: async () => { guard(); await 0; all[n].delete(i); tell(n) } } },
    collection: (n) => ({ onSnapshot: (f, bad) => { subs[n].push({ f, bad }); if (window.EMPTY_CACHE) f({ docs: [], metadata: { fromCache: true } }); setTimeout(() => f(snap(n)), window.EMPTY_CACHE || 5) } }) }
  const answers = ${JSON.stringify(answers || [])}, asked = []
  const sample = Object.assign(async () => ({ text: '' }), { json: async (m) => { asked.push(m); const a = answers.shift(); if (a && a.error) throw a.error; return a } })
  window.claude = { use: async (n) => ({ db, sample })[n] || null }
  window.fake = { logs, base, asked, push: (e) => { logs.set(e[0].tx, { t: e[0].t, w: e[0].w, j: JSON.stringify(e) }); tell('log') }, fail: (x, n) => { fail = x; times = n || 1e9 }, lose: (code) => subs.log.forEach((s) => s.bad({ code })), events: () => [...base.values(), ...logs.values()].flatMap((d) => JSON.parse(d.j)) }
})()`
