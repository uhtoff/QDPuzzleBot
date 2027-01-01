// The notes window, the notes panel and the keys in the organiser and admin decks, each opened from its file.
//   tools-node docs/decks/check-notes.mjs
// Needs Playwright. The solver deck is left out: its slides reveal lines one at a time, so the arrow keys there do not
// always change slide, and it has no deck label.
import { chromium } from 'playwright';
import { dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const b = await chromium.launch();
const problems = [];
for (const [file, label] of [['puzzbot-for-organisers.html', 'Puzzbot for organisers'], ['puzzbot-for-admins.html', 'Puzzbot for admins']]) {
  const ctx = await b.newContext({ viewport: { width: 1280, height: 720 } });
  const p = await ctx.newPage();
  const errs = []; p.on('pageerror', e => errs.push(String(e)));
  await p.goto('file://' + here + '/' + file);
  const n = await p.evaluate(() => document.querySelectorAll('.slide').length);
  if (n < 3) problems.push(file + ': only ' + n + ' slides');
  const [pop] = await Promise.all([ctx.waitForEvent('page'), p.keyboard.press('p')]);
  await pop.waitForSelector('#where');
  const say = async () => ({ where: await pop.textContent('#where'), body: (await pop.textContent('#body')).trim().slice(0, 40), next: await pop.textContent('#next'), title: await pop.title() });
  let s = await say();
  if (s.title !== 'Notes: ' + label) problems.push(file + ': notes window title ' + s.title);
  if (s.where !== `Slide 1 of ${n}`) problems.push(file + ': ' + s.where);
  if (!s.body) problems.push(file + ': slide 1 has no notes');
  // an arrow key in either window moves both
  await p.keyboard.press('ArrowRight'); await pop.waitForFunction(() => document.getElementById('where').textContent.startsWith('Slide 2 '));
  await pop.keyboard.press('ArrowRight'); await p.waitForFunction(() => location.hash === '#3');
  s = await say(); if (!s.next.startsWith('Next slide:') || s.next.length < 20) problems.push(file + ': next line ' + s.next);
  await p.keyboard.press('End'); await p.waitForFunction(n => location.hash === '#' + n, n);
  s = await say(); if (!s.next.includes('last slide')) problems.push(file + ': last slide says ' + s.next);
  const empty = await p.evaluate(() => [...document.querySelectorAll('.slide')].map((x, i) => x.querySelector('.notes p') ? 0 : i + 1).filter(Boolean));
  if (empty.length) problems.push(file + ': no notes on slides ' + empty);
  // every slide but the title carries the deck's name
  const who = await p.evaluate(() => document.querySelectorAll('.who').length); if (who !== n - 1) problems.push(file + ': deck label on ' + who + ' slides of ' + n);
  await p.keyboard.press('n'); if (!(await p.evaluate(() => document.body.classList.contains('notes-on')))) problems.push(file + ': N did not open the notes');
  if (errs.length) problems.push(file + ': ' + errs.join(' | '));
  await ctx.close();
}
console.log(problems.length ? problems.join('\n') : 'both decks: notes window, notes panel and keys work; every slide has notes');
await b.close();
process.exit(problems.length ? 1 : 0);
