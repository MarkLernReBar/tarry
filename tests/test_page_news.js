/* What the page says of an event, of what a project owner should hear, and of an outside wait. Run: node tests/test_page_news.js (needs Playwright). */
const fs = require('fs'), os = require('os'), path = require('path'), http = require('http'), assert = require('assert'), { execFileSync } = require('child_process')
let chromium
try { ({ chromium } = require('playwright')) } catch { console.log('skipped: Playwright not installed'); process.exit(0) }
const app = path.join(__dirname, '..', 'plugin', 'app'), fake = require('./page.js'), H = require(path.join(app, 'core.js')), today = H.num('2027-01-04')
const steps = [{ do: 'person', as: 'a', set: { name: 'Dana' } }, { do: 'person', as: 'b', set: { name: 'Bev' } }, { do: 'project', as: 'g', set: { name: 'Gala', due: '2027-01-09', owner: '$a' } }, { do: 'task', as: 'd', set: { title: 'Dinner', project: '$g', days: 0, due: '2027-01-09' } },
  { do: 'task', set: { title: 'Thanks', project: '$g', owner: '$b', days: 2, after: ['$d'] } }, { do: 'task', set: { title: 'Print', project: '$g', days: 1 } }]
const seed = H.change([], steps, 'me', today).events
;(async () => {
  const srv = http.createServer((q, r) => { const n = q.url.split(/[?#]/)[0].slice(1) || 'index.html'; r.setHeader('content-type', /css$/.test(n) ? 'text/css' : /js$/.test(n) ? 'text/javascript' : 'text/html'); fs.createReadStream(path.join(app, path.basename(n))).on('error', () => r.end()).pipe(r) }).listen(0)
  const b = await chromium.launch(), errors = []
  const page = async () => { const p = await (await b.newContext({ viewport: { width: 1200, height: 800 } })).newPage(); p.on('pageerror', (e) => errors.push(String(e))); await p.clock.setFixedTime(new Date('2027-01-04T17:00:00Z')); return p }
  let p = await page()
  await p.addInitScript(fake(seed)); await p.goto('http://localhost:' + srv.address().port + '/'); await p.waitForTimeout(250)
  assert.match(await p.textContent('#head'), /Everything lands when promised/) // the thank-you notes come after the day
  assert.equal(await p.locator('.projects .late').count(), 0)
  await p.selectOption('#who', { label: 'Dana' }); await p.waitForTimeout(80)
  assert.match(await p.textContent('#main'), /Also in your project2.*Dinner.*Print/)
  // the page for a sponsor, from the script
  const d = fs.mkdtempSync(path.join(os.tmpdir(), 'tarry-')), T = (c, a, input) => execFileSync(process.platform === 'win32' ? 'python' : 'python3', [path.join(app, '..', 'scripts', 'tarry.py'), c, '--dir', d, ...a], { input })
  T('init', ['--name', 'G']); T('batch', ['--today', '2027-01-04'], JSON.stringify(steps))
  const outside = async (day) => { T('view', ['Gala', '--outside', '--today', day, '--out', path.join(d, 'x.html')]); const q = await page(); await q.goto('file://' + path.join(d, 'x.html')); await q.waitForTimeout(150); if (process.argv[2]) await q.screenshot({ path: process.argv[2] }); return [await q.textContent('#head'), await q.textContent('#sub')] }
  assert.deepEqual(await outside('2027-01-04'), ['Dinner: Sat Jan 9', 'As of Mon, Jan 4.'])
  process.argv.length = 2
  assert.match((await outside('2027-01-11'))[0], /Gala lands \d+ days late/) // the day went by and nobody said it happened
  assert.deepEqual(errors, [])
  await b.close(); srv.close()
  console.log('page news ok')
})().catch((e) => { console.error(e); process.exit(1) })
