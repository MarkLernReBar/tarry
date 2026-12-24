/* Several people on one task, on the live page: the field, the card, one's own list, the box and People. Run: node tests/test_page_helpers.js (needs Playwright). SHOTS=folder keeps pictures. */
const fs = require('fs'), path = require('path'), http = require('http'), assert = require('assert')
let chromium
try { ({ chromium } = require('playwright')) } catch { console.log('skipped: Playwright not installed'); process.exit(0) }
const app = path.join(__dirname, '..', 'plugin', 'app'), fake = require('./page.js'), H = require(path.join(app, 'core.js')), today = H.num('2027-01-04')
const seed = H.change([], [{ do: 'person', as: 'a', set: { name: 'Priya Nair' } }, { do: 'person', as: 'b', set: { name: 'Tom Adeyemi' } }, { do: 'person', as: 'c', set: { name: 'Lena Fox', off: [['2027-01-07', '2027-01-08']] } }, { do: 'person', set: { name: 'Joel Nim', gone: '2026-12-31' } },
  { do: 'project', as: 'p', set: { name: 'Site', due: '2027-01-29' } }, { do: 'task', set: { title: 'Copy', project: '$p', owner: '$a', days: 5 } }, { do: 'task', set: { title: 'Build', project: '$p', owner: '$b', days: 5 } }, { do: 'task', set: { title: 'Idea', owner: '$b', days: 9 } }], 'me', today).events
const id = (n) => seed.find((e) => (e.f.title || e.f.name || '').startsWith(n)).id
;(async () => {
  const srv = http.createServer((q, r) => { const n = q.url.split(/[?#]/)[0].slice(1) || 'index.html'; r.setHeader('content-type', /css$/.test(n) ? 'text/css' : /js$/.test(n) ? 'text/javascript' : 'text/html'); fs.createReadStream(path.join(app, path.basename(n))).on('error', () => r.end()).pipe(r) }).listen(0)
  const b = await chromium.launch(), errors = [], shot = (p, n) => process.env.SHOTS ? p.screenshot({ path: path.join(process.env.SHOTS, n + '.png') }) : null
  const p = await (await b.newContext({ viewport: { width: 1300, height: 900 } })).newPage()
  p.on('pageerror', (e) => errors.push(String(e)))
  await p.clock.setFixedTime(new Date('2027-01-04T17:00:00Z'))
  await p.addInitScript(fake(seed, [{ say: 'Priya helps too.', steps: [{ do: 'set', ref: id('Build'), set: { with: [id('Lena') + ' 50%', id('Priya')] } }] }]))
  await p.goto('http://localhost:' + srv.address().port + '/#board'); await p.waitForTimeout(250)
  const crew = async () => H.replay(await p.evaluate(() => fake.events())).get(id('Build')).f.with, card = p.locator('.card', { hasText: 'Build' })
  await card.click()
  const f = p.locator('#sheet label', { hasText: 'Helping' }).locator('input')
  await f.fill('Zed'); await f.press('Enter'); await p.waitForTimeout(100)
  assert.match(await p.textContent('#toast'), /Nobody is called Zed here/); assert.equal(await crew(), undefined)
  await f.fill('lena, priya 25%'); await f.press('Enter'); await p.waitForTimeout(100)
  assert.deepEqual(await crew(), [[id('Lena'), 100], [id('Priya'), 25]])
  assert.equal(await f.inputValue(), 'Lena Fox; Priya Nair 25%')
  assert.match(await p.textContent('#sheet'), /Lena Fox is there for 3 of its 5 days\. The date doesn't move for it/)
  await shot(p, 'helping')
  await p.keyboard.press('Escape')
  assert.match(await card.textContent(), /Tom Adeyemi with Lena Fox and Priya Nair 25%/)
  // the box
  await p.fill('#say', 'priya helps with the build, lena half days'); await p.press('#say', 'Enter'); await p.waitForSelector('#out .go')
  assert.match(await p.textContent('#out'), /Build, helped by Lena Fox 50%, Priya Nair/)
  assert.match(await p.evaluate(() => fake.asked[0][0].content), new RegExp('"with":\\["' + id('Lena') + '","' + id('Priya') + ' 25%"\\]'))
  await p.click('#out .go'); await p.waitForTimeout(100)
  assert.deepEqual(await crew(), [[id('Lena'), 50], [id('Priya'), 100]])
  // People: her help is counted, work with no date stands apart, and whoever left isn't there
  await p.evaluate(() => (location.hash = 'people')); await p.waitForTimeout(100)
  const people = await p.textContent('main')
  assert.match(people, /Priya Nair.*10 of 5/); assert.match(people, /Lena Fox.*1\.5 of 3/); assert.match(people, /Tom Adeyemi.*and 9 days of work with no date5 of 5/); assert.doesNotMatch(people, /Joel/)
  await shot(p, 'people')
  // her own list has what she helps with, and says whose it is
  const me = p.locator('header select').last()
  await me.selectOption({ label: 'Lena Fox' }); await p.evaluate(() => (location.hash = 'today')); await p.waitForTimeout(100)
  assert.match(await p.textContent('main'), /Build.*Tom Adeyemi with/); assert.doesNotMatch(await p.textContent('main'), /Copy/)
  await shot(p, 'mine')
  assert.deepEqual(errors, [])
  await b.close(); srv.close(); console.log('page helpers ok')
})().catch((e) => { console.error(e); process.exit(1) })
