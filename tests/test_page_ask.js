/* What a change does, shown before it is saved. Run: node tests/test_page_ask.js (needs Playwright). With --time it measures dragging on plans of 500 and 2,000 tasks. */
const fs = require('fs'), path = require('path'), http = require('http'), assert = require('assert')
let chromium
try { ({ chromium } = require('playwright')) } catch { console.log('skipped: Playwright not installed'); process.exit(0) }
const app = path.join(__dirname, '..', 'plugin', 'app'), fake = require('./page.js'), H = require(path.join(app, 'core.js')), today = H.num('2027-01-04')
const seed = H.change([], [{ do: 'person', as: 'a', set: { name: 'Priya Nair' } }, { do: 'person', as: 'b', set: { name: 'Tom Adeyemi' } }, { do: 'project', as: 'p', set: { name: 'Site', due: '2027-01-29' } },
  { do: 'task', as: 'c', set: { title: 'Copy', project: '$p', owner: '$a', days: 3 } }, { do: 'task', as: 'd', set: { title: 'Design', project: '$p', owner: '$b', days: 4, after: ['$c'] } },
  { do: 'task', as: 'e', set: { title: 'Build', project: '$p', owner: '$b', days: 5, after: ['$d'] } }, { do: 'task', as: 'f', set: { title: 'Testing', project: '$p', owner: '$a', days: 2, after: ['$e'] } },
  { do: 'task', set: { title: 'Go live', project: '$p', days: 0, due: '2027-01-29', after: ['$f'] } }, { do: 'task', set: { title: 'Photos', project: '$p', owner: '$a', days: 2 } }], 'me', today).events
