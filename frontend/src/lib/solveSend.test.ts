import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import { COMPLETE_MARK } from "./answers";
import { sendSolve, type SolveDraft, type SolveSendDeps } from "./solveSend";

function setup(result: { solved: boolean; line?: string; sheet_warning?: string } | Error, canReopen = true) {
  const drafts: SolveDraft[] = [];
  const deps = {
    solve: vi.fn((_vars: Parameters<SolveSendDeps["solve"]>[0]) => (result instanceof Error ? Promise.reject(result) : Promise.resolve(result))),
    progress: vi.fn(),
    done: vi.fn(),
    hide: vi.fn(),
    sheetWarning: vi.fn(),
    error: vi.fn(),
    reopen: vi.fn((d: SolveDraft) => { drafts.push(d); return canReopen; }),
  } satisfies SolveSendDeps;
  return { deps, drafts };
}
const req = { puzzleId: 7, name: "Otter", text: "CAT", mode: "full" as const };
const shown = (fn: ReturnType<typeof vi.fn>) => (fn.mock.calls[0][0] as Error).message;

describe("sendSolve", () => {
  it("shows progress, then turns the same toast into the result", async () => {
    const { deps } = setup({ solved: true });
    await sendSolve(req, deps);
    expect(deps.solve).toHaveBeenCalledWith({ puzzleId: 7, solution: "CAT", mode: "full", allowShort: undefined });
    const id = deps.progress.mock.calls[0][0];
    expect(deps.progress).toHaveBeenCalledWith(id, 'Solving "Otter"…');
    expect(deps.done).toHaveBeenCalledWith(id, 'Marked "Otter" solved', "green");
    expect(deps.reopen).not.toHaveBeenCalled();
    expect(deps.error).not.toHaveBeenCalled();
  });

  it("ends the result toast with the server's line, in the one toast", async () => {
    const { deps } = setup({ solved: true, line: "Top marks." });
    await sendSolve(req, deps);
    const id = deps.progress.mock.calls[0][0];
    expect(deps.done.mock.calls).toEqual([[id, 'Marked "Otter" solved. Top marks.', "green"]]);
  });

  it("sends the Backsolved tick with a full solve and words the result as a backsolve", async () => {
    const { deps } = setup({ solved: true, line: "Bold of you." });
    await sendSolve({ ...req, backsolved: true }, deps);
    expect(deps.solve).toHaveBeenCalledWith({
      puzzleId: 7, solution: "CAT", mode: "full", allowShort: undefined, backsolved: true,
    });
    expect(deps.done.mock.calls[0].slice(1)).toEqual(['Marked "Otter" backsolved. Bold of you.', "green"]);
  });

  it("does not send the tick with an added or partial answer", async () => {
    for (const mode of ["add", "partial"] as const) {
      const { deps } = setup({ solved: false });
      await sendSolve({ ...req, mode, backsolved: true }, deps);
      expect(deps.solve.mock.calls[0][0]).not.toHaveProperty("backsolved");
    }
  });

  it("puts the tick back when a refused backsolve reopens the window", async () => {
    const err = new ApiError("short", "answers_short", 409, { have: 2, expected: 4 });
    const { deps, drafts } = setup(err);
    await sendSolve({ ...req, backsolved: true }, deps);
    expect(drafts).toEqual([{
      puzzleId: 7, text: "CAT", backsolved: true,
      short: { have: 2, expected: 4, mode: "full", text: "CAT" },
    }]);
  });

  it("passes allowShort and the sheet warning through", async () => {
    const data = { solved: true, sheet_warning: "tab stuck" };
    const { deps } = setup(data);
    await sendSolve({ ...req, allowShort: true }, deps);
    expect(deps.solve.mock.calls[0][0].allowShort).toBe(true);
    expect(deps.sheetWarning).toHaveBeenCalledWith(data);
  });

  it("words an unsolved result by mode", async () => {
    const add = setup({ solved: false });
    await sendSolve({ ...req, mode: "add" }, add.deps);
    expect(add.deps.progress.mock.calls[0][1]).toBe('Adding answer to "Otter"…');
    expect(add.deps.done.mock.calls[0].slice(1)).toEqual(['Added answer to "Otter"', "blue"]);
    const partial = setup({ solved: false });
    await sendSolve({ ...req, mode: "partial" }, partial.deps);
    expect(partial.deps.done.mock.calls[0].slice(1)).toEqual(['Marked "Otter" partially solved', "blue"]);
  });

  it("gives each send its own toast", async () => {
    const { deps } = setup({ solved: true });
    await sendSolve(req, deps);
    await sendSolve(req, deps);
    expect(deps.progress.mock.calls[0][0]).not.toBe(deps.progress.mock.calls[1][0]);
  });

  it("reopens with the typed answer and shows the reason when a solve is refused", async () => {
    const err = new ApiError("That answer is too long.", "answer_too_long", 400);
    const { deps, drafts } = setup(err);
    await sendSolve(req, deps);
    expect(deps.hide).toHaveBeenCalledWith(deps.progress.mock.calls[0][0]);
    expect(deps.done).not.toHaveBeenCalled();
    expect(drafts).toEqual([{ puzzleId: 7, text: "CAT", short: null }]);
    expect(deps.error).toHaveBeenCalledWith(err);
  });

  it("reopens on the cut-short choice, with no error toast, when the server says short", async () => {
    const err = new ApiError("short", "answers_short", 409, { have: 2, expected: 4 });
    const { deps, drafts } = setup(err);
    await sendSolve(req, deps);
    expect(drafts).toEqual([
      { puzzleId: 7, text: "CAT", short: { have: 2, expected: 4, mode: "full", text: "CAT" } },
    ]);
    expect(deps.error).not.toHaveBeenCalled();
  });

  it("puts the answer in the error toast when the window can't reopen", async () => {
    const { deps } = setup(new ApiError("That answer is too long.", "answer_too_long", 400), false);
    await sendSolve(req, deps);
    expect(shown(deps.error)).toBe(`Couldn't record CAT for "Otter": That answer is too long.`);
    const short = setup(new ApiError("Expecting 4.", "answers_short", 409, { have: 2, expected: 4 }), false);
    await sendSolve(req, short.deps);
    expect(shown(short.deps.error)).toBe(`Couldn't record CAT for "Otter": Expecting 4.`);
  });

  it("never puts the completion mark in the answer box or the toast", async () => {
    const back = setup(new Error("Discord is busy"));
    await sendSolve({ ...req, text: COMPLETE_MARK }, back.deps);
    expect(back.drafts[0].text).toBe("");
    const gone = setup(new Error("Discord is busy"), false);
    await sendSolve({ ...req, text: COMPLETE_MARK }, gone.deps);
    expect(shown(gone.deps.error)).toBe(`Couldn't mark "Otter" complete: Discord is busy`);
  });
});
