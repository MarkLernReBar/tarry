/* The live page in a real browser, with a stand-in for Claude. Run: node tests/test_page.js (needs Playwright). */
const fs = require('fs'), path = require('path'), http = require('http'), assert = require('assert')
let chromium
try { ({ chromium } = require('playwright')) } catch { console.log('skipped: Playwright not installed'); process.exit(0) }
const app = path.join(__dirname, '..', 'plugin', 'app'), fake = require('./page.js'), H = require(path.join(app, 'core.js')), today = H.num('2027-01-04')
const seed = H.change([], [{ do: 'person', as: 'a', set: { name: 'Priya Nair' } }, { do: 'person', as: 'b', set: { name: 'Tom Adeyemi' } }, { do: 'project', as: 'p', set: { name: 'Site', due: '2027-01-29' } }, { do: 'task', as: 'x', set: { title: 'Copy', project: '$p', owner: '$a', days: 5 } },
  { do: 'task', as: 'y', set: { title: 'Build <img src=x onerror=window.hit=1>', project: '$p', owner: '$b', days: 8, after: ['$x'] } }, { do: 'task', as: 'z', set: { title: 'Go live', project: '$p', days: 0, due: '2027-01-29', after: ['$y'] } }], 'me', today).events
const id = (n) => seed.find((e) => (e.f.title || e.f.name || '').startsWith(n)).id
;(async () => {
  const srv = http.createServer((q, r) => { const n = q.url.split(/[?#]/)[0].slice(1) || 'index.html'; r.setHeader('content-type', /css$/.test(n) ? 'text/css' : /js$/.test(n) ? 'text/javascript' : 'text/html'); fs.createReadStream(path.join(app, path.basename(n))).on('error', () => r.end()).pipe(r) }).listen(0)
  const url = 'http://localhost:' + srv.address().port + '/', b = await chromium.launch(), errors = []
  const open = async (init, hash = '', o = {}) => { const p = await (await b.newContext({ viewport: { width: 1300, height: 900 }, ...o })).newPage(); p.on('pageerror', (e) => errors.push(String(e))); await p.clock.setFixedTime(new Date('2027-01-04T17:00:00Z')); if (init) await p.addInitScript(init); await p.goto(url + hash); await p.waitForTimeout(250); return p }
  const state = (p) => p.evaluate(() => fake.events()).then((e) => H.replay(e))

  let p = await open(fake(seed, [{ say: 'Tom is away that week.', steps: [{ do: 'set', ref: id('Tom'), set: { off: [['2027-01-11', '2027-01-22']] } }] }, { say: 'Which one?', steps: [] }, { say: 'x', steps: [{ do: 'set', ref: 'made-up', set: { days: 1 } }] }, { error: { code: 'rate_limited' } }]), '#timeline')
  assert.match(await p.textContent('#head'), /Everything lands when promised/)
  // stretch a bar: the ripple shows while dragging, nothing is saved until it is let go
  const bar = p.locator('.lane', { hasText: 'Copy' }).locator('.bar'), n0 = (await p.evaluate(() => fake.logs.size))
  let q = await bar.boundingBox()
  const DAY = q.width / 5
  await p.mouse.move(q.x + q.width - 1, q.y + 9); await p.mouse.down(); await p.mouse.move(q.x + q.width + DAY * 9, q.y + 9, { steps: 6 })
  assert.match(await p.textContent('#read'), /Site still makes Fri Jan 29, with 2 working days to spare.*Moves 1 other task/s)
  await p.keyboard.press('Escape'); await p.mouse.up(); await p.waitForTimeout(350)
  assert.equal(await p.evaluate(() => fake.logs.size), n0)
  await p.mouse.move(q.x + q.width - 1, q.y + 9); await p.mouse.down(); await p.mouse.move(q.x + q.width + DAY * 7, q.y + 9, { steps: 6 }); await p.mouse.up(); await p.waitForTimeout(100)
  assert.equal((await state(p)).get(id('Copy')).f.days, 10)
  await p.click('#toast button'); await p.waitForTimeout(100)
  assert.equal((await state(p)).get(id('Copy')).f.days, 5)
  // say it in words: shown first, then saved
  await p.fill('#say', 'Tom is off for two weeks from the 11th'); await p.press('#say', 'Enter'); await p.waitForSelector('#out .go')
  assert.match(await p.textContent('#out'), /Site lands Wed Feb 3, 5 days after its promise.*Tom Adeyemi, away 2027-01-11 to 2027-01-22/s)
  const before = await p.evaluate(() => fake.logs.size)
  await p.click('#out .go'); await p.waitForTimeout(100)
  assert.equal(await p.evaluate(() => fake.logs.size), before + 1)
  assert.match(await p.textContent('#head'), /Site lands 5 days late/)
  for (const [say, want] of [['do the thing', /Which one/], ['more', /can't be done as asked/], ['again', /busy/]]) { await p.fill('#say', say); await p.press('#say', 'Enter'); await p.waitForTimeout(80); assert.match(await p.textContent('#out'), want) }
  assert.equal(await p.inputValue('#say'), 'again')
  // somebody else changes the plan while a field is being typed in
  await p.locator('.lane', { hasText: 'Copy' }).locator('.lab').click(); await p.locator('#sheet input[type=number]').fill('4')
  const c = H.change(await p.evaluate(() => fake.events()), [{ do: 'task', set: { title: 'From Tom', project: id('Site'), days: 1 } }, { do: 'set', ref: id('Copy'), set: { section: 'Words' } }], 'tom', today)
  await p.evaluate((e) => fake.push(e), c.events); await p.waitForTimeout(80)
  assert.equal(await p.locator('#sheet input[type=number]').inputValue(), '4')
  assert.equal(await p.locator('.lane', { hasText: 'From Tom' }).count(), 1)
  await p.locator('#sheet input[type=number]').press('Enter'); await p.waitForTimeout(100)
  const f = (await state(p)).get(id('Copy')).f
  assert.deepEqual([f.days, f.section], [4, 'Words'])
  await p.keyboard.press('Escape')
  // a save that fails is taken back and said out loud
  await p.evaluate(() => fake.fail('permission_denied')); await p.evaluate(() => (location.hash = 'today')); await p.waitForTimeout(100)
  await p.locator('.tick').first().click(); await p.waitForTimeout(100)
  assert.match(await p.textContent('#toast'), /Not saved: you can look/)
  assert.equal((await state(p)).get(id('Copy')).f.status, undefined)
  for (const v of ['today', 'timeline', 'board', 'people']) { await p.evaluate((v) => (location.hash = v), v); await p.waitForTimeout(60); assert.doesNotMatch(await p.textContent('main'), /\[object|undefined|NaN/) }
  assert.equal(await p.evaluate(() => window.hit), undefined)
  // finish from the list, on a phone, with nothing wider than the screen
  p = await open(fake(seed), '#today', { viewport: { width: 360, height: 740 }, isMobile: true, hasTouch: true })
  await p.locator('.tick').first().tap(); await p.waitForTimeout(100)
  assert.equal((await state(p)).get(id('Copy')).f.status, 'done')
  for (const v of ['today', 'timeline', 'board', 'people']) { await p.evaluate((v) => (location.hash = v), v); await p.waitForTimeout(60); assert.ok((await p.evaluate(() => document.documentElement.scrollWidth)) <= 360, v) }
  // two people with the page open at once: every save reaches the other, and late ones too
  const ana = await open(fake(seed), '#timeline'), ben = await open(fake(seed), '#board'), sent = new Set(seed.map((e) => e.tx))
  const news = async (from) => { const by = {}; for (const e of await from.evaluate(() => fake.events())) if (!sent.has(e.tx)) (by[e.tx] = by[e.tx] || []).push(e); return Object.values(by) }
  const meet = async () => { const a = await news(ana), c = await news(ben); for (const x of a) { await ben.evaluate((e) => fake.push(e), x); sent.add(x[0].tx) } for (const x of c) { await ana.evaluate((e) => fake.push(e), x); sent.add(x[0].tx) } await ana.waitForTimeout(60) }
  const alike = async () => { const v = async (p) => JSON.stringify([...(await state(p))].map(([i, x]) => [i, x.f]).sort()); assert.equal(await v(ana), await v(ben)); return state(ana) }
  const sheet = async (p, n, hash) => { await p.evaluate(() => (location.hash = 'timeline')); await p.waitForTimeout(60); await p.locator('.lane', { hasText: n }).locator('.lab').click() }
  await sheet(ana, 'Copy'); await sheet(ben, 'Copy')
  await ana.locator('#sheet input[type=number]').fill('3'); await ana.locator('#sheet input[type=number]').press('Enter')
  await ben.locator('#sheet input[type=date]').first().fill('2027-01-06'); await ben.waitForTimeout(80)
  await ana.waitForTimeout(80); await meet()
  let both = (await alike()).get(id('Copy')).f
  assert.deepEqual([both.days, both.due], [3, '2027-01-06'])
  assert.equal(await ben.locator('#sheet input[type=number]').inputValue(), '3')
  // each links the other way round, neither having seen the other's: both are told, and either can undo it
  const yes = async (p) => { if (await p.locator('#out .go').isVisible()) await p.click('#out .go'); await p.waitForTimeout(80) } // a big change waits for Save
  const waits = async (p, n, on) => { await sheet(p, n); await p.locator('#sheet select').last().selectOption(on); await p.waitForTimeout(80); await yes(p) }
  await ben.evaluate((e) => fake.push(e), H.change(await ben.evaluate(() => fake.events()), [{ do: 'task', as: 'q', set: { title: 'Photos', project: id('Site'), days: 1 } }], 'ben', today).events); await meet()
  const photos = [...(await state(ana)).values()].find((x) => x.f.title === 'Photos').id
  await waits(ana, 'Photos', id('Copy')); await waits(ben, 'Copy', photos); await meet(); await alike()
  for (const p of [ana, ben]) assert.match(await p.textContent('#sub'), /Copy and Photos wait for each other|Photos and Copy wait for each other/)
  await sheet(ben, 'Copy'); await ben.locator('#sheet input[type=number]').fill('4'); await ben.locator('#sheet input[type=number]').press('Enter'); await ben.waitForTimeout(80); await yes(ben) // in a circle, which dates move depends on whose link came last
  assert.equal((await state(ben)).get(id('Copy')).f.days, 4)
  await ben.locator('#sheet [aria-label="Stop waiting for Photos"]').click(); await ben.waitForTimeout(80); await yes(ben); await meet(); await alike()
  assert.doesNotMatch(await ana.textContent('#sub'), /wait for each other/)
  // Claude is busy twice, then not: saved without a word. Down for longer: nothing typed is lost
  p = await open(fake(seed), '#today')
  await p.evaluate(() => fake.fail('unavailable', 2)); await p.locator('.tick').first().click(); await p.waitForTimeout(4200)
  assert.equal((await state(p)).get(id('Copy')).f.status, 'done')
  await sheet(p, 'Build'); await p.evaluate(() => fake.fail('quota_exceeded')); await p.fill('#sheet [aria-label="Write a note"]', 'The tiles are late'); await p.locator('#sheet .x').focus(); await p.waitForTimeout(100)
  assert.match(await p.textContent('#toast'), /no room left/)
  await p.evaluate(() => fake.fail(false)); await p.locator('#toast button', { hasText: 'Try again' }).click(); await p.waitForTimeout(100)
  assert.equal(H.live(await state(p), 'note')[0].f.text, 'The tiles are late')
  assert.match(await p.textContent('#sheet'), /The tiles are late/)
  // the updates stop: the page says so and keeps what it has
  await p.evaluate(() => fake.lose('revoked')); assert.match(await p.textContent('#toast'), /may be out of date/); assert.equal(await p.locator('.lane', { hasText: 'Build' }).count(), 1)
  // an old empty copy from the browser is not an empty plan
  p = await open('window.EMPTY_CACHE = 900;' + fake(seed), '#today'); assert.doesNotMatch(await p.textContent('main'), /Nothing is planned/); await p.waitForTimeout(900); assert.match(await p.textContent('main'), /Copy/)
  // hundreds of changes: the page packs the old ones, and nothing is lost while two pages do it
  const many = [...seed]
  for (let n = 0; n < 360; n++) many.push({ t: new Date(Date.UTC(2027, 0, 2, 0, n)).toISOString().slice(0, 23) + '000Z', w: 'me', tx: 'old' + n, n: 0, k: 'note', id: 'n_' + n, f: { on: id('Copy'), text: 'Said "' + n + '"' } })
  p = await open('Math.random = () => 0.0001;' + fake(many), '#today')
  await p.locator('.tick').first().click(); await p.waitForTimeout(4500)
  const left = await p.evaluate(() => [fake.logs.size, fake.base.size]), after = await state(p)
  assert.ok(left[0] <= 60 && left[1] >= 1, String(left)); assert.equal(H.live(after, 'note').length, 360); assert.equal(after.get(id('Copy')).f.status, 'done')
  assert.match(await p.textContent('main'), /Build/)
  // empty, and outside Claude
  p = await open(fake([])); assert.match(await p.textContent('main'), /Nothing is planned yet/)
  await p.click('main .link'); await p.keyboard.type('Order the tiles'); await p.keyboard.press('Tab'); await p.waitForTimeout(100)
  assert.equal(H.live(await state(p), 'task')[0].f.title, 'Order the tiles')
  await p.keyboard.press('Escape'); assert.match(await p.textContent('main'), /Order the tiles|Nothing needs you/)
  p = await open(null); assert.match(await p.textContent('#head'), /opens in Claude/)
  assert.deepEqual(errors, [])
  await b.close(); srv.close(); console.log('page ok')
})().catch((e) => { console.error(e); process.exit(1) })
