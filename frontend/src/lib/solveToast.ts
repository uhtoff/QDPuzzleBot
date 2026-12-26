import type { SolvedNote } from "../types";

export interface SolveToast {
  title: string;
  message: string;
}

/**
 * The toast a board push asks for when a puzzle has just been solved or
 * backsolved: the line the server chose (the same one posted in the puzzle's
 * channel). The push carries it, so no tab asks the server for anything.
 *
 * Null for the solver's own dashboard: the solve they sent ends its own toast
 * with the same line (lib/solveSend), and a second one would repeat it.
 */
export function solveToast(note: SolvedNote | undefined, meId: number | null | undefined): SolveToast | null {
  if (!note || !note.line) return null;
  if (note.solver_id != null && meId != null && note.solver_id === meId) return null;
  const how = note.backsolved ? "backsolved" : "solved";
  return {
    title: note.by ? `"${note.name}" ${how} by ${note.by}` : `"${note.name}" ${how}`,
    message: note.line,
  };
}

/** The solver's own result toast: what happened, then the server's line. */
export function solvedMessage(name: string, backsolved: boolean, line?: string | null): string {
  const base = `Marked "${name}" ${backsolved ? "backsolved" : "solved"}`;
  return line ? `${base}. ${line}` : base;
}
