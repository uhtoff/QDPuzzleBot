/**
 * Several names from one box, one per line, for the add dialogs (the dashboard
 * twin of `!p A, B, C`; design: docs/superpowers/specs/2026-12-13-name-lists-design.md).
 * Lines, not commas: a name may contain a comma, and a line break cannot be
 * part of a name, so there is nothing to disambiguate here.
 */

/** Most names one submit may create (MAX_NAMES in bot/core/name_list.py). */
export const MAX_NAMES = 20;

export interface NameLines {
  /** The distinct names, in the order typed. */
  names: string[];
  /** Names typed more than once (first spelling), each listed once. */
  repeats: string[];
}

/** Trimmed, non-empty lines; a repeat (ignoring case) keeps its first spelling. */
export function parseNameLines(text: string): NameLines {
  const names: string[] = [];
  const repeats: string[] = [];
  const seen = new Map<string, string>();
  for (const line of text.split(/\r?\n/)) {
    const name = line.trim().split(/\s+/).join(" ");
    if (!name) continue;
    const key = name.toLowerCase();
    const first = seen.get(key);
    if (first !== undefined) {
      if (!repeats.includes(first)) repeats.push(first);
      continue;
    }
    seen.set(key, name);
    names.push(name);
  }
  return { names, repeats };
}

/** The names among `names` that `existing` already holds, ignoring case. */
export function alreadyThere(names: string[], existing: Iterable<string>): string[] {
  const taken = new Set<string>();
  for (const e of existing) taken.add(e.toLowerCase());
  return names.filter((n) => taken.has(n.toLowerCase()));
}

export interface ListResult {
  made: string[];
  missed: { name: string; reason: string }[];
}

/**
 * Create each name in turn, never in parallel (each create takes the hunt's
 * create lock on the server, and every puzzle makes a sheet). A failure does
 * not stop the rest: it is collected with its reason. Never rejects.
 */
export async function createEach(
  names: string[],
  createOne: (name: string) => Promise<unknown>,
): Promise<ListResult> {
  const result: ListResult = { made: [], missed: [] };
  for (const name of names) {
    try {
      await createOne(name);
      result.made.push(name);
    } catch (err) {
      result.missed.push({ name, reason: err instanceof Error ? err.message : String(err) });
    }
  }
  return result;
}

function plural(noun: string, n: number): string {
  return n === 1 ? noun : `${noun}s`;
}

/** The one toast after a list ran: what was made, and what was not and why. */
export function listSummary(noun: string, r: ListResult): { message: string; color: "green" | "yellow"; autoClose: number } {
  const parts: string[] = [];
  if (r.made.length) parts.push(`Created ${r.made.length} ${plural(noun, r.made.length)}: ${r.made.join(", ")}.`);
  if (r.missed.length) {
    parts.push(`Not created: ${r.missed.map((m) => `${m.name} (${m.reason})`).join("; ")}.`);
  }
  if (!parts.length) parts.push("Nothing was created.");
  const clean = r.missed.length === 0 && r.made.length > 0;
  return { message: parts.join(" "), color: clean ? "green" : "yellow", autoClose: clean ? 5000 : 20000 };
}

/** The submit button's label: "Create" for one, "Create 3 puzzles" for several. */
export function createLabel(noun: string, count: number, several: boolean): string {
  return several ? `Create ${count} ${plural(noun, count)}` : "Create";
}

export interface ListPlan extends NameLines {
  /** Names that already exist: shown, and left out of `wanted`. */
  skipped: string[];
  /** What a submit would create. */
  wanted: string[];
  /** More names than one submit may create: nothing is created. */
  tooMany: boolean;
  /** What to tell the person before they submit (empty when there is nothing to say). */
  notes: string[];
}

/** Everything the dialog shows about a typed list before it is submitted. */
export function planList(text: string, existing: Iterable<string> = []): ListPlan {
  const { names, repeats } = parseNameLines(text);
  const skipped = alreadyThere(names, existing);
  const wanted = names.filter((n) => !skipped.includes(n));
  const tooMany = names.length > MAX_NAMES;
  const notes: string[] = [];
  if (tooMany) notes.push(`That is ${names.length} names; at most ${MAX_NAMES} can be made at once.`);
  if (skipped.length) notes.push(`Already exists, will be skipped: ${skipped.join(", ")}.`);
  if (repeats.length) notes.push(`Listed twice, kept once: ${repeats.join(", ")}.`);
  return { names, repeats, skipped, wanted, tooMany, notes };
}

/**
 * What a key press in the name box does. Shift+Enter is the usual "new line"
 * key, so in the one-line box it opens the several-names box (user,
 * 2026-12-14); there it is an ordinary new line, as plain Enter is.
 * Ctrl/Cmd+Enter always creates. Plain Enter creates only from the one-line box.
 */
export function nameKeyAction(
  e: { key: string; shiftKey: boolean; ctrlKey: boolean; metaKey: boolean },
  several: boolean,
): "submit" | "several" | null {
  if (e.key !== "Enter") return null;
  if (e.ctrlKey || e.metaKey) return "submit";
  if (several) return null;
  return e.shiftKey ? "several" : "submit";
}
