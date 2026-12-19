// Final screenshots (settled, animations finished).  node shots.js
const T = require('./lib');
(async () => {
  const b = await T.launch();
  const go = async (mock, o, q) => { const x = await T.ctx(b, Object.assign({ mock, speed: 80 }, o)); await x.page.goto(T.BASE + '/?q=' + encodeURIComponent(q || T.expectOf(mock).q)); await T.done(x.page); await x.page.waitForTimeout(1300); return x; };
  let x = await go('new_shape', {});
  await T.shot(x.page, '02_collapsed_1366_light');
  await x.page.click('#morebtn'); await x.page.waitForTimeout(100);
  await T.shot(x.page, '03_expanded_1366_light_full', { fullPage: true });
  await T.shot(x.page, '03_expanded_1366_light_fold');
  await x.c.close();
  x = await go('new_shape', { dark: true });
  await T.shot(x.page, '07_dark_collapsed_1366');
  await x.page.hover('#ovbody a.chip'); await x.page.waitForTimeout(150); await T.shot(x.page, '07_dark_popover_1366');
  await x.page.mouse.move(3, 3); await x.page.click('#morebtn'); await x.page.waitForTimeout(350);
  await T.shot(x.page, '07_dark_expanded_1366_full', { fullPage: true });
  await x.c.close();
  x = await go('new_shape', { w: 390, h: 844 });
  await T.shot(x.page, '06_narrow_390_collapsed_light');
  await x.page.evaluate(() => document.querySelector('#rail').scrollIntoView({ block: 'center' })); await T.shot(x.page, '06_narrow_390_strip_light');
  await x.page.click('#morebtn'); await T.shot(x.page, '06_narrow_390_expanded_light_full', { fullPage: true });
  await x.c.close();
  x = await go('new_shape', { w: 390, h: 844, dark: true });
  await T.shot(x.page, '06_narrow_390_collapsed_dark');
  await x.c.close();
  for (const m of ['old_q04', 'old_q07', 'new_q09', 'new_q02', 'new_q06']) {
    x = await go(m, {}); await T.shot(x.page, '02_collapsed_' + m);
    if (m === 'old_q04' || m === 'new_q06') { await x.page.click('#morebtn'); await T.shot(x.page, '03_expanded_' + m + '_full', { fullPage: true }); }
    await x.c.close();
  }
  x = await go('new_truncated', {}); await x.page.evaluate(() => document.querySelector('#ovnote').scrollIntoView({ block: 'center' })); await T.shot(x.page, '08_truncated'); await x.c.close();
  x = await go('new_unverified', { dark: true }); await T.shot(x.page, '09_unverified_dark'); await x.c.close();
  x = await go('new_unverified', {}); await T.shot(x.page, '09_unverified_light'); await x.c.close();
  x = await go('old_error_nodone', { dark: true }); await T.shot(x.page, '10_error_partial_dark'); await x.c.close();
  x = await go('notincorpus', {}); await T.shot(x.page, '11_not_in_corpus'); await x.c.close();
  await b.close(); console.log('shots written to', T.SHOTS);
})().catch(e => { console.error(e); process.exit(1); });
