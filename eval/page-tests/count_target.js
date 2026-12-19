// How much of a folder of answers the "My target" values reach.  node count_target.js <folder of .md> ['<json target>']
// Per answer: command boxes shown, boxes with a saved value in them, boxes folded as repeats, "→ yours:" tags in the
// Fill-in list, and the placeholders that are still on screen. Needs dev_server.py.
const T = require('./lib');
const dir = process.argv[2], tgt = JSON.parse(process.argv[3] || '{"ip":"10.10.10.5","me":"10.10.14.7","domain":"corp.local","user":"svc_sql","password":"Passw0rd!"}');
(async () => {
  const b = await T.launch(), { page } = await T.ctx(b, {});
  await page.goto(T.BASE + '/');
  await page.evaluate(t => { TF.forEach(f => { TGT[f] = t[f] || ''; }); TGT_VER++; }, tgt);
  let tot = { boxes: 0, filled: 0, same: 0, tags: 0, left: 0 };
  for (const f of T.fs.readdirSync(dir).filter(x => x.endsWith('.md')).sort()) {
    const md = T.fs.readFileSync(T.path.join(dir, f), 'utf8').replace(/^<!--[\s\S]*?-->\n# Q:[^\n]*\n\n/, '');
    const r = await page.evaluate(s => {
      const doc = buildDoc(s, null, true), d = document.createElement('div'); d.innerHTML = doc.blocks.join('');
      d.querySelectorAll('code[data-ci]').forEach(c => { const v = doc.codes[+c.dataset.ci]; if (typeof v === 'string' && c.textContent !== v) c.textContent = v; });
      tvApply(d);
      const vis = [...d.querySelectorAll('.cblock')].filter(x => !x.classList.contains('same'));
      const left = []; vis.forEach(x => (x.querySelector('pre').textContent.match(/<[^<>\n]{1,40}>|\{\{[^}\n]{1,40}\}\}/g) || []).forEach(p => left.push(p)));
      return { boxes: vis.length, filled: vis.filter(x => x.classList.contains('tv')).length, same: d.querySelectorAll('.cblock.same').length,
        tags: (s.match(/→\s*yours:/g) || []).length, left: [...new Set(left)], shown: vis.filter(x => x.classList.contains('tv')).map(x => x.querySelector('pre').textContent.split('\n')[0].slice(0, 110)) };
    }, md);
    Object.keys(tot).forEach(k => { tot[k] += k === 'left' ? r.left.length : r[k]; });
    console.log(`${f.padEnd(8)} boxes ${String(r.boxes).padStart(2)}  with your values ${String(r.filled).padStart(2)}  folded ${r.same}  tags ${r.tags}  still placeholders: ${r.left.join(' ') || '-'}`);
    if (process.env.SHOW) r.shown.forEach(x => console.log('      ' + x));
  }
  console.log('\nTOTAL', JSON.stringify(tot));
  await b.close();
})().catch(e => { console.error(e); process.exit(2); });
