const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  const errs = [];
  const mk = async (name) => {
    const ctx = await browser.newContext({ viewport: { width: 1400, height: 1000 } });
    const p = await ctx.newPage();
    p.on("pageerror", e => errs.push(`${name}: ${e.message}`));
    await p.goto("http://localhost:8765/");
    await p.waitForFunction(() => document.body.innerText.includes("live"), null, { timeout: 15000 });
    return p;
  };
  const A = await mk("A");
  const B = await mk("B");
  const state = (p, L, arr) => p.evaluate(([L, arr]) => JSON.stringify(pu[L][arr]), [L, arr]);
  const canvas = async (p) => { const c = p.locator("canvas:visible"); let best=null; for (let i=0;i<await c.count();i++){const b=await c.nth(i).boundingBox(); if(b && (!best || b.width*b.height>best.width*best.height)) best=b;} return best; };
  const settle = () => new Promise(r => setTimeout(r, 600));

  // 1. A (setter) puts a clue number in problem mode
  await A.click("#mo_number_lb").catch(()=>A.click("label[for=mo_number]"));
  let bb = await canvas(A);
  await A.mouse.click(bb.x + bb.width * 0.3, bb.y + bb.height * 0.3);
  await A.keyboard.press("5");
  await settle();
  console.log("A pu_q.number", await state(A, "pu_q", "number"));
  console.log("B pu_q.number", await state(B, "pu_q", "number"));

  // 2. B switches to solution mode, shades a cell
  await B.click("label[for=pu_a]");
  await B.click("label[for=mo_surface]");
  bb = await canvas(B);
  await B.mouse.click(bb.x + bb.width * 0.5, bb.y + bb.height * 0.5);
  await settle();
  console.log("B pu_a.surface", await state(B, "pu_a", "surface"));
  console.log("A pu_a.surface", await state(A, "pu_a", "surface"));

  // 3. B undoes
  await B.keyboard.press("Control+z");
  await settle();
  console.log("after undo: A pu_a.surface", await state(A, "pu_a", "surface"), "B", await state(B, "pu_a", "surface"));

  // 4. late joiner C
  const C = await mk("C");
  await settle();
  console.log("C pu_q.number", await state(C, "pu_q", "number"));

  await A.screenshot({ path: __dirname + "/A.png" });
  await B.screenshot({ path: __dirname + "/B.png" });
  console.log("badges:", await A.evaluate(() => [...document.querySelectorAll("div")].pop().textContent));
  console.log("errors:", errs);
  await browser.close();
})();
