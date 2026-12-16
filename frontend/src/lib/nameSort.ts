// One name ordering for every list sorted by name: All puzzles / By group, the
// matching panel, and the evidence table's Source and Target columns.
import { foldForSearch } from "./searchText";

const collator = new Intl.Collator(undefined, { sensitivity: "base", numeric: true });

/** A leading "The", "A" or "An" is skipped when sorting (user, 2026-12-16), as a
 *  library shelves books: "The Withered Lover" files under W. A name that is
 *  only the word ("The") keeps it. */
const LEADING_ARTICLE = /^(the|an|a)\s+(?=\S)/i;

export function nameSortKey(name: string): string {
  return foldForSearch(name.trim().replace(LEADING_ARTICLE, ""));
}

/** Compare two names for sorting: by the name less any leading article, then
 *  by the whole name so "Hammer" and "The Hammer" always come out the same way. */
export function compareNames(a: string, b: string): number {
  return collator.compare(nameSortKey(a), nameSortKey(b))
    || collator.compare(foldForSearch(a), foldForSearch(b))
    || collator.compare(a, b);
}
