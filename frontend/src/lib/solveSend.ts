import { ApiError, type SolveMode } from "../api";
import { COMPLETE_MARK } from "./answers";
import { solvedMessage } from "./solveToast";

/** The cut-short choice the solve window shows: solve anyway, just add, or cancel. */
export interface ShortPrompt {
  have: number;
  expected: number;
  mode: SolveMode;
  text: string;
}

/** What a refused solve puts back in the solve window when it reopens. */
export interface SolveDraft {
  puzzleId: number;
  text: string;
  short: ShortPrompt | null;
  /** The Backsolved tick, when it was on. */
  backsolved?: boolean;
}

export interface SolveRequest {
  puzzleId: number;
  name: string;
  text: string;
  mode: SolveMode;
  allowShort?: boolean;
  /** Record a full solve as a backsolve (the window's Backsolved tick). */
  backsolved?: boolean;
}

export interface SolveSendDeps {
  solve(vars: { puzzleId: number; solution: string; mode: SolveMode; allowShort?: boolean; backsolved?: boolean }): Promise<{
    solved: boolean;
    /** The line the server chose for a full solve; the result toast ends with it. */
    line?: string;
    sheet_warning?: string;
  }>;
  /** Show the in-progress toast. */
  progress(id: string, message: string): void;
  /** Turn the in-progress toast into the result. */
  done(id: string, message: string, color: "green" | "blue"): void;
  hide(id: string): void;
  sheetWarning(data: unknown): void;
  error(e: unknown): void;
  /** Reopen the solve window with this draft; false when it can't (it is showing
   *  another puzzle, or its host has gone). */
  reopen(draft: SolveDraft): boolean;
}

let seq = 0;

/**
 * Send one solve after its window has closed: a toast tracks it, so several can
 * run back to back. A refusal reopens the window with the typed answer (and the
 * cut-short choice, when that was the refusal); when the window can't reopen,
 * the error toast carries the answer instead, so it is never lost.
 */
export async function sendSolve(req: SolveRequest, deps: SolveSendDeps): Promise<void> {
  const id = `solve-${req.puzzleId}-${++seq}`;
  const complete = req.text === COMPLETE_MARK;
  // Only a full solve can be a backsolve; adding an answer solves nothing by itself.
  const backsolved = !!req.backsolved && req.mode === "full";
  deps.progress(id, req.mode === "full" ? `Solving "${req.name}"…` : `Adding answer to "${req.name}"…`);
  try {
    const data = await deps.solve({
      puzzleId: req.puzzleId,
      solution: req.text,
      mode: req.mode,
      allowShort: req.allowShort || undefined,
      ...(backsolved ? { backsolved: true } : {}),
    });
    const message = data.solved
      ? solvedMessage(req.name, backsolved, data.line)
      : req.mode === "add"
        ? `Added answer to "${req.name}"`
        : `Marked "${req.name}" partially solved`;
    deps.done(id, message, data.solved ? "green" : "blue");
    deps.sheetWarning(data);
  } catch (e) {
    deps.hide(id);
    const isShort = e instanceof ApiError && e.slug === "answers_short";
    const short: ShortPrompt | null = isShort
      ? { have: Number(e.detail.have), expected: Number(e.detail.expected), mode: req.mode, text: req.text }
      : null;
    const reopened = deps.reopen({
      puzzleId: req.puzzleId, text: complete ? "" : req.text, short,
      ...(req.backsolved ? { backsolved: true } : {}),
    });
    if (reopened) {
      // The reopened window's cut-short choice says it; anything else needs its reason.
      if (!isShort) deps.error(e);
      return;
    }
    const why = e instanceof Error ? e.message : String(e);
    deps.error(
      new Error(
        complete
          ? `Couldn't mark "${req.name}" complete: ${why}`
          : `Couldn't record ${req.text} for "${req.name}": ${why}`,
      ),
    );
  }
}
