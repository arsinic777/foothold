// How many commands does the reader SEE twice? Renders every answer .md of a folder in the real page (no model call)
// and counts, per answer: boxes = visible command boxes whose text is identical to an earlier visible box (outside
// "From your notes"); inline = a whole command of a visible box also written inline in the sentence right above it.
//   node count_repeats.js <answers dir> [page file relative to this folder, default index.html]
const T = require('./lib');
const dir = process.argv[2], alt = process.argv[3];
(async () => {
  const b = await T.launch(); const { page } = await T.ctx(b, {});
  if (alt) await page.route(T.BASE + '/', r => r.fulfill({ body: T.fs.readFileSync(T.path.join(T.DIR, alt), 'utf8'), contentType: 'text/html; charset=utf-8' }));   // an older copy of the page, for before/after
  await page.goto(T.BASE + '/');
  await page.waitForFunction(() => typeof buildDoc === 'function');
  let tb = 0, ti = 0, ab = 0, ai = 0, n = 0, folded = 0, pointed = 0;
  for (const f of T.fs.readdirSync(dir).filter(x => x.endsWith('.md')).sort()) {
    let t = T.fs.readFileSync(T.path.join(dir, f), 'utf8'); if (t.startsWith('<!--')) t = t.split('\n').slice(1).join('\n');
    const md = t.replace(/^(# [^\n]*\n)+/, '').trim();
    const r = await page.evaluate(s => {
      const d = document.createElement('div'); d.className = 'md'; d.id = 'ovbody-probe'; d.innerHTML = buildDoc(s, null, true).blocks.join(''); document.body.appendChild(d);
      const norm = x => x.replace(/\s+/g, ' ').trim();
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const seen = new Set(); let boxes = 0, inline = 0;
      const all = [...d.querySelectorAll('.cblock')];
      for (const cb of all) {
        const pre = cb.querySelector('pre'); if (!pre || !vis(pre)) continue;
        const c = norm(pre.textContent); if (!c) continue;
        const notes = !!cb.closest('.sn');
        if (seen.has(c) && !notes) boxes++;
        seen.add(c);
        // the sentence right above this box (same list item, or the previous block)
        const li = cb.closest('li'); const above = li ? li.querySelector(':scope > .lit') : (cb.closest('.blk') && cb.closest('.blk').previousElementSibling);
        if (above) { const lines = pre.textContent.split('\n').map(norm).filter(x => /\S\s+\S/.test(x) && x.length >= 8);
          [...above.querySelectorAll('code')].forEach(k => { if (lines.includes(norm(k.textContent))) inline++; }); }
      }
      const out = { boxes, inline, folded: d.querySelectorAll('.cblock.same').length, pointed: (d.textContent.match(/the command below|The command below/g) || []).length };
      d.remove(); return out;
    }, md);
    n++; tb += r.boxes; ti += r.inline; ab += r.boxes > 0; ai += r.inline > 0; folded += r.folded; pointed += r.pointed;
    if (process.argv.includes('-v') && (r.boxes || r.inline)) console.log(f, r);
  }
  console.log(`${n} answers | repeated boxes on screen: ${tb} (in ${ab} answers) | command inline + boxed: ${ti} (in ${ai} answers) | folded: ${folded} | sentences pointed at the box: ${pointed}`);
  await b.close();
})();
