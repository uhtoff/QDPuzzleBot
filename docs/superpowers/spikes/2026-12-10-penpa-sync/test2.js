const { chromium } = require(process.env.PLAYWRIGHT || "playwright");
(async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROME || undefined });
  const errs = [];
  const mk = async (name) => {
    const p = await (await browser.newContext({ viewport: { width: 1400, height: 1000 } })).newPage();
    p.on("pageerror", e => errs.push(`${name}: ${e.message}`));
    await p.goto("http://localhost:8765/");
    await p.waitForFunction(() => document.body.innerText.includes("live"), null, { timeout: 15000 });
    return p;
  };
  const canvas = async (p) => { const c = p.locator("canvas:visible"); let best=null; for (let i=0;i<await c.count();i++){const b=await c.nth(i).boundingBox(); if(b && (!best || b.width*b.height>best.width*best.height)) best=b;} return best; };
  const settle = () => new Promise(r => setTimeout(r, 700));
  const st = (p, e) => p.evaluate(e);
  const A = await mk("A"), B = await mk("B");

  // lines: B in solution mode draws a line by dragging
  await B.click("label[for=pu_a]"); await B.click("label[for=mo_line]");
  let bb = await canvas(B);
  await B.mouse.move(bb.x+bb.width*0.25, bb.y+bb.height*0.55); await B.mouse.down();
  await B.mouse.move(bb.x+bb.width*0.45, bb.y+bb.height*0.55, {steps: 8});
  await B.mouse.move(bb.x+bb.width*0.45, bb.y+bb.height*0.75, {steps: 8}); await B.mouse.up();
  await settle();
  console.log("line B", await st(B, "JSON.stringify(pu.pu_a.line)"));
  console.log("line A", await st(A, "JSON.stringify(pu.pu_a.line)"));

  // concurrent: A and B both shade different cells at the same time
  await A.click("label[for=pu_a]"); await A.click("label[for=mo_surface]"); await B.click("label[for=mo_surface]");
  bb = await canvas(A);
  await Promise.all([A.mouse.click(bb.x+bb.width*0.15, bb.y+bb.height*0.15), B.mouse.click(bb.x+bb.width*0.85, bb.y+bb.height*0.85)]);
  await settle();
  console.log("concurrent A", await st(A, "JSON.stringify(pu.pu_a.surface)"), "B", await st(B, "JSON.stringify(pu.pu_a.surface)"));

  // structural: A makes a new 30x30 grid
  await A.evaluate(() => { document.getElementById("nb_size1").value = 30; document.getElementById("nb_size2").value = 30; create_newboard(); });
  await settle(); await settle();
  console.log("new grid A", await st(A, "pu.nx+'x'+pu.ny"), "B", await st(B, "pu.nx+'x'+pu.ny"));
  // fill a big grid's solution layer then measure tick
  await A.evaluate(() => { for (let i=0;i<1500;i++) pu.pu_a.surface[i*3]=1; for (let i=0;i<1500;i++) pu.pu_a.number[i*3+1]=["7",1,"1"]; pu.redraw(); });
  await settle(); await settle();
  console.log("big: B surface count", await st(B, "Object.keys(pu.pu_a.surface).length"), "B number count", await st(B, "Object.keys(pu.pu_a.number).length"));
  await new Promise(r => setTimeout(r, 1500));
  console.log("badge A", await A.evaluate(() => document.getElementById("syncbadge").textContent));

  // hex grid
  await A.evaluate(() => { UserSettings.gridtype = "hex"; document.getElementById("nb_size1").value = 5; create_newboard(); });
  await settle(); await settle();
  console.log("hex A", await st(A, "pu.gridtype"), "B", await st(B, "pu.gridtype"));
  await B.click("label[for=pu_a]").catch(()=>{}); await B.click("label[for=mo_surface]").catch(()=>{});
  bb = await canvas(B);
  await B.mouse.click(bb.x+bb.width*0.5, bb.y+bb.height*0.5);
  await settle();
  console.log("hex shade B", await st(B, "JSON.stringify(pu.pu_a.surface)"), "A", await st(A, "JSON.stringify(pu.pu_a.surface)"));
  await A.screenshot({ path: __dirname + "/hexA.png" });
  console.log("errors:", errs);
  await browser.close();
})();
