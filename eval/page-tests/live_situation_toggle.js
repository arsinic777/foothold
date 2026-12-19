// Real-browser check: the Situation toggle forces the situation layout on a topic-style question (1 paid call).
const pw = require('playwright-core');
(async () => {
  const b = await pw.chromium.launch({ headless: true }); const p = await (await b.newContext({ viewport: { width: 1366, height: 768 } })).newPage();
  const errs = [], api = []; p.on('pageerror', e => errs.push(e.message)); p.on('request', r => { if (r.url().includes('/api/ai')) api.push(r.url()); });
  await p.goto('http://127.0.0.1:8080/');
  const tog = p.locator('.toggle[data-tog="situation"]'); await tog.click();
  console.log('situation toggle on:', await tog.evaluate(e => e.classList.contains('on')));
  await p.fill('#q', 'kerberoast with svc_sql and password Summer2024 against dc01.corp.local'); await p.keyboard.press('Enter');
  await p.waitForFunction(() => { const f = document.querySelector('#ovfoot'); return f && f.offsetParent !== null && /traced|unverified|Generated/i.test(f.textContent); }, null, { timeout: 90000 });
  const r = await p.evaluate(() => ({ t: document.querySelector('#ovbody').innerText.slice(0, 330), first: (document.querySelector('#ovbody .cblock pre') || {}).textContent, foot: document.querySelector('#ovfoot').innerText.replace(/\s+/g, ' ').match(/✓[^C]*|[0-9]+ unverified/) }));
  console.log('api has situation=1:', /situation=1/.test(api[0]), '| "For your situation" shown:', /For your situation/.test(r.t));
  console.log('first command:', JSON.stringify(r.first)); console.log('footer check:', r.foot && r.foot[0]); console.log('page errors:', errs.length);
  await b.close();
})().catch(e => { console.error('TEST FAILED:', e.message); process.exit(1); });
