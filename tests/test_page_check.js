/* The page and the pages `view` writes, where parts meet: a write the database shows before it has taken it, an answer that got lost, a clock that ran ahead, outside time in the hand, what a client can read in the file. Run: node tests/test_page_check.js (needs Playwright). SHOTS=folder keeps pictures. */
const fs = require('fs'), os = require('os'), path = require('path'), http = require('http'), assert = require('assert'), { execFileSync } = require('child_process')
let chromium
try { ({ chromium } = require('playwright')) } catch { console.log('skipped: Playwright not installed'); process.exit(0) }
const app = process.env.TARRY_APP || path.join(__dirname, '..', 'plugin', 'app'), fake = require('./page.js'), H = require(path.join(__dirname, '..', 'plugin', 'app', 'core.js')), today = H.num('2027-01-04')
const seed = H.change([], [{ do: 'person', as: 'a', set: { name: 'Priya Nair' } }, { do: 'person', as: 'b', set: { name: 'Tom Adeyemi' } }, { do: 'project', as: 'p', set: { name: 'House', due: '2027-02-05' } },
  { do: 'task', as: 'c', set: { title: 'Plaster', project: '$p', owner: '$a', days: 3 } }, { do: 'task', as: 'd', set: { title: 'Paint', project: '$p', owner: '$b', days: 4, after: ['$c'] } },
  { do: 'task', as: 'e', set: { title: 'Kitchen maker', project: '$p', lead: 10, after: ['$d'] } }, { do: 'task', set: { title: 'Handover', project: '$p', days: 0, due: '2027-02-05', after: ['$e'] } }, { do: 'task', set: { title: 'Photos', owner: '$a', days: 2 } }], 'me', today).events
