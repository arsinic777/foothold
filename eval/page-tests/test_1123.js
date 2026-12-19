// Page changes of 2026-11-23, in the real page against mock streams (no model call).   node test_1123.js
const T = require('./lib');
let fails = 0, n = 0;
const ok = (name, cond, detail) => { n++; if (!cond) { fails++; console.log('FAIL', name, detail === undefined ? '' : JSON.stringify(detail).slice(0, 600)); } else console.log('ok  ', name); };
(async () => {
  const b = await T.launch();
  for (const w of [1366, 390]) {
    // 1) the web pass came back short: the page says so
    let { c, page } = await T.ctx(b, { mock: 't1123_web_short', w, speed: 60 });
    await page.goto(T.BASE + '/'); await T.ask(page, 'how do i kerberoast with impacket'); await T.done(page);
    let r = await page.evaluate(() => ({ bar: [...document.querySelectorAll('#ovwarn .bar.webshort')].map(x => x.textContent), plain: document.querySelectorAll('#ovwarn .bar.web:not(.webshort)').length,
      sw: document.documentElement.scrollWidth, vw: window.innerWidth }));
    ok(`[${w}] web-short notice is shown once, with the reason`, r.bar.length === 1 && /rate-limited right now \(brave, duckduckgo\)/.test(r.bar[0]) && /corpus looked thin/.test(r.bar[0]) && r.plain === 0, r);
    ok(`[${w}] no horizontal overflow with the notice`, r.sw <= r.vw + 1, r);
    await page.reload(); await page.waitForTimeout(700);     // the notice survives the per-tab cache
    r = await page.evaluate(() => [...document.querySelectorAll('#ovwarn .bar.webshort')].length);
    ok(`[${w}] web-short notice is still there when the answer comes back from the tab cache`, r === 1, r);
    ok(`[${w}] the notice carries its own Try again button (a re-ask would come from the tab cache)`, await page.evaluate(() => !!document.querySelector('#ovwarn .bar.webshort [data-act="regen"]')), '');
    await T.resetLog(); await page.click('#ovwarn .bar.webshort [data-act="regen"]'); await T.done(page);
    ok(`[${w}] Try again really asks the server again`, (await T.log()).length === 1, await T.log());
    ok(`[${w}] no page errors (web-short)`, page._errors.length === 0, page._errors);
    await c.close();

    // 1b) thin corpus, web pass rate-limited, model had nothing: the "miss" card keeps the notice and does not offer the web as untried
    ({ c, page } = await T.ctx(b, { mock: 't1123_miss_web', w, speed: 60 }));
    await page.goto(T.BASE + '/'); await T.ask(page, 'something the corpus does not cover'); await T.done(page);
    r = await page.evaluate(() => ({ bar: [...document.querySelectorAll('#ovwarn .bar.webshort')].map(x => x.textContent), miss: (document.querySelector('#ovbody .miss') || {}).textContent || '', btn: (document.querySelector('#web2') || {}).textContent || '', act: (document.querySelector('#web2') || { dataset: {} }).dataset.act }));
    ok(`[${w}] miss card: the rate-limit notice is still shown`, r.bar.length === 1 && /rate-limited/.test(r.bar[0]), r);
    ok(`[${w}] miss card: says the web was tried, button retries instead of "Search the live web"`, /live web was tried as well/.test(r.miss) && /Try the web again/.test(r.btn) && r.act === 'regen' && !/Search the live web instead/.test(r.miss), r);
    ok(`[${w}] no page errors (miss)`, page._errors.length === 0, page._errors);
    await c.close();

    // 2) situation layout asked for, block missing: notice + Regenerate
    ({ c, page } = await T.ctx(b, { mock: 't1123_sit_missing', w, speed: 60 }));
    await page.goto(T.BASE + '/'); await T.ask(page, 'how do i kerberoast with impacket'); await T.done(page);
    r = await page.evaluate(() => ({ note: document.querySelector('#ovnote').textContent, btn: !!document.querySelector('#ovnote [data-act="regen"]'), foot: document.querySelector('#ovfoot').textContent }));
    ok(`[${w}] missing-situation notice with a Regenerate button`, /No .For your situation. command this time/.test(r.note) && r.btn, r);
    ok(`[${w}] footer keeps the plain "quoted" wording when nothing was adapted`, /Commands are quoted from the cited sources/.test(r.foot) && !/adapted to your details/.test(r.foot), r.foot);
    await page.reload(); await page.waitForTimeout(700);
    ok(`[${w}] the missing-situation notice survives the tab cache`, await page.evaluate(() => /No .For your situation. command this time/.test(document.querySelector('#ovnote').textContent)), '');
    await c.close();

    // 3) a real situation answer: all-bold lead shown plain, repeated Example left out, footer says "adapted"
    const e = T.expectOf('t1123_sit_ok');
    ({ c, page } = await T.ctx(b, { mock: 't1123_sit_ok', w, speed: 60 }));
    await page.goto(T.BASE + '/'); await T.ask(page, 'situation mock'); await T.done(page);
    await page.evaluate(() => { const m = document.querySelector('#morebtn'); if (m && !m.hidden && m.getAttribute('aria-expanded') !== 'true') m.click(); });
    await page.waitForTimeout(150);
    r = await page.evaluate(() => { const lead = document.querySelector('#ovbody .blk'); return { leadText: lead.textContent, leadStrong: [...lead.querySelectorAll('strong')].map(s => s.textContent.length),
      pres: [...document.querySelectorAll('#ovbody .cblock:not(.bare) pre')].map(p => p.textContent), body: document.querySelector('#ovbody').textContent,
      note: document.querySelector('#ovnote').textContent, foot: document.querySelector('#ovfoot').textContent, sw: document.documentElement.scrollWidth, vw: window.innerWidth }; });
    const rawLead = e.mdRaw.split('\n\n')[0];
    ok(`[${w}] fixture really has an all-bold lead sentence and a repeated Example`, /^\*\*[^*]{60,}\*\*/.test(rawLead) && T.fences(e.mdRaw).length === T.fences(e.md).length + 1, { rawLead: rawLead.slice(0, 80), raw: T.fences(e.mdRaw).length, vis: T.fences(e.md).length });
    ok(`[${w}] the lead is not one long bold run any more, and no ** leaks into the text`, r.leadStrong.every(x => x < 60) && !/\*\*/.test(r.leadText), { strong: r.leadStrong, lead: r.leadText.slice(0, 120) });
    const words = rawLead.replace(/[*`]/g, ' ').split(/\s+/).filter(x => x.length >= 5);
    ok(`[${w}] every word of the lead is still on the page`, words.every(x => r.leadText.includes(x)), words.filter(x => !r.leadText.includes(x)));
    ok(`[${w}] command boxes = the answer's commands minus the repeated Example, byte for byte`, JSON.stringify(r.pres) === JSON.stringify(T.fences(e.md)), { got: r.pres.length, want: T.fences(e.md).length });
    ok(`[${w}] no "Example" label left dangling`, !/Example:/.test(r.body), '');
    ok(`[${w}] footer says the situation command was adapted`, /adapted to your details/.test(r.foot), r.foot);
    ok(`[${w}] no horizontal overflow`, r.sw <= r.vw + 1, { sw: r.sw, vw: r.vw });
    await page.click('[data-act="copyans"]');
    ok(`[${w}] Copy answer still gives the model's full markdown`, (await page.evaluate(() => navigator.clipboard.readText())) === e.mdRaw.trim(), '');
    ok(`[${w}] no page errors (situation)`, page._errors.length === 0, page._errors);
    await T.shot(page, 't1123_sit_ok_' + w, { fullPage: true });
    await c.close();
  }
  // 4) repeats: folded boxes, pointing sentence, jump / Show / Copy, cache
  for (const w of [1366, 390]) {
    const e = T.expectOf('t1123_repeats');
    const { c, page } = await T.ctx(b, { mock: 't1123_repeats', w, speed: 60 });
    await page.goto(T.BASE + '/'); await T.ask(page, 'repeats mock'); await T.done(page);
    const snap = () => page.evaluate(() => { const vis = el => !!(el.offsetParent || el.getClientRects().length); const q = s => [...document.querySelectorAll('#ovbody ' + s)];
      return { folded: q('.cblock.same').map(x => ({ shown: x.classList.contains('shown'), pre: vis(x.querySelector('pre')), to: x.querySelector('.cb-same').dataset.to, notes: !!x.closest('.sn') })),
        visPres: q('.cblock pre').filter(vis).map(p => p.textContent), all: q('.cblock pre').map(p => p.textContent), text: document.querySelector('#ovbody').innerText,
        clamp: document.querySelector('#ovwrap').classList.contains('clamp'), sw: document.documentElement.scrollWidth, vw: window.innerWidth }; });
    let r = await snap();
    ok(`[${w}] every command of the answer is still in the page, byte for byte`, JSON.stringify(r.all) === JSON.stringify(T.fences(e.md)), { got: r.all.length, want: T.fences(e.md).length });
    ok(`[${w}] the two repeated boxes (step 1, Tools) are folded, the copy under "From your notes" is not`, r.folded.length === 2 && r.folded.every(f => !f.pre && !f.notes), r.folded);
    await page.evaluate(() => { const m = document.querySelector('#morebtn'); if (m && !m.hidden && m.getAttribute('aria-expanded') !== 'true') m.click(); }); await page.waitForTimeout(150);
    r = await snap();
    ok(`[${w}] the reader sees each command once (plus their own note)`, new Set(r.visPres).size === r.visPres.length - 1 && r.visPres.filter(x => x === 'nmap -p- 10.10.10.5').length === 2, r.visPres);
    ok(`[${w}] the sentence above a box points at it instead of spelling the command out`, /then run the command below on the open ports/.test(r.text), r.text.slice(0, 400));
    ok(`[${w}] no horizontal overflow`, r.sw <= r.vw + 1, { sw: r.sw, vw: r.vw });
    // collapse again, then jump from a folded box: the answer opens and the original is highlighted
    await page.evaluate(() => { const m = document.querySelector('#morebtn'); if (m && m.getAttribute('aria-expanded') === 'true') m.click(); }); await page.waitForTimeout(100);
    await page.evaluate(() => document.querySelectorAll('#ovbody .cb-same')[1].click()); await page.waitForTimeout(250);
    const j = await page.evaluate(() => { const to = document.querySelectorAll('#ovbody .cb-same')[1].dataset.to; const o = document.querySelector('#ovbody .cblock[data-cb="' + to + '"]');
      return { flash: o.classList.contains('flash'), same: o.querySelector('pre').textContent === document.querySelectorAll('#ovbody .cblock.same pre')[1].textContent, clamp: document.querySelector('#ovwrap').classList.contains('clamp') }; });
    ok(`[${w}] "same command as above" opens the answer and highlights the right box`, j.flash && j.same && !j.clamp, j);
    await page.evaluate(() => document.querySelector('#ovbody .cblock.same .cb-show').click()); await page.waitForTimeout(60);
    r = await snap(); ok(`[${w}] Show reveals that copy in place`, r.folded[0].shown && r.folded[0].pre, r.folded);
    await page.evaluate(() => document.querySelectorAll('#ovbody .cblock.same')[1].querySelector('.copybtn').click()); await page.waitForTimeout(80);
    ok(`[${w}] Copy on a folded box copies its command`, (await page.evaluate(() => navigator.clipboard.readText())) === 'nmap -p- --min-rate 5000 10.10.10.5', '');
    await page.reload(); await page.waitForTimeout(700);
    r = await snap(); ok(`[${w}] folds are back after a reload from the tab cache`, r.folded.length === 2 && r.folded.every(f => !f.pre), r.folded);
    ok(`[${w}] no page errors (repeats)`, page._errors.length === 0, page._errors);
    await c.close();
  }
  await b.close();
  console.log(`\n${n} checks, ${fails} failures`);
  process.exit(fails ? 1 : 0);
})();
