/* Gaps between tasks on the live page, in a real browser. Run: node tests/test_page_gaps.js (needs Playwright). */
const fs = require('fs'), path = require('path'), http = require('http'), assert = require('assert')
let chromium
try { ({ chromium } = require('playwright')) } catch { console.log('skipped: Playwright not installed'); process.exit(0) }
const app = path.join(__dirname, '..', 'plugin', 'app'), fake = require('./page.js'), H = require(path.join(app, 'core.js')), today = H.num('2027-01-04')
const seed = H.change([], [{ do: 'project', as: 'p', set: { name: 'House', due: '2027-01-29' } }, { do: 'task', as: 'a', set: { title: 'Plaster', project: '$p', days: 3 } }, { do: 'task', as: 'b', set: { title: 'Paint', project: '$p', days: 2, after: ['$a +2 calendar days'] } },
  { do: 'task', as: 'c', set: { title: 'Snag list', project: '$p', days: 1, after: ['$b start +1d'] } }, { do: 'task', set: { title: 'Carpet', project: '$p', days: 1, after: ['$b -1d', '$a'] } }], 'me', today).events
const id = (n) => seed.find((e) => (e.f.title || e.f.name) === n).id
;(async () => {
  const srv = http.createServer((q, r) => { const n = q.url.split(/[?#]/)[0].slice(1) || 'index.html'; r.setHeader('content-type', /css$/.test(n) ? 'text/css' : /js$/.test(n) ? 'text/javascript' : 'text/html'); fs.createReadStream(path.join(app, path.basename(n))).on('error', () => r.end()).pipe(r) }).listen(0)
  const url = 'http://localhost:' + srv.address().port + '/', b = await chromium.launch(), errors = []
  const open = async (init, hash, o = {}) => { const p = await (await b.newContext({ viewport: { width: 1300, height: 900 }, ...o })).newPage(); p.on('pageerror', (e) => errors.push(String(e))); await p.clock.setFixedTime(new Date('2027-01-04T17:00:00Z')); await p.addInitScript(init); await p.goto(url + hash); await p.waitForTimeout(250); return p }
  const state = async (p) => H.replay(await p.evaluate(() => fake.events())), ends = async (p, n) => H.iso(H.forecast(await state(p), today).get(id(n)).f)
  const shot = async (p, n) => process.env.SHOTS && (await p.screenshot({ path: path.join(process.env.SHOTS, n + '.png') }))
  const said = [{ say: 'The plaster dries for four days.', steps: [{ do: 'set', ref: id('Paint'), set: { after: [id('Plaster') + ' +4 calendar days'] } }] }]
  let p = await open(fake(seed, said), '#timeline')
  // the timeline says each gap once, before the bar it holds back, and draws a link from a start at the start
  assert.deepEqual((await p.locator('.tl svg text').allTextContents()).sort(), ['+2 calendar days', '-1d', 'start +1d'].sort())
  assert.equal(await p.locator('.tl svg path').count(), 4)
  await shot(p, 'timeline')
  // the sheet says it in words, and changes it
  await p.locator('.lane', { hasText: 'Paint' }).locator('.lab').click()
  assert.match(await p.textContent('#sheet'), /Plastercan start 2 calendar days after it ends/)
  assert.equal(await p.locator('#sheet form').count(), 0)
  await p.locator('#sheet [aria-label="Gap after Plaster"]').click()
  assert.equal(await p.locator('#sheet form input').inputValue(), '2')
  assert.equal(await p.locator('#sheet form select').inputValue(), '+c')
  await shot(p, 'sheet')
  await p.locator('#sheet form input').fill('3'); await p.locator('#sheet form select').selectOption('+d'); await p.locator('#sheet form button').click(); await p.waitForTimeout(100)
  assert.equal((await state(p)).get(id('Paint')).f['gap:' + id('Plaster')], '+3d')
  assert.match(await p.textContent('#sheet'), /can start 3 working days after it ends/)
  assert.equal(await ends(p, 'Paint'), '2027-01-13')
  // nothing: the link stays, the gap goes; taking the link off and putting it back brings no gap with it
  await p.locator('#sheet [aria-label="Gap after Plaster"]').click(); await p.locator('#sheet form input').fill('0'); await p.keyboard.press('Enter'); await p.waitForTimeout(100)
  let f = (await state(p)).get(id('Paint')).f
  assert.deepEqual([f.after, 'gap:' + id('Plaster') in f], [[id('Plaster')], false])
  await p.click('#toast button'); await p.waitForTimeout(100)
  assert.equal((await state(p)).get(id('Paint')).f['gap:' + id('Plaster')], '+3d')
  await p.locator('#sheet [aria-label="Stop waiting for Plaster"]').click(); await p.waitForTimeout(100)
  assert.deepEqual(Object.keys((await state(p)).get(id('Paint')).f).filter((k) => /^(after|gap)/.test(k)), [])
  await p.locator('#sheet select').last().selectOption(id('Plaster')); await p.waitForTimeout(100)
  f = (await state(p)).get(id('Paint')).f
  assert.deepEqual([f.after, 'gap:' + id('Plaster') in f], [[id('Plaster')], false])
  // adding a link leaves the gaps of the others alone
  await p.locator('.lane', { hasText: 'Carpet' }).locator('.lab').click(); await p.locator('#sheet select').last().selectOption(id('Snag list')); await p.waitForTimeout(100)
  f = (await state(p)).get(id('Carpet')).f
  assert.deepEqual([f.after, f['gap:' + id('Paint')]], [[id('Paint'), id('Plaster'), id('Snag list')], '-1d'])
  // said in words: Claude is told the gaps, and can write one
  await p.fill('#say', 'The plaster needs four days to dry'); await p.press('#say', 'Enter'); await p.waitForSelector('#out .go')
  assert.match(await p.textContent('#out'), /Paint, can start 4 calendar days after Plaster ends/)
  assert.ok((await p.evaluate(() => fake.asked[0][0].content)).includes(id('Paint') + ' -1d'))
  await p.click('#out .go'); await p.waitForTimeout(100)
  assert.equal((await state(p)).get(id('Paint')).f['gap:' + id('Plaster')], '+4c')
  // two people: one gives a gap to a link that the other has just taken off. The link stays off, and comes back clean
  const at = await p.evaluate(() => fake.events()), off = H.change(at, [{ do: 'set', ref: id('Carpet'), set: { after: [id('Plaster')] } }], 'ana', today).events.map((e) => ({ ...e, t: '2027-01-04T17:00:00.000900Z' }))
  await p.locator('.lane', { hasText: 'Carpet' }).locator('.lab').click(); await p.locator('#sheet [aria-label="Gap after Paint"]').click(); await p.locator('#sheet form input').fill('2')
  await p.evaluate((e) => fake.push(e), off); await p.waitForTimeout(80)
  await p.locator('#sheet form button').click(); await p.waitForTimeout(100)
  f = (await state(p)).get(id('Carpet')).f
  assert.deepEqual([f.after, Object.keys(f).filter((k) => k.startsWith('gap:'))], [[id('Plaster')], []])
  assert.doesNotMatch(await p.textContent('#sheet'), /working days before/)
  // on a phone the form fits
  p = await open(fake(seed), '#timeline', { viewport: { width: 360, height: 740 }, isMobile: true, hasTouch: true })
  await p.locator('.lane', { hasText: 'Paint' }).locator('.lab').tap(); await p.locator('#sheet [aria-label="Gap after Plaster"]').tap()
  assert.ok((await p.evaluate(() => document.documentElement.scrollWidth)) <= 360)
  assert.ok(await p.evaluate(() => { const s = document.querySelector('#sheet'); return s.scrollWidth <= s.clientWidth }))
  await p.locator('#sheet form').scrollIntoViewIfNeeded(); await shot(p, 'phone')
  assert.deepEqual(errors, [])
  await b.close(); srv.close(); console.log('page gaps ok')
})().catch((e) => { console.error(e); process.exit(1) })
