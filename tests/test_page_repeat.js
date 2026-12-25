/* Something that repeats, on the live page: how often, until when, and what is said when a round is done. Run: node tests/test_page_repeat.js (needs Playwright). SHOTS=folder keeps pictures. */
const fs = require('fs'), path = require('path'), http = require('http'), assert = require('assert')
let chromium
try { ({ chromium } = require('playwright')) } catch { console.log('skipped: Playwright not installed'); process.exit(0) }
const app = path.join(__dirname, '..', 'plugin', 'app'), fake = require('./page.js'), H = require(path.join(app, 'core.js')), today = H.num('2027-01-04')
const seed = H.change([], [{ do: 'person', as: 'a', set: { name: 'Priya Nair' } }, { do: 'project', as: 'p', set: { name: 'Site', due: '2027-01-29' } }, { do: 'task', set: { title: 'Site check', project: '$p', owner: '$a', due: '2027-01-04' } }], 'Priya Nair', today).events
const id = seed.find((e) => e.f.title === 'Site check').id
;(async () => {
  const srv = http.createServer((q, r) => { const n = q.url.split(/[?#]/)[0].slice(1) || 'index.html'; r.setHeader('content-type', /css$/.test(n) ? 'text/css' : /js$/.test(n) ? 'text/javascript' : 'text/html'); fs.createReadStream(path.join(app, path.basename(n))).on('error', () => r.end()).pipe(r) }).listen(0)
  const b = await chromium.launch(), errors = [], shot = (p, n) => process.env.SHOTS ? p.screenshot({ path: path.join(process.env.SHOTS, n + '.png') }) : null
  const p = await (await b.newContext({ viewport: { width: 1300, height: 900 } })).newPage()
  p.on('pageerror', (e) => errors.push(String(e)))
  await p.clock.setFixedTime(new Date('2027-01-04T17:00:00Z'))
  await p.addInitScript(fake(seed, []))
  await p.goto('http://localhost:' + srv.address().port + '/#board'); await p.waitForTimeout(250)
  const field = (n, tag) => p.locator('#sheet label', { hasText: n }).locator(tag), toast = () => p.textContent('#toast'), nap = () => p.waitForTimeout(150)
  const now = async () => H.replay(await p.evaluate(() => fake.events()))
  await p.locator('.card', { hasText: 'Site check' }).click()
  assert.equal(await field('Until, if it stops', 'input').count(), 0)
  await field('Repeats', 'select').selectOption('1w'); await nap()
  assert.match(await toast(), /Comes back every week\./)
  const until = field('Until, if it stops', 'input')
  await until.fill('2027-01-11'); await until.press('Enter'); await nap()
  assert.match(await toast(), /every week until Mon Jan 11: 1 more after this one, the last Mon Jan 11/)
  await shot(p, 'repeat')
  await field('Status', 'select').selectOption('done'); await nap()
  assert.match(await toast(), /Comes back Mon Jan 11\./)
  // the finished round is not the last one, so there is nothing to set on it
  assert.equal(await field('Repeats', 'select').count(), 0)
  await field('Status', 'select').selectOption('todo'); await nap()
  assert.match(await toast(), /The next one, Mon Jan 11, is still there as well/)
  await field('Status', 'select').selectOption('done'); await nap()
  // the last one says so, and can go on from there
  await p.click('#sheet .x'); await nap()
  assert.equal((await now()).get(id + '~2').f.ends, '2027-01-11')
  await p.locator('.card', { hasText: 'Site check' }).filter({ hasText: 'Jan 11' }).click()
  await field('Status', 'select').selectOption('done'); await nap()
  assert.match(await toast(), /That was the last one: it was to come back until/)
  assert.equal((await now()).has(id + '~3'), false)
  await until.fill('2027-02-01'); await nap()
  assert.match(await toast(), /Comes back Mon Jan 18\./)
  assert.equal((await now()).get(id + '~3').f.due, '2027-01-18')
  assert.deepEqual(errors, [])
  await b.close(); srv.close()
  console.log('page repeat ok')
})().catch((e) => { console.error(e); process.exit(1) })
