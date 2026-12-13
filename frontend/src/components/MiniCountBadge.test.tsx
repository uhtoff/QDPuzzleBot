import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MantineProvider } from "@mantine/core";
import type { BoardGroup, MiniPuzzle, Puzzle } from "../types";
import { FIRE, fixtureBoard, mk, rd } from "../lib/matchingFixture";
import { memberBadge } from "../lib/matching";
import { MiniCountBadge } from "./MiniCountBadge";

const mini = (id: number, solved: boolean): MiniPuzzle => ({ ...mk(id, `m${id}`, { solved }), image_media_ids: [] });
const parent = (minis: MiniPuzzle[]): Puzzle =>
  mk(100, "T", { is_meta: true, is_minimeta: minis.length > 0, mini_puzzles: minis, rounds: [rd(FIRE, ["target"], true)] });
const group = (puzzles: Puzzle[]): BoardGroup => ({ ...fixtureBoard()[0], tag_group_id: FIRE, target_puzzle_id: 100, puzzles });
const render = (p: Puzzle, g: BoardGroup | null, puzzles: Puzzle[]) =>
  renderToStaticMarkup(<MantineProvider><MiniCountBadge {...memberBadge(p, g, puzzles)} /></MantineProvider>);

const fiveMinis = () => [mini(1, true), mini(2, true), mini(3, true), mini(4, false), mini(5, false)];

describe("MiniCountBadge", () => {
  it("unpromoted: 3/5 with the minis tip", () => {
    const p = parent(fiveMinis());
    const html = render(p, null, [p]);
    expect(html).toContain("3/5");
    expect(html).toContain('data-tip="3/5 minis solved"');
  });
  it("promoted (example C): feeder Y solved makes it 4/6, tip names minis and feeders", () => {
    const p = parent(fiveMinis());
    const y = mk(200, "Y", { solved: true, rounds: [rd(FIRE, ["feeds"])] });
    const html = render(p, group([p, y]), [p, y]);
    expect(html).toContain("4/6");
    expect(html).toContain('data-tip="4/6 solved (minis and feeders)"');
  });
  it("promoted but with no feeders: still the minis tip", () => {
    const p = parent(fiveMinis());
    const html = render(p, group([p]), [p]);
    expect(html).toContain("3/5");
    expect(html).toContain('data-tip="3/5 minis solved"');
  });
  it("a puzzle with no minis has no badge", () => {
    const p = parent([]);
    expect(render(p, null, [p])).not.toContain("Minis solved");
  });
});
