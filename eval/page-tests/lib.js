// shared helpers for the ui2 test scripts (node + playwright-core, headless Chromium)
const pw = require('playwright-core');
const fs = require('fs'), path = require('path');
const BASE = 'http://127.0.0.1:8099';
const DIR = __dirname, SHOTS = path.join(DIR, 'shots');
fs.mkdirSync(SHOTS, { recursive: true });

async function launch() { return pw.chromium.launch({ headless: true }); }

/* a fresh context: its own cookies (which mock stream /api/ai replays), storage, viewport, theme */
async function ctx(browser, o = {}) {
  const c = await browser.newContext({
    viewport: { width: o.w || 1366, height: o.h || 768 },
    colorScheme: o.dark ? 'dark' : 'light',
    reducedMotion: o.reduced ? 'reduce' : 'no-preference',
    hasTouch: !!o.touch,
    permissions: ['clipboard-read', 'clipboard-write'],
  });
  const ck = [];
  if (o.mock) ck.push({ name: 'kbmock', value: o.mock, url: BASE });
  ck.push({ name: 'kbspeed', value: String(o.speed || 40), url: BASE });
  await c.addCookies(ck);
  const page = await c.newPage();
  page._errors = []; page._reqs = [];
  page.on('pageerror', e => page._errors.push('pageerror: ' + e.message));
  page.on('console', m => { if (m.type() === 'error') page._errors.push('console: ' + m.text()); });
  page.on('request', r => page._reqs.push(r.url()));
  return { c, page };
}
async function setMock(c, name) { await c.addCookies([{ name: 'kbmock', value: name, url: BASE }]); }
async function setSpeed(c, s) { await c.addCookies([{ name: 'kbspeed', value: String(s), url: BASE }]); }
/* The page leaves out a closing "Example:" whose command repeats an earlier one exactly (2026-11-23), so the
   expectation drops that tail too. Everything else in the markdown must still reach the page. */
function visibleMd(md) {
  const m = /\n\*\*Example:\*\*\s*\n+```[^\n]*\n([\s\S]*?)\n```\s*$/.exec(md || '');
  if (!m) return md;
  const head = md.slice(0, m.index);
  return fences(head).some(f => f.trim() === m[1].trim()) ? head : md;
}
const expectOf = name => { const e = JSON.parse(fs.readFileSync(path.join(DIR, 'streams', name + '.expect.json'), 'utf8')); if (typeof e.md === 'string') { e.mdRaw = e.md; e.md = visibleMd(e.md); } return e; };
/* wait until the answer has finished (footer or a note is showing) */
async function done(page, t = 30000) {
  await page.waitForFunction(() => typeof CUR !== 'undefined' && CUR && CUR.done && !document.querySelector('#overview').classList.contains('loading'), null, { timeout: t });
  await page.waitForTimeout(60);
}
async function ask(page, q) { await page.fill('#q', q); await page.press('#q', 'Enter'); }
async function log() { return (await (await fetch(BASE + '/mock/_log')).json()); }
async function resetLog() { await fetch(BASE + '/mock/_reset'); }
const shot = (page, name, o = {}) => page.screenshot(Object.assign({ path: path.join(SHOTS, name + '.png') }, o));

/* independent fence extractor (CommonMark rules: ``` or ~~~, closer = same char & at least as long,
   content lines lose at most the opener's indentation). Deliberately NOT the page's code. */
function fences(md) {
  const L = md.split('\n'), out = [];
  for (let i = 0; i < L.length; i++) {
    const m = /^( *)(`{3,}|~{3,})(.*)$/.exec(L[i]);
    if (!m || (m[2][0] === '`' && m[3].includes('`'))) continue;
    const ind = m[1].length, ch = m[2][0], n = m[2].length, buf = [];
    let j = i + 1;
    for (; j < L.length; j++) {
      const c = /^ *(`{3,}|~{3,}) *$/.exec(L[j]);
      if (c && c[1][0] === ch && c[1].length >= n) break;
      let k = 0; while (k < ind && L[j][k] === ' ') k++;
      buf.push(L[j].slice(k));
    }
    out.push(buf.join('\n'));
    i = j;
  }
  return out;
}
/* Fill-in bullets of an answer: [{raw, snippet}] where snippet is a markup-free piece of the explanation */
function fillBullets(md) {
  const L = md.split('\n'), out = [];
  for (let i = 0; i < L.length; i++) {
    if (!/^\s*\*\*\s*fill[\s-]?in\s*:?\s*\*\*:?\s*$/i.test(L[i])) continue;
    let j = i + 1;
    while (j < L.length) {
      const m = /^\s*[-*+]\s+(.*)$/.exec(L[j]);
      if (m) {
        const parts = m[1].replace(/^(\*\*.+?\*\*|`.+?`)(\s*\/\s*(\*\*.+?\*\*|`.+?`))*/, '').split(/[`*_\[\]\\<>]/).map(s => s.replace(/^[\s:—–-]+/, '').trim()).filter(s => s.length >= 6);
        out.push({ raw: m[1], snippet: parts.sort((a, b) => b.length - a.length)[0] || '' });
        j++;
      } else if (L[j].trim() === '' && j + 1 < L.length && /^\s*[-*+]\s+/.test(L[j + 1])) j++;
      else break;
    }
    i = j - 1;
  }
  return out;
}
module.exports = { pw, fs, path, BASE, DIR, SHOTS, launch, ctx, setMock, setSpeed, expectOf, done, ask, log, resetLog, shot, fences, fillBullets };
