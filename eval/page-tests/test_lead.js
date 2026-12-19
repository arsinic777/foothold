// lead highlight on the 12 answers + the live one: print what gets highlighted
const T = require('./lib');
(async () => { const b = await T.launch(); const { page } = await T.ctx(b, {}); await page.goto(T.BASE + '/');
  const files = []; for (let n = 1; n <= 12; n++) files.push(JSON.parse(T.fs.readFileSync(T.path.join(T.DIR, 'streams', 'old_q' + String(n).padStart(2, '0') + '.expect.json'), 'utf8')).md);
  for (const x of ['live_answer.md', 'new_shape.md']) { const fp = T.path.join(T.DIR, x); if (T.fs.existsSync(fp)) files.push(T.fs.readFileSync(fp, 'utf8')); }   // optional extras
  for (const f of files) { const r = await page.evaluate(s => { const d = document.createElement('div'); d.innerHTML = renderMD(s); const m = d.querySelectorAll('mark.key'); const p = d.querySelector('p.lead');
    return { n: m.length, mark: m[0] ? m[0].textContent : '', lead: p ? p.textContent.length : -1 }; }, f); console.log(r.n, '[' + r.mark.length + '/' + r.lead + ']', r.mark.slice(0, 150)); }
  await b.close(); })();
