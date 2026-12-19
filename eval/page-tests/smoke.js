// quick look: node smoke.js <mock> [width] [dark] -> shots/smoke_<mock>_<w>.png (+ expanded)
const T = require('./lib');
(async () => {
  const name = process.argv[2] || 'new_shape', w = +(process.argv[3] || 1366), dark = process.argv[4] === 'dark';
  const b = await T.launch();
  const { page } = await T.ctx(b, { mock: name, w, h: w < 600 ? 844 : 768, dark });
  const e = T.expectOf(name);
  await page.goto(T.BASE + '/?q=' + encodeURIComponent(e.q));
  await T.done(page);
  await T.shot(page, 'smoke_' + name + '_' + w + (dark ? '_dark' : ''));
  const info = await page.evaluate(() => ({ cut: CUR.cut, clamp: document.querySelector('#ovwrap').classList.contains('clamp'), h: document.querySelector('#ovbody').getBoundingClientRect().height,
    chips: document.querySelectorAll('#ovbody a.chip').length, boxes: document.querySelectorAll('#ovbody .cblock').length, sw: document.documentElement.scrollWidth, btn: document.querySelector('#morebtn').textContent }));
  console.log(JSON.stringify(info));
  if (info.clamp) { await page.click('#morebtn'); await page.waitForTimeout(100); }
  await T.shot(page, 'smoke_' + name + '_' + w + (dark ? '_dark' : '') + '_full', { fullPage: true });
  console.log('errors:', page._errors);
  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
