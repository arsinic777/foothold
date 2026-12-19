// The answer AS THE READER SEES IT: render each answer .md of a folder in the page and write the visible text
// (folded copies, collapsed placeholder lists and buttons left out) to <out dir>/<id>.txt.   No model call.
//   node export_visible.js <answers dir> <out dir> [older page file in this folder]
const T = require('./lib');
const [dir, out, alt] = process.argv.slice(2);
T.fs.mkdirSync(out, { recursive: true });
(async () => {
  const b = await T.launch(); const { page } = await T.ctx(b, { w: 1100 });
  if (alt) await page.route(T.BASE + '/', r => r.fulfill({ body: T.fs.readFileSync(T.path.join(T.DIR, alt), 'utf8'), contentType: 'text/html; charset=utf-8' }));
  await page.goto(T.BASE + '/'); await page.waitForFunction(() => typeof buildDoc === 'function');
  for (const f of T.fs.readdirSync(dir).filter(x => x.endsWith('.md')).sort()) {
    let t = T.fs.readFileSync(T.path.join(dir, f), 'utf8'); if (t.startsWith('<!--')) t = t.split('\n').slice(1).join('\n');
    const q = (/^# Q: (.*)$/m.exec(t) || [, ''])[1]; const md = t.replace(/^(# [^\n]*\n)+/, '').trim();
    const txt = await page.evaluate(s => { const d = document.createElement('div'); d.className = 'md'; d.style.width = '760px'; d.innerHTML = buildDoc(s, null, true).blocks.join(''); document.body.appendChild(d);
      d.querySelectorAll('.copybtn, .cb-show, .cb-ph, .cb-fill, .cb-lang').forEach(x => x.remove());
      d.querySelectorAll('.cb-same').forEach(x => { x.textContent = '[same command as above - not printed again]'; });
      d.querySelectorAll('pre').forEach(p => { if (p.offsetParent) p.textContent = '    ' + p.textContent.split('\n').join('\n    '); });
      const r = d.innerText.replace(/\n{3,}/g, '\n\n').trim(); d.remove(); return r; }, md);
    T.fs.writeFileSync(T.path.join(out, f.replace(/\.md$/, '.txt')), 'QUESTION: ' + q + '\n\n' + txt + '\n');
  }
  await b.close(); console.log('wrote', T.fs.readdirSync(out).length, 'files to', out);
})();
