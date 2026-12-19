// Renderer unit cases (the audit's rendering_bugs list), run inside the real page.  node test_unit.js
const T = require('./lib');
let fails = 0, n = 0;
const ok = (name, cond, detail) => { n++; if (!cond) { fails++; console.log('FAIL', name, detail === undefined ? '' : JSON.stringify(detail)); } else console.log('ok  ', name); };
// the twelve captured answers: eval/before/ was removed after the page was installed, the same markdown lives on in the mock streams
const md = f => JSON.parse(T.fs.readFileSync(T.path.join(T.DIR, 'streams', 'old_' + f.replace(/\.md$/, '') + '.expect.json'), 'utf8')).md;
(async () => {
  const b = await T.launch();
  const { page } = await T.ctx(b, {});
  await page.goto(T.BASE + '/');
  const R = (src) => page.evaluate(s => { const d = document.createElement('div'); d.innerHTML = renderMD(s); document.body.appendChild(d); d.id = 'ut';
    const q = sel => [...d.querySelectorAll(sel)];
    const r = { html: d.innerHTML, text: d.textContent, codes: q('code:not(pre code)').map(c => c.textContent), pres: q('pre').map(c => c.textContent), bare: q('.cblock.bare pre').map(c => c.textContent),
      tags: t => 0, count: {}, hrefs: q('a').map(a => a.getAttribute('href')), ol: q('ol').map(o => ({ start: o.getAttribute('start'), li: o.children.length, boxes: o.querySelectorAll(':scope > li > .cblock').length })),
      ul: q('ul').map(o => ({ li: o.children.length, nested: o.querySelectorAll(':scope > li > ul').length })), cells: q('tr').map(tr => [...tr.children].map(td => td.textContent)),
      langs: q('.cb-lang').map(x => x.textContent), fill: q('.cblock').map(cb => ({ cmd: cb.querySelector('pre').textContent, fill: cb.querySelector('.cb-fill') ? cb.querySelector('.cb-fill').textContent : '' })),
      tfill: q('.tb-fill .cb-fill').map(x => x.textContent), other: q('.ph-other').map(x => x.textContent), warn: q('.cb-warn').map(x => x.textContent), callout: q('.callout').map(x => x.textContent), ps: q('p').map(x => x.textContent) };
    ['h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'blockquote', 'hr', 'em', 'strong', 'del', 'table', 'ol', 'ul', 'li', '.cblock', 'mark'].forEach(t => r.count[t] = q(t).length);
    d.remove(); return r; }, src);

  { // the closing Example is hidden only when it repeats an earlier command exactly
    let r = await R('Lead **x** here.\n\n**For your situation** (adapted from the sources):\n\n```\nevil-winrm -i 10.10.10.5 -u administrator -H abc\n```\n\n- **Why this one:** fits.\n\n**Example:**\n\n```\nevil-winrm -i 10.10.10.5 -u administrator -H abc\n```');
    ok('Example identical to an earlier command is left out', r.pres.length === 1 && !/Example/.test(r.text), r.pres);
    r = await R('Lead **x** here.\n\n```\nevil-winrm -i <target> -u <user>\n```\n\n**Example:**\n\n```\nevil-winrm -i 10.10.10.5 -u administrator\n```');
    ok('Example that differs from every earlier command is kept', r.pres.length === 2 && /Example/.test(r.text), r.pres);
    r = await R('Lead **x** here.\n\n```\nnmap -p- 10.10.10.5\n```\n\n**Example:**\n\n```\nnmap -p- 10.10.10.5\n```\n\n## After\n\n- **a:** b');
    ok('a repeated Example that is not the last thing is left alone', r.pres.length === 2, r.pres);
  }
  { // while streaming: the Example must not flash; a cut-off answer keeps its partial Example
    const RS = (src, done) => page.evaluate(([s, dn]) => { const d = document.createElement('div'); d.innerHTML = buildDoc(s, null, dn).blocks.join(''); return { pres: [...d.querySelectorAll('pre')].map(p => p.textContent), text: d.textContent, cut: buildDoc(s, null, dn).cut }; }, [src, done]);
    const head = 'Lead **x** here.\n\n```\nevil-winrm -i 10.10.10.5 -u administrator -H abc\n```\n\n- **Why this one:** fits.\n\n**Example:**\n\n';
    const full = head + '```\nevil-winrm -i 10.10.10.5 -u administrator -H abc\n```';
    let seen = 0;
    for (let n = head.length; n <= full.length; n++) { const x = await RS(full.slice(0, n), false); if (x.pres.length !== 1 || /Example/.test(x.text)) seen++; }
    ok('streaming: a repeated Example is never on screen at any character boundary', seen === 0, seen);
    const other = head + '```\nevil-winrm -i 10.10.10.5 -u bob -p pw\n```';
    let x = await RS(other.slice(0, head.length + 22), false); ok('streaming: still hidden while it matches the start of the earlier command', x.pres.length === 1, x.pres);
    x = await RS(other.slice(0, head.length + 36), false); ok('streaming: shown as soon as it differs', x.pres.length === 2 && /Example/.test(x.text), x.pres);
    x = await RS(head + '```\nevil-winrm -i 10.10', true); ok('finished but cut off inside the Example: the partial box stays and the cut is reported', x.pres.length === 2 && x.cut === true, x);
    x = await RS('Lead **x** here.\n\n**Example:**\n\n```\nid\n```', true); ok('an Example with no earlier command is kept', x.pres.length === 1 && /Example/.test(x.text), x.pres);
    // citations on a dropped Example move to the copy that stays (finding: chips disappeared)
    const chips = await page.evaluate(() => { const src = 'Lead sentence that is long enough to be the lead of the answer.\n\n```\nid\n```\n\n- **a:** b\n\n**Example:**\n\n```\nid\n```';
      const S = newState('q', 'default', {}); S.acc = src; S.hits = normHits([{ url: 'https://a.example/x', title: 'A', source: 'a', bi: 0 }, { url: 'https://b.example/y', title: 'B', source: 'b', bi: 1 }]); S.gotHits = true; S.sawStatus = true; S.valNew = true;
      S.cites = [{ off: src.indexOf('- **a'), source: 'https://a.example/x', title: 'A', index: 0 }, { off: src.length, source: 'https://b.example/y', title: 'B', index: 1 }];
      const d = document.createElement('div'); d.innerHTML = buildDoc(src, S, true).blocks.join(''); return { n: d.querySelectorAll('a.chip').length, pres: d.querySelectorAll('pre').length, ids: [...d.querySelectorAll('a.chip')].map(c => c.getAttribute('data-c')).join(',').split(',').sort().join(',') }; });
    ok('citation that pointed at the dropped Example still has a chip (both sources reachable from the kept command)', chips.pres === 1 && chips.ids === '0,1', chips);
    // lead: a bolded sentence with a bold term inside (rendered literal ** before)
    let l = await R('**A **bind shell** waits on the target for you to connect in, while a **reverse shell** connects from the target back to your listener.**\n\n## Key Differences\n\n- **a:** b');
    ok('lead bolded as a whole with bold terms inside: no literal **, terms stay bold, words intact', !/\*\*/.test(l.text) && l.count.strong >= 2 && l.text.includes('A bind shell waits on the target') && l.text.includes('back to your listener.'), l.text.slice(0, 160));
    l = await R('**Kerberoasting** requests service tickets for accounts with an SPN so you can crack them offline.\n\n## How\n\n- **a:** b');
    ok('lead that opens with a bold term keeps it', l.count.strong >= 1 && /^Kerberoasting requests/.test(l.text.trim()), l.text.slice(0, 80));
  }
  { // repeats: a command inline AND boxed under it; a box identical to an earlier one
    const V = (src, done = true) => page.evaluate(([s, dn]) => { const d = document.createElement('div'); d.className = 'md'; d.innerHTML = buildDoc(s, null, dn).blocks.join(''); document.body.appendChild(d);
      const vis = el => !!(el.offsetParent || el.getClientRects().length);
      const r = { text: d.textContent, pres: [...d.querySelectorAll('pre')].map(p => p.textContent), visPres: [...d.querySelectorAll('pre')].filter(vis).map(p => p.textContent), inl: [...d.querySelectorAll('code:not(pre code)')].map(c => c.textContent),
        same: d.querySelectorAll('.cblock.same').length, to: [...d.querySelectorAll('.cb-same')].map(b => b.dataset.to), ids: [...d.querySelectorAll('.cblock')].map(b => b.dataset.cb) };
      d.remove(); return r; }, [src, done]);
    let x = await V('- **Explicit user form:** Use this to name the run-as user. The docs give `sudo -u root vim -c \'!sh\'`.\n\n```\nsudo -u root vim -c \'!sh\'\n```');
    ok('inline + boxed: the sentence points at the box, the command is printed once', /The docs give the command below\./.test(x.text) && x.inl.length === 0 && x.pres.length === 1, x.text);
    x = await V('To fix it, run the command `stty raw -echo; fg` now.\n\n```\nstty raw -echo; fg\n```'); ok('"run the command `x`" -> "run the command below"', /run the command below now\./.test(x.text) && !/command the command/.test(x.text), x.text);
    x = await V('- **Search:** You looked for files owned by that group. `find / -group bugtracker 2>/dev/null`\n\n```\nfind / -group bugtracker 2>/dev/null\n```'); ok('a command that is a sentence of its own is left to the box', /owned by that group\.$/.test(x.text.split('Copy')[0].trim()) && x.inl.length === 0, x.text);
    x = await V('Use the `-request` flag with `GetUserSPNs.py`.\n\n```\nGetUserSPNs.py -request corp.local/bob\n```'); ok('a flag or a tool name mentioned inline is NOT touched', x.inl.length === 2 && !/command below/.test(x.text), x.inl);
    x = await V('Run `nmap -p- 10.10.10.5` or `nmap -sV 10.10.10.5`.\n\n```\nnmap -p- 10.10.10.5\nnmap -sV 10.10.10.5\n```'); ok('two inline commands in one sentence are left alone (no "the command below, the command below")', x.inl.length === 2, x.text);
    x = await V('Run `nmap -p- 10.10.10.5` first.\n\nSome other paragraph.\n\n```\nnmap -p- 10.10.10.5\n```'); ok('only the box DIRECTLY under the sentence counts', x.inl.length === 1, x.text);
    x = await V('Run `nmap -p- 10.10.10.5` first.\n\n```\nnmap -p- 10.10', false); ok('streaming: no rewrite until the line in the box is complete', x.inl.length === 1, x.text);
    const dup = 'Lead sentence long enough to be the lead of this answer.\n\n```\nnmap -p- 10.10.10.5\n```\n\n## Steps\n\n1. **Scan:** all ports.\n\n```\nnmap -p- 10.10.10.5\n```\n\n2. **Then:** versions.\n\n```\nnmap -sV 10.10.10.5\n```';
    x = await V(dup); ok('a box identical to an earlier one is folded to one line, the others stay', x.same === 1 && x.visPres.length === 2 && x.pres.length === 3 && x.to[0] === x.ids[0], { same: x.same, vis: x.visPres.length, to: x.to, ids: x.ids });
    ok('the folded copy says where the command is', /same command as above/.test(x.text), '');
    x = await V('Lead sentence long enough to be the lead of this answer.\n\n```\nsudo vim -c \'!sh\'\n```\n\n## 📓 From your notes\n\n- **Vaccine:** you ran this.\n\n```\nsudo vim -c \'!sh\'\n```'); ok('a repeat inside "From your notes" is never folded', x.same === 0 && x.visPres.length === 2, x.same);
    x = await V('Lead sentence long enough to be the lead of this answer.\n\n```\nnmap -p- 10.10.10.5\n```\n\n- **Again:** x\n\n```\nnmap -p- 10.10', false); ok('streaming: a box still being written is not folded', x.same === 0, x.same);
    x = await V('Lead sentence long enough to be the lead of this answer.\n\n```\nnmap -p- 10.10.10.5\n```\n\n- **Other:** x\n\n```\nnmap -p-  10.10.10.5\n```'); ok('a box that differs by even one character is NOT folded', x.same === 0, x.same);
    x = await V('Lead sentence long enough to be the lead of this answer.\n\n```\nnmap -p- 10.10.10.5\n```\n\n## Steps\n\n1. **Scan:** run `nmap -p- 10.10.10.5` first.\n\n```\nnmap -p- 10.10.10.5\n```\n\n2. **Then:** wait.');
    ok('a sentence is NOT pointed at a box that is folded (nothing would be below it)', x.same === 1 && x.inl.includes('nmap -p- 10.10.10.5') && !/command below/.test(x.text), x.text);
    x = await V('Fix the terminal: press Ctrl+Z, then run `stty raw -echo; fg` and press Enter.\n\n```\npython3 -c \'import pty;pty.spawn("/bin/bash")\'\nstty raw -echo; fg\nexport TERM=xterm\n```');
    ok('a sentence is NOT pointed at a box with several lines (which line would "below" be?)', x.inl.includes('stty raw -echo; fg') && !/command below/.test(x.text), x.text);
  }
  let r = await R('1. a\n2. b\n\n```\nx\n```\n\n3. c\n   ```sh\n   y\n     z\n   ```\n4. d');
  ok('numbered list is one <ol> with 4 items, numbering continues across flush + indented fences', r.ol.length === 1 && r.ol[0].li === 4 && r.ol[0].boxes === 2, r.ol);
  ok('indented fence loses only the opener indent', r.pres[1] === 'y\n  z', r.pres);
  r = await R('5. five\n6. six'); ok('<ol start> keeps the first number', r.ol[0].start === '5', r.ol);
  r = await R('- top\n  - child a\n  - child b\n- next'); ok('nested bullets', r.ul.length === 2 && r.ul[0].li === 2 && r.ul[0].nested === 1 && r.ul[1].li === 2, r.ul);
  r = await R('~~~powershell\nGet-ChildItem | Select -First 1\n~~~'); ok('~~~ fence + language label', r.pres[0] === 'Get-ChildItem | Select -First 1' && r.langs[0] === 'powershell', r);
  r = await R('````\n```\ninner\n```\n````'); ok('longer fence may contain a shorter one', r.pres.length === 1 && r.pres[0] === '```\ninner\n```', r.pres);
  r = await R('text\n\n```\nnever closed\nline 2'); ok('unclosed fence still renders as a command box', r.pres[0] === 'never closed\nline 2', r.pres);
  r = await R('#### Linux\n\n##### five\n\n###### six'); ok('#### .. ###### headings', r.count.h4 === 1 && r.count.h5 === 1 && r.count.h6 === 1 && !/#/.test(r.text), r.text);
  r = await R('> note one\n> note two'); ok('blockquote', r.count.blockquote === 1 && !/>/.test(r.text), r.text);
  r = await R('a\n\n---\n\nb\n\n***'); ok('horizontal rules', r.count.hr === 2 && !/---|\*\*\*/.test(r.text), r.text);
  r = await R('Specifying a _custom injection point marker_ (`*`); keep snake_case_name and file_name.txt and *star* too. ~~gone~~');
  ok('italics with word-boundary guards', r.count.em === 2 && r.count.del === 1 && r.text.includes('snake_case_name') && r.text.includes('file_name.txt') && !/_custom|marker_/.test(r.text), r.text);
  r = await R('[wiki](https://en.wikipedia.org/wiki/Kerberos_(protocol)) and <https://example.org/a_b> and [x](javascript:alert(1))');
  ok('links: parentheses kept, autolink, javascript: refused', r.hrefs[0] === 'https://en.wikipedia.org/wiki/Kerberos_(protocol)' && r.hrefs[1] === 'https://example.org/a_b' && !r.hrefs.some(h => /javascript/i.test(h)), r.hrefs);
  r = await R('Use `UNION/**/SELECT` and then `/**/` again.'); ok('** inside inline code stays literal', r.codes[0] === 'UNION/**/SELECT' && r.codes[1] === '/**/' && r.count.strong === 0, r.codes);
  r = await R('| a | b |\n|---|---|\n| find | `cat /etc/passwd | grep root` |\n| esc | `a \\| b` and c \\| d |\n| | |\n|');
  ok('pipe inside a table-cell command does not split the cell', r.cells[1].length === 2 && r.codes[0] === 'cat /etc/passwd | grep root', r.cells);
  ok('\\| in a table cell is a literal pipe', r.codes[1] === 'a | b' && r.cells[2][1].includes('c | d'), r.cells);
  ok('rows with only empty cells are skipped', r.cells.length === 3, r.cells);
  r = await R('| Method | Command |\n|---|---|\n| Socat | `socat file:`tty`,raw,echo=0 tcp-listen:12345` |\n| two | `a` or `b` and `-l`/`-L` |');
  ok('command with backticks inside backticks shows exactly', r.codes[0] === 'socat file:`tty`,raw,echo=0 tcp-listen:12345', r.codes);
  ok('ordinary neighbouring code spans are not merged', r.codes.slice(1).join(',') === 'a,b,-l,-L', r.codes);
  r = await R('Run `` echo `id` `` now and ``x``.'); ok('double-backtick spans', r.codes[0] === 'echo `id`' && r.codes[1] === 'x', r.codes);
  r = await R('Nmap -p- covers every port\n\nHydra -t 4 stays quiet\n\nCertutil -urlcache gets flagged by Defender\n\nnmap -p- covers every port in the range');
  ok('_bareCmd does not box prose', r.bare.length === 0, r.bare);
  r = await R('Intro line.\n\ntool --flag value --other-flag'); ok('_bareCmd still boxes a bare command line', r.bare.length === 1 && r.bare[0] === 'tool --flag value --other-flag', r.bare);
  r = await R('Lead.\n\n**Example:**'); ok('trailing empty "Example:" label is not shown', !/Example/.test(r.text), r.text);
  r = await R('Lead.\n\n**Example:**\n\n```\nx\n```'); ok('"Example:" label with a command is shown', /Example:/.test(r.text) && r.pres[0] === 'x', r.text);
  r = await R('Lead text here.\n\n```\ncmd a\n```\n\n⚠ after the box\n\n⚠ before the next box:\n\n```\ncmd b\n```\n\nA paragraph in between.\n\n⚠ alone at the end');
  ok('⚠ lines attach to the neighbouring command box', r.warn.length === 2 && r.warn[0].includes('after the box') && r.warn[1].includes('before the next') && r.callout.length === 1, { w: r.warn, c: r.callout });
  // fill-in: q03 case collision, q04 backslash-escaped labels
  r = await R(md('q03.md'));
  const ipBox = r.fill.filter(f => /<ip>/.test(f.cmd)), IPBox = r.fill.filter(f => /<IP>|<target>/.test(f.cmd));
  ok('q03: <ip> boxes get the <ip> explanation', ipBox.length > 0 && ipBox.every(f => f.fill.includes('in your template') && !f.fill.includes('Example: 10.0.0.3')), ipBox);
  ok('q03: <IP>/<target> boxes get their own explanation', IPBox.length > 0 && IPBox.every(f => f.fill.includes('Example: 10.0.0.3') && !f.fill.includes('in your template')), IPBox);
  ok('q03: nothing left in "Other placeholders" that a box uses', !r.other.join('').includes('in your template'), r.other);
  r = await R(md('q04.md'));
  ok('q04: \\<LHOST\\> label has no stray backslash and sits under the table that uses it', r.tfill.length === 1 && r.tfill[0].includes('<LHOST>') && r.tfill[0].includes('<LPORT>') && !/\\/.test(r.tfill[0]), r.tfill);
  ok('q04: socat table cell shows the command exactly', r.codes.includes('socat file:`tty`,raw,echo=0 tcp-listen:12345'), r.codes.filter(c => /socat/.test(c)));
  r = await R(md('q07.md')); ok('q07: "hashes.rc4 / hashes.aes128 / hashes.aes256" bullet matches its commands', r.fill.some(f => /hashes\.rc4/.test(f.cmd) && f.fill.includes('split by etype')) , r.other);
  r = await R(md('q06.md')); ok('q06: truncated table renders header only, no empty row', r.cells.length === 1 && r.cells[0].length === 5, r.cells);
  ok('q06: bullets with commands form one list', r.ul.length >= 1 && r.ul[0].li === 4, r.ul);
  r = await R(md('q02.md')); ok('q02: dangling Example label dropped', !/Example:/.test(r.text) && r.count.mark === 1);
  // citations that arrive at the start of a line must not break block detection (old contract) nor enter a fence
  const C = (src, offs, mode) => page.evaluate(([src, offs, mode]) => {
    const S = newState('q', 'default', {}); S.acc = src; S.done = true; S.sawStatus = mode === 'new';
    S.hits = [{ url: 'https://a.example/x', source: 'SrcA', title: 'T', heading_path: 'SrcA > T', origin: 'corpus', repo_date: '2026-11-01' }];
    S.cites = offs.map(o => ({ off: o, source: 'https://a.example/x', title: 'SrcA > T', index: 0 }));
    const d = document.createElement('div'); d.innerHTML = buildDoc(src, S, true).blocks.join('');
    const where = [...d.querySelectorAll('a.chip')].map(c => c.parentElement.className || c.parentElement.tagName);
    return { where, pres: [...d.querySelectorAll('pre')].map(p => p.textContent), h2: d.querySelectorAll('h2').length, li: d.querySelectorAll('li').length, tr: d.querySelectorAll('tr').length,
      chipText: [...d.querySelectorAll('a.chip')].map(c => c.parentElement.textContent.replace(/\s+/g, ' ').trim().slice(0, 40)) };
  }, [src, offs, mode]);
  const doc = 'Lead.\n\n## Heading\n\n- item one\n- item two\n\n```bash\nrun --it\n```\n\n| a | b |\n|---|---|\n| c | d |\n\n**Fill in:**\n- **<x>**: expl\n\nLast para.';
  const at = s => doc.indexOf(s);
  let c = await C(doc, [0, at('## Heading'), at('- item one'), at('```bash'), at('run --it') + 3, at('| c | d |'), at('**Fill in:**'), at('Last para.')], 'old');
  ok('old contract: markers at line starts keep every block intact', c.h2 === 1 && c.li >= 2 && c.pres[0] === 'run --it' && c.tr === 2, c);
  ok('old contract: chips land on p / li / code strip / last table cell', JSON.stringify(c.where) === JSON.stringify(['P', 'lit', 'cb-head', 'TD', 'P']), c.where);
  c = await C(doc, [5, at('## Heading') - 1, at('- item one') + 10, at('- item two') + 10, at('```\n\n|') + 3, at('| c | d |') + 9, doc.length], 'new');
  ok('new contract: chips land on the block that just ended', JSON.stringify(c.where) === JSON.stringify(['P', 'lit', 'lit', 'cb-head', 'TD', 'P']), c);
  ok('no chip text ever inside a command', c.pres[0] === 'run --it');
  // ---- review findings (fix pass) ----------------------------------------------------------------------------
  r = await R('9. nine\n10. **Ten:** heredoc\n   ```bash\n   cat <<EOF > x.yml\n   a:\n     b: 1\n   EOF\n   ```\n11. eleven');
  ok('fence under item 10 with a 3-space indent keeps relative indentation', r.pres[0] === 'cat <<EOF > x.yml\na:\n  b: 1\nEOF' && r.ol[0].li === 3, r.pres);
  r = await R('1. **One:** text\n  ```python\n  def f():\n      return 1\n  ```\n2. two'); ok('2-space fence under "1. " loses 2 spaces only', r.pres[0] === 'def f():\n    return 1', r.pres);
  r = await R('-   **Wide:** text\n  ```\n  a\n    b\n  ```'); ok('fence indented less than a wide bullet marker', r.pres[0] === 'a\n  b', r.pres);
  r = await R('1. **Makefile:** create it\n   ```make\n   all:\n\tgcc -o x x.c\n   ```\n2. next'); ok('a leading TAB inside an indented fence survives', r.pres[0] === 'all:\n\tgcc -o x x.c', r.pres);
  r = await R('Lead.\n\nClean up:\n\n```bash\nrm -rf /tmp/wor');
  ok('fence still open at the end: exact text, box marked cut off', r.pres[0] === 'rm -rf /tmp/wor' && /class="cblock cut"/.test(r.html) && /cut off/.test(r.html), r.html.slice(0, 300));
  r = await R('Lead.\n\n```bash\nls\n```'); ok('closed fence is not marked cut off', !/cb-cut|cblock cut/.test(r.html));
  r = await page.evaluate(() => ['a\n\n```\nx', 'a\n\n**Example:**', 'a\n\n| h | i |\n|---|---|\n| 1 | 2 |\n|', 'a\n\n```\nx\n```\n\nb', 'a\n\n**Fill in:**\n- **<x>**: y'].map(m => buildDoc(m, null, true).cut));
  ok('cut-off detection: open fence / dangling label / lone pipe yes, complete answers no', JSON.stringify(r) === '[true,true,true,false,false]', r);
  r = await R('```bash\nhydra -t <threads> -s <port> -l <user> -x <N> ssh://x\n```\n\n**Fill in:**\n- **<threads>:** -t sets the number of parallel tasks.\n- **<port>** -s is only needed off 22.\n- `<user>` --login name of one account.\n- `<N>` -1 keeps the default.');
  ok('Fill-in explanation that starts with a flag keeps its dashes', ['-t sets the number', '-s is only needed', '--login name', '-1 keeps the default'].every(t => r.fill[0].fill.includes(t)), r.fill);
  r = await R('```\n**Fill in:**\n- <IP>: looks like a fill-in bullet\nnmap <IP>\n```\n\nText.');
  ok('"Fill in:" inside a code fence is content, not a placeholder list', r.pres[0] === '**Fill in:**\n- <IP>: looks like a fill-in bullet\nnmap <IP>' && r.fill[0].fill === '' && r.other.length === 0, r);
  r = await R('Loop: `for i in `seq 1 10`; do echo $i; done` end.\n\nKill: `kill -9 `pidof nginx`` end.\n\nOwn: `chown `id -u`:`id -g` /tmp/x` end.\n\nTwo: `ls` and `pwd` here.');
  ok('inline command with a multi-word backtick substitution is one code span', JSON.stringify(r.codes) === JSON.stringify(['for i in `seq 1 10`; do echo $i; done', 'kill -9 `pidof nginx`', 'chown `id -u`:`id -g` /tmp/x', 'ls', 'pwd']), r.codes);
  r = await page.evaluate(() => { const d = document.createElement('div'); d.innerHTML = renderMD('| Cmd | Why |\n|---|---|\n| `for i in `seq 1 3`; do ping -c1 10.0.0.$i; done` | sweep |\n| run`x`now | glued |');
    return [...d.querySelectorAll('td code')].map(c => [c.textContent, c.classList.contains('cc')]); });
  ok('table cell: whole command is click-to-copy, a fragment glued to text is not', JSON.stringify(r) === JSON.stringify([['for i in `seq 1 3`; do ping -c1 10.0.0.$i; done', true], ['x', false]]), r);
  r = await R('Copy it from \\\\10.10.14.7\\share\\nc.exe to C:\\Windows\\Temp\\*.log and HTB\\$svc and C:\\Users\\<user>\\Desktop.');
  ok('Windows / UNC paths in prose keep every backslash', r.text.includes('\\\\10.10.14.7\\share\\nc.exe to C:\\Windows\\Temp\\*.log and HTB\\$svc and C:\\Users\\<user>\\Desktop.'), r.text);
  r = await R('Escapes: \\<LHOST\\> and tcp:\\<LHOST\\>:\\<LPORT\\> and \\*literal\\* and 2 \\* 3 and a\\_b and \\`tick\\` and 1\\. done.');
  ok('real markdown escapes still render clean', r.text.includes('Escapes: <LHOST> and tcp:<LHOST>:<LPORT> and *literal* and 2 * 3 and a_b and `tick` and 1. done.') && r.count.em === 0, r.text);
  r = await R('Globs: ls *.c* and *.txt *.log and __init__.py and a*b*c, but *this* and __that__ are emphasis.');
  ok('globs and dunder names are not emphasis; real emphasis still is', r.text.includes('ls *.c* and *.txt *.log and __init__.py and a*b*c') && r.count.em === 1 && r.count.strong === 1, [r.text, r.count.em, r.count.strong]);
  r = await R('Use `nmap -p-` or `ls` but `python3 -c \'import pty;pty.spawn("/bin/bash")\'` is long.');
  ok('short inline code gets the no-break class, long code does not', /<code class="nb">nmap -p-<\/code>/.test(r.html) && /<code>python3/.test(r.html), r.html);
  r = await page.evaluate(() => [
    snippet({ preview: '---------------------------------- | Password Last Set Year | Count | ---------------------------------- | 2019 | 4 | --------', heading_path: 'Rubeus > Kerberoast' }),
    snippet({ preview: '=========== TECHNIQUE -- SUID + PATH HIJACK (linux privesc) =========== WHAT: a SUID binary that calls a program by name', heading_path: 'n' }),
    snippet({ preview: '{% hint style="warning" %} [![Version-shield]](https://raw.githubusercontent.com/x/y.svg) See [the docs](https://x.test/d) for the full install guide', heading_path: 'Tool > Install notes' }),
    snippet({ preview: 'Run cat /etc/passwd | grep root | cut -d: -f1 to list the root-like accounts on the box', heading_path: 'x' }),
    snippet({ preview: '--- | --- | ---', heading_path: 'Docs > Options table', title: 'Other' }) ]);
  ok('snippets: no rule lines, table bars, template tags or badge links; shell pipes kept; falls back to the section name',
    r[0] === 'Password Last Set Year Count 2019 4' && /^TECHNIQUE -- SUID \+ PATH HIJACK \(linux privesc\) WHAT: a SUID binary/.test(r[1]) && r[2] === 'See the docs for the full install guide' && r[3].includes('| grep root | cut') && r[4] === 'Options table', r);
  r = await page.evaluate(() => [normUsage({ input_tokens: '<img src=x onerror=1>', output_tokens: 7 }), normUsage({ input_tokens: ['<b>'], output_tokens: { toString: 'x' } }), normUsage({ input_tokens: '120', output_tokens: 30.4 }), normUsage('x')]);
  ok('usage token counts are coerced to numbers', JSON.stringify(r) === JSON.stringify([{ input_tokens: 0, output_tokens: 7 }, { input_tokens: 0, output_tokens: 0 }, { input_tokens: 120, output_tokens: 30 }, null]), r);
  console.log('\n' + n + ' checks, ' + fails + ' failures; page errors: ' + JSON.stringify(page._errors));
  await b.close(); process.exit(fails || page._errors.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });
