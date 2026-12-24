/* How the live page holds up in use: keyboard, phone, double clicks, lost connections, odd names. Run: node tests/test_page_page.js (needs Playwright). */
const fs = require('fs'), path = require('path'), http = require('http'), assert = require('assert')
let chromium
try { ({ chromium } = require('playwright')) } catch { console.log('skipped: Playwright not installed'); process.exit(0) }
const app = process.env.TARRY_APP || path.join(__dirname, '..', 'plugin', 'app'), fake = require('./page.js'), H = require(path.join(app, 'core.js')), today = H.num('2027-01-04')
const make = (steps) => H.change([], steps, 'me', today).events
const seed = make([{ do: 'person', as: 'a', set: { name: 'Priya Nair' } }, { do: 'person', as: 'b', set: { name: 'Tom Adeyemi' } }, { do: 'project', as: 'p', set: { name: 'Site', due: '2027-01-29' } }, { do: 'task', as: 'x', set: { title: 'Copy', project: '$p', owner: '$a', days: 5 } },
  { do: 'task', as: 'y', set: { title: 'Build', project: '$p', owner: '$b', days: 8, after: ['$x'] } }, { do: 'task', as: 'z', set: { title: 'Go live', project: '$p', days: 0, due: '2027-01-29', after: ['$y'] } }, { do: 'task', set: { title: 'Photos', project: '$p', owner: '$b', days: 2 } }, { do: 'task', set: { title: 'Menu', project: '$p', owner: '$b' } }])
