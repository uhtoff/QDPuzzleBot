import { MEDIA_ID, test, withImage } from "./helpers";
import * as fs from "fs";

test("zz layout trace", async ({ page }, info) => {
  await withImage(page);
  await page.evaluate(() => {
    const w = window as any;
    w.__log = [];
    const t0 = performance.now();
    const r = (el: Element | null | undefined) => {
      if (!el) return null;
      const b = el.getBoundingClientRect();
      return [Math.round(b.x * 10) / 10, Math.round(b.y * 10) / 10, Math.round(b.width * 10) / 10, Math.round(b.height * 10) / 10];
    };
    const tick = () => {
      const dlg = document.querySelector(".mantine-Modal-content");
      const img = dlg?.querySelector(`img[draggable=false]`) as HTMLImageElement | null;
      const frame = img?.parentElement?.parentElement?.parentElement;
      const stack = frame?.parentElement;
      const toolbar = stack?.firstElementChild;
      const content = dlg;
      w.__log.push({
        t: Math.round(performance.now() - t0),
        content: r(content), contentTf: content ? getComputedStyle(content).transform : null,
        header: r(dlg?.querySelector(".mantine-Modal-header")),
        title: r(dlg?.querySelector(".mantine-Modal-title")),
        body: r(dlg?.querySelector(".mantine-Modal-body")),
        toolbar: r(toolbar), frame: r(frame), margin: r(img?.parentElement?.parentElement),
        img: r(img), imgC: img ? [img.complete, img.naturalWidth] : null,
        fonts: document.fonts.status,
        fs: frame ? (frame as HTMLElement).style.cssText.length : 0,
        imgStyle: img ? img.style.maxWidth + "|" + img.style.maxHeight : null,
      });
      if (performance.now() - t0 < 2500) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  });
  await page.getByTitle("Mark up").first().click();
  await page.waitForFunction(() => (window as any).__log.at(-1).t > 2400);
  const log = await page.evaluate(() => (window as any).__log);
  fs.writeFileSync(`/tmp/claude-1000/-home-russ-projects-puzzbot--claude-worktrees-bridge-cse-01AJEeokBV1AvkE2JmEKckcf/ff638266-2f53-52cf-a731-d1dc4b2bd0dd/scratchpad/trace-${info.repeatEachIndex}.json`, JSON.stringify(log));
  void MEDIA_ID;
});
