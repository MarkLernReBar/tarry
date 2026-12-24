/* Statuses of the team's own on the live page: columns, dragging with a mouse and a finger, the task sheet and the box. Run: node tests/test_page_status.js (needs Playwright). SHOTS=folder keeps pictures. */
const fs = require('fs'), path = require('path'), http = require('http'), assert = require('assert')
let chromium
try { ({ chromium } = require('playwright')) } catch { console.log('skipped: Playwright not installed'); process.exit(0) }
const app = path.join(__dirname, '..', 'plugin', 'app'), fake = require('./page.js'), H = require(path.join(app, 'core.js')), today = H.num('2027-01-04')
const plain = H.change([], [{ do: 'person', as: 'a', set: { name: 'Priya Nair' } }, { do: 'person', as: 'b', set: { name: 'Tom Adeyemi' } }, { do: 'project', as: 'p', set: { name: 'Site', due: '2027-01-29' } }, { do: 'task', as: 'x', set: { title: 'Copy', project: '$p', owner: '$a', days: 5 } },
  { do: 'task', set: { title: 'Build', project: '$p', owner: '$b', days: 8, after: ['$x'] } }, { do: 'task', set: { title: 'Photos', project: '$p', owner: '$b', days: 2, status: 'doing' } }], 'me', today).events