const id = (n) => seed.find((e) => (e.f.title || e.f.name) === n).id
/* The database as it is described: a page's own write is shown at once, marked as on its way, and taken back if it is refused. late: how long the answer takes. */
const real = (events) => fake(events) + `;(() => {
  const subs = { log: [], base: [] }, has = { log: new Map(fake.logs), base: new Map() }, away = new Set(), use = claude.use
  const say = (n) => subs[n].forEach((f) => f({ docs: [...has[n]].map(([id, d]) => ({ id, exists: true, data: () => d, metadata: { hasPendingWrites: away.has(id), fromCache: false } })), metadata: { fromCache: false, hasPendingWrites: away.size > 0 } }))
  window.net = { refuse: null, lost: null, late: 30, has, push: (e) => { has.log.set(e[0].tx, { t: e[0].t, w: e[0].w, j: JSON.stringify(e) }); say('log') }, events: () => [...has.log].filter(([i]) => !away.has(i)).flatMap(([, d]) => JSON.parse(d.j)) }
  const db = { collection: (n) => ({ onSnapshot: (f) => { subs[n].push(f); setTimeout(() => say(n), 5) } }), doc: (p) => { const [n, i] = p.split('/'); return { delete: async () => { has[n].delete(i); say(n) }, set: async (d) => {
    const old = has[n].get(i); has[n].set(i, d); away.add(i); say(n)
    await new Promise((r) => setTimeout(r, net.late)); away.delete(i)
    if (net.refuse) { old ? has[n].set(i, old) : has[n].delete(i); say(n); throw { code: net.refuse } }
    say(n); if (net.lost) throw { code: net.lost }
  } } } }
  claude.use = async (n) => (n === 'db' ? db : use(n))
})()`
;(async () => {
  const srv = http.createServer((q, r) => { const n = q.url.split(/[?#]/)[0].slice(1) || 'index.html'; r.setHeader('content-type', /css$/.test(n) ? 'text/css' : /js$/.test(n) ? 'text/javascript' : 'text/html'); fs.createReadStream(path.join(app, path.basename(n))).on('error', () => r.end()).pipe(r) }).listen(0)
  const url = 'http://localhost:' + srv.address().port + '/', b = await chromium.launch(), errors = [], bad = []
  const page = async (o = {}) => { const p = await (await b.newContext({ viewport: { width: 1300, height: 900 }, ...o })).newPage(); p.setDefaultTimeout(5000); p.on('pageerror', (e) => errors.push(e.stack)); p.on('dialog', (d) => { p.asked = d.type(); d.accept() }); await p.clock.setFixedTime(new Date('2027-01-04T17:00:00Z')); return p }
  const open = async (init, hash = '#timeline', o) => { const p = await page(o); await p.addInitScript(typeof init === 'string' ? init : fake(init || seed)); await p.goto(url + hash); await p.waitForTimeout(250); return p }
  const rest = (p, ms = 150) => p.waitForTimeout(ms), lane = (p, n) => p.locator('.lane:not(.head)', { has: p.locator(`[title="${n}"]`) }), state = async (p) => H.replay(await p.evaluate(() => (window.net || fake).events())), get = async (p, n) => (await state(p)).get(id(n)).f, shown = (p, s) => p.locator(s).isVisible(), shot = (p, n) => process.env.SHOTS ? p.screenshot({ path: path.join(process.env.SHOTS, n + '.png') }) : null
  const drag = async (p, n, days, end) => { await rest(p, 260); const q = await lane(p, n).locator('.bar').boundingBox(), W = await p.evaluate(() => { const s = document.querySelectorAll('.days span'); return (s[1].offsetLeft - s[0].offsetLeft) / 7 }), x = end ? q.x + q.width : q.x + 6; await p.mouse.move(x, q.y + 9); await p.mouse.down(); await p.mouse.move(x + W * days, q.y + 9, { steps: 6 }); await rest(p); await p.mouse.up(); await rest(p) }
  const size = async (p, n, v) => { await lane(p, n).locator('.lab').click(); await p.locator('#sheet input[type=number]').fill(v); await p.keyboard.press('Enter'); await rest(p) }, val = (p) => p.locator('#sheet input[type=number]').inputValue()
  const check = async (name, fn) => { try { await fn() } catch (e) { bad.push(name); console.error('FAILED ' + name + '\n  ' + String(e.stack).split('\n').slice(0, 12).join('\n  ')) } finally { for (const c of b.contexts()) await c.close() } }

  await check('a change that is refused doesn\'t stay on the page as if it were saved', async () => {
    const p = await open(real(seed)); await p.evaluate(() => (net.refuse = 'invalid_argument')); await size(p, 'Photos', '4'); await rest(p, 300)
    assert.match(await p.textContent('#toast'), /Not saved/); assert.equal((await get(p, 'Photos')).days, 2); await p.keyboard.press('Escape'); await rest(p); await lane(p, 'Photos').locator('.lab').click(); assert.equal(await val(p), '2')
    await p.evaluate(() => (net.refuse = 'quota_exceeded')); await p.keyboard.press('Escape'); await size(p, 'Photos', '5'); await rest(p, 300); assert.match(await p.textContent('#toast'), /Not saved.*Discard/); await p.click('#toast button:has-text("Discard")'); await rest(p); await p.keyboard.press('Escape'); await rest(p); await lane(p, 'Photos').locator('.lab').click(); assert.equal(await val(p), '2')
  })
  await check('leaving while a change is on its way asks first', async () => {
    const p = await open(real(seed)); await p.evaluate(() => (net.late = 4000)); await size(p, 'Photos', '4'); assert.equal(await val(p), '4'); await p.reload(); assert.equal(p.asked, 'beforeunload')
  })
  await check('a change that got there although its answer was lost is saved, once, and not offered again', async () => {
    const p = await open(real(seed)), n = await p.evaluate(() => net.has.log.size); await p.evaluate(() => (net.lost = 'internal')); await size(p, 'Photos', '4'); await rest(p, 300)
    assert.doesNotMatch(await p.textContent('#toast'), /Not saved/); assert.equal((await get(p, 'Photos')).days, 4); assert.equal(await p.evaluate(() => net.has.log.size), n + 1)
    // the same, but the news that it is there comes later
    await p.keyboard.press('Escape'); await p.evaluate(() => { net.lost = null; net.refuse = 'internal' }); await size(p, 'Photos', '6'); await rest(p, 300); assert.match(await p.textContent('#toast'), /Not saved/)
    await p.evaluate(() => { net.refuse = null; const s = net.sent; dispatchEvent(new Event('online')) }); await rest(p, 300); assert.equal((await get(p, 'Photos')).days, 6); assert.ok(!/Not saved/.test(await p.textContent('#toast')) || !(await shown(p, '#toast')))
  })
  await check('a big change saved on the real database is written once', async () => {
    const p = await open(real(seed)), n = await p.evaluate(() => net.has.log.size); await drag(p, 'Plaster', 21); assert.match(await p.textContent('#out'), /Not saved yet/); await shot(p, 'card'); await p.dblclick('#out .go'); await rest(p, 300)
    assert.equal(await p.evaluate(() => net.has.log.size), n + 1); assert.ok((await get(p, 'Plaster')).start); assert.match(await p.textContent('#toast'), /^Saved\. House lands/)
  })
  await check('a change that waits still counts for a task last changed by a clock that ran ahead', async () => {
    const p = await open([...seed, { t: '2027-01-09T09:00:00.000000Z', w: 'tom', tx: 'txfar', n: 0, k: 'task', id: id('Plaster'), f: { start: '2027-01-05' } }]); await drag(p, 'Plaster', 21); assert.match(await p.textContent('#out'), /Not saved yet/)
    await p.click('#out .go'); await rest(p); assert.ok((await get(p, 'Plaster')).start > '2027-01-20')
  })
  await check('Save is written at the moment of Save, so it stands over what somebody said while it waited', async () => {
    const p = await open(); await drag(p, 'Plaster', 21); const t0 = await p.evaluate(() => fake.logs.size); await p.clock.setFixedTime(new Date('2027-01-04T19:00:00Z')); await p.click('#out .go'); await rest(p); assert.equal(await p.evaluate(() => fake.logs.size), t0 + 1)
    assert.ok((await p.evaluate(() => fake.events())).pop().t.startsWith('2027-01-04T19'))
  })
  await check('outside time in the hand: its end changes how long it takes, and neither move gives it a size', async () => {
    const p = await open(); let f; await drag(p, 'Kitchen maker', 2); if (await shown(p, '#out .go')) await p.click('#out .go'); await rest(p); f = await get(p, 'Kitchen maker'); assert.ok(f.start); assert.deepEqual([f.days, f.lead], [undefined, 10])
    const w = async () => (await lane(p, 'Kitchen maker').locator('.bar').boundingBox()).width, was = await w(); await drag(p, 'Kitchen maker', 3, true); if (await shown(p, '#out .go')) await p.click('#out .go'); await rest(p, 350); f = await get(p, 'Kitchen maker'); assert.deepEqual([f.days, f.lead], [undefined, 13]); assert.ok((await w()) > was + 20)
  })
  await check('however long the list, what it does and Save are in sight', async () => {
    const steps = [...Array(20)].map((_, i) => ({ do: 'task', set: { title: 'Part ' + i, project: id('House'), days: 30, after: [id('Paint')] } }))
    for (const o of [{}, { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }, { viewport: { width: 650, height: 420 } }]) {
      const p = await open(fake(seed, [{ say: 'Twenty parts.', steps }]), '#timeline', o); await p.fill('#say', 'add twenty parts'); await p.press('#say', 'Enter'); await rest(p, 300); await shot(p, 'long-' + (o.viewport ? o.viewport.width : 1300))
      const out = await p.locator('#out').boundingBox(); for (const s of ['#out .go', '#out .big']) { const q = await p.locator(s).boundingBox(); assert.ok(q.y >= out.y && q.y + q.height <= out.y + out.height + 1, s) }
      const hit = await p.locator('#out .go').boundingBox(); assert.ok(await p.evaluate(([x, y]) => document.elementFromPoint(x, y).className === 'btn go', [hit.x + 9, hit.y + 9]))
    }
  })
  await check('nothing in a name is ever read as code, on any view', async () => {
    const x = '<img src=x onerror="window.hurt=1">\'"&lt;</script><b>', ev = H.change([], [{ do: 'person', as: 'a', set: { name: x, role: x } }, { do: 'person', as: 'b', set: { name: x + ' two' } }, { do: 'project', as: 'p', set: { name: x, due: '2027-01-06' } }, { do: 'task', as: 'c', set: { title: x, project: '$p', owner: '$a', with: ['$b 50%'], days: 3, section: x, notes: x, waiting_on: x, until: '2027-01-12', 'x:Own': x } }, { do: 'task', set: { title: x + '2', project: '$p', after: ['$c +2d'] } }, { do: 'note', on: '$c', text: x }].map((s) => (s.set && delete s.set['x:Own'], s)), x, today).events
    ev.push({ t: H.stamp(ev), w: x, tx: 'txx', n: 0, k: 'plan', id: 'plan', f: { name: x, 'status:w_x': [x.slice(0, 60), 'waiting', 2.5] } }, { t: H.stamp(ev), w: x, tx: 'txx', n: 1, k: 'task', id: ev.find((e) => e.f.title === x).id, f: { ['x:' + x]: x, status: 'waiting', word: 'w_x' } })
    const p = await open(fake(ev, [{ say: x, steps: [{ do: 'task', set: { title: x, days: 40 } }, { do: 'note', on: ev.find((e) => e.f.title === x).id, text: x }] }]), '#today')
    for (const v of ['Timeline', 'Board', 'People', 'Today']) { await p.click('#nav button:has-text("' + v + '")'); await rest(p, 60); if (v === 'Timeline') { await p.locator('button.lab').first().click(); await rest(p); await p.keyboard.press('Escape') } }
    await p.fill('#say', x); await p.press('#say', 'Enter'); await rest(p); await p.click('#out .go'); await rest(p); assert.equal(await p.evaluate(() => window.hurt), undefined); assert.equal(await p.locator('img').count(), 0)
  })
  await check('two pages open: a note half written on one isn\'t sent by the other', async () => {
    const p = await open(), q = await p.context().newPage(); await q.clock.setFixedTime(new Date('2027-01-04T17:00:00Z')); await q.addInitScript(fake(seed)); await q.goto(url + '#timeline'); await rest(q, 250)
    await lane(p, 'Photos').locator('.lab').click(); await p.locator('#sheet [aria-label="Write a note"]').click(); await p.keyboard.type('Half a'); await lane(q, 'Photos').locator('.lab').click(); await q.locator('#sheet [aria-label="Write a note"]').click(); await q.keyboard.press('Escape'); await rest(q)
    assert.equal(H.live(await state(q), 'note').length, 0); await p.keyboard.type(' thought'); await p.reload(); await rest(p, 250) // left there by a page that was closed, it can still be added
    if (!(await shown(p, '#sheet'))) await lane(p, 'Photos').locator('.lab').click(); assert.equal(await p.inputValue('#sheet [aria-label="Write a note"]'), 'Half a thought'); await p.click('#sheet button:has-text("Add note")'); await rest(p); assert.deepEqual(H.live(await state(p), 'note').map((n) => n.f.text), ['Half a thought']); assert.equal(await p.inputValue('#sheet [aria-label="Write a note"]'), '')
  })

  /* the pages view writes, against what the script says of the same plan */
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'tarry-')), T = (c, a = [], input) => execFileSync(process.platform === 'win32' ? 'python' : 'python3', [path.join(__dirname, '..', 'plugin', 'scripts', 'tarry.py'), c, '--dir', d, '--today', '2027-01-04', ...a], { input, encoding: 'utf8' })
  T('init', ['--name', 'SECRETplan'])
  T('batch', [], JSON.stringify([{ do: 'person', as: 'l', set: { name: 'SECRETlena', role: 'SECRETrole', off: [['2027-01-06', '2027-01-12']] } }, { do: 'person', as: 's', set: { name: 'SECRETsam' } }, { do: 'status', ref: 'SECRETstatus', set: { kind: 'doing' } }, { do: 'project', as: 'b', set: { name: 'SECRETother' } }, { do: 'task', as: 'b1', set: { title: 'SECRETfirst', project: '$b', days: 10, owner: '$l' } }, { do: 'task', as: 'b2', set: { title: 'SECRETsecond', project: '$b', days: 4, owner: '$l', after: ['$b1'] } },
    { do: 'project', as: 'a', set: { name: 'Site', due: '2027-03-05', goal: 'SECRETgoal', owner: '$s' } }, { do: 'task', as: 'a1', set: { title: 'Design', project: '$a', section: 'SECRETsection', days: 3, owner: '$l', with: ['SECRETsam 37%'], notes: 'SECRETnotes', 'x:SECRETfield': 'SECRETvalue', waiting_on: 'SECRETwait', until: '2027-01-08' } }, { do: 'task', as: 'a2', set: { title: 'Build', project: '$a', days: 5, owner: '$s', after: ['$a1 +4d', '$b2'], status: 'SECRETstatus' } },
    { do: 'task', set: { title: 'Go live', project: '$a', days: 0, due: '2027-03-03', after: ['$a2 +2 calendar days'] } }, { do: 'note', on: '$a1', text: 'SECRETnote' }].map((x) => (x.set && x.set.status === 'SECRETstatus' ? { ...x, set: { ...x.set, status: 'todo' } } : x))))
  const look = async (a) => { T('view', ['Site', ...a, '--out', path.join(d, 'x.html')]); const p = await page(); await p.goto('file://' + path.join(d, 'x.html')); await rest(p, 200); return p }
  await check('the page of one project has the dates the plan has, though they rest on another project', async () => {
    const p = await look([]), plan = JSON.parse(T('plan', ['--json'])), says = T('plan', ['Site']); await p.click('#nav button:has-text("Timeline")')
    assert.match(says, /Build .*finishes Thu Feb 4/); assert.match(await lane(p, 'Build').locator('.lab').getAttribute('aria-label'), /Thu Feb 4$/); assert.ok(plan)
    assert.match(says, /2 working days to spare \(20 if everything is done as early as it can be\)/); assert.match(await p.textContent('#sub'), /with 2 working days to spare \(20 if everything is done as early as it can be\)/)
  })
  await check('a client\'s file holds nothing from inside, hidden or shown, and not how much room we keep', async () => {
    const p = await look(['--outside']), h = fs.readFileSync(path.join(d, 'x.html'), 'utf8'); await shot(p, 'client'); assert.equal((h.match(/SECRET\w+/g) || []).join(), ''); const V = await p.evaluate(() => TARRY_VIEW)
    for (const [, r] of V.F) { assert.equal(r.soon, r.f); assert.ok(!('est' in r) && !('eff' in r) && !r.why) }
    for (const e of V.events) for (const k of Object.keys(e.f)) assert.ok(['name', 'title', 'project', 'status', 'due', 'days', 'after', 'parent', 'done_at', 'tz', 'week', 'holidays'].includes(k) && (k !== 'days' || e.f.days === 0), k)
    assert.match(await p.textContent('#head'), /Go live: Wed Mar 3/)
  })
  await check('who wrote a note is said by name', async () => {
    const p = await open(); await p.selectOption('#who', { label: 'Priya Nair' }); await lane(p, 'Photos').locator('.lab').click(); await p.fill('#sheet [aria-label="Write a note"]', 'North wall first'); await p.click('#sheet button:has-text("Add note")'); await rest(p); assert.match(await p.textContent('#sheet'), /North wall firstPriya Nair, Jan 4/)
  })
  assert.deepEqual(errors, [])
  await b.close(); srv.close()
  if (bad.length) { console.error(bad.length + ' failed'); process.exit(1) }
  console.log('page check ok')
})().catch((e) => { console.error(e); process.exit(1) })
