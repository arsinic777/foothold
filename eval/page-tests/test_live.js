// ONE real /api/ai request through the dev-server proxy (costs a model call).  node test_live.js "<question>"
const T = require('./lib');
(async () => {
  const q = process.argv[2] || 'scan all tcp ports with nmap';
  const b = await T.launch();
  const { c, page } = await T.ctx(b, {});
  await c.clearCookies();                       // no mock cookie -> real server
  const evs = [];
  await page.addInitScript(() => { const O = window.EventSource; window.__ev = []; window.EventSource = function (u) { const es = new O(u);
    ['status', 'hits', 'token', 'citation', 'validation', 'error', 'done'].forEach(n => es.addEventListener(n, e => window.__ev.push([n, Math.round(performance.now()), e.data === undefined ? null : String(e.data).slice(0, 300)]))); return es; }; window.EventSource.prototype = O.prototype; });
  const t0 = Date.now();
  await page.goto(T.BASE + '/?q=' + encodeURIComponent(q));
  await page.waitForTimeout(1500); await T.shot(page, 'live_loading');
  await T.done(page, 150000);
  await page.waitForTimeout(1200);
  const r = await page.evaluate(() => {
    const ev = window.__ev, cnt = {}; ev.forEach(e => cnt[e[0]] = (cnt[e[0]] || 0) + 1);
    const chips = [...document.querySelectorAll('#ovbody a.chip')];
    const bad = chips.filter(ch => { const p = ch.parentElement; if (p.classList.contains('cb-head')) return false; let nx = ch.nextSibling; while (nx && nx.nodeType === 3 && !nx.textContent.trim()) nx = nx.nextSibling; return !!nx || !p.matches('p,.lit,td,th,.callout,.cb-warn'); }).length;
    const unresolved = chips.filter(ch => ch.dataset.c.split(',').some(i => !/^\d+$/.test(i))).length;
    const wrong = CUR.cites.filter(ci => { const k = resolveCard(ci, CUR.hits); return k < 0 || CUR.hits[k].url !== ci.source; }).length;
    return { counts: cnt, first: ev.slice(0, 3).map(e => [e[0], e[1]]), firstTokenMs: (ev.find(e => e[0] === 'token') || [])[1], doneMs: (ev.find(e => e[0] === 'done') || [])[1],
      statuses: ev.filter(e => e[0] === 'status').map(e => e[2]), validation: ev.filter(e => e[0] === 'validation').map(e => e[2]), doneData: ev.filter(e => e[0] === 'done').map(e => e[2]),
      hasBi: CUR.hits.some(h => h.bi != null), isNew: isNewContract(CUR), cites: CUR.cites.length, chips: chips.length, chipsNotAtBlockEnd: bad, chipsWithoutCard: unresolved, citesWithWrongCard: wrong,
      boxes: document.querySelectorAll('#ovbody .cblock').length, foot: document.querySelector('#ovfoot').textContent.slice(0, 400), note: document.querySelector('#ovnote').textContent, warn: document.querySelector('#ovwarn').textContent.slice(0, 200),
      acc: CUR.acc, pres: [...document.querySelectorAll('#ovbody .cblock:not(.bare) pre')].map(p => p.textContent), clamp: document.querySelector('#ovwrap').classList.contains('clamp'), cut: CUR.cut };
  });
  const want = T.fences(r.acc);
  console.log(JSON.stringify(Object.assign({}, r, { acc: undefined, pres: undefined }), null, 1));
  console.log('fences byte-exact:', JSON.stringify(want) === JSON.stringify(r.pres), want.length, 'errors:', page._errors, 'total s:', (Date.now() - t0) / 1000);
  T.fs.writeFileSync(T.path.join(T.DIR, 'live_answer.md'), r.acc);
  await T.shot(page, 'live_collapsed'); await page.click('#morebtn').catch(() => {}); await T.shot(page, 'live_expanded_full', { fullPage: true });
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
