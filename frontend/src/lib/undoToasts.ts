/** What an Undo toast's inverse touches: one answer, or (answerId null) the
 *  whole puzzle. */
export type UndoSubject = { puzzleId: number; answerId: number | null };

function overlaps(a: UndoSubject, b: UndoSubject): boolean {
  return a.puzzleId === b.puzzleId &&
    (a.answerId === null || b.answerId === null || a.answerId === b.answerId);
}

/** The open Undo toasts of one Matching panel. An older toast's inverse was
 *  computed before a newer move of the same answer, so pressing it would
 *  apply a stale inverse: a newer move retires it first. */
export class UndoToasts {
  private open = new Map<string, { subject: UndoSubject; retire: () => void }>();

  add(id: string, subject: UndoSubject, retire: () => void): void {
    this.open.set(id, { subject, retire });
  }

  remove(id: string): void {
    this.open.delete(id);
  }

  /** Retire (and forget) every open toast that `subject` overlaps; returns
   *  their ids. */
  supersede(subject: UndoSubject): string[] {
    const ids: string[] = [];
    for (const [id, t] of this.open) {
      if (!overlaps(t.subject, subject)) continue;
      this.open.delete(id);
      t.retire();
      ids.push(id);
    }
    return ids;
  }
}
