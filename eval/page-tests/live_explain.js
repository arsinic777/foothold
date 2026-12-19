// Real-browser check of the installed page against the live server (2 paid model calls):
// the Explain toggle and a situation question. Run: node eval/page-tests/live_explain.js
const pw = require('playwright-core');
(async () => {
  const b = await pw.chromium.launch({ headless: true });
  const c = await b.newContext({ viewport: { width: 1366, height: 768 }, permissions: ['clipboard-read', 'clipboard-write'] });
  const p = await c.newPage(); const errs = [], api = [];
  p.on('pageerror', e => errs.push(e.message));
  p.on('console', m => { if (m.type() === 'error') errs.push(m.text()); });
  p.on('request', r => { if (r.url().includes('/api/ai')) api.push(r.url()); });
  const ask = async (q) => {
    await p.fill('#q', q); await p.keyboard.press('Enter');
    await p.waitForFunction(() => { const f = document.querySelector('#ovfoot'); return f && f.offsetParent !== null && /Generated|claude|traced|unverified/i.test(f.textContent); }, null, { timeout: 90000 });
  };
  const stats = () => p.evaluate(() => ({
    boxes: document.querySelectorAll('#ovbody .cblock').length,
    heads: [...document.querySelectorAll('#ovbody h2,#ovbody h3')].map(h => h.textContent.trim()),
    text: document.querySelector('#ovbody').innerText.slice(0, 260),
    foot: document.querySelector('#ovfoot').innerText.replace(/\s+/g, ' ').slice(0, 200),
    rail: document.querySelectorAll('#rail .rcard, #rail [class*=card]').length,
    more: !!document.querySelector('.morebtn, #morebtn, [class*=more]'),
  }));
  await p.goto('http://127.0.0.1:8080/');
  const tog = p.locator('.toggle[data-tog="explain"]');
  console.log('explain toggle present:', await tog.count() === 1, '| on before click:', await tog.evaluate(e => e.classList.contains('on')));
  // 1) situation question, Explain off
  await ask('sudo -l shows i can run /usr/bin/find as root on 10.10.10.5, how do i get root');
  let s = await stats();
  console.log('\n[situation] api url has explain:', /explain=1/.test(api[api.length - 1]));
  console.log('[situation] boxes', s.boxes, '| headings', JSON.stringify(s.heads)); console.log('[situation] text:', s.text.replace(/\n+/g, ' | '));
  const first = await p.evaluate(() => { const pre = document.querySelector('#ovbody .cblock pre'); return pre ? pre.textContent : null; });
  console.log('[situation] first command box:', JSON.stringify(first)); console.log('[situation] footer:', s.foot);
  await p.screenshot({ path: 'live_situation.png' });
  // 2) same question, Explain on
  await tog.click();
  console.log('\nexplain on after click:', await tog.evaluate(e => e.classList.contains('on')));
  await ask('sudo -l shows i can run /usr/bin/find as root on 10.10.10.5, how do i get root');
  s = await stats();
  console.log('[explain] api url:', api[api.length - 1].replace(/^.*\/api\/ai\?/, '').slice(-60), '| has explain=1:', /explain=1/.test(api[api.length - 1]));
  console.log('[explain] boxes', s.boxes, '(limit 2) | headings', JSON.stringify(s.heads)); console.log('[explain] footer:', s.foot);
  console.log('[explain] page url:', p.url().replace('http://127.0.0.1:8080', ''));
  console.log('\npaid requests:', api.length, '| page errors:', errs.length, errs.slice(0, 3));
  await b.close();
})().catch(e => { console.error('TEST FAILED:', e.message); process.exit(1); });