const id = (n) => seed.find((e) => (e.f.title || e.f.name) === n).id
/* Many projects of 25 tasks, in chains, as entries straight into the log. */
function big(n) {
  const out = [], add = (k, id, f) => out.push({ t: '2027-01-02T00:00:00.000000Z', w: 'me', tx: 'big' + ((out.length / 400) | 0), n: out.length % 400, k, id, f })
  for (let i = 0; i < 12; i++) add('person', 'w' + i, { name: 'Person ' + i })
  for (let p = 0; p < n / 25; p++) {
    add('project', 'p' + p, { name: 'Project ' + p, due: '2027-04-01' })
    for (let i = 0; i < 25; i++) add('task', 't' + p + '_' + i, { title: 'Task ' + p + '.' + i, project: 'p' + p, owner: 'w' + ((i + p) % 12), days: 1 + ((i * 7 + p) % 5), ...(i ? { after: ['t' + p + '_' + (i - 1 - (i % 3 === 0 && i > 1)), ...(i > 6 && i % 4 === 0 ? ['t' + p + '_' + (i - 5)] : [])] } : {}) })
  }
  return out
}
;(async () => {
  const srv = http.createServer((q, r) => { const n = q.url.split(/[?#]/)[0].slice(1) || 'index.html'; r.setHeader('content-type', /css$/.test(n) ? 'text/css' : /js$/.test(n) ? 'text/javascript' : 'text/html'); fs.createReadStream(path.join(app, path.basename(n))).on('error', () => r.end()).pipe(r) }).listen(0)
  const url = 'http://localhost:' + srv.address().port + '/', b = await chromium.launch(), errors = []
  const open = async (ev, answers, o = {}, hash = '#timeline') => { const p = await (await b.newContext({ viewport: { width: 1300, height: 1000 }, ...o })).newPage(); p.on('pageerror', (e) => errors.push(e.stack)); await p.clock.setFixedTime(new Date('2027-01-04T17:00:00Z')); await p.addInitScript(fake(ev, answers)); await p.goto(url + hash); await p.waitForTimeout(250); return p }
  const state = (p) => p.evaluate(() => fake.events()).then((e) => H.replay(e)), wrote = (p) => p.evaluate(() => fake.logs.size + fake.base.size), rest = (p, ms = 120) => p.waitForTimeout(ms)
  const lane = (p, n) => p.locator('.lane:not(.head)', { has: p.locator(`[title="${n}"]`) }), bar = (p, n) => lane(p, n).locator('.bar'), shown = (p, s) => p.locator(s).isVisible()
  const DAY = (p) => p.evaluate(() => { const s = document.querySelectorAll('.days span'); return (s[1].offsetLeft - s[0].offsetLeft) / 7 })
  const grab = async (p, n, days, end) => { await bar(p, n).scrollIntoViewIfNeeded(); await rest(p, 260); const q = await bar(p, n).boundingBox(), W = await DAY(p), x = end ? q.x + q.width - 1 : q.x + 5; await p.mouse.move(x, q.y + 9); await p.mouse.down(); await p.mouse.move(x + W * days, q.y + 9, { steps: 6 }); await rest(p) }
  const other = async (p, steps) => { const c = H.change(await p.evaluate(() => fake.events()), steps, 'tom', today); await p.evaluate((e) => fake.push(e), c.events); await rest(p) }

  if (process.argv.includes('--time')) {
    for (const n of [500, 2000]) {
      const p = await open(big(n)); await rest(p, 3000)
      await grab(p, 'Task 0.1', 1)
      const q = await bar(p, 'Task 0.1').boundingBox(), cdp = await p.context().newCDPSession(p)
      await p.evaluate(() => { window.marks = []; const go = (t) => { marks.push(t); window.on = requestAnimationFrame(go) }; go(performance.now()) })
      await cdp.send('Performance.enable'); const busy = async () => Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics.map((m) => [m.name, m.value]))
      const b0 = await busy(), t0 = Date.now(); let i = 0
      while (Date.now() - t0 < 5000) { const k = (i++ % 240) / 240; await p.mouse.move(q.x + 5 + (k < 0.5 ? k : 1 - k) * 700, q.y + 9); await new Promise((r) => setTimeout(r, 6)) }
      const b1 = await busy(), d = await p.evaluate(() => { cancelAnimationFrame(on); return marks.slice(1).map((t, i) => t - marks[i]).sort((a, b) => a - b) }), at = (x) => d[Math.floor(d.length * x)].toFixed(1)
      console.log(n + ' tasks: ' + d.length + ' frames, middle ' + at(0.5) + ' ms, 95th ' + at(0.95) + ' ms, longest ' + d[d.length - 1].toFixed(1) + ' ms; main thread ' + (((b1.TaskDuration - b0.TaskDuration) * 1000) / d.length).toFixed(1) + ' ms a frame. ' + (await p.textContent('#read .big')))
      await p.mouse.move(q.x + 200, q.y + 9); await rest(p, 300)
      const t1 = Date.now(); await p.mouse.up(); await p.waitForSelector('#out .go'); console.log('  letting go: ' + (Date.now() - t1) + ' ms'); await p.close()
    }
    await b.close(); srv.close(); return
  }

  // while dragging: everything that would move shows where it lands, the project too, and nothing is written
  let p = await open(seed), n0 = await wrote(p)
  const land0 = (await p.locator('.land').boundingBox()).x
  await grab(p, 'Copy', 14)
  assert.match(await p.textContent('#read'), /Site lands Thu Feb 4, 6 days after its promise.*Moves 4 other tasks: Design, Build, Testing, Go live/)
  assert.equal(await p.locator('.ghost').count(), 4); assert.match(await p.textContent('.land'), /6 days late/)
  await rest(p, 260); assert.ok((await p.locator('.land').boundingBox()).x > land0 + 20)
  // let go: it breaks a promise, so it waits, and still nothing is written
  await p.mouse.up(); await rest(p, 300)
  assert.equal(await wrote(p), n0)
  assert.match(await p.textContent('#out'), /Not saved yet.*Copy, not before Mon Jan 18.*Site lands Thu Feb 4, 6 days after its promise.*Moves 4 other tasks/); assert.match(await p.textContent('#sub'), /^Not saved yet/)
  assert.equal(await p.locator('.ghost').count(), 4)
  // a click elsewhere, Enter there, another view: it goes on waiting, and the whole page shows it
  await p.mouse.click(640, 300); await p.keyboard.press('Enter'); await p.click('#nav button:has-text("Board")'); await rest(p)
  assert.ok(await shown(p, '#out .go')); assert.equal(await wrote(p), n0); assert.match(await p.textContent('#head'), /6 days late/)
  await p.click('#nav button:has-text("Timeline")')
  // Escape puts it back, and it can be shown again
  await p.keyboard.press('Escape'); await rest(p)
  assert.ok(!(await shown(p, '#out'))); assert.match(await p.textContent('#head'), /Everything lands/); assert.equal(await p.locator('.ghost').count(), 0); assert.equal(await wrote(p), n0)
  await p.click('#toast button'); await rest(p); assert.ok(await shown(p, '#out .go'))
  // a second change joins the first; one save, one entry, one undo
  await grab(p, 'Photos', 2, true); await p.mouse.up(); await rest(p)
  assert.equal(await wrote(p), n0); assert.match(await p.textContent('#out ul'), /Copy, not before Mon Jan 18.*Photos, size 4 days/)
  await p.click('#out .go'); await rest(p)
  assert.equal(await wrote(p), n0 + 1)
  let S = await state(p); assert.deepEqual([S.get(id('Copy')).f.start, S.get(id('Photos')).f.days], ['2027-01-18', 4]); assert.ok(!(await shown(p, '#out')))
  await p.click('#toast button'); await rest(p)
  S = await state(p); assert.deepEqual([S.get(id('Copy')).f.start, S.get(id('Photos')).f.days], [undefined, 2])
  // carried back by hand: nothing is left to save
  n0 = await wrote(p); await grab(p, 'Copy', 14); await p.mouse.up(); await rest(p, 300); await grab(p, 'Copy', -14); await p.mouse.up(); await rest(p)
  assert.ok(!(await shown(p, '#out'))); assert.equal(await wrote(p), n0)
  // small: saved at once, with Undo
  await grab(p, 'Photos', 1, true); await p.mouse.up(); await rest(p)
  assert.equal(await wrote(p), n0 + 1); assert.equal((await state(p)).get(id('Photos')).f.days, 3); assert.ok(!(await shown(p, '#out'))); assert.match(await p.textContent('#toast'), /Undo/)

  // somebody else's change while one waits: new dates, the same field, a deleted task, a link the other way round
  p = await open(seed); await grab(p, 'Copy', 14); await p.mouse.up(); await rest(p)
  await other(p, [{ do: 'set', ref: id('Build'), set: { days: 7 } }])
  assert.match(await p.textContent('#out'), /Site lands Mon Feb 8, 10 days after its promise.*so these dates are new/)
  await other(p, [{ do: 'set', ref: id('Copy'), set: { start: '2027-01-06' } }])
  assert.match(await p.textContent('#out'), /Somebody else just changed Copy too. Save puts yours in its place/)
  n0 = await wrote(p); await p.click('#out .go'); await rest(p); S = await state(p)
  assert.equal(await wrote(p), n0 + 1); assert.deepEqual([S.get(id('Copy')).f.start, S.get(id('Build')).f.days], ['2027-01-18', 7])
  p = await open(seed); await grab(p, 'Copy', 14); await p.mouse.up(); await rest(p)
  await other(p, [{ do: 'delete', ref: id('Copy') }]); assert.ok(!(await shown(p, '#out'))); assert.match(await p.textContent('#toast'), /deleted Copy/); assert.equal((await state(p)).get(id('Copy')).f.start, undefined)
  await grab(p, 'Design', 14); await other(p, [{ do: 'delete', ref: id('Design') }]); assert.ok(!(await shown(p, '#read'))); await p.mouse.up(); await rest(p); assert.equal(await lane(p, 'Design').count(), 0); assert.ok(!(await shown(p, '#out')))
  p = await open(seed); await lane(p, 'Photos').locator('.lab').click(); await p.locator('#sheet input[type=number]').fill('9'); await p.keyboard.press('Enter'); await rest(p) // small
  await p.locator('#sheet select').last().selectOption(id('Go live')); await rest(p); assert.match(await p.textContent('#out'), /Site lands/)
  n0 = await wrote(p); await other(p, [{ do: 'set', ref: id('Copy'), set: { after: [id('Photos')] } }]); assert.match(await p.textContent('#toast'), /the other way round/); assert.ok(!(await shown(p, '#out'))); assert.equal(H.circle(await state(p)).length, 0)
  // and while a bar is still in the hand
  p = await open(seed); await grab(p, 'Copy', 14); await other(p, [{ do: 'set', ref: id('Build'), set: { days: 7 } }]); assert.match(await p.textContent('#read'), /Site lands Mon Feb 8/); await p.keyboard.press('Escape'); await p.mouse.up(); await rest(p); assert.equal(await lane(p, 'Build').count(), 1)

  // the sheet: the same question; the field shows what is asked about. A finished task is a fact and never asked about
  p = await open(seed); n0 = await wrote(p); await lane(p, 'Design').locator('.lab').click(); await p.locator('#sheet input[type=number]').fill('20'); await p.keyboard.press('Enter'); await rest(p)
  assert.equal(await wrote(p), n0); assert.match(await p.textContent('#out'), /Design, size 20 days.*Site lands/); assert.equal(await p.locator('#sheet input[type=number]').inputValue(), '20')
  await p.fill('#sheet [aria-label="Write a note"]', 'The tiles are late'); await p.locator('#sheet .x').focus(); await rest(p); assert.equal(await wrote(p), n0 + 1) // a note is just a note
  await p.keyboard.press('Escape'); await rest(p); assert.equal(await p.locator('#sheet input[type=number]').inputValue(), '4'); assert.ok(await shown(p, '#sheet'))
  assert.equal(H.live(await state(p), 'note').length, 1); await p.keyboard.press('Escape'); assert.ok(!(await shown(p, '#sheet')))
  await p.evaluate(() => (location.hash = 'today')); await rest(p); await p.click('[aria-label="Finish Copy"]'); await rest(p); assert.equal((await state(p)).get(id('Copy')).f.status, 'done'); assert.ok(!(await shown(p, '#out')))
  // a save that fails is offered again
  p = await open(seed); await grab(p, 'Copy', 14); await p.mouse.up(); await rest(p); await p.evaluate(() => fake.fail('quota_exceeded')); await p.click('#out .go'); await rest(p); assert.match(await p.textContent('#toast'), /Not saved/)
  await p.evaluate(() => fake.fail(false)); await p.click('#toast button:has-text("Try again")'); await rest(p); assert.equal((await state(p)).get(id('Copy')).f.start, '2027-01-18')

  // the box: shown on the timeline, a second thought takes its place, a question leaves it waiting
  p = await open(seed, [{ say: 'Adding it.', steps: [{ do: 'task', set: { title: 'Legal', project: id('Site'), days: 2 } }] }, { say: 'Five, then.', steps: [{ do: 'task', set: { title: 'Legal', project: id('Site'), days: 5 } }] }, { say: 'It rests on Build.', steps: [] }, { error: { code: 'rate_limited' } }])
  n0 = await wrote(p); const say = async (t) => { await p.fill('#say', t); await p.press('#say', 'Enter'); await rest(p, 200) }
  await say('Legal needs two days'); assert.match(await p.textContent('#out'), /Adding it.*New task: Legal.*size 2 days/s); assert.equal(await lane(p, 'Legal').count(), 1)
  await say('make it five'); assert.match(await p.textContent('#out'), /size 5 days/); assert.equal(await lane(p, 'Legal').count(), 1)
  await say('what does it rest on?'); assert.match(await p.textContent('#out'), /It rests on Build.*Not saved yet/s); await say('again'); assert.match(await p.textContent('#out'), /busy.*Not saved yet/s)
  assert.equal(await wrote(p), n0); await p.click('#out .go'); await rest(p); assert.equal(await wrote(p), n0 + 1); assert.equal(H.live(await state(p), 'task').filter((t) => t.f.title === 'Legal').length, 1)

  // keys alone: arrows move, Enter lets go, Enter again saves; Escape and leaving never save. No motion when none is wanted
  p = await open(seed, [], { reducedMotion: 'reduce' }); n0 = await wrote(p); const lab = lane(p, 'Copy').locator('.lab')
  assert.match(await bar(p, 'Copy').evaluate((e) => getComputedStyle(e).transitionProperty + getComputedStyle(e).transitionDuration), /none|0s/)
  await lab.focus(); for (let i = 0; i < 14; i++) await p.keyboard.press('ArrowRight'); await rest(p)
  assert.match(await p.textContent('#read'), /Site lands Thu Feb 4.*Enter to let go/); assert.equal(await p.locator('.ghost').count(), 4)
  await p.keyboard.press('Escape'); await rest(p); assert.ok(!(await shown(p, '#read'))); assert.equal(await p.evaluate(() => document.activeElement.title), 'Copy')
  for (let i = 0; i < 14; i++) await p.keyboard.press('ArrowRight'); await p.keyboard.press('Enter'); await rest(p)
  assert.equal(await wrote(p), n0); assert.equal(await p.evaluate(() => document.activeElement.textContent), 'Save'); await p.keyboard.press('Enter'); await rest(p)
  assert.equal(await wrote(p), n0 + 1); assert.equal((await state(p)).get(id('Copy')).f.start, '2027-01-18'); assert.equal(await p.evaluate(() => document.activeElement.title), 'Copy')
  await lane(p, 'Photos').locator('.lab').focus(); await p.keyboard.press('Shift+ArrowRight'); await p.keyboard.press('Tab'); await rest(p); assert.equal(await wrote(p), n0 + 1); assert.match(await p.textContent('#out'), /Photos, size 3 days.*No other dates move/)

  // by finger, on a phone: hold, then drag. A swipe only scrolls, a tap opens
  p = await open(seed, [], { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }); n0 = await wrote(p); await bar(p, 'Copy').scrollIntoViewIfNeeded(); await p.evaluate(() => scrollTo(0, 420)); await rest(p)
  const cdp = await p.context().newCDPSession(p), W = await DAY(p); let q = await bar(p, 'Copy').boundingBox()
  const touch = (type, x, y = q.y + 9) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] })
  await touch('touchStart', q.x + 9); for (let i = 1; i < 6; i++) await touch('touchMove', q.x + 9 + i * 20); await touch('touchEnd'); await rest(p, 400); assert.ok(!(await shown(p, '#read'))); assert.ok(!(await shown(p, '#sheet'))); assert.equal(await wrote(p), n0)
  await p.evaluate(() => { const t = document.querySelector('.tl'); t.scrollLeft = t.dataset.at }); await rest(p); q = await bar(p, 'Copy').boundingBox()
  await touch('touchStart', q.x + 9); await rest(p, 450); for (let i = 1; i <= 8; i++) await touch('touchMove', q.x + 9 + i * W); await rest(p)
  const s0 = await p.evaluate(() => document.querySelector('.tl').scrollLeft); assert.match(await p.textContent('#read'), /Moves 3|Moves 4/); await touch('touchMove', 386); await rest(p, 500); assert.ok((await p.evaluate(() => document.querySelector('.tl').scrollLeft)) > s0, 'scrolls at the edge')
  await touch('touchEnd'); await rest(p, 300); assert.equal(await wrote(p), n0); assert.match(await p.textContent('#out'), /days after its promise/); assert.ok((await p.evaluate(() => document.documentElement.scrollWidth)) <= 390)
  await p.locator('#out .btn:not(.go)').tap(); await rest(p); assert.ok(!(await shown(p, '#out'))); assert.equal(await wrote(p), n0)
  await bar(p, 'Copy').scrollIntoViewIfNeeded(); await bar(p, 'Copy').tap(); await rest(p); assert.ok(await shown(p, '#sheet'))
  await p.locator('#sheet input[type=number]').fill('20'); await p.locator('#sheet input[type=number]').press('Enter'); await rest(p); await p.locator('#out .go').tap(); await rest(p); assert.equal((await state(p)).get(id('Copy')).f.days, 20) // reachable over the sheet

  assert.deepEqual(errors, [])
  await b.close(); srv.close(); console.log('page ask ok')
})().catch((e) => { console.error(e); process.exit(1) })
