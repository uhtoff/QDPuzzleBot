// Original, generated pictures for the screenshots (SVG, rendered to PNG by the
// browser at start-up). Nothing here is copied from anywhere.

const FONT = "font-family='Georgia, serif'";

export function colourGridSvg(w = 720, h = 540) {
  const cols = ["#ffb3c7", "#ffd6a5", "#fdffb6", "#caffbf", "#9bf6ff", "#bdb2ff"];
  const order = [
    [0, 1, 2, 3, 4, 5], [1, 2, 3, 4, 5, 0], [2, 5, 0, 1, 3, 4],
    [3, 4, 5, 0, 1, 2], [4, 0, 1, 5, 2, 3], [5, 3, 4, 2, 0, 1],
  ];
  const cell = 70, ox = 150, oy = 80;
  let s = `<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}' viewBox='0 0 ${w} ${h}'>
  <rect width='100%' height='100%' fill='#fffaf0'/>
  <text x='${w / 2}' y='46' text-anchor='middle' ${FONT} font-size='30' fill='#5c3d6e'>Cotton Candy Colours</text>`;
  order.forEach((row, r) => row.forEach((c, k) => {
    const x = ox + k * cell, y = oy + r * cell;
    s += `<rect x='${x}' y='${y}' width='${cell - 4}' height='${cell - 4}' rx='10' fill='${cols[c]}' stroke='#8a7a99' stroke-width='2'/>`;
    if ((r * 6 + k) % 5 === 1) s += `<text x='${x + 31}' y='${y + 42}' text-anchor='middle' ${FONT} font-size='26' fill='#4a3b57'>${(r + k) % 6 + 1}</text>`;
  }));
  s += `<text x='${w / 2}' y='${h - 28}' text-anchor='middle' ${FONT} font-size='18' fill='#7a6a88'>each row and column uses every colour once</text></svg>`;
  return { svg: s, w, h };
}

export function spunSugarSvg(w = 600, h = 360) {
  let s = `<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}' viewBox='0 0 ${w} ${h}'><rect width='100%' height='100%' fill='#f3f0ff'/>`;
  const sw = ["#ff8fab", "#ffb347", "#ffe66d", "#95e1a3", "#74c0fc", "#b197fc"];
  sw.forEach((c, i) => {
    s += `<circle cx='${70 + i * 92}' cy='150' r='38' fill='${c}' opacity='0.9'/>`;
    s += `<rect x='${64 + i * 92}' y='190' width='12' height='120' rx='6' fill='#c9a37a'/>`;
    s += `<text x='${70 + i * 92}' y='158' text-anchor='middle' ${FONT} font-size='22' fill='#3b2f4a'>${"ABCDEF"[i]}</text>`;
  });
  s += `<text x='${w / 2}' y='56' text-anchor='middle' ${FONT} font-size='26' fill='#5c3d6e'>Stall price board (photo)</text></svg>`;
  return { svg: s, w, h };
}

// A hand-drawn-looking letter grid, used as a clue picture.
export function letterGridSvg(w = 640, h = 480) {
  const rows = ["CRAZYQK", "AROUNDE", "LUCKYVL", "OPDUCKS", "UMBRELA", "SWINGEO", "TICKETS"];
  let s = `<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}' viewBox='0 0 ${w} ${h}'><rect width='100%' height='100%' fill='#fdf6e3'/>`;
  const cell = 52, ox = 120, oy = 54;
  rows.forEach((row, r) => [...row].forEach((ch, c) => {
    const x = ox + c * cell, y = oy + r * cell;
    s += `<rect x='${x}' y='${y}' width='${cell}' height='${cell}' fill='none' stroke='#b8a98a' stroke-width='1.5'/>`;
    s += `<text x='${x + cell / 2}' y='${y + 36}' text-anchor='middle' ${FONT} font-size='30' fill='#3b3b3b'>${ch}</text>`;
  }));
  s += `<ellipse cx='${ox + 3 * cell + 26}' cy='${oy + 3 * cell + 26}' rx='34' ry='30' fill='none' stroke='#e03131' stroke-width='3'/>`;
  s += `<text x='${w / 2}' y='34' text-anchor='middle' ${FONT} font-size='20' fill='#7a6a48' font-style='italic'>found on the back of a ticket stub</text></svg>`;
  return { svg: s, w, h };
}

