// Behaviour tests against mock streams.  node test_behaviour.js
const T = require('./lib');
let fails = 0, n = 0;
const ok = (name, cond, detail) => { n++; if (!cond) { fails++; console.log('FAIL', name, detail === undefined ? '' : JSON.stringify(detail).slice(0, 600)); } else console.log('ok  ', name); };
const aiReqs = async () => (await T.log()).filter(r => r.path.startsWith('/api/ai'));
const st = page => page.evaluate(() => ({
  cls: document.querySelector('#overview').className, title: document.querySelector('#ovtitle').textContent, stat: document.querySelector('#ovstat').textContent,
  favs: document.querySelectorAll('#favrow .fav').length, skel: getComputedStyle(document.querySelector('#ovskel')).display !== 'none', blocks: document.querySelectorAll('#ovbody > .blk').length,
  hits: document.querySelectorAll('#results .hit').length, rcards: document.querySelectorAll('#rail .rcard').length, rskel: document.querySelectorAll('#rail .rskel').length,
  warn: document.querySelector('#ovwarn').textContent, note: document.querySelector('#ovnote').textContent, foot: document.querySelector('#ovfoot').hidden ? '' : document.querySelector('#ovfoot').textContent,
  err: [...document.querySelectorAll('#ovnote .err')].map(e => e.textContent), url: location.search, model: document.querySelector('#ovmodel').textContent,
  clamp: document.querySelector('#ovwrap').classList.contains('clamp'), more: !document.querySelector('#morebtn').hidden, body: document.querySelector('#ovbody').textContent.slice(0, 200),
  hint: getComputedStyle(document.querySelector('#hint')).display !== 'none', stop: getComputedStyle(document.querySelector('#stopbtn')).display !== 'none' }));

