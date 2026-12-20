// History panel (2026-11-23): what was looked up in the last 24 hours, kept in the browser, reopened without a
// model call, older entries delete themselves.   node test_history.js   (needs dev_server.py)
const T = require('./lib');
let fails = 0, n = 0;
const ok = (name, cond, detail) => { n++; if (!cond) { fails++; console.log('FAIL', name, detail === undefined ? '' : JSON.stringify(detail)); } else console.log('ok  ', name); };
(async () => {
  const b = await T.launch();
  const { c, page } = await T.ctx(b, { mock: 'new_shape' });
  await page.goto(T.BASE + '/');
  const rows = () => page.$$eval('#histl .hrow', r => r.map(x => ({ q: x.querySelector('.hq').textContent, m: x.querySelector('.hm').textContent, t: x.querySelector('.ht').textContent })));
  const stored = () => page.evaluate(() => JSON.parse(localStorage.getItem('foothold-history-v1') || '[]'));
  const aiReqs = async () => (await T.log()).length;

  ok('start: History button there, no count', await page.isVisible('#histbtn') && !(await page.isVisible('#histn')));
  await page.click('#histbtn');
  ok('empty history says so', /Nothing yet/.test(await page.textContent('#histl')) && !(await page.isVisible('#histclear')));
  await page.click('#histdone');

  await T.resetLog();
  await T.ask(page, 'how do i pack a folder'); await T.done(page);
  await page.click('[data-tog="web"]');
  await T.ask(page, 'how do i unpack a folder'); await T.done(page);
  await page.click('[data-tog="web"]');
  ok('two answers -> count 2', (await page.textContent('#histn')) === '2' && await aiReqs() === 2, await aiReqs());
  await page.click('#histbtn');
  let r = await rows();
  ok('newest first, with the time and the switches that were on', r.length === 2 && r[0].q === 'how do i unpack a folder' && /web/.test(r[0].m) && r[1].q === 'how do i pack a folder' && r[1].m === '' && /^\d\d:\d\d$/.test(r[0].t), r);
  const shownBefore = await page.$eval('#ovbody', x => x.textContent);
  await page.click('#histl .hrow:nth-child(2) .hopen'); await T.done(page);
  ok('opening an entry shows the saved answer without a new request', await aiReqs() === 2 && (await page.inputValue('#q')) === 'how do i pack a folder' && (await page.$$eval('#ovbody .cblock', x => x.length)) > 3 && !(await page.isVisible('#hist')), await aiReqs());
  ok('the switches go back to what that answer used', !(await page.$eval('[data-tog="web"]', x => x.classList.contains('on'))) && /how\+do\+i\+pack/.test(page.url()) && !/web=1/.test(page.url()), page.url());
  ok('the footer says it is a saved answer', /saved answer from \d\d:\d\d/.test(await page.textContent('#ovfoot')), await page.textContent('#ovfoot'));
  ok('looking at a saved answer does not add a second entry', (await stored()).length === 2);
  await page.click('#histbtn'); await page.click('#histl .hrow:nth-child(1) .hopen'); await T.done(page);
  ok('the web answer comes back with its switch on', await page.$eval('[data-tog="web"]', x => x.classList.contains('on')) && /web=1/.test(page.url()) && await aiReqs() === 2);
  await page.goBack(); await page.waitForTimeout(250);
  ok('Back returns to the previous entry', (await page.inputValue('#q')) === 'how do i pack a folder' && await aiReqs() === 2, await page.inputValue('#q'));

  // a new tab of the same browser (session cache is empty there) still has the history
  const p2 = await c.newPage(); await p2.goto(T.BASE + '/');
  ok('another tab sees the same history', (await p2.textContent('#histn')) === '2');
  await p2.click('#histbtn'); await p2.click('#histl .hrow:nth-child(1) .hopen');
  await p2.waitForFunction(() => typeof CUR !== 'undefined' && CUR && CUR.done);
  ok('and opens the saved answer there too, without a request', await aiReqs() === 2 && (await p2.$$eval('#ovbody .cblock', x => x.length)) > 3);
  await p2.close();

  // asking the same thing again replaces its entry instead of adding one
  await page.click('[data-tog="web"]').catch(() => {});
  await page.evaluate(() => { WEB = false; syncToggles(); });
  await T.ask(page, 'how do i pack a folder'); await T.done(page);
  ok('asking again (a fresh answer) keeps one entry for it, moved to the top', (await stored()).length === 2 && (await stored())[0].q === 'how do i pack a folder' && await aiReqs() === 3, [(await stored()).map(x => x.q), await aiReqs()]);

  // keyword search
  await page.click('[data-tog="kw"]'); await T.ask(page, 'tar gzip'); await page.waitForTimeout(600);
  await page.click('[data-tog="kw"]'); await page.click('#histbtn'); r = await rows();
  ok('an offline keyword search is listed as such', r[0].q === 'tar gzip' && r[0].m === 'offline keyword', r);
  await page.click('#histl .hrow:nth-child(1) .hopen'); await page.waitForTimeout(600);
  ok('opening it runs the offline search again, no model call', await aiReqs() === 3 && /k=1/.test(page.url()) && await page.evaluate(() => document.body.classList.contains('kwmode')));

  // 24 hours
  await page.evaluate(() => { const a = JSON.parse(localStorage.getItem('foothold-history-v1')); a[a.length - 1].ts = Date.now() - 25 * 3600 * 1000; a[1].ts = Date.now() - 23 * 3600 * 1000; localStorage.setItem('foothold-history-v1', JSON.stringify(a)); histSync(); });
  ok('an entry older than 24 hours is gone, from the list and from storage', (await page.textContent('#histn')) === '2' && (await stored()).length === 2 && !(await stored()).some(x => x.q === 'how do i unpack a folder'), (await stored()).map(x => x.q));
  await page.click('#histbtn'); r = await rows();
  ok('one from 23 hours ago is still there', r.length === 2 && r.some(x => /^(yest\. )?\d\d:\d\d$/.test(x.t)), r);
  await page.evaluate(() => { localStorage.setItem('foothold-history-v1', JSON.stringify([{ id: 'x', q: 'broken entry', ts: Date.now(), key: 'x', acc: 5 }, { nope: 1 }, 'junk'])); histSync(); });
  r = await rows();
  ok('damaged storage: junk dropped, a broken entry is offered as a new search instead of crashing', r.length === 1);
  await page.click('#histl .hopen'); await page.waitForTimeout(300);
  ok('  ... and that costs no model call', await aiReqs() === 3 && page._errors.length === 0, [await aiReqs(), page._errors]);
  await page.evaluate(() => { localStorage.setItem('foothold-history-v1', '{not json'); histSync(); });
  ok('unreadable storage counts as empty', !(await page.isVisible('#histn')));

  // remove one, clear all, text is never markup
  await page.evaluate(() => { histPut({ key: 'k1', q: '<img src=x onerror=window.__h=1>', acc: 'x', opts: {} }); histPut({ key: 'k2', q: 'second', acc: 'y', opts: {} }); });
  await page.evaluate(() => { document.querySelector('#hist').hidden = false; histSync(); });
  r = await rows();
  ok('a question is shown as text, never as markup', r.some(x => x.q === '<img src=x onerror=window.__h=1>') && !(await page.evaluate(() => window.__h)) && (await page.$$eval('#histl img', x => x.length)) === 0, r);
  await page.click('#histl .hrow:nth-child(1) .hdel');
  ok('× removes one entry', (await rows()).length === 1 && (await stored()).length === 1);
  await page.click('#histclear');
  ok('Clear history empties the list and the storage', (await rows()).length === 0 && (await page.evaluate(() => localStorage.getItem('foothold-history-v1'))) === null && !(await page.isVisible('#histn')));
  await page.evaluate(() => { for (let i = 0; i < 95; i++) histPut({ key: 'k' + i, q: 'q' + i, acc: 'a', opts: {} }); });
  ok('at most 80 entries are kept, the newest ones', (await stored()).length === 80 && (await stored())[0].q === 'q94');
  await page.evaluate(() => histSave([]));

  // layout
  await page.evaluate(() => { histPut({ key: 'k1', q: 'a fairly long question that someone might type into the search box on a small phone screen to see how it wraps', acc: 'x', opts: { web: true, deep: true } }); });
  await page.goto(T.BASE + '/?q=' + encodeURIComponent('how do i pack a folder')); await T.done(page);
  await page.click('#histbtn'); await page.click('#tgtbtn');
  ok('desktop, after a search: both panels span the page, not one grid cell', await page.evaluate(() => { const w = document.querySelector('#modes').getBoundingClientRect().width; return ['#hist', '#tgt'].every(s => document.querySelector(s).getBoundingClientRect().width > w * 0.9); }), await page.evaluate(() => ['#modes', '#hist', '#tgt'].map(s => Math.round(document.querySelector(s).getBoundingClientRect().width))));
  await T.shot(page, 'history_desktop');
  const { page: ph } = await T.ctx(b, { mock: 'new_shape', w: 390, h: 800 });
  await ph.goto(T.BASE + '/');
  await ph.evaluate(() => { histPut({ key: 'k1', q: 'a fairly long question that someone might type into the search box on a small phone screen', acc: 'x', opts: { web: true } }); histPut({ key: 'k2', q: 'short one', acc: 'y', opts: {} }); });
  await ph.click('#histbtn');
  ok('phone, start page: panel fits, no sideways scroll', await ph.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth && document.querySelector('#hist').getBoundingClientRect().right <= window.innerWidth));
  await T.shot(ph, 'history_phone_home');
  await ph.click('#histdone'); await T.ask(ph, 'how do i pack a folder'); await T.done(ph);
  ok('phone, after a search: the switch row with History still fits', await ph.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), await ph.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]));
  await T.shot(ph, 'history_phone_asked');
  console.log(`\n${n} checks, ${fails} failures; page errors: ${JSON.stringify(page._errors.concat(ph._errors))}`);
  await b.close();
  process.exit(fails || page._errors.length || ph._errors.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
