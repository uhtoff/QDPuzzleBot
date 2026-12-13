/** What the puzzle drawer's "Minis" row shows and offers. Null: no row (a mini's own drawer). */
export interface MinisRow {
  summary: string;
  canAdd: boolean;
  canDeleteAll: boolean;
}

export function minisRow({ isMini, minis, canManage, editable }: {
  isMini: boolean;
  minis: { solved: boolean }[];
  canManage: boolean;
  editable: boolean;
}): MinisRow | null {
  if (isMini) return null;
  const solved = minis.filter((m) => m.solved).length;
  return {
    summary: minis.length === 0 ? "No minis" : `${solved} of ${minis.length} solved`,
    canAdd: editable,
    // Organiser-tier on the server, and only meaningful when there is something to delete.
    canDeleteAll: editable && canManage && minis.length > 0,
  };
}