export function carnivalMapSvg(w = 720, h = 480) {
  let s = `<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}' viewBox='0 0 ${w} ${h}'><rect width='100%' height='100%' fill='#f1ead2'/>
  <path d='M40 420 C 200 300, 320 380, 460 260 S 640 200, 690 90' fill='none' stroke='#c9b27a' stroke-width='16' stroke-linecap='round'/>`;
  const tents = [[150, 150, "#e03131", "Big Top"], [330, 110, "#1971c2", "Midway"], [520, 170, "#2f9e44", "Sideshow"], [260, 330, "#f08c00", "Tickets"], [560, 360, "#9c36b5", "Ringmaster"]];
  tents.forEach(([x, y, c, label]) => {
    s += `<polygon points='${x - 46},${y + 34} ${x},${y - 40} ${x + 46},${y + 34}' fill='${c}' stroke='#333' stroke-width='2'/>`;
    s += `<rect x='${x - 46}' y='${y + 34}' width='92' height='30' fill='${c}' opacity='0.75' stroke='#333' stroke-width='2'/>`;
    s += `<text x='${x}' y='${y + 92}' text-anchor='middle' ${FONT} font-size='19' fill='#333'>${label}</text>`;
  });
  s += `<text x='${w / 2}' y='34' text-anchor='middle' ${FONT} font-size='24' fill='#6b4f2a' font-style='italic'>Carnival grounds (not to scale)</text>
  <g stroke='#6b4f2a' stroke-width='2' fill='none'><circle cx='640' cy='430' r='28'/><path d='M640 402 L640 458 M612 430 L668 430'/></g></svg>`;
  return { svg: s, w, h };
}

// A big "spreadsheet screenshot" for the Canvas view.
export function bigSheetSvg(w = 1600, h = 1000) {
  let s = `<svg xmlns='http://www.w3.org/2000/svg' width='${w}' height='${h}' viewBox='0 0 ${w} ${h}'><rect width='100%' height='100%' fill='#ffffff'/>`;
  const cw = 160, ch = 40;
  for (let c = 0; c <= w / cw; c++) s += `<line x1='${c * cw}' y1='0' x2='${c * cw}' y2='${h}' stroke='#d0d7de'/>`;
  for (let r = 0; r <= h / ch; r++) s += `<line x1='0' y1='${r * ch}' x2='${w}' y2='${r * ch}' stroke='#d0d7de'/>`;
  const words = ["TENT", "ROPE", "POLE", "FLAG", "DRUM", "BELL", "HOOP", "CAGE", "MASK", "WAND", "CAPE", "STILT"];
  for (let r = 1; r < h / ch - 1; r++) for (let c = 0; c < w / cw; c++) {
    if ((r * 7 + c * 3) % 4 === 0) s += `<text x='${c * cw + 12}' y='${r * ch + 27}' font-family='Arial' font-size='18' fill='#333'>${words[(r + c * 5) % words.length]} ${(r * 3 + c) % 9 + 1}</text>`;
  }
  s += `<rect x='0' y='0' width='${w}' height='${ch}' fill='#e7ecf3'/>`;
  for (let c = 0; c < w / cw; c++) s += `<text x='${c * cw + 12}' y='27' font-family='Arial' font-size='18' font-weight='bold' fill='#444'>Col ${"ABCDEFGHIJ"[c]}</text>`;
  s += `</svg>`;
  return { svg: s, w, h };
}

export function avatarSvg(name, colour) {
  return `<svg xmlns='http://www.w3.org/2000/svg' width='128' height='128' viewBox='0 0 128 128'><rect width='128' height='128' rx='64' fill='${colour}'/><text x='64' y='84' text-anchor='middle' font-family='Arial' font-weight='bold' font-size='64' fill='white'>${name[0].toUpperCase()}</text></svg>`;
}
