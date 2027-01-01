// Screenshot every slide of one deck (all its lines shown) at 1280x720, and report anything that pokes outside its
// slide or any page error. Also takes one picture with the notes open and one on a phone held upright.
//   tools-node docs/decks/shoot.mjs <full path of a built deck> <folder for the pictures>
// Needs Playwright. Follow it with sheet.py for contact sheets of the pictures.
import { chromium, devices } from 'playwright';
const [file, out] = process.argv.slice(2);
const b = await chromium.launch();
const p = await b.newPage({ viewport: { width: 1280, height: 720 }, deviceScaleFactor: 1 });
const errors = []; p.on('pageerror', e => errors.push(String(e))); p.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
await p.goto('file://' + file); await p.evaluate(() => document.fonts.ready);
const n = await p.evaluate(() => document.querySelectorAll('.slide').length);
const report = [];
for (let i = 0; i < n; i++) {
  await p.evaluate(i => { deck.show(i); document.querySelectorAll('.slide.active .step').forEach(e => e.classList.add('on')); }, i);
  await p.waitForFunction(() => document.getAnimations().filter(a => a.constructor.name === 'CSSTransition').every(a => a.playState === 'finished'));
  // anything (bar decoration) poking outside the 1920x1080 slide, or text wider than its box
  const bad = await p.evaluate(() => { const s = document.querySelector('.slide.active'); const r = s.getBoundingClientRect(); const out = [];
    s.querySelectorAll('h1,h2,h3,p,li,td,.frame,.card,.ticket,.keys div,.todo3 div,.msg,.cmdline,.foot').forEach(e => { const q = e.getBoundingClientRect();
      if (q.width && (q.left < r.left - 1 || q.right > r.right + 1 || q.top < r.top - 1 || q.bottom > r.bottom + 1)) out.push('outside: ' + e.className + ' ' + e.textContent.slice(0, 30));
      if (e.scrollWidth > e.clientWidth + 2 && getComputedStyle(e).display !== 'inline') out.push('overflow: ' + e.textContent.slice(0, 30)); });
    return out; });
  if (bad.length) report.push(`slide ${i + 1}: ${bad.join('; ')}`);
  await p.screenshot({ path: `${out}/s${String(i + 1).padStart(2, '0')}.png` });
}
await p.evaluate(() => { deck.show(5); deck.toggleNotes(true); });
await p.waitForFunction(() => document.getAnimations().filter(a => a.constructor.name === 'CSSTransition').every(a => a.playState === 'finished'));
await p.screenshot({ path: `${out}/notes-desktop.png` });
const ph = await b.newPage({ ...devices['iPhone 13'] });
await ph.goto('file://' + file + '#6'); await ph.evaluate(() => document.fonts.ready);
await ph.waitForFunction(() => document.getAnimations().filter(a => a.constructor.name === 'CSSTransition').every(a => a.playState === 'finished'));
await ph.screenshot({ path: `${out}/phone-portrait.png` });
console.log(n, 'slides;', report.length ? report.join('\n') : 'nothing outside its slide;', errors.length ? 'ERRORS: ' + errors.join(' | ') : 'no page errors');
await b.close();
