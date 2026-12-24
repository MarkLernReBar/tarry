/* A change that waits for Save, together with everything else the live page does: failed saves, gaps, statuses of their own, a finger, a second person, the box. Run: node tests/test_page_together.js (needs Playwright). SHOTS=folder keeps pictures. */
const fs = require('fs'), path = require('path'), http = require('http'), assert = require('assert')
let chromium
try { ({ chromium } = require('playwright')) } catch { console.log('skipped: Playwright not installed'); process.exit(0) }
const app = process.env.TARRY_APP || path.join(__dirname, '..', 'plugin', 'app'), fake = require('./page.js'), H = require(path.join(app, 'core.js')), today = H.num('2027-01-04')
const base = H.change([], [{ do: 'person', as: 'a', set: { name: 'Priya Nair' } }, { do: 'person', as: 'b', set: { name: 'Tom Adeyemi' } }, { do: 'project', as: 'p', set: { name: 'House', due: '2027-01-29' } },
  { do: 'task', as: 'c', set: { title: 'Plaster', project: '$p', owner: '$a', days: 3 } }, { do: 'task', as: 'd', set: { title: 'Paint', project: '$p', owner: '$b', days: 4, after: ['$c +2 calendar days'] } },
  { do: 'task', as: 'e', set: { title: 'Kitchen', project: '$p', owner: '$b', days: 5, after: ['$d'] } }, { do: 'task', as: 'f', set: { title: 'Snag list', project: '$p', owner: '$a', days: 2, after: ['$e'] } },
  { do: 'task', set: { title: 'Survey', project: '$p', owner: '$a', days: 2, after: ['$c start +5d'] } }, { do: 'task', set: { title: 'Photos', project: '$p', owner: '$a', days: 2 } }], 'me', today).events
const seed = [...base, { t: H.stamp(base), w: 'me', tx: 'txs', n: 0, k: 'plan', id: 'plan', f: { name: 'Fernhill', 'status:w_rev': ['In review', 'doing', 2.5], 'status:w_cli': ['With client', 'waiting', 2.7] } }]
const id = (n) => seed.find((e) => (e.f.title || e.f.name) === n).id, gap = 'gap:' + id('Plaster')
const phone = { viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true }
;(async () => {
  const srv = http.createServer((q, r) => { const n = q.url.split(/[?#]/)[0].slice(1) || 'index.html'; r.setHeader('content-type', /css$/.test(n) ? 'text/css' : /js$/.test(n) ? 'text/javascript' : 'text/html'); fs.createReadStream(path.join(app, path.basename(n))).on('error', () => r.end()).pipe(r) }).listen(0)
  const url = 'http://localhost:' + srv.address().port + '/', b = await chromium.launch(), errors = [], bad = [], asked = []
  const open = async (init, hash = '#timeline', o = {}) => { const p = await (await b.newContext({ viewport: { width: 1300, height: 1000 }, ...o })).newPage(); p.setDefaultTimeout(5000); p.on('pageerror', (e) => errors.push(e.stack)); p.on('dialog', (d) => { asked.push(d.type()); d.accept() }); await p.clock.setFixedTime(new Date('2027-01-04T17:00:00Z')); await p.addInitScript(typeof init === 'string' ? init : fake(init || seed)); await p.goto(url + hash); await p.waitForTimeout(250); return p }
  const state = (p) => p.evaluate(() => fake.events()).then((e) => H.replay(e)), get = async (p, n) => (await state(p)).get(id(n)).f, wrote = (p) => p.evaluate(() => fake.logs.size), rest = (p, ms = 120) => p.waitForTimeout(ms)
  const lane = (p, n) => p.locator('.lane:not(.head)', { has: p.locator(`[title="${n}"]`) }), bar = (p, n) => lane(p, n).locator('.bar'), out = (p) => p.textContent('#out'), shown = (p, s) => p.locator(s).isVisible(), card = (p, n) => p.locator('.card', { hasText: n }), col = (p, n) => p.locator('.stack[aria-label="' + n + '"]')
  const DAY = (p) => p.evaluate(() => { const s = document.querySelectorAll('.days span'); return (s[1].offsetLeft - s[0].offsetLeft) / 7 })
  const grab = async (p, n, days) => { await rest(p, 260); const q = await bar(p, n).boundingBox(), W = await DAY(p); await p.mouse.move(q.x + 5, q.y + 9); await p.mouse.down(); await p.mouse.move(q.x + 5 + W * days, q.y + 9, { steps: 6 }); await rest(p) }
  const wait = async (p) => { await grab(p, 'Plaster', 14); await p.mouse.up(); await rest(p); assert.ok(await shown(p, '#out .go')) }
  const other = async (p, steps) => { const c = H.change(await p.evaluate(() => fake.events()), steps, 'tom', today); await p.evaluate((e) => fake.push(e), c.events); await rest(p) }
  const shot = (p, n) => process.env.SHOTS ? p.screenshot({ path: path.join(process.env.SHOTS, n + '.png') }) : null, save = async (p) => { await p.click('#out .go'); await rest(p) }
  const fingers = async (p) => { const c = await p.context().newCDPSession(p); return (type, x, y) => c.send('Input.dispatchTouchEvent', { type, touchPoints: type === 'touchEnd' ? [] : [{ x, y }] }) }
  const check = async (name, fn) => { try { await fn() } catch (e) { bad.push(name); console.error('FAILED ' + name + '\n  ' + String(e.stack).split('\n').slice(0, 12).join('\n  ')) } finally { for (const c of b.contexts()) await c.close() } }

  await check('a change waits while an earlier save has failed: neither is lost, and the retried one is not somebody else\'s', async () => {
    const p = await open(); await p.evaluate(() => fake.fail('quota_exceeded'))
    await lane(p, 'Photos').locator('.lab').click(); await p.locator('#sheet .t').fill('Pictures'); await p.keyboard.press('Enter'); await rest(p); await p.keyboard.press('Escape'); await rest(p)
    assert.match(await p.textContent('#toast'), /Not saved/); await wait(p); assert.match(await p.textContent('#toast'), /Not saved.*Try again/); await shot(p, 'failed')
    // the change that waits is put back and shown again; the failed one is still offered
    await p.keyboard.press('Escape'); await rest(p); await p.click('#toast button:has-text("Show it again")'); await rest(p); assert.ok(await shown(p, '#out .go')); assert.match(await p.textContent('#toast'), /Not saved.*Try again/); assert.ok(await shown(p, '#toast'))
    await p.evaluate(() => fake.fail(false)); await p.click('#toast button:has-text("Try again")'); await rest(p)
    assert.equal((await get(p, 'Photos')).title, 'Pictures'); assert.equal((await get(p, 'Plaster')).start, undefined); assert.match(await out(p), /Not saved yet/); assert.doesNotMatch(await out(p), /Somebody else/)
    await save(p); assert.equal((await get(p, 'Plaster')).start, '2027-01-18')
  })
  await check('a retried change to the very field that waits is still our own', async () => {
    const p = await open(); await p.evaluate(() => fake.fail('quota_exceeded')); await lane(p, 'Plaster').locator('.lab').click(); const size = p.locator('#sheet input[type=number]')
    await size.fill('4'); await p.keyboard.press('Enter'); await rest(p); if (await shown(p, '#out .go')) await save(p)
    await size.fill('20'); await p.keyboard.press('Enter'); await rest(p); assert.match(await out(p), /Plaster, size 20 days/)
    await p.evaluate(() => fake.fail(false)); await p.click('#toast button:has-text("Try again")'); await rest(p); assert.equal((await get(p, 'Plaster')).days, 4); assert.doesNotMatch(await out(p), /Somebody else/)
    await p.evaluate(() => fake.fail('quota_exceeded')); await save(p); assert.match(await p.textContent('#toast'), /Not saved/); assert.ok(!(await shown(p, '#out'))) // the waiting one can fail too, and be tried again
    await p.evaluate(() => { fake.fail(false); dispatchEvent(new Event('online')) }); await rest(p); assert.equal((await get(p, 'Plaster')).days, 20)
  })
  await check('a gap changed in the sheet that breaks a promise waits, in words, and goes back', async () => {
    const p = await open(), n = await wrote(p), give = async (v) => { await p.locator('#sheet [aria-label="Gap after Plaster"]').click(); await p.locator('#sheet form input').fill(v); await p.keyboard.press('Enter'); await rest(p) }
    await lane(p, 'Paint').locator('.lab').click(); await give('20')
    assert.equal(await wrote(p), n); assert.match(await out(p), /Paint, can start 20 calendar days after Plaster ends.*House lands .* after its promise.*Moves 2 other tasks: Kitchen, Snag list/); assert.match(await p.textContent('#sheet'), /can start 20 calendar days after it ends/); assert.match(await p.locator('.tl text').allTextContents().then(String), /\+20 calendar days/)
    assert.equal(await p.evaluate(() => document.activeElement.textContent), 'Save'); await shot(p, 'gap')
    await p.keyboard.press('Escape'); await rest(p); assert.match(await p.textContent('#sheet'), /can start 2 calendar days after it ends/); assert.equal(await wrote(p), n)
    await give('20'); await p.keyboard.press('Enter'); await rest(p); assert.equal((await get(p, 'Paint'))[gap], '+20c'); assert.equal(await wrote(p), n + 1)
    await p.click('#toast button:has-text("Undo")'); await rest(p); assert.equal((await get(p, 'Paint'))[gap], '+2c')
  })
  await check('a link taken off and put back in one waiting change comes back without its gap; a gap goes when somebody else takes off the link', async () => {
    let p = await open(); await wait(p); await lane(p, 'Paint').locator('.lab').click()
    await p.click('#sheet [aria-label="Stop waiting for Plaster"]'); await rest(p); assert.match(await out(p), /Paint, waits for cleared/); await p.locator('#sheet select').last().selectOption(id('Plaster')); await rest(p)
    assert.match(await out(p), /Paint, can start when Plaster ends/); await save(p); const f = await get(p, 'Paint'); assert.deepEqual([f.after, f[gap]], [[id('Plaster')], undefined])
    p = await open(); await lane(p, 'Paint').locator('.lab').click(); await p.click('#sheet [aria-label="Gap after Plaster"]'); await p.fill('#sheet form input', '20'); await p.keyboard.press('Enter'); await rest(p); assert.ok(await shown(p, '#out .go'))
    await other(p, [{ do: 'set', ref: id('Paint'), set: { after: [] } }]); assert.ok(!(await shown(p, '#out'))); assert.match(await p.textContent('#toast'), /took off a link of Paint/); assert.doesNotMatch(await p.textContent('#sheet'), /can start 20/)
  })
  await check('a card dragged on the board joins the change that waits, in their own status', async () => {
    const p = await open(), n = await wrote(p); await wait(p); await p.click('#nav button:has-text("Board")'); await card(p, 'Photos').dragTo(col(p, 'With client')); await rest(p)
    assert.equal(await wrote(p), n); assert.equal(await col(p, 'With client').locator('.card').count(), 1); assert.match(await out(p), /Photos, status With client/); assert.doesNotMatch(await out(p), /w_|word/); await shot(p, 'board')
    await other(p, [{ do: 'set', ref: id('Photos'), set: { status: 'waiting' } }]); assert.match(await out(p), /Somebody else just changed Photos too/) // same kind, other word: the word and the kind stay together
    await save(p); assert.equal(await wrote(p), n + 2); let S = await state(p); assert.equal(H.word(S, S.get(id('Photos'))), 'With client'); assert.equal(S.get(id('Plaster')).f.start, '2027-01-18')
    const last = (await p.evaluate(() => fake.events())).filter((e) => e.id === id('Photos') && 'word' in e.f).pop().f; assert.deepEqual([last.status, last.word], ['waiting', 'w_cli'])
    await card(p, 'Photos').dragTo(col(p, 'In review')); await rest(p); S = await state(p); assert.equal(H.word(S, S.get(id('Photos'))), 'In review'); assert.ok(!(await shown(p, '#out'))) // on its own, a status isn't asked about
  })
  await check('a bar dragged by finger, in rows of 44, over the card and back', async () => {
    const p = await open(seed, '#timeline', phone), n = await wrote(p), touch = await fingers(p)
    await p.evaluate(() => scrollTo(0, 420)); await rest(p); assert.deepEqual(await p.evaluate(() => [...new Set([...document.querySelectorAll('.lane:not(.head)')].map((e) => e.offsetHeight))]), [44])
    const W = await DAY(p), q = await bar(p, 'Plaster').boundingBox()
    assert.equal(await p.evaluate(([x, y]) => document.elementFromPoint(x, y).classList.contains('bar'), [q.x + 12, q.y - 8]), true) // the whole height of the row takes the finger
    await touch('touchStart', q.x + 12, q.y - 8); await rest(p, 450); for (let i = 1; i <= 6; i++) await touch('touchMove', q.x + 12 + i * W, q.y - 8); await rest(p)
    assert.match(await p.textContent('#read'), /Moves/); assert.ok(await p.evaluate(() => document.querySelectorAll('.ghost').length) > 2); await shot(p, 'touch-hand'); const d = await p.evaluate(() => { const l = [...document.querySelectorAll('.lane:not(.head)')].map((e) => e.offsetTop + e.offsetParent.offsetTop + 22), ys = [...document.querySelectorAll('.tl path')].map((e) => Number(/V([\d.]+)H[\d.-]+$/.exec(e.getAttribute('d'))[1])); return ys.every((y) => l.includes(y)) })
    assert.ok(d, 'lines end in the middle of a row')
    await touch('touchEnd'); await rest(p, 300); assert.equal(await wrote(p), n); assert.ok(await shown(p, '#out .go')); await shot(p, 'touch-card')
    for (const e of await p.locator('#out .btn').all()) assert.ok((await e.boundingBox()).height >= 43.5)
    // the card can be reached over an open task, and what is behind the task can't
    await p.evaluate(() => scrollTo(0, 420)); await lane(p, 'Photos').locator('.lab').tap(); await rest(p); assert.deepEqual(await p.evaluate(() => [document.getElementById('main').inert, document.getElementById('ask').inert]), [true, false])
    await p.locator('#out .btn:not(.go)').tap(); await rest(p); assert.deepEqual(await p.evaluate(() => [document.getElementById('main').inert, document.getElementById('ask').inert]), [true, true]); assert.equal(await wrote(p), n)
  })
  await check('a wide screen that is touched has rows of 44 too, and the bar follows the finger', async () => {
    const p = await open(seed, '#timeline', { hasTouch: true, isMobile: true, viewport: { width: 1100, height: 900 } }), touch = await fingers(p), W = await DAY(p), q = await bar(p, 'Plaster').boundingBox(); assert.match(await p.textContent('#how'), /Hold a bar/)
    await touch('touchStart', q.x + 9, q.y + 9); await rest(p, 450); for (let i = 1; i <= 14; i++) await touch('touchMove', q.x + 9 + i * W, q.y + 9); await rest(p); assert.ok(Math.abs((await bar(p, 'Plaster').boundingBox()).x - q.x - 14 * W) < 3); await shot(p, 'tablet'); await touch('touchEnd'); await rest(p); assert.ok(await shown(p, '#out .go')); assert.equal((await lane(p, 'Plaster').boundingBox()).height, 44)
  })
  await check('the box stopped while its proposal waits: the proposal is still there, and the next answer takes its place', async () => {
    const slow = fake(seed) + ';{const o=claude.use;claude.use=async n=>n==="sample"?{json:()=>new Promise(r=>window.answer=r)}:o(n)}', legal = (days) => ({ say: 'Adding it.', steps: [{ do: 'task', set: { title: 'Legal', project: id('House'), days } }] })
    const p = await open(slow), n = await wrote(p), ask = async (t) => { await p.fill('#say', t); await p.press('#say', 'Enter'); await rest(p) }, tell = async (a) => { await p.evaluate((a) => answer(a), a); await rest(p) }
    await ask('Legal needs two days'); await tell(legal(2)); assert.match(await out(p), /Legal.*size 2 days/); await ask('make it five'); assert.match(await out(p), /Reading the plan/)
    await p.click('#out button:has-text("Stop")'); await rest(p); assert.match(await out(p), /Not saved yet.*Legal.*size 2 days/s); assert.equal(await p.inputValue('#say'), 'make it five'); await tell(legal(9)); assert.match(await out(p), /size 2 days/)
    await p.press('#say', 'Enter'); await rest(p); await other(p, [{ do: 'set', ref: id('Kitchen'), set: { days: 6 } }]); assert.match(await out(p), /Reading the plan/); await p.fill('#say', 'and then'); await tell(legal(5))
    assert.match(await out(p), /size 5 days/); assert.equal(await lane(p, 'Legal').count(), 1); assert.equal(await p.inputValue('#say'), 'and then'); assert.equal(await p.evaluate(() => document.activeElement.id), 'say') // still typing: the focus stays
    // a question leaves it waiting, and the answer stays when somebody else's change comes in
    await ask('what does it rest on?'); await tell({ say: 'It rests on Paint.', steps: [] }); await other(p, [{ do: 'set', ref: id('Kitchen'), set: { days: 5 } }]); assert.match(await out(p), /It rests on Paint.*Not saved yet/s)
    await save(p); assert.equal(H.live(await state(p), 'task').filter((t) => t.f.title === 'Legal').map((t) => t.f.days).join(), '5'); assert.equal(await wrote(p), n + 3)
  })
  await check('a bar dragged while the box is still thinking: its card comes when the answer is stopped', async () => {
    const p = await open(fake(seed) + ';{const o=claude.use;claude.use=async n=>n==="sample"?{json:()=>new Promise(r=>window.answer=r)}:o(n)}'), n = await wrote(p); await p.fill('#say', 'Who is free?'); await p.press('#say', 'Enter'); await rest(p)
    await grab(p, 'Plaster', 14); await p.mouse.up(); await rest(p); assert.equal(await wrote(p), n); assert.match(await out(p), /Reading the plan/); await p.click('#out button:has-text("Stop")'); await rest(p)
    assert.match(await out(p), /Not saved yet.*Plaster, not before Mon Jan 18/); await save(p); assert.equal(await wrote(p), n + 1); assert.equal(await p.inputValue('#say'), 'Who is free?')
  })
  await check('a gap and a status of their own, said in the box', async () => {
    const p = await open(fake(seed, [{ say: 'Longer to dry.', steps: [{ do: 'set', ref: id('Paint'), set: { after: [id('Plaster') + ' +4 calendar days'], status: 'in review' } }] }]))
    await p.fill('#say', 'Plaster needs four days to dry'); await p.press('#say', 'Enter'); await rest(p); assert.match(await out(p), /Paint, .*can start 4 calendar days after Plaster ends/); assert.match(await out(p), /status In review/); assert.doesNotMatch(await out(p), /w_|word/); await save(p)
    const S = await state(p); assert.equal(S.get(id('Paint')).f[gap], '+4c'); assert.equal(H.word(S, S.get(id('Paint'))), 'In review'); assert.equal(await p.evaluate(() => document.activeElement.id), 'say')
  })
  await check('a second person\'s change arrives while a finger is down', async () => {
    const p = await open(seed, '#timeline', phone), n = await wrote(p), touch = await fingers(p); await p.evaluate(() => scrollTo(0, 420)); await rest(p); const W = await DAY(p); let q = await bar(p, 'Plaster').boundingBox()
    // before the bar is lifted, and again while it is carried
    await touch('touchStart', q.x + 9, q.y + 9); await other(p, [{ do: 'set', ref: id('Kitchen'), set: { days: 7 } }]); await rest(p, 350); for (let i = 1; i <= 4; i++) await touch('touchMove', q.x + 9 + i * W, q.y + 9); await rest(p)
    const t0 = await p.textContent('#read'); await other(p, [{ do: 'set', ref: id('Kitchen'), set: { days: 12 } }]); assert.notEqual(await p.textContent('#read'), t0); await touch('touchEnd'); await rest(p, 300)
    assert.match(await out(p), /Not saved yet/); assert.equal(await wrote(p), n + 2); await p.locator('#out .go').tap(); await rest(p); assert.equal((await get(p, 'Kitchen')).days, 12); assert.ok((await get(p, 'Plaster')).start)
    // the very task under the finger is deleted before it is lifted
    await p.evaluate(() => scrollTo(0, 420)); await bar(p, 'Photos').scrollIntoViewIfNeeded(); await rest(p, 300); q = await bar(p, 'Photos').boundingBox(); await touch('touchStart', q.x + 9, q.y + 9); await other(p, [{ do: 'delete', ref: id('Photos') }]); await rest(p, 350); await touch('touchMove', q.x + 60, q.y + 9); await touch('touchEnd'); await rest(p); assert.equal(await lane(p, 'Photos').count(), 0)
  })
  await check('a finger carries a card on the board while a change waits and another arrives', async () => {
    const p = await open(seed, '#timeline', phone), n = await wrote(p), touch = await fingers(p); await lane(p, 'Plaster').locator('.lab').tap(); await p.locator('#sheet input[type=number]').fill('20'); await p.locator('#sheet input[type=number]').press('Enter'); await rest(p); assert.ok(await shown(p, '#out .go')); await p.locator('#sheet .x').tap(); await p.locator('#nav button:has-text("Board")').tap(); await rest(p)
    await p.evaluate(() => { document.querySelector('.board').scrollLeft = 0; scrollTo(0, 200) }); await rest(p, 200); const q = await card(p, 'Photos').boundingBox(); await touch('touchStart', q.x + 100, q.y + 12); await rest(p, 480); assert.equal(await p.locator('.lift').count(), 1)
    await other(p, [{ do: 'set', ref: id('Kitchen'), set: { days: 6 } }]); assert.equal(await p.locator('.lift').count(), 1); await touch('touchMove', 200, q.y + 20); await touch('touchMove', 370, q.y + 20); await p.waitForFunction(() => document.querySelector('.stack[data-to=w_rev]').getBoundingClientRect().left < 200); await touch('touchMove', 230, q.y + 20); await rest(p, 60); await touch('touchEnd'); await rest(p, 200)
    assert.equal(await wrote(p), n + 1); assert.match(await out(p), /Photos, status In review/); assert.equal(await p.locator('.lift,.held,.stack.over').count(), 0); await p.locator('#out .go').tap(); await rest(p); const S = await state(p); assert.equal(H.word(S, S.get(id('Photos'))), 'In review'); assert.equal(S.get(id('Plaster')).f.days, 20)
  })
  await check('a half written note outlives everything that happens while a change waits', async () => {
    const p = await open(), n = await wrote(p); await wait(p); await lane(p, 'Paint').locator('.lab').click(); const note = p.locator('#sheet [aria-label="Write a note"]'); await note.click(); await p.keyboard.type('Ask about the'); await other(p, [{ do: 'set', ref: id('Kitchen'), set: { days: 6 } }])
    assert.equal(await note.inputValue(), 'Ask about the'); assert.match(await out(p), /so these dates are new/); await p.keyboard.type(' colour'); await p.reload(); await rest(p, 250); assert.ok(asked.includes('beforeunload')); assert.ok(!(await shown(p, '#out'))) // it asks before it lets the change go
    if (!(await shown(p, '#sheet'))) await lane(p, 'Paint').locator('.lab').click(); assert.equal(await note.inputValue(), 'Ask about the colour'); await p.keyboard.press('Escape'); await rest(p); await wait(p); await lane(p, 'Paint').locator('.lab').click()
    const k = await wrote(p); await note.click(); await p.keyboard.type('. '); await save(p) // the click on Save leaves the note, which is saved by itself, and saves the change
    assert.equal(await wrote(p), k + 2); assert.equal(H.live(await state(p), 'note')[0].f.text, 'Ask about the colour.'); assert.equal((await get(p, 'Plaster')).start, '2027-01-18'); assert.equal(await note.inputValue(), '')
    assert.equal(n, seed.map((e) => e.tx).filter((x, i, a) => a.indexOf(x) === i).length)
  })
  await check('a note saved while a change waits says it was noted, not what the other change does', async () => {
    const p = await open(); await wait(p); await lane(p, 'Paint').locator('.lab').click(); await p.fill('#sheet [aria-label="Write a note"]', 'Two coats'); await p.click('#sheet button:has-text("Add note")'); await rest(p); assert.match(await p.textContent('#toast'), /^Noted/); assert.ok(await shown(p, '#out .go'))
  })
  await check('dragging a task whose follower starts five days after it starts', async () => {
    const p = await open(), x = async (n) => (await bar(p, n).boundingBox()).x, W = await DAY(p), s0 = await x('Survey'), d0 = await p.evaluate(() => [...document.querySelectorAll('.tl path')].length)
    await grab(p, 'Plaster', 7); await rest(p, 300); assert.ok(Math.abs((await x('Survey')) - s0 - 7 * W) < 3); assert.match(await p.textContent('#read'), /Survey/); assert.match(String(await p.locator('.tl text').allTextContents()), /start \+5d/); await shot(p, 'start-link')
    const t = await p.locator('.tl text', { hasText: 'start +5d' }).boundingBox(); assert.ok(t.x + t.width <= (await x('Survey'))); assert.equal(await p.evaluate(() => document.querySelectorAll('.tl path').length), d0)
    const ends = await p.evaluate(() => { const l = [...document.querySelectorAll('.tl path')].map((e) => e.getAttribute('d')), b = [...document.querySelectorAll('.lane:not(.head)')].find((e) => e.querySelector('[title=Plaster]')).querySelector('.bar'); return l.some((d) => Math.abs(parseFloat(d.slice(1)) - parseFloat(b.style.left)) < 1) }); assert.ok(ends, 'its line leaves the left end')
    await p.mouse.up(); await rest(p); if (await shown(p, '#out .go')) await save(p); const S = await state(p), F = H.forecast(S, today); assert.deepEqual([H.iso(F.get(id('Plaster')).s), H.iso(F.get(id('Survey')).s)], ['2027-01-11', '2027-01-18'])
  })
  await check('Tab goes on through the fields; Enter goes to Save; a double click on Save saves once', async () => {
    const p = await open(), n = await wrote(p), on = () => p.evaluate(() => { const a = document.activeElement, l = a.closest('label'); return (l || a).firstChild.textContent }); await lane(p, 'Plaster').locator('.lab').click(); await p.locator('#sheet input[type=number]').focus(); await p.keyboard.press('Control+A'); await p.keyboard.type('20'); await p.keyboard.press('Tab'); await rest(p)
    assert.match(await out(p), /size 20 days/); assert.equal(await on(), 'Not before'); await p.locator('#sheet input[type=number]').fill('21'); await p.keyboard.press('Enter'); await rest(p); assert.equal(await on(), 'Save'); await p.dblclick('#out .go'); await rest(p); assert.equal(await wrote(p), n + 1); assert.equal((await get(p, 'Plaster')).days, 21)
  })
  await check('a new task thrown away with its change closes its sheet and lets go of the page behind it', async () => {
    const p = await open(seed, '#timeline', phone); await lane(p, 'Plaster').locator('.lab').tap(); await p.locator('#sheet input[type=number]').fill('20'); await p.locator('#sheet input[type=number]').press('Enter'); await rest(p); await p.locator('#sheet .x').tap(); await p.locator('.add').tap(); await rest(p); assert.ok(await shown(p, '#sheet'))
    await p.locator('#out .btn:not(.go)').tap(); await rest(p); assert.ok(!(await shown(p, '#sheet'))); assert.equal(await p.evaluate(() => document.getElementById('main').inert), false)
  })
  await check('long and right to left names on the card', async () => {
    const long = 'Agree the terms with the landlord and all fourteen tenants before anybody signs '.repeat(3), ev = H.change([], [{ do: 'project', as: 'p', set: { name: long, due: '2027-01-12' } }, { do: 'task', as: 'a', set: { title: 'כתיבה', project: '$p', days: 3 } }, { do: 'task', set: { title: 'W'.repeat(150), project: '$p', days: 2, after: ['$a +1d'] } }], 'me', today).events
    const p = await open(ev, '#timeline', phone); await lane(p, 'כתיבה').or(p.locator('.lane:not(.head)').first()).first().locator('.lab').tap(); await p.locator('#sheet input[type=number]').fill('20'); await p.locator('#sheet input[type=number]').press('Enter'); await rest(p); await shot(p, 'long')
    assert.match(await p.textContent('#effect'), /\u2026 lands .* after its promise/); assert.match(await out(p), /\u2068כתיבה\u2069, size 20 days/); assert.ok(await p.evaluate(() => { const o = document.getElementById('out'); return o.scrollWidth <= o.clientWidth && document.documentElement.scrollWidth <= 390 })); const q = await p.locator('#out .go').boundingBox(); assert.ok(q.y + q.height <= 844, 'Save is on the screen')
  })
  assert.deepEqual(errors, [])
  await b.close(); srv.close()
  if (bad.length) { console.error(bad.length + ' failed'); process.exit(1) }
  console.log('page together ok')
})().catch((e) => { console.error(e); process.exit(1) })