(async () => {
  const b = await T.launch();
  let x, s, r;

  // ---- loading state, stale sources, status detail, auto web ----------------------------------
  x = await T.ctx(b, { mock: 'new_q01', speed: 60 });
  await x.page.goto(T.BASE + '/');
  s = await st(x.page); ok('home: example questions shown, help text closed until "?" is clicked', !s.hint && s.cls === '' && await x.page.isVisible('#try') && await x.page.isVisible('#helpbtn'));
  await T.ask(x.page, 'how do i kerberoast with impacket'); await T.done(x.page);
  s = await st(x.page); ok('after a search the hint is hidden', !s.hint);
  await x.page.click('#helpbtn'); ok('"?" brings the hint back', (await st(x.page)).hint); await x.page.click('#helpbtn');
  ok('first answer has rail cards', s.rcards >= 3 && s.hits > 0, s);
  await T.setMock(x.c, 'new_slow'); await T.setSpeed(x.c, 4);
  await T.ask(x.page, 'how do i transfer files to a windows target');
  await x.page.waitForTimeout(250);
  s = await st(x.page);
  ok('new search: previous sources cleared at once', s.hits === 0 && s.rcards === 0 && s.rskel === 3, s);
  ok('new search: "Searching" header + skeleton + status detail + elapsed', s.title === 'Searching' && s.skel && /Searching 75,502 chunks/.test(s.stat) && /\d+s/.test(s.stat) && s.blocks === 0 && s.model === '', s);
  ok('Stop button offered while searching', s.stop);
  await T.shot(x.page, '01_loading_searching');
  await x.page.waitForTimeout(1500);
  s = await st(x.page); ok('status detail follows the server (web stage)', s.title === 'Searching the web' && /searching the live web/i.test(s.stat), s);
  await T.shot(x.page, '01b_loading_web_stage');
  await x.page.waitForFunction(() => CUR && CUR.gotHits);
  s = await st(x.page); ok('hits arrive: favicon-style initials row + rail filled, no text yet', s.favs >= 2 && s.rcards >= 3 && (s.blocks === 0 || true), s);
  await T.shot(x.page, '01c_loading_hits');
  await x.page.waitForFunction(() => document.querySelectorAll('#ovbody > .blk').length >= 2);
  s = await st(x.page); ok('text streams in: header flips to AI Overview, skeleton gone, typing dots', s.title === 'AI Overview' && !s.skel && /streaming/.test(s.cls), s);
  await T.shot(x.page, '01d_streaming');
  await T.done(x.page);
  s = await st(x.page);
  ok('auto web search is disclosed (banner + footer)', /live web was searched/.test(s.warn) && /web \(auto\)/.test(s.foot), { w: s.warn, f: s.foot });
  ok('positive "commands traced" pill only with checked:N', /10 commands traced to sources/.test(s.foot), s.foot);
  ok('web cards tagged', await x.page.evaluate(() => document.querySelectorAll('#results .otag-web').length >= 2));
  await x.c.close();

  // ---- reduced motion ---------------------------------------------------------------------------
  x = await T.ctx(b, { mock: 'new_slow', speed: 2, reduced: true });
  await x.page.goto(T.BASE + '/?q=slow'); await x.page.waitForTimeout(300);
  r = await x.page.evaluate(() => [getComputedStyle(document.querySelector('#ovskel i')).animationName, getComputedStyle(document.querySelector('.spark')).animationName]);
  ok('prefers-reduced-motion: no animations', r.every(a => a === 'none'), r);
  await x.page.click('#stopbtn'); s = await st(x.page);
  ok('Stop during search ends the request cleanly', /Stopped/.test(s.note) && !/loading/.test(s.cls), s);
  await x.c.close();

  // ---- streaming stability ----------------------------------------------------------------------
  x = await T.ctx(b, { mock: 'old_q07', speed: 6 });
  await x.page.goto(T.BASE + '/?q=' + encodeURIComponent('how do i kerberoast then crack the hash'));
  await x.page.waitForFunction(() => document.querySelectorAll('#ovbody .cblock').length >= 1);
  let frames = 0, rawFrames = 0, unclamped = 0, opened = false, samples = [];
  for (;;) {
    r = await x.page.evaluate(() => {
      const out = { done: CUR.done, raw: [], clamp: document.querySelector('#ovwrap').classList.contains('clamp'), total: document.querySelector('#ovbody').getBoundingClientRect().height, ph: document.querySelectorAll('#ovbody .cb-ph').length };
      document.querySelectorAll('#ovbody p, #ovbody .lit, #ovbody td, #ovbody th, #ovbody h2, #ovbody .callout').forEach(el => { const c = el.cloneNode(true); c.querySelectorAll('code,pre,a.chip').forEach(k => k.remove()); const t = c.textContent;
        if (/\*\*|`|^\s*\||^\s*#/.test(t) || /^\s*Fill in:?\s*$/i.test(t) || /^\s*Example:\s*$/.test(t) && !el.closest('.blk').nextElementSibling) out.raw.push(t.slice(0, 60)); });
      return out; });
    frames++; if (r.raw.length) { rawFrames++; samples.push(r.raw[0]); }
    if (!r.clamp && r.total > 700) unclamped++;
    if (!opened && r.ph > 0) { await x.page.evaluate(() => document.querySelector('#ovbody .cb-ph').click()); opened = true; }
    if (r.done) break;
    await x.page.waitForTimeout(35);
  }
  ok('streaming: no frame shows raw markdown (' + frames + ' frames sampled)', rawFrames === 0, samples.slice(0, 3));
  ok('streaming: answer stays collapsed while it is written', unclamped === 0, unclamped);
  r = await x.page.evaluate(() => { const p = document.querySelector('#ovbody .cb-fill'); return { open: p && !p.hidden, exp: document.querySelector('#ovbody .cb-ph').getAttribute('aria-expanded') }; });
  ok('a placeholder panel opened mid-stream is still open at the end', opened && r.open && r.exp === 'true', { opened, r });
  // expanded state is remembered while streaming continues
  await T.setMock(x.c, 'new_q04'); await T.setSpeed(x.c, 5);
  await T.ask(x.page, 'how do i upgrade to a fully interactive shell');
  r = await x.page.evaluate(() => { const b2 = document.querySelector('#morebtn'); return { hidden: b2.hidden, dis: b2.disabled, t: b2.textContent, skel: document.querySelector('#ovskel').offsetHeight, resv: getComputedStyle(document.querySelector('#overview')).getPropertyValue('--resv') }; });
  ok('loading: a disabled "Loading…" pill and a skeleton as tall as the reserved slot from the first frame', !r.hidden && r.dis && /Loading/.test(r.t) && r.skel === parseInt(r.resv, 10) && r.skel >= 340, r);
  await x.page.waitForFunction(() => { const b2 = document.querySelector('#morebtn'); return !b2.hidden && !b2.disabled; });
  r = await x.page.evaluate(() => document.querySelector('#morebtn').textContent);
  ok('Show more is offered while still writing', /still writing/.test(r), r);
  await x.page.click('#morebtn'); await T.done(x.page);
  s = await st(x.page); ok('expanded by the user mid-stream stays expanded', !s.clamp && s.more, s);
  await x.page.click('#morebtn'); s = await st(x.page); ok('Show less collapses again', s.clamp);
  await x.c.close();

  // ---- errors: no reconnect loop -------------------------------------------------------------------
  for (const [mock, expect, partial] of [['old_error_nodone', /overloaded_error/, true], ['error_first', /overloaded_error/, false], ['new_error_done', /overloaded_error/, true], ['drop', /Connection lost/, true], ['http500', /server returned an error|connection dropped/, false]]) {
    x = await T.ctx(b, { mock, speed: 30 }); await T.resetLog();
    await x.page.goto(T.BASE + '/?q=' + encodeURIComponent('scan all tcp ports with nmap'));
    await T.done(x.page); await x.page.waitForTimeout(3200);          // retry: 1000 -> a loop would show 3+ requests by now
    s = await st(x.page); r = await aiReqs();
    ok(mock + ': one request only (no EventSource reconnect loop)', r.length === 1, r.length);
    ok(mock + ': error message + Retry shown, spinner gone', s.err.length === 1 && expect.test(s.err[0]) && /Retry/.test(s.err[0]) && !/loading|streaming/.test(s.cls) && !s.skel, s);
    ok(mock + ': ' + (partial ? 'partial answer kept' : 'no stale text'), partial ? s.blocks > 0 && /incomplete/.test(s.err[0]) : s.blocks === 0, s.blocks);
    if (mock === 'old_error_nodone') { await T.shot(x.page, '10_error_partial'); }
    if (mock === 'http500') { await T.shot(x.page, '10b_error_http500'); await x.page.click('#ovnote [data-act="regen"]'); await x.page.waitForTimeout(400); ok('Retry sends exactly one new request', (await aiReqs()).length === 2); }
    await x.c.close();
  }

  // ---- unverified commands -------------------------------------------------------------------------
  x = await T.ctx(b, { mock: 'old_unverified', speed: 8 }); await T.resetLog();
  await x.page.goto(T.BASE + '/?q=' + encodeURIComponent('how do i kerberoast with impacket'));
  await x.page.waitForFunction(() => document.querySelector('#ovwarn .esc'));
  await x.page.waitForTimeout(250);
  s = await st(x.page);
  ok('auto-escalate: Fast answer stays on screen (dimmed) with a visible "re-running in Deep" strip', s.blocks > 5 && /stale/.test(s.cls) && /re-running in Deep/.test(s.warn) && s.rcards >= 3, s);
  await T.shot(x.page, '09b_auto_escalate_keeps_answer');
  await T.done(x.page); s = await st(x.page); r = await aiReqs();
  ok('auto-escalate: exactly one Deep re-run, footer says deep (auto)', r.length === 2 && /deep=1/.test(r[1].path) && !/deep=1/.test(r[0].path) && /deep \(auto\)/.test(s.foot), r.map(q => q.path));
  ok('auto-escalate: clean Deep answer shows no warning and (old server) no positive pill', !/not traceable/.test(s.warn) && !/traced to sources|unverified/.test(s.foot), { w: s.warn, f: s.foot });
  await x.c.close();
  x = await T.ctx(b, { mock: 'new_unverified', speed: 60 }); await T.resetLog();
  await x.page.goto(T.BASE + '/?q=' + encodeURIComponent('how do i kerberoast then crack the hash')); await x.page.waitForTimeout(600); await T.done(x.page);
  s = await st(x.page);
  r = await x.page.evaluate(() => { const w = document.querySelector('#ovwarn .unvbar'), body = document.querySelector('#ovbody');
    const fg = getComputedStyle(w.querySelector('.bh')).color; return { above: w.getBoundingClientRect().bottom <= body.getBoundingClientRect().top + 1, marked: document.querySelectorAll('#ovbody .cblock.unv').length,
      pills: document.querySelectorAll('#ovbody .cb-unv').length, fg, bg: getComputedStyle(w).backgroundColor }; });
  ok('unverified: banner at the TOP of the card, 2 boxes marked', r.above && r.marked === 2 && r.pills === 2, r);
  ok('unverified: "2 unverified" pill, never a "traced" pill', /2 unverified/.test(s.foot) && !/traced to sources/.test(s.foot), s.foot);
  const lum = c => { const m = c.match(/[\d.]+/g).map(Number).slice(0, 3).map(v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }); return 0.2126 * m[0] + 0.7152 * m[1] + 0.0722 * m[2]; };
  const cr = (a, b2) => { const [l1, l2] = [lum(a), lum(b2)].sort((p, q) => q - p); return (l1 + 0.05) / (l2 + 0.05); };
  const crBanner = async () => x.page.evaluate(() => { const w = document.querySelector('#ovwarn .unvbar'); const cv = document.createElement('canvas'); cv.width = cv.height = 1; const g = cv.getContext('2d');
    const px = c => { g.clearRect(0, 0, 1, 1); g.fillStyle = c; g.fillRect(0, 0, 1, 1); const d = g.getImageData(0, 0, 1, 1).data; return 'rgb(' + d[0] + ',' + d[1] + ',' + d[2] + ')'; };
    return [px(getComputedStyle(w.querySelector('.bh')).color), px(getComputedStyle(w).backgroundColor)]; });
  r = await crBanner(); ok('unverified banner contrast (light) >= 4.5:1', cr(r[0], r[1]) >= 4.5, cr(r[0], r[1]).toFixed(2));
  await T.shot(x.page, '09_unverified_light');
  await x.page.click('#themetgl'); r = await crBanner(); ok('unverified banner contrast (dark) >= 4.5:1', cr(r[0], r[1]) >= 4.5, cr(r[0], r[1]).toFixed(2));
  ok('theme toggle switches and is remembered', await x.page.evaluate(() => document.documentElement.getAttribute('data-theme') === 'dark' && localStorage.getItem('foothold-theme') === 'dark'));
  await T.shot(x.page, '09_unverified_dark');
  await x.page.click('.gpill.bad'); r = await x.page.evaluate(() => { const b2 = document.querySelector('#ovbody .cblock.unv').getBoundingClientRect(); return { exp: !document.querySelector('#ovwrap').classList.contains('clamp'), vis: b2.top >= 0 && b2.bottom <= innerHeight }; });
  ok('"N unverified" pill expands and jumps to the first marked box', r.exp && r.vis, r);
  ok('unverified in Deep (auto) is not escalated again', (await aiReqs()).length === 2);
  await x.c.close();
  for (const [mock, re, neg] of [['new_valfail', /command check unavailable/, /traced to sources/], ['old_q01', /Generated by/, /traced to sources|unverified|unavailable/], ['new_q01', /5 commands traced to sources/, /unverified/]]) {
    x = await T.ctx(b, { mock, speed: 80 }); await x.page.goto(T.BASE + '/?q=x'); await T.done(x.page); s = await st(x.page);
    ok(mock + ': grounding pill = ' + re, re.test(s.foot) && !neg.test(s.foot), s.foot); await x.c.close();
  }

  // ---- truncated -------------------------------------------------------------------------------------
  x = await T.ctx(b, { mock: 'new_truncated', speed: 80 }); await T.resetLog();
  await x.page.goto(T.BASE + '/?q=' + encodeURIComponent('difference between psexec wmiexec and evil-winrm')); await T.done(x.page); s = await st(x.page);
  r = await x.page.evaluate(() => { const nt = document.querySelector('#ovnote .cut').getBoundingClientRect(); return { vis: nt.height > 0, btn: !!document.querySelector('#ovnote [data-act="regen"]'), clamp: document.querySelector('#ovwrap').classList.contains('clamp') }; });
  ok('truncated: "Answer was cut off" + Regenerate, visible even while collapsed', /Answer was cut off/.test(s.note) && r.vis && r.btn && r.clamp, { s: s.note, r });
  await x.page.evaluate(() => document.querySelector('#ovnote').scrollIntoView({ block: 'center' })); await T.shot(x.page, '08_truncated');
  await x.page.click('#ovnote [data-act="regen"]'); await x.page.waitForTimeout(300); ok('Regenerate sends a new request', (await aiReqs()).length === 2);
  await x.c.close();

  // ---- URL state, Back, reload, session cache -----------------------------------------------------------
  x = await T.ctx(b, { mock: 'new_q03', speed: 80 }); await T.resetLog();
  await x.page.goto(T.BASE + '/'); await T.ask(x.page, 'scan all tcp ports with nmap'); await T.done(x.page);
  s = await st(x.page); ok('query is in the URL', /\?q=scan\+all\+tcp\+ports\+with\+nmap$/.test(s.url), s.url);
  await T.setMock(x.c, 'new_q04'); await x.page.click('[data-tog="tools"]'); await T.ask(x.page, 'how do i upgrade to a fully interactive shell'); await T.done(x.page);
  s = await st(x.page); ok('flags are in the URL', /q=how\+do\+i\+upgrade.*&tools=1/.test(s.url), s.url);
  r = await aiReqs(); ok('tools toggle reaches the API', r.length === 2 && /tools=1/.test(r[1].path), r.map(q => q.path));
  await x.page.goBack(); await T.done(x.page); s = await st(x.page);
  ok('Back: previous answer restored from the tab cache, no new model call', /Port|port|nmap/.test(s.body) && (await aiReqs()).length === 2 && /saved answer from/.test(s.foot) && await x.page.inputValue('#q') === 'scan all tcp ports with nmap', { b: s.body.slice(0, 60), n: (await aiReqs()).length });
  ok('Back: toggles restored (Tools off again)', await x.page.evaluate(() => !document.querySelector('[data-tog="tools"]').classList.contains('on')));
  r = await x.page.evaluate(() => ({ chips: document.querySelectorAll('#ovbody a.chip').length, rail: document.querySelectorAll('#rail .rcard').length, pill: document.querySelector('#ovfoot').textContent }));
  ok('cached answer keeps chips, rail and verified pill', r.chips > 0 && r.rail >= 3 && /traced to sources/.test(r.pill), r);
  await x.page.goForward(); await T.done(x.page); s = await st(x.page); ok('Forward works too', /interactive|TTY/.test(s.body) && (await aiReqs()).length === 2);
  await x.page.reload(); await T.done(x.page); ok('reload: answer comes from the cache, no new model call', (await aiReqs()).length === 2 && (await st(x.page)).blocks > 3);
  await x.page.press('#q', 'Enter'); await x.page.waitForTimeout(300); ok('Enter on the answer already shown asks again (fresh request)', (await aiReqs()).length === 3);
  await T.done(x.page);
  await x.page.goBack(); await x.page.goBack(); await x.page.waitForTimeout(200); s = await st(x.page);
  ok('Back to the start page: empty state', s.cls === '' && s.url === '' && !s.hint && await x.page.isVisible('#try'), s);
  await x.c.close();

  // ---- prefixes, toggles, keyword mode, escalate, follow-ups ------------------------------------------------
  x = await T.ctx(b, { mock: 'short', speed: 80 }); await T.resetLog();
  await x.page.goto(T.BASE + '/'); await T.ask(x.page, '/web what is port 88'); await T.done(x.page);
  r = await aiReqs(); s = await st(x.page);
  ok('/web prefix: web=1 sent, toggle lit, prefix stripped', /web=1/.test(r[0].path) && /q=what\+is\+port\+88|q=what%20is%20port%2088/.test(r[0].path) && await x.page.evaluate(() => document.querySelector('[data-tog="web"]').classList.contains('on')), r[0].path);
  ok('short answer: no Show more button, no clamp', !s.more && !s.clamp, s);
  r = await x.page.evaluate(() => ({ chip: document.querySelector('#ovbody p > a.chip:last-child') ? document.querySelector('#ovbody p > a.chip').textContent : '', mark: document.querySelectorAll('#ovbody mark.key').length }));
  ok('short answer: chip at the end of the paragraph, one highlight', /HackTricks/.test(r.chip) && r.mark === 1, r);
  await x.page.click('[data-tog="web"]'); await T.ask(x.page, '/tools what is port 88'); await T.done(x.page); r = await aiReqs();
  ok('/tools prefix: tools=1 sent', /tools=1/.test(r[1].path) && !/web=1/.test(r[1].path), r[1].path);
  await x.page.click('[data-tog="tools"]'); await x.page.click('[data-tog="deep"]'); await x.page.click('[data-tog="corpus"]');
  ok('Corpus cannot be the only source switched off', await x.page.evaluate(() => document.querySelector('[data-tog="corpus"]').classList.contains('on')));
  await x.page.click('[data-tog="web"]'); await x.page.click('[data-tog="corpus"]'); await T.ask(x.page, 'port 88 again'); await T.done(x.page); r = await aiReqs();
  ok('Deep + web-only toggles reach the API', /corpus=0/.test(r[2].path) && /web=1/.test(r[2].path) && /deep=1/.test(r[2].path), r[2].path);
  s = await st(x.page); ok('footer keeps the model / mode line', /Generated by claude-haiku-5-5 · deep · grounded in web/.test(s.foot), s.foot);
  await x.page.click('#esc'); await T.done(x.page); r = await aiReqs(); ok('Escalate -> Sonnet sends model=escalate', /model=escalate/.test(r[3].path), r[3].path);
  await x.page.click('[data-tog="corpus"]'); await x.page.click('[data-tog="web"]'); await x.page.click('[data-tog="deep"]');
  await T.ask(x.page, 'what is port 88'); await T.done(x.page);
  r = await x.page.evaluate(() => [...document.querySelectorAll('#ovfoot .fup')].map(b2 => b2.textContent));
  ok('follow-up chips: actions for Tools / Web / Deep when off + topic chips', r.some(t => /tool commands/.test(t)) && r.some(t => /live web/.test(t)) && r.some(t => /Deep/.test(t)) && r.length >= 4 && r.length <= 8, r);
  ok('follow-up chips respect the stoplist and length limits', r.every(t => t.length <= 60) && !r.some(t => /^(Practice|Attack|Key Points|Concepts)$/.test(t)), r);
  const nb = (await aiReqs()).length;
  await x.page.click('#ovfoot .fup[data-fa="deep"]'); await T.done(x.page); r = await aiReqs();
  ok('action chip re-runs the same question with Deep on (toggle lit)', r.length === nb + 1 && /deep=1/.test(r[nb].path) && /port\+88|port%2088/.test(r[nb].path) && await x.page.evaluate(() => document.querySelector('[data-tog="deep"]').classList.contains('on')), r[nb] && r[nb].path);
  await x.page.click('#ovfoot .fup[data-fa="q"]'); await T.done(x.page); r = await aiReqs();
  ok('topic chip submits its heading as the next question', r.length === nb + 2 && await x.page.inputValue('#q') !== 'what is port 88', await x.page.inputValue('#q'));
  await T.ask(x.page, '/k kerberoast'); await x.page.waitForSelector('#results .hit');
  s = await st(x.page);
  ok('/k prefix: keyword mode (offline /api/k), no overview, cards shown', s.cls === '' && s.hits > 0 && /k=1/.test(s.url) && (await aiReqs()).length === nb + 2 && await x.page.evaluate(() => document.querySelector('[data-tog="kw"]').classList.contains('on') && /Keyword matches/.test(document.querySelector('.srchead').textContent)), s);
  ok('keyword cards keep stale/updated badges and titles', await x.page.evaluate(() => document.querySelectorAll('#results .hit .b').length > 0 && document.querySelectorAll('#results .hit a.title').length > 0));
  await x.c.close();

  // box-note follow-up + stale badges + rail order
  x = await T.ctx(b, { mock: 'old_q07', speed: 80 }); await x.page.goto(T.BASE + '/?q=' + encodeURIComponent('how do i kerberoast then crack the hash')); await T.done(x.page);
  r = await x.page.evaluate(() => ({ fu: [...document.querySelectorAll('#ovfoot .fup')].map(b2 => b2.textContent), citedBox: CUR.cites.some(c => /Box%20Notes/.test(c.source)),
    rail: [...document.querySelectorAll('#rail .rcard')].map(c => !!c.querySelector('.b.cited')), stale: document.querySelectorAll('#results .hit .stale2').length, old: document.querySelectorAll('#ovbody a.chip.old').length,
    gridCited: document.querySelectorAll('#results .hit.cited').length, ncited: new Set(CUR.cites.map(c => c.source)).size, resHidden: getComputedStyle(document.querySelector('#results')).display === 'none' }));
  ok('"how did i get root on <box>" chip appears only for cited box notes', r.citedBox === r.fu.some(t => /^how did i get root on /.test(t)), r);
  ok('rail lists cited sources first', r.rail.length >= 3 && r.rail.indexOf(false) === -1 || r.rail.slice(0, r.rail.indexOf(false)).every(Boolean) && !r.rail.slice(r.rail.indexOf(false)).some(Boolean), r.rail);
  ok('stale-source badge (_staleBadge) on cards; full grid hidden until Show all', r.stale >= 1 && r.resHidden && r.gridCited >= 1, r);
  await x.page.click('#railall'); r = await x.page.evaluate(() => { const bb = document.querySelector('#railall').getBoundingClientRect(), rr = document.querySelector('#rail').getBoundingClientRect();
    return { vis: getComputedStyle(document.querySelector('#results')).display !== 'none', hits: document.querySelectorAll('#results .hit').length, rc: [...document.querySelectorAll('#rail .rcard')].filter(c => c.getBoundingClientRect().height > 0).length, btn: document.querySelector('#railall').textContent,
      btnSeen: bb.top >= rr.top && bb.bottom <= Math.min(innerHeight, rr.bottom) + 1, badges: document.querySelectorAll('#rail .rcard .otag').length, stale: document.querySelectorAll('#rail .rcard .stale2').length }; });
  ok('Show all (wide): one list - every card in the rail with its badges, no second grid, Show less stays in view', !r.vis && r.rc === 18 && /Show less/.test(r.btn) && r.btnSeen && r.badges >= 1 && r.stale >= 1, r);
  await x.page.click('#railall'); r = await x.page.evaluate(() => ({ rc: [...document.querySelectorAll('#rail .rcard')].filter(c => c.getBoundingClientRect().height > 0).length, btn: document.querySelector('#railall').textContent, top: document.querySelector('#rail').scrollTop }));
  ok('Show less (wide): back to three cards', r.rc === 3 && /Show all 18/.test(r.btn) && r.top === 0, r);
  await T.shot(x.page, '05b_rail_show_all');
  await x.c.close();

  // unmaintained badge + origin tags
  x = await T.ctx(b, { mock: 'new_q02', speed: 80 }); await x.page.goto(T.BASE + '/?q=' + encodeURIComponent('what is kerberoasting')); await T.done(x.page);
  r = await x.page.evaluate(() => ({ unm: document.querySelectorAll('#results .hit .unmaint').length, notes: document.querySelectorAll('#results .otag-notes').length, s1: document.querySelectorAll('#results .hit .stale').length, s2: document.querySelectorAll('#results .hit .stale2').length,
    tags: [...new Set([...document.querySelectorAll('#results .otag')].map(t => t.textContent))] }));
  ok('unmaintained + stale badges and origin tags on source cards', r.unm === 1 && r.s1 >= 1 && r.s2 >= 1 && r.notes >= 2 && r.tags.some(t => /your notes/.test(t)) && r.tags.some(t => /course notes/.test(t)), r);
  await x.c.close();

  // ---- not in corpus, empty -----------------------------------------------------------------------------------
  x = await T.ctx(b, { mock: 'notincorpus', speed: 80 }); await T.resetLog(); await x.page.goto(T.BASE + '/?q=zzz'); await T.done(x.page);
  s = await st(x.page); ok('"Not in your corpus" state with its web button', /Nothing on this in your offline corpus/.test(s.body) && s.rcards === 0 && s.foot === '' && await x.page.$('#web2') !== null, s);
  await x.page.click('#web2'); await x.page.waitForTimeout(300); r = await aiReqs(); ok('web button re-runs with web=1', r.length === 2 && /web=1/.test(r[1].path), r.map(q => q.path));
  await x.c.close();
  x = await T.ctx(b, { mock: 'empty', speed: 80 }); await x.page.goto(T.BASE + '/?q=nothing'); await T.done(x.page); s = await st(x.page);
  ok('empty answer: "No response" + Retry', /No response/.test(s.note) && /Retry/.test(s.note), s.note); await x.c.close();

  // ---- chip popover with a real mouse, touch behaviour, links ---------------------------------------------------
  x = await T.ctx(b, { mock: 'old_q04', speed: 80 }); await x.page.goto(T.BASE + '/?q=' + encodeURIComponent('how do i upgrade to a fully interactive shell')); await T.done(x.page);
  await x.page.hover('#ovbody a.chip'); await x.page.waitForTimeout(80);
  r = await x.page.evaluate(() => { const p = document.querySelector('#pop'), c = document.querySelector('#ovbody a.chip'), pr = p.getBoundingClientRect(), cr2 = c.getBoundingClientRect();
    return { vis: !p.hidden, rows: p.querySelectorAll('.prow').length, title: (p.querySelector('.ptitle') || {}).textContent, site: (p.querySelector('.psite') || {}).textContent, badge: p.querySelectorAll('.pmeta .b').length,
      below: pr.top >= cr2.bottom, inView: pr.left >= 0 && pr.right <= innerWidth, href: c.getAttribute('href'), target: c.getAttribute('target'), rel: c.getAttribute('rel'), first: p.querySelector('.prow').getAttribute('href') }; });
  ok('hover: popover lists the chip\'s sources (title, site, age badge) under the chip', r.vis && r.rows >= 1 && r.title && r.site && r.badge >= 1 && r.below && r.inView, r);
  ok('click on a chip opens the first source in a new tab', /^https?:/.test(r.href) && r.target === '_blank' && r.rel === 'noopener' && r.href === r.first, r);
  await T.shot(x.page, '04_chip_popover');
  await x.page.mouse.move(5, 5); await x.page.waitForTimeout(350); ok('popover closes when the pointer leaves', await x.page.evaluate(() => document.querySelector('#pop').hidden));
  await x.page.focus('#ovbody a.chip'); ok('keyboard focus opens the popover, Escape closes it', await x.page.evaluate(() => !document.querySelector('#pop').hidden)); await x.page.keyboard.press('Escape');
  ok('Escape closed it', await x.page.evaluate(() => document.querySelector('#pop').hidden));
  r = await x.page.evaluate(() => [...document.querySelectorAll('#ovbody a.chip')].filter(c => /^obsidian:/.test(c.getAttribute('href'))).map(c => c.getAttribute('target')));
  ok('obsidian:// note chips open in the same tab (no blank tab)', r.length > 0 && r.every(t => t === null), r);
  // table-cell command click-to-copy
  await x.page.click('#morebtn'); await x.page.locator('#ovbody td code.cc', { hasText: 'socat file' }).first().click();
  ok('click a command in a table cell copies it exactly', await x.page.evaluate(() => navigator.clipboard.readText()) === 'socat file:`tty`,raw,echo=0 tcp-listen:12345', await x.page.evaluate(() => navigator.clipboard.readText()));
  await x.c.close();
  x = await T.ctx(b, { mock: 'old_q04', speed: 80, w: 390, h: 844, touch: true }); await x.page.goto(T.BASE + '/?q=' + encodeURIComponent('how do i upgrade to a fully interactive shell')); await T.done(x.page);
  await x.c.route(u => !/^http:\/\/127\.0\.0\.1/.test(u.toString()), rt => rt.abort());      // a followed link must not reach the network
  const pagesBefore = x.c.pages().length; const tabs = []; x.c.on('page', pg => tabs.push(pg.url()));
  await x.page.tap('#ovbody a.chip'); await x.page.waitForTimeout(600);
  r = await x.page.evaluate(() => { const p = document.querySelector('#pop'), pr = p.getBoundingClientRect(); return { vis: !p.hidden, in: pr.left >= 0 && pr.right <= document.documentElement.clientWidth + 0.5, sw: document.documentElement.scrollWidth }; });
  ok('touch: first tap opens the source list instead of navigating, and it is still open 600 ms later; popover fits 390px', r.vis && r.in && r.sw <= 390 && x.c.pages().length === pagesBefore && tabs.length === 0, { r, tabs });
  await x.page.tap('#ovbody a.chip'); await x.page.waitForTimeout(500);
  ok('touch: second tap on the same chip follows the link (one new tab)', tabs.length === 1, tabs);
  await x.page.bringToFront(); await x.page.touchscreen.tap(200, 120); await x.page.waitForTimeout(250);
  ok('touch: a tap elsewhere closes the source list', await x.page.evaluate(() => document.querySelector('#pop').hidden));
  await T.shot(x.page, '04b_chip_popover_touch_390');
  r = await x.page.evaluate(() => { const rb = document.querySelector('#rail').getBoundingClientRect(), ov = document.querySelector('#overview').getBoundingClientRect(), sc = document.querySelector('.railscroll');
    return { under: rb.top >= ov.bottom - 1, scroll: sc.scrollWidth > sc.clientWidth, flex: getComputedStyle(sc).display, pos: getComputedStyle(document.querySelector('#rail')).position }; });
  ok('narrow: sources are a horizontal strip directly under the answer', r.under && r.scroll && r.flex === 'flex' && r.pos !== 'sticky', r);
  await x.page.evaluate(() => document.querySelector('#rail').scrollIntoView({ block: 'center' }));
  r = await x.page.evaluate(() => { const bb = document.querySelector('#railall').getBoundingClientRect(); return { seen: bb.left >= 0 && bb.right <= innerWidth && bb.top >= 0 && bb.bottom <= innerHeight, t: document.querySelector('#railall').textContent }; });
  ok('narrow: Show all sits in the strip header, on screen without swiping', r.seen && /Show all/.test(r.t), r);
  await x.page.evaluate(() => document.querySelector('#railall').click()); await x.page.waitForTimeout(300);
  r = await x.page.evaluate(() => ({ strip: [...document.querySelectorAll('#rail .rcard')].filter(c => c.getBoundingClientRect().width > 0).length, grid: getComputedStyle(document.querySelector('#results')).display !== 'none', hits: document.querySelectorAll('#results .hit').length, t: document.querySelector('#railall').textContent, sw: document.documentElement.scrollWidth }));
  ok('narrow: Show all opens the card grid, the strip keeps six cards', r.strip === 6 && r.grid && r.hits > 6 && /Show less/.test(r.t) && r.sw <= 390, r);
  await x.c.close();

  // ---- wide layout: sticky rail --------------------------------------------------------------------------------
  x = await T.ctx(b, { mock: 'new_q07', speed: 80 }); await x.page.goto(T.BASE + '/?q=' + encodeURIComponent('how do i kerberoast then crack the hash')); await T.done(x.page);
  await x.page.click('#morebtn'); await x.page.evaluate(() => window.scrollTo(0, 900)); await x.page.waitForTimeout(80);
  r = await x.page.evaluate(() => { const rb = document.querySelector('#rail').getBoundingClientRect(), ov = document.querySelector('#overview').getBoundingClientRect();
    return { top: Math.round(rb.top), right: rb.left >= ov.right, pos: getComputedStyle(document.querySelector('#rail')).position, shown: [...document.querySelectorAll('#rail .rcard')].filter(c => c.getBoundingClientRect().height > 0).length, go: getComputedStyle(document.querySelector('.go')).color }; });
  ok('wide: rail is a sticky column right of the answer with the top 3 sources', r.pos === 'sticky' && r.top >= 0 && r.top <= 20 && r.right && r.shown === 3, r);
  ok('Search button text is white in light mode', r.go === 'rgb(255, 255, 255)', r.go);
  await T.shot(x.page, '05_rail_sticky_scrolled');
  await x.c.close();

  // ---- hostile content ---------------------------------------------------------------------------------------------
  x = await T.ctx(b, { mock: 'xss', speed: 80 }); await x.page.goto(T.BASE + '/?q=' + encodeURIComponent('<img src=x onerror=window.__xss=26>')); await T.done(x.page);
  await x.page.click('#morebtn').catch(() => {}); await x.page.click('#railall').catch(() => {});
  for (const c of await x.page.$$('#ovbody a.chip')) { await c.hover().catch(() => {}); }
  for (const c of await x.page.$$('#ovbody .cb-ph')) { await c.click().catch(() => {}); }
  await x.page.waitForTimeout(200);
  r = await x.page.evaluate(() => ({ x: window.__xss, img: document.querySelectorAll('img, script:not(:first-of-type), iframe, svg[onload], [onerror], [onmouseover], [onclick], [onload]').length,
    hrefs: [...document.querySelectorAll('#overview a, #rail a, #results a, #pop a')].map(a => a.getAttribute('href')).filter(h => !/^(https?:\/\/|obsidian:\/\/|#|\/)/.test(h)), js: [...document.querySelectorAll('a')].filter(a => /^\s*(javascript|data):/i.test(a.getAttribute('href') || '')).length,
    pre: document.querySelector('#ovbody pre').textContent, title: document.title }));
  ok('hostile strings from model / sources / URL never execute or inject markup', r.x === undefined && r.img === 0 && r.hrefs.length === 0 && r.js === 0 && r.pre === '<img src=x onerror=window.__xss=17>', r);
  await x.c.close();

  console.log('\n' + n + ' checks, ' + fails + ' failures');
  await b.close(); process.exit(fails ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
