/**
 * Rules for a puzzle's given answers (a pasted list the puzzle hands out).
 * Mirrors bot/core/given.py; the server re-checks everything, so these only
 * let the dashboard ask its questions and show the result before it answers.
 * Answer length is left to the server.
 */

/** Most items one paste may hold (MAX_GIVEN_PER_PASTE in bot/core/given.py). */
export const MAX_GIVEN_PER_PASTE = 200;

// Python's str.splitlines() boundaries.
const LINE_BREAK = /\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/;

/** A paste split into answers (trimmed, upper-cased): one per line, or
 *  comma-separated within a line. "/" is not a separator; repeats are kept for
 *  the caller to ask about. Throws RangeError past MAX_GIVEN_PER_PASTE. */
export function parseGiven(text: string): string[] {
  const items: string[] = [];
  for (const line of text.split(LINE_BREAK)) {
    const pieces = line.includes(",") ? line.split(",") : [line];
    for (const piece of pieces) {
      const answer = piece.trim().toUpperCase();
      if (answer) items.push(answer);
    }
  }
  if (items.length > MAX_GIVEN_PER_PASTE) {
    throw new RangeError(
      `That paste has ${items.length} given answers; the most at once is ${MAX_GIVEN_PER_PASTE}.`,
    );
  }
  return items;
}

/** The comparison key: accents dropped, spacing collapsed, case ignored. */
export function givenKey(text: string): string {
  return text
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .trim()
    .replace(/\s+/g, " ")
    .toLowerCase()
    .replace(/ß/g, "ss");
}

/** Each offending item of `fresh` once, as typed, in order of first offence:
 *  it matches something in `existing` or an earlier item of `fresh`. */
export function duplicates(existing: readonly string[], fresh: readonly string[]): string[] {
  const seen = new Set(existing.map(givenKey));
  const reported = new Set<string>();
  const out: string[] = [];
  for (const item of fresh) {
    const key = givenKey(item);
    if (seen.has(key)) {
      if (!reported.has(key)) {
        reported.add(key);
        out.push(item);
      }
    } else {
      seen.add(key);
    }
  }
  return out;
}

/** `fresh` minus anything in `existing` or repeated earlier; first spellings, in order. */
export function withoutDuplicates(existing: readonly string[], fresh: readonly string[]): string[] {
  const seen = new Set(existing.map(givenKey));
  const out: string[] = [];
  for (const item of fresh) {
    const key = givenKey(item);
    if (!seen.has(key)) {
      seen.add(key);
      out.push(item);
    }
  }
  return out;
}

export type AddPlan =
  | { kind: "empty" }
  | { kind: "send"; items: string[] }
  /** The paste repeats the list or itself: ask before anything is sent. */
  | { kind: "ask"; items: string[]; duplicates: string[] };

/** What to do with a paste against the current list. Throws RangeError (too many). */
export function planAdd(existing: readonly string[], text: string): AddPlan {
  const items = parseGiven(text);
  if (items.length === 0) return { kind: "empty" };
  const repeats = duplicates(existing, items);
  return repeats.length ? { kind: "ask", items, duplicates: repeats } : { kind: "send", items };
}

/** Would changing answer `id` to `text` match a different given answer? */
export function editRepeats(list: readonly { id: number; answer: string }[], id: number, text: string): boolean {
  const key = givenKey(text);
  return list.some((g) => g.id !== id && givenKey(g.answer) === key);
}
