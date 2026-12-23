/* A stand-in for the parts of Claude the live page uses, for tests: a shared database and a scripted Claude. */
module.exports = (events, answers) => `(() => { const logs = new Map(); const subs = []; let fail = false
  const ev = ${JSON.stringify(events)}; const by = {}; for (const e of ev) (by[e.tx] = by[e.tx] || []).push(e)
  for (const k in by) logs.set(k, { t: by[k][0].t, w: by[k][0].w, j: JSON.stringify(by[k]) })
  const snap = () => ({ docs: [...logs].map(([id, d]) => ({ id, exists: true, data: () => d })), metadata: { fromCache: false } })
  const tell = () => subs.forEach((f) => f(snap()))
  const db = { doc: (p) => ({ set: async (d) => { if (fail) throw { code: fail, message: fail }; await 0; logs.set(p.split('/')[1], d); tell() } }), collection: (n) => ({ onSnapshot: (f) => { if (n === 'log') { subs.push(f); setTimeout(() => f(snap()), 5) } else setTimeout(() => f({ docs: [] }), 5) } }) }
  const answers = ${JSON.stringify(answers || [])}, asked = []
  const sample = Object.assign(async () => ({ text: '' }), { json: async (m) => { asked.push(m); const a = answers.shift(); if (a && a.error) throw a.error; return a } })
  window.claude = { use: async (n) => ({ db, sample })[n] || null }
  window.fake = { logs, asked, push: (e) => { logs.set(e[0].tx, { t: e[0].t, w: e[0].w, j: JSON.stringify(e) }); tell() }, fail: (x) => (fail = x), events: () => [...logs.values()].flatMap((d) => JSON.parse(d.j)) }
})()`