const id = (n) => seed.find((e) => (e.f.title || e.f.name || '').startsWith(n)).id
const phone = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }
;(async () => {
  const srv = http.createServer((q, r) => { const n = q.url.split(/[?#]/)[0].slice(1) || 'index.html'; r.setHeader('content-type', /css$/.test(n) ? 'text/css' : /js$/.test(n) ? 'text/javascript' : 'text/html'); fs.createReadStream(path.join(app, path.basename(n))).on('error', () => r.end()).pipe(r) }).listen(0)
  const url = 'http://localhost:' + srv.address().port + '/', b = await chromium.launch(), errors = [], bad = []
  const open = async (init, hash = '', o = {}) => { const c = await b.newContext({ viewport: { width: 1300, height: 900 }, ...o }), p = await c.newPage(); p.setDefaultTimeout(5000); p.on('pageerror', (e) => errors.push(String(e))); p.on('dialog', (d) => d.accept()); await p.clock.setFixedTime(new Date('2027-01-04T17:00:00Z')); await p.addInitScript(init); await p.goto(url + hash); await p.waitForTimeout(200); return p }
  const state = (p) => p.evaluate(() => fake.events()).then((e) => H.replay(e)), get = async (p, n) => (await state(p)).get(id(n)).f, done = async (p) => H.live(await state(p), 'task').filter((t) => t.f.status === 'done').length
  const nap = (p, n = 80) => p.waitForTimeout(n), sheet = async (p, n) => { await p.evaluate(() => (location.hash = 'timeline')); await nap(p); await p.locator('.lane .lab', { hasText: n }).click(); await nap(p) }
  const on = (p) => p.evaluate(() => { const a = document.activeElement; return a === document.body ? 'nothing' : a.getAttribute('aria-label') || (a.closest('label') || a).firstChild.textContent })
  const field = (p, name) => p.locator('#sheet label', { hasText: name }).locator('input,select'), size = (p) => p.locator('#sheet input[type=number]')
  const check = async (name, fn) => { try { await fn() } catch (e) { bad.push(name); console.error('FAILED ' + name + '\n  ' + String(e.message).split('\n').slice(0, 6).join('\n  ')) } finally { for (const c of b.contexts()) await c.close() } }

  await check('a date typed on the keyboard is saved when it is whole, and an old one survives being typed over', async () => {
    const p = await open(fake(seed)); await sheet(p, 'Build')
    await field(p, 'Promised').focus(); await p.keyboard.type('02152027', { delay: 20 }); await p.keyboard.press('Enter'); await nap(p)
    assert.match(await p.textContent('#out'), /Build, promised Mon Feb 15.*Site lands/); await p.keyboard.press('Enter'); await nap(p) // it breaks the promise on the project, so it waits for Save
    assert.equal((await get(p, 'Build')).due, '2027-02-15')
    await p.keyboard.press('Escape'); await sheet(p, 'Go live')
    await field(p, 'Promised').focus(); await p.keyboard.type('02', { delay: 20 }); await nap(p)
    assert.equal((await get(p, 'Go live')).due, '2027-01-29')
    await p.keyboard.press('Escape'); await nap(p)
    assert.equal((await get(p, 'Go live')).due, '2027-01-29')
  })
  await check('arrow keys in a list and in a number save once, at the end', async () => {
    const p = await open(fake(seed)); await sheet(p, 'Copy'); const n = await p.evaluate(() => fake.logs.size)
    await field(p, 'Status').focus(); for (let i = 0; i < 3; i++) await p.keyboard.press('ArrowDown'); await p.keyboard.press('ArrowUp')
    await p.keyboard.press('Tab'); await nap(p)
    assert.equal((await get(p, 'Copy')).status, 'waiting'); assert.equal(await p.evaluate(() => fake.logs.size), n + 1); assert.equal(await on(p), 'Owner')
    await size(p).focus(); for (let i = 0; i < 3; i++) await p.keyboard.press('ArrowUp'); await p.keyboard.press('Tab'); await nap(p)
    assert.equal((await get(p, 'Copy')).days, 8); assert.equal(await p.evaluate(() => fake.logs.size), n + 2)
  })
  await check('a number that is not one changes nothing and says so', async () => {
    const p = await open(fake(seed)); await sheet(p, 'Copy')
    for (const [v, say] of [['1e', /isn't a number/], ['-4', /from 0 to 2000/], ['99999', /from 0 to 2000/]]) { await size(p).focus(); await p.keyboard.press('Control+A'); await p.keyboard.type(v); await p.keyboard.press('Tab'); await nap(p); assert.equal((await get(p, 'Copy')).days, 5); assert.match(await p.textContent('#toast'), say); assert.equal(await size(p).inputValue(), '5') }
  })
  await check('the click that leaves a field still does what it was for', async () => {
    const p = await open(fake(seed)); await sheet(p, 'Copy')
    await p.locator('#sheet textarea').last().click(); await p.keyboard.type('Ask Tom'); await p.locator('#sheet .x').click(); await nap(p)
    assert.ok(await p.locator('#sheet').isHidden()); assert.equal(H.live(await state(p), 'note').length, 1)
    await sheet(p, 'Copy'); await p.locator('#sheet .t').click(); await p.keyboard.type(' text'); await p.locator('#nav button', { hasText: 'Board' }).click(); await nap(p)
    assert.match(p.url(), /#board/); assert.match((await get(p, 'Copy')).title, /text/)
  })
  await check('a double click is one click', async () => {
    let p = await open(fake(seed), '#today'); await p.locator('.tick').first().dblclick(); await nap(p); assert.equal(await done(p), 1)
    await p.locator('.add').dblclick(); await nap(p); assert.equal(H.live(await state(p), 'task').filter((t) => t.f.title === 'New task').length, 1)
    p = await open(fake(seed), '#today', phone); const q = await p.locator('.tick').first().boundingBox(); for (let i = 0; i < 2; i++) await p.touchscreen.tap(q.x + 12, q.y + 12); await nap(p); assert.equal(await done(p), 1)
  })
  await check('the keyboard keeps its place', async () => {
    const p = await open(fake(seed), '#today')
    await p.locator('#nav button').nth(2).focus(); await p.keyboard.press('Enter'); await nap(p); assert.equal(await on(p), 'Board')
    await p.locator('#nav button').nth(0).focus(); await p.keyboard.press('Enter'); await nap(p)
    await p.locator('.tick').first().focus(); await p.keyboard.press('Enter'); await nap(p); assert.match(await on(p), /^Finish /)
    await p.locator('.open', { hasText: 'Photos' }).first().focus(); await p.keyboard.press('Enter'); await nap(p); assert.equal(await on(p), 'Close')
    assert.equal(await p.locator('#sheet').getAttribute('aria-label'), 'Photos'); await p.keyboard.press('Escape'); await nap(p); assert.equal(await on(p), 'Photos')
    await p.evaluate((e) => fake.push(e), H.change(seed, [{ do: 'task', set: { title: 'From Tom' } }], 'tom', today).events); await nap(p); assert.equal(await on(p), 'Photos')
  })
  await check('nothing done while the connection is down is lost', async () => {
    const p = await open(fake(seed), '#today'); await p.evaluate(() => fake.fail('unavailable'))
    for (let i = 0; i < 2; i++) { await p.locator('.tick').first().click(); await nap(p, 600) }
    await nap(p, 9000); assert.match(await p.textContent('#toast'), /2 changes are not saved/); assert.equal(await done(p), 0)
    await p.evaluate(() => { fake.fail(false); dispatchEvent(new Event('online')) }); await nap(p, 200)
    assert.equal(await done(p), 2); assert.match(await p.textContent('#toast'), /All 2 changes saved/)
  })
  await check('a new task and its name are saved in that order, or not at all', async () => {
    const p = await open(fake(seed), '#today'); await p.evaluate(() => fake.fail('unavailable', 3))
    await p.locator('.add').click(); await p.keyboard.type('Order the tiles'); await p.keyboard.press('Enter'); await nap(p, 5000)
    assert.ok(H.live(await state(p), 'task').every((t) => t.f.title)); await p.locator('#toast button', { hasText: 'Try again' }).click(); await nap(p, 200)
    assert.deepEqual(H.live(await state(p), 'task').map((t) => t.f.title).filter((n) => !seed.some((e) => e.f.title === n)), ['Order the tiles'])
  })
  await check('a save that hangs says so', async () => {
    const p = await open(fake(seed) + ';{const o=claude.use;claude.use=async n=>{const d=await o(n);return n==="db"?{collection:d.collection,doc:()=>({set:()=>new Promise(()=>{})})}:d}}', '#today')
    await p.locator('.tick').first().click(); await nap(p, 6300); assert.ok(await p.locator('#toast').isVisible()); assert.match(await p.textContent('#toast'), /Still saving/)
  })
  await check('words in the box stay until there is an answer that can be used', async () => {
    const p = await open(fake(seed, [{ say: 'x', steps: [null] }, 'text', null, { say: { a: 1 } }, { say: 'x', steps: [{ do: 'set', ref: id('Copy'), set: { days: '5' } }] }, { say: 'Added.', steps: [{ do: 'task', set: { title: '<b onclick=x>x</b>' } }] }]), '#today')
    for (let i = 0; i < 5; i++) { await p.fill('#say', 'words ' + i); await p.press('#say', 'Enter'); await nap(p); assert.equal(await p.inputValue('#say'), 'words ' + i); assert.match(await p.textContent('#out'), /still in the box/) }
    await p.reload(); await nap(p, 200); assert.equal(await p.inputValue('#say'), 'words 4')
  })
  await check('a slow answer can be stopped, and does not eat what was typed since', async () => {
    const p = await open(fake(seed) + ';{const o=claude.use;claude.use=async n=>n==="sample"?{json:()=>new Promise(r=>window.answer=r)}:o(n)}', '#today')
    await p.fill('#say', 'first'); await p.press('#say', 'Enter'); await nap(p); await p.fill('#say', 'second'); await p.evaluate(() => answer({ say: 'Yes', steps: [] })); await nap(p); assert.equal(await p.inputValue('#say'), 'second')
    await p.press('#say', 'Enter'); await nap(p); await p.locator('#out button', { hasText: 'Stop' }).click(); await p.evaluate(() => answer({ say: 'Too late', steps: [] })); await nap(p)
    assert.ok(await p.locator('#out').isHidden()); assert.equal(await p.inputValue('#say'), 'second'); assert.ok(await p.locator('#go').isEnabled())
  })
  await check('the back button goes back, and closes a task first', async () => {
    const p = await open(fake(seed), '#today', phone); await p.locator('#nav button', { hasText: 'Board' }).tap(); await p.locator('.card').first().tap(); await nap(p)
    await p.locator('#sheet textarea').last().fill('Typed, then back'); await p.goBack(); await nap(p)
    assert.ok(await p.locator('#sheet').isHidden()); assert.match(p.url(), /#board/); assert.equal(H.live(await state(p), 'note').length, 1)
    await p.goForward(); await nap(p); assert.ok(await p.locator('#sheet').isVisible()); await p.goBack(); await nap(p); await p.goBack(); await nap(p); assert.match(p.url(), /#today/)
  })
  await check('a half written note is there after a reload', async () => {
    const p = await open(fake(seed), '#board'); await p.locator('.card').first().click(); await p.locator('#sheet textarea').last().click(); await p.keyboard.type('Half a no'); await p.reload(); await nap(p, 250)
    assert.ok(await p.locator('#sheet').isVisible()); assert.equal(await p.locator('#sheet textarea').last().inputValue(), 'Half a no')
  })
  await check('the place in the board and an opened list survive a change by somebody else', async () => {
    let p = await open(fake(seed), '#board', phone); const push = (p) => p.evaluate((e) => fake.push(e), H.change(seed, [{ do: 'task', set: { title: 'From Tom' } }], 'tom', today).events), at = () => p.evaluate(() => document.querySelector('.board').scrollLeft)
    await p.evaluate(() => (document.querySelector('.board').scrollLeft = 600)); await nap(p, 300); const x = await at(); await push(p); await nap(p); assert.ok(x > 300); assert.equal(await at(), x)
    const many = make(Array.from({ length: 30 }, (_, i) => ({ do: 'task', set: { title: 'Task ' + i, days: 1 } })))
    p = await open(fake(many), '#today'); await p.locator('.more').first().click(); const n = await p.locator('.row').count(); await p.locator('.tick').nth(12).click(); await nap(p); assert.ok((await p.locator('.row').count()) > n - 4)
  })
  await check('a bar follows the pointer while the timeline scrolls', async () => {
    const p = await open(fake(make([{ do: 'task', as: 'a', set: { title: 'First', days: 5 } }, { do: 'task', set: { title: 'Second', days: 200, after: ['$a'] } }])), '#timeline'), bar = p.locator('.lane', { hasText: 'First' }).locator('.bar'), q = await bar.boundingBox(), t = await p.locator('.tl').boundingBox()
    await p.mouse.move(q.x + 10, q.y + 9); await p.mouse.down(); await p.mouse.move(q.x + 90, q.y + 9, { steps: 3 }); await p.mouse.wheel(260, 0); await nap(p, 300)
    assert.ok(Math.abs((await bar.boundingBox()).x + 10 - (q.x + 90)) < 45); await p.mouse.move(t.x + t.width - 8, q.y + 9, { steps: 3 }); await nap(p, 500); assert.ok((await p.evaluate(() => document.querySelector('.tl').scrollLeft)) > 330)
    await p.keyboard.press('Escape'); await p.mouse.up()
  })
  await check('long and right to left names leave the news in sight, and the headline is true', async () => {
    const long = 'Agree the terms with the landlord, the insurers and all fourteen tenants before anybody signs '.repeat(3)
    let p = await open(fake(make([{ do: 'project', as: 'p', set: { name: long, due: '2027-01-05' } }, { do: 'task', set: { title: 'W'.repeat(200), project: '$p', days: 9 } }])), '#today', phone)
    assert.match(await p.textContent('#head'), /lands \d+ days late$/); assert.ok((await p.locator('.band').boundingBox()).height < 420)
    assert.ok(await p.evaluate(() => [...document.querySelectorAll('.band *, .row *')].every((e) => e.className === 'tick' || e.scrollWidth <= e.clientWidth + 1 || getComputedStyle(e).display === 'inline')))
    p = await open(fake(make([{ do: 'person', as: 'a', set: { name: 'נועה לוי' } }, { do: 'task', set: { title: 'כתיבה', owner: '$a', days: 1 } }])), '#today'); assert.match(await p.textContent('.row small'), /\u2068נועה לוי\u2069/)
    await p.locator('.row .open').first().click(); assert.equal(await p.inputValue('#sheet .t'), 'כתיבה')
    p = await open(fake(make([{ do: 'project', as: 'p', set: { name: 'Old', due: '2027-01-08' } }, { do: 'task', set: { title: 'Wrote it', project: '$p', status: 'done' } }]))); assert.match(await p.textContent('#head'), /Everything here is done/)
    p = await open(fake(make([{ do: 'task', set: { title: 'Order the tiles', days: 2 } }]))); assert.match(await p.textContent('#head'), /Order the tiles lands tomorrow/)
    p = await open(fake(seed), '#today'); await p.selectOption('#who', { label: 'Tom Adeyemi' }); assert.match(await p.textContent('main'), /No size or date yet.*Menu/)
  })
  await check('everything to press on a phone is at least 44 by 44, and a task covers what is behind it', async () => {
    const p = await open(fake(seed), '#today', phone)
    for (const v of ['today', 'timeline', 'board', 'people', 'sheet']) {
      if (v === 'sheet') { await sheet(p, 'Build'); assert.ok(await p.evaluate(() => document.getElementById('main').inert)) } else { await p.evaluate((v) => (location.hash = v), v); await nap(p) }
      const small = await p.evaluate(() => [...document.querySelectorAll('button, select, input, textarea')].filter((e) => e.offsetParent && !e.closest('[inert]')).filter((e) => { const r = e.getBoundingClientRect(), more = e.className === 'tick' ? 22 : 0; return r.height + more < 43.5 || r.width + more < 43.5 }).map((e) => e.className + ' ' + e.textContent.slice(0, 20)))
      assert.deepEqual(small, [], v)
    }
    await p.locator('#sheet .x').tap(); assert.ok(!(await p.evaluate(() => document.getElementById('main').inert)))
  })
  await check('a page left open past midnight moves on as soon as it is looked at', async () => {
    const p = await open(fake(seed), '#today'); await p.clock.setFixedTime(new Date('2027-01-06T17:00:00Z')); await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange'))); await nap(p); assert.match(await p.textContent('.row em'), /Jan 12|tomorrow|Jan 7/)
  })
  assert.deepEqual(errors, [])
  await b.close(); srv.close()
  if (bad.length) { console.error(bad.length + ' failed'); process.exit(1) }
  console.log('page use ok')
})().catch((e) => { console.error(e); process.exit(1) })
