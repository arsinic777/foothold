// Render assertions for the twelve captured answers (old + new contract streams) and the new-shape sample.
// node test_render.js            -> prints one line per run and a summary; exit code 1 on any failure
const T = require('./lib');
const names = [];
for (let n = 1; n <= 12; n++) { const k = String(n).padStart(2, '0'); names.push('old_q' + k, 'new_q' + k); }
names.push('old_shape', 'new_shape');
names.push('old_list10', 'new_list10');   // review finding: fences under list items 9-11 with a constant 3-space indent (fix/add_streams.py)
if (process.env.FOOTHOLD_STREAMS) { names.length = 0; names.push(...process.env.FOOTHOLD_STREAMS.split(',').filter(Boolean)); }   // e.g. fresh answers from make_fresh_streams.py
const VIEWS = [{ w: 1366, h: 768, dark: false }, { w: 390, h: 844, dark: true }];
let fails = 0; const rows = [];
const bad = (run, msg) => { fails++; console.log('  FAIL [' + run + '] ' + msg); };

(async () => {
  const b = await T.launch();
  for (const v of VIEWS) for (const name of names) {
    const run = name + '@' + v.w + (v.dark ? 'd' : 'l');
    const e = T.expectOf(name);
    const { c, page } = await T.ctx(b, { mock: name, w: v.w, h: v.h, dark: v.dark, speed: 60 });
    await page.goto(T.BASE + '/?q=' + encodeURIComponent(e.q));
    await T.done(page);
    // ---- (5) collapsed state -------------------------------------------------
    const col = await page.evaluate(() => {
      const wrap = document.querySelector('#ovwrap'), body = document.querySelector('#ovbody'), top = body.getBoundingClientRect().top;
      const box = body.querySelector('.cblock'), lead = body.firstElementChild, btn = document.querySelector('#morebtn');
      return { clamp: wrap.classList.contains('clamp'), wrapH: wrap.getBoundingClientRect().height, total: body.getBoundingClientRect().height, cut: CUR.cut,
        boxB: box ? box.getBoundingClientRect().bottom - top : 0, leadB: lead.getBoundingClientRect().bottom - top, btn: !btn.hidden, btnTxt: btn.textContent,
        target: window.innerWidth < 700 ? 480 : 430, sw: document.documentElement.scrollWidth, iw: window.innerWidth,
        hiddenText: body.innerText.length };
    });
    if (col.clamp) {
      if (!col.btn) bad(run, 'clamped but no Show more button');
      if (col.boxB > col.cut + 0.5) bad(run, 'first command box not fully inside the visible part: box ' + col.boxB + ' cut ' + col.cut);
      if (col.leadB > col.cut + 0.5) bad(run, 'lead not fully visible');
      const lim = Math.max(col.target, col.boxB, col.leadB) + 7;
      if (col.cut > lim) bad(run, 'cut ' + col.cut + ' above limit ' + lim);
      if (col.wrapH > col.cut + 59) bad(run, 'wrap taller than cut + peek: ' + col.wrapH);
    } else if (col.total > col.target * 1.6) bad(run, 'long answer (' + col.total + 'px) is not collapsed');
    if (col.sw > col.iw) bad(run, 'horizontal overflow while collapsed: ' + col.sw + ' > ' + col.iw);
    if (col.clamp) { await page.click('#morebtn'); await page.waitForTimeout(40); }
    const exp = await page.evaluate(() => ({ clamp: document.querySelector('#ovwrap').classList.contains('clamp'), ae: document.querySelector('#morebtn').getAttribute('aria-expanded'), sw: document.documentElement.scrollWidth }));
    if (exp.clamp) bad(run, 'still clamped after Show more');
    if (col.clamp && exp.ae !== 'true') bad(run, 'Show more did not flip aria-expanded');
    if (exp.sw > col.iw) bad(run, 'horizontal overflow while expanded: ' + exp.sw + ' > ' + col.iw);
    // ---- (6) nothing sticks out of the viewport (outside scroll containers) ---
    const over = await page.evaluate(() => {
      const out = []; const vw = document.documentElement.clientWidth;
      document.querySelectorAll('#overview *, #rail *, #results *, .top *').forEach(el => {
        const r = el.getBoundingClientRect(); if (!r.width || r.right <= vw + 0.5) return;
        if (el.closest('pre, .tblw, .railscroll')) return;
        out.push(el.tagName + '.' + el.className + ' right=' + Math.round(r.right));
      });
      return out.slice(0, 5);
    });
    if (over.length) bad(run, 'elements past the right edge: ' + over.join(' | '));
    // ---- (1) commands byte-for-byte + Copy -----------------------------------
    const want = T.fences(e.md);
    const got = await page.evaluate(() => [...document.querySelectorAll('#ovbody .cblock:not(.bare) pre')].map(p => p.textContent));
    if (JSON.stringify(got) !== JSON.stringify(want)) {
      bad(run, 'fenced text differs: want ' + want.length + ' boxes, got ' + got.length);
      for (let i = 0; i < Math.max(want.length, got.length); i++) if (want[i] !== got[i]) { console.log('    want:', JSON.stringify(want[i]), '\n    got: ', JSON.stringify(got[i])); break; }
    }
    const bare = await page.evaluate(() => [...document.querySelectorAll('#ovbody .cblock.bare pre')].map(p => p.textContent));
    if (bare.length) bad(run, 'prose boxed as a command: ' + JSON.stringify(bare));
    if (v.w === 1366) {
      const btns = await page.$$('#ovbody .cblock:not(.bare) .copybtn');
      for (let i = 0; i < btns.length; i++) {
        await btns[i].click();
        const clip = await page.evaluate(() => navigator.clipboard.readText());
        if (clip !== want[i]) { bad(run, 'Copy #' + i + ' differs: ' + JSON.stringify(clip) + ' vs ' + JSON.stringify(want[i])); break; }
      }
      const cover = await page.evaluate(() => [...document.querySelectorAll('#ovbody .cblock')].filter(cb => {
        const a = cb.querySelector('.copybtn').getBoundingClientRect(), p = cb.querySelector('pre').getBoundingClientRect();
        return !(a.bottom <= p.top + 0.5 || a.top >= p.bottom);
      }).length);
      if (cover) bad(run, cover + ' Copy buttons overlap their command');
      await page.click('[data-act="copyans"]');
      const ans = await page.evaluate(() => navigator.clipboard.readText());
      if (ans !== (e.mdRaw || e.md).trim()) bad(run, 'Copy answer is not the model markdown');
    }
    // ---- (2) no literal markdown markup visible -------------------------------
    const raw = await page.evaluate(() => {
      const out = [];
      document.querySelectorAll('#ovbody p, #ovbody .lit, #ovbody td, #ovbody th, #ovbody h1, #ovbody h2, #ovbody h3, #ovbody h4, #ovbody h5, #ovbody h6, #ovbody .callout, #ovbody .cb-warn, #ovbody .cb-fill li, #ovbody .ph-other li').forEach(el => {
        const c = el.cloneNode(true); c.querySelectorAll('code, pre, a.chip').forEach(k => k.remove());
        const t = c.textContent;
        const boldStart = el.firstElementChild && el.firstElementChild.tagName === 'STRONG' && el.textContent.trim().startsWith(el.firstElementChild.textContent.trim());
        if (/\*\*|__|`|^\s*#{1,6}\s|^\s*\||\|\s*$|^\s*>|^\s*[-*+]\s|~~|\\[<>*_|]|⟦/.test(t) || (!boldStart && /^\s*\d+[.)]\s/.test(t))) out.push(el.tagName + ': ' + t.slice(0, 90));   // "**1. Label.**" is the model's own bold text, not a list marker
      });
      return out;
    });
    if (raw.length) bad(run, 'literal markdown visible: ' + raw.slice(0, 4).join(' || '));
    // ---- (3) chips: end of block + right card ---------------------------------
    const chips = await page.evaluate(() => {
      const res = { n: 0, bad: [], pop: [] };
      document.querySelectorAll('#ovbody a.chip').forEach(ch => {
        res.n++;
        const par = ch.parentElement;
        if (ch.closest('pre')) res.bad.push('chip inside a code box');
        if (par.classList.contains('cb-head')) return;
        if (!par.matches('p, .lit, td, th, .callout, .cb-warn')) res.bad.push('chip in unexpected parent ' + par.tagName + '.' + par.className);
        let nx = ch.nextSibling; while (nx && nx.nodeType === 3 && !nx.textContent.trim()) nx = nx.nextSibling;
        if (nx) res.bad.push('chip is not last in its block: ' + par.textContent.slice(0, 50));
        if (par.matches('td, th') && par.nextElementSibling) res.bad.push('chip not in the last cell of its row');
        if (par.querySelectorAll(':scope > a.chip').length > 1) res.bad.push('more than one chip in a block');
      });
      return res;
    });
    chips.bad.forEach(m => bad(run, m));
    let placed = 0;
    for (const x of e.expect) {
      const r = await page.evaluate(x => {
        let el = null;
        if (x.kind === 'fence') el = document.querySelectorAll('#ovbody .cblock:not(.bare)')[x.ord];
        else {
          const c = [...document.querySelectorAll('#ovbody p, #ovbody .lit, #ovbody tr, #ovbody .callout, #ovbody .cb-warn')].filter(n => n.textContent.includes(x.snippet));
          el = c[c.length - 1];
        }
        if (!el) return { err: 'block not found' };
        const chip = x.kind === 'fence' ? el.querySelector('.cb-head a.chip') : (el.matches('tr') ? el.querySelector('td:last-child > a.chip') : el.querySelector(':scope > a.chip'));
        if (!chip) return { err: 'no chip on its block' };
        showPop(chip);
        const urls = [...document.querySelectorAll('#pop a.prow')].map(a => a.dataset.url), names = [...document.querySelectorAll('#pop .ptitle')].map(a => a.textContent);
        hidePop();
        const ids = chip.dataset.c.split(',');
        return { urls, names, cardUrls: ids.map(i => (CUR.hits[+i] || {}).url), href: chip.getAttribute('href') };
      }, x);
      if (r.err) { bad(run, 'citation for "' + (x.snippet || 'fence ' + x.ord) + '": ' + r.err); continue; }
      if (!r.urls.includes(x.source) || !r.cardUrls.includes(x.source)) bad(run, 'chip for "' + (x.snippet || 'fence ' + x.ord) + '" does not name the cited source ' + x.source);
      else placed++;
    }
    // every chip's popover rows are real cards
    const orphan = await page.evaluate(() => [...document.querySelectorAll('#ovbody a.chip')].filter(ch => ch.dataset.c.split(',').some(i => !/^\d+$/.test(i) || !CUR.hits[+i])).length);
    if (orphan) bad(run, orphan + ' chips do not resolve to a card');
    // ---- (4) every Fill-in bullet reachable ------------------------------------
    const fb = T.fillBullets(e.md);
    const fillTxt = await page.evaluate(() => [...document.querySelectorAll('#ovbody .cb-fill, #ovbody .ph-other')].map(n => n.textContent).join('\n'));
    let fmiss = 0; fb.forEach(f => { if (!f.snippet || !fillTxt.includes(f.snippet)) { fmiss++; bad(run, 'Fill-in bullet not in the DOM: ' + f.raw.slice(0, 70)); } });
    // ---- nothing dropped: every word of the markdown is somewhere in the page ---
    const lost = await page.evaluate(md => {
      const txt = document.querySelector('#ovbody').textContent.replace(/\s+/g, ' ');
      const words = md.replace(/```[^\n]*|~~~[^\n]*/g, ' ').split(/[\s`*|_\[\]()\\#>~-]+/).filter(w => w.length >= 5);
      return words.filter(w => !txt.includes(w)).slice(0, 6);
    }, e.md.replace(/\*\*Example:\*\*\s*$/, '').replace(/\*\*Fill in:\*\*/gi, ''));
    if (lost.length) bad(run, 'text missing from the page: ' + lost.join(', '));
    if (page._errors.length) bad(run, 'page errors: ' + page._errors.join(' | '));
    const ext = page._reqs.filter(u => !u.startsWith(T.BASE));
    if (ext.length) bad(run, 'external requests: ' + ext.join(', '));
    rows.push({ run, boxes: want.length, chips: chips.n, cites: e.expect.length, placed, fill: fb.length, clamp: col.clamp, cut: Math.round(col.cut), total: Math.round(col.total), box1: Math.round(col.boxB) });
    console.log(run.padEnd(18), 'boxes', String(want.length).padStart(2), 'chips', String(chips.n).padStart(2), 'cites ' + placed + '/' + e.expect.length, 'fill', fb.length - fmiss + '/' + fb.length,
      col.clamp ? 'collapsed ' + Math.round(col.cut) + ' of ' + Math.round(col.total) + 'px (box1 ends ' + Math.round(col.boxB) + ')' : 'not collapsed (' + Math.round(col.total) + 'px)');
    await c.close();
  }
  await b.close();
  T.fs.writeFileSync(T.path.join(T.DIR, 'render_results.json'), JSON.stringify(rows, null, 1));
  console.log('\n' + rows.length + ' runs, ' + fails + ' failures');
  process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