const id = (n) => plain.find((e) => (e.f.title || e.f.name || '').startsWith(n)).id
const own = (words) => [...plain, { t: H.stamp(plain), w: 'me', tx: 'txs', n: 0, k: 'plan', id: 'plan', f: { name: 'Fernhill', ...words } }]
const seed = own({ 'status:w_rev': ['In review', 'doing', 2.5], 'status:w_cli': ['With client', 'waiting', 2.7], 'status:w_shp': ['Ready to ship', 'doing', 3.5] })
;(async () => {
  const srv = http.createServer((q, r) => { const n = q.url.split(/[?#]/)[0].slice(1) || 'index.html'; r.setHeader('content-type', /css$/.test(n) ? 'text/css' : /js$/.test(n) ? 'text/javascript' : 'text/html'); fs.createReadStream(path.join(app, path.basename(n))).on('error', () => r.end()).pipe(r) }).listen(0)
  const url = 'http://localhost:' + srv.address().port + '/', b = await chromium.launch(), errors = []
  const open = async (init, hash = '', o = {}) => { const p = await (await b.newContext({ viewport: { width: 1300, height: 900 }, ...o })).newPage(); p.on('pageerror', (e) => errors.push(String(e))); await p.clock.setFixedTime(new Date('2027-01-04T17:00:00Z')); await p.addInitScript(init); await p.goto(url + hash); await p.waitForTimeout(250); return p }
  const state = (p) => p.evaluate(() => fake.events()).then((e) => H.replay(e))
  const at = async (p, n) => { const S = await state(p), t = S.get(id(n)); return [t.f.status, H.word(S, t)] }
  const heads = (p) => p.locator('.stack h2').evaluateAll((xs) => xs.map((x) => x.firstChild.textContent))
  const shot = (p, n) => process.env.SHOTS ? p.screenshot({ path: path.join(process.env.SHOTS, n + '.png') }) : null
  const col = (p, n) => p.locator('.stack[aria-label="' + n + '"]'), card = (p, n) => p.locator('.card', { hasText: n })

  // none of their own: four columns, as ever
  let p = await open(fake(plain), '#board')
  assert.deepEqual(await heads(p), ['To do', 'Doing', 'Waiting', 'Done'])
  assert.equal(await p.locator('.board').getAttribute('class'), 'board'); assert.equal(await p.locator('.stack[title]').count(), 0)
  await shot(p, 'plain')
  await card(p, 'Copy').dragTo(col(p, 'Waiting')); await p.waitForTimeout(100)
  assert.deepEqual((await p.evaluate(() => fake.events())).pop().f, { status: 'waiting' })

  // a column for each, in the plan's order, and a drag sets both the kind and the word
  p = await open(fake(seed, [{ say: 'Copy goes to the client.', steps: [{ do: 'set', ref: id('Copy'), set: { status: 'with client' } }] }, { say: 'x', steps: [{ do: 'set', ref: id('Copy'), set: { status: 'Nowhere' } }] }]), '#board')
  assert.deepEqual(await heads(p), ['To do', 'Doing', 'In review', 'With client', 'Waiting', 'Ready to ship', 'Done'])
  await card(p, 'Photos').dragTo(col(p, 'In review')); await p.waitForTimeout(100)
  assert.deepEqual(await at(p, 'Photos'), ['doing', 'In review'])
  await card(p, 'Copy').dragTo(col(p, 'With client')); await p.waitForTimeout(100)
  assert.deepEqual(await at(p, 'Copy'), ['waiting', 'With client'])
  assert.equal(await col(p, 'With client').locator('.card').count(), 1)
  await shot(p, 'board')
  await card(p, 'Photos').dragTo(col(p, 'Doing')); await p.waitForTimeout(100)
  assert.deepEqual(await at(p, 'Photos'), ['doing', null])
  await p.click('#toast button'); await p.waitForTimeout(100)
  assert.deepEqual(await at(p, 'Photos'), ['doing', 'In review'])
  // the sheet
  await card(p, 'Copy').click()
  const sel = p.locator('#sheet select').first()
  assert.deepEqual(await sel.locator('option').allTextContents(), await heads(p)); assert.equal(await sel.inputValue(), 'w_cli')
  await shot(p, 'sheet')
  await sel.selectOption({ label: 'Ready to ship' }); await p.waitForTimeout(100)
  assert.deepEqual(await at(p, 'Copy'), ['doing', 'Ready to ship'])
  assert.doesNotMatch(await p.textContent('#sheet'), /w_/)
  await p.keyboard.press('Escape')
  // the box: Claude is told their words, and what it will do is shown in them
  await p.fill('#say', 'copy is with the client'); await p.press('#say', 'Enter'); await p.waitForSelector('#out .go')
  assert.match(await p.textContent('#out'), /Copy, status With client/); assert.doesNotMatch(await p.textContent('#out'), /w_|word/)
  const told = await p.evaluate(() => fake.asked[0][0].content)
  assert.match(told, /"statuses":\[\{"name":"In review","kind_of":"doing"\}/); assert.match(told, /"status":"Ready to ship"/)
  await p.click('#out .go'); await p.waitForTimeout(100)
  assert.deepEqual(await at(p, 'Copy'), ['waiting', 'With client'])
  await p.fill('#say', 'copy goes nowhere'); await p.press('#say', 'Enter'); await p.waitForTimeout(100)
  assert.match(await p.textContent('#out'), /no status called Nowhere/); await p.keyboard.press('Escape')
  for (const v of ['today', 'timeline']) { await p.evaluate((v) => (location.hash = v), v); await p.waitForTimeout(80); assert.match(await p.textContent('main'), /With client/); assert.doesNotMatch(await p.textContent('main'), /not written down|waiting on \?|undefined/); await shot(p, v) }
  // somebody with an older page moves it: the column follows, and nothing is left behind
  await p.evaluate(() => (location.hash = 'board'))
  await p.evaluate((e) => fake.push(e), [{ t: '2027-02-01T00:00:00.000000Z', w: 'old', tx: 'old', n: 0, k: 'task', id: id('Copy'), f: { status: 'done' } }]); await p.waitForTimeout(100)
  assert.equal(await col(p, 'Done').locator('.card').count(), 1)

  // two people drop the same card in two places before either hears of it
  const ana = await open(fake(seed), '#board'), ben = await open(fake(seed), '#board')
  await card(ana, 'Photos').dragTo(col(ana, 'With client')); await card(ben, 'Photos').dragTo(col(ben, 'In review')); await ana.waitForTimeout(100)
  const news = async (q) => (await q.evaluate(() => fake.events())).filter((e) => !seed.some((s) => s.tx === e.tx)), a1 = await news(ana), b1 = await news(ben)
  await ana.evaluate((e) => fake.push(e), b1); await ben.evaluate((e) => fake.push(e), a1); await ana.waitForTimeout(100)
  const both = await at(ana, 'Photos')
  assert.deepEqual(both, await at(ben, 'Photos')); assert.ok(['waiting,With client', 'doing,In review'].includes(String(both)), String(both))

  // on a phone: a finger that moves at once scrolls, one that waits picks the card up and carries it across
  p = await open(fake(seed), '#board', { viewport: { width: 360, height: 740 }, isMobile: true, hasTouch: true })
  assert.ok((await p.evaluate(() => document.documentElement.scrollWidth)) <= 360)
  const cdp = await p.context().newCDPSession(p), touch = (type, x, y) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] })
  await p.evaluate(() => (document.querySelector('.board').scrollLeft = 0)); await card(p, 'Copy').scrollIntoViewIfNeeded()
  let q = await card(p, 'Copy').boundingBox(), n0 = await p.evaluate(() => fake.logs.size)
  await touch('touchStart', q.x + 200, q.y + 12); for (let k = 1; k < 9; k++) { await touch('touchMove', q.x + 200 - k * 22, q.y + 12); await p.waitForTimeout(16) } await touch('touchEnd'); await p.waitForTimeout(700)
  assert.ok((await p.evaluate(() => document.querySelector('.board').scrollLeft)) > 100); assert.equal(await p.evaluate(() => fake.logs.size), n0)
  await p.evaluate(() => (document.querySelector('.board').scrollLeft = 0)); await p.waitForTimeout(200)
  q = await card(p, 'Copy').boundingBox()
  await touch('touchStart', q.x + 100, q.y + 12); await p.waitForTimeout(480); assert.equal(await p.locator('.lift').count(), 1)
  await touch('touchMove', 200, q.y + 20); await touch('touchMove', 335, q.y + 20); await p.waitForFunction(() => { const s = document.querySelector('.stack[data-to=w_rev]').getBoundingClientRect(); return s.left < 200 }, null, { timeout: 8000 })
  await touch('touchMove', 230, q.y + 20); await p.waitForTimeout(60); await shot(p, 'phone-drag'); await touch('touchEnd'); await p.waitForTimeout(150)
  assert.deepEqual(await at(p, 'Copy'), ['doing', 'In review']); assert.equal(await p.locator('.lift,.held,.stack.over').count(), 0); assert.ok(await p.locator('#sheet').isHidden())
  assert.ok((await p.evaluate(() => document.querySelector('.board').scrollLeft)) > 100) // it stays where they were looking
  await shot(p, 'phone')
  // let go outside any column: nothing changes. A tap still opens the task
  await p.waitForTimeout(400); q = await card(p, 'Copy').boundingBox(); n0 = await p.evaluate(() => fake.logs.size)
  await touch('touchStart', q.x + 60, q.y + 12); await p.waitForTimeout(480); await touch('touchMove', 180, 20); await p.waitForTimeout(30); await touch('touchEnd'); await p.waitForTimeout(100)
  assert.equal(await p.evaluate(() => fake.logs.size), n0)
  await p.evaluate(() => scrollTo(0, 200)); await card(p, 'Copy').tap(); await p.waitForTimeout(60); assert.ok(await p.locator('#sheet').isVisible())
  assert.equal(await p.locator('#sheet select').first().inputValue(), 'w_rev'); await shot(p, 'phone-sheet')

  // ten of their own with long names: it scrolls inside the board and never widens the page
  const lots = {}; for (let n = 0; n < 10; n++) lots['status:w_' + n] = ['A rather long status name, number ' + n + (n === 3 ? 'WithoutAnySpacesAtAllInIt' : ''), H.STATUS[n % 4], 1 + n / 3]
  p = await open(fake(own(lots)), '#board'); await shot(p, 'lots')
  assert.equal(await p.locator('.stack').count(), 14); assert.ok((await p.evaluate(() => document.documentElement.scrollWidth)) <= 1300)
  assert.deepEqual(errors, [])
  await b.close(); srv.close(); console.log('page statuses ok')
})().catch((e) => { console.error(e); process.exit(1) })
