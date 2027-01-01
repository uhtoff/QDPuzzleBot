# Template named functions: tidy-up notes (2026-12-31, updated 2027-01-01)

**Status (2027-01-01):** the user decided to do the FULL MERGE BEFORE MIT, in one master change, so the
master stays as it is until then. The small fixes are in the shared edit copy and verified (110 functions).
The merge itself is not started there. Nothing here is live.
A new team member wants to add many formulas, so do one more reconciliation pass (below) before
settling names. The repo is public: sheet links and ids are kept out of this folder on purpose.

## Facts
- The master had 112 named functions: 60 `BFG_`, 52 others. `BFG_` marks one author's designed set
  and is also their credit. The two sets overlap.
- The Sheets API cannot edit named functions. Rebuilding from an export loses every description and
  argument help, so a change that keeps them is made by hand (Data > Named functions).
- Old hunt sheets keep their own copies; a change reaches new sheets only.

## Decided by the user
- Nothing broken or confusingly named should stay in the template. (The earlier "no big changes before
  MIT" was overturned for this merge on 2027-01-01.)
- A full rename that merges the two sets is fine to propose; credit the BFG author on REFERENCE.
- `COMMON_LETTERS` is a better name than `LETTER_AND`. `EIGENLETTER` is a puzzle term: keep it.
- One `BRAILLE` that works either way, like `MORSE`.

## Small fixes before MIT (DONE in the edit copy; formulas in small-fixes.txt)
Keep each name and its help text; replace the formula.

| Function | Problem (seen in a sheet) | Fix |
|---|---|---|
| `BFG_MORSE` | `?` and `*` encode as A (VLOOKUP wildcards) | as `MORSE` in proposed-functions.txt; tested |
| `MORSE_TO` | `*` encodes as A (`?` is fine) | escape `*` and `~` too; tested |
| `MISSING_LETTERS` | error on hyphens and empty cells, wrong on `]` | calls `BFG_LETTER_NOT`; tested |
| `SCRABBLE`, `BFG_SCRABBLE_TILE` | `?` scores 1, not 0 (same wildcard cause) | escape wildcards; tested. Still wrong in the test copy |
| `BRAILLE` | one way only | as `BRAILLE` in proposed-functions.txt; tested |

Also: REFERENCE row 41's Braille formula has lost spaces and is wrong from U on; use `=BRAILLE(G41)`.
Delete `ROTATE` (identical to `CYCLE_STRING`; it shifts letters, not a grid) and `INDEX_INTO_WORD`
(identical to `INDEX_INTO_SENTENCE`; it picks a word), and repoint their examples. Tell the team first.

## Full merge (to do before MIT): 112 -> 95
The edit copy is already at 110: `ROTATE` and `INDEX_INTO_WORD` are gone. Counts exclude new formulas.
**Identical pairs, keep the first:** `PERIODIC`/`ATOMIC`, `INDEX_INTO_SENTENCE`/`INDEX_INTO_WORD`,
`CYCLE_STRING`/`ROTATE`, `CYCLIC_ORDER`/`CYCLE_EXTRACT`, `ALPHABET`/`BFG_ALPHABET`,
`COMMON_LETTERS` (from `BFG_COMMON_LETTERS`)/`BFG_LETTER_AND`.

**BFG formula takes the plain name:** `SCRABBLE`, `MAKE_CROSSWORD` (drops digits from answers),
`CROSSWORD_LETTER`, `BRACKET_SPLIT`, `MISSING_LETTERS` (from `BFG_LETTER_NOT`),
`MORSE` (replaces `MORSE_TO`, `MORSE_FROM`).

**Plain one stays:** `ENUMERATE` (the BFG one ignores digits), `SORT_BY_LENGTH` (`SORT_BY_LENGTHS` also
strips and capitalises). `BFG_FACTORIAL` goes: Google has `FACT`.

**New names, to avoid a clash or make a pair:** `BFG_FREQUENCY` -> `LETTER_COUNTS`, `BFG_PERIODIC` -> `ELEMENT_SPLITS`, `BFG_ROTATE` -> `ROTATE_RIGHT`, `BFG_XOR` -> `XOR_DIGITS`, `BFG_XOR_ITER` -> `XOR_DIGITS_ITER`, `TURN` -> `ROTATE_LEFT`.

**Only lose the prefix** (includes the ones named above): `ACROSTIC_NUMBER`, `ALPHABET`, `AS_ELEMENTS`, `ATBASH`, `BASE_10`, `BASE_ALPHA_FROM`, `BASE_ALPHA_TO`, `BASE_N`, `BASE_SYMBOLS`, `BINARY`, `BRACKET_SPLIT`, `BRAILLE`, `BRAILLE_OPTIONS`, `CHESS`, `CIPHER_DECRYPT`, `CIPHER_KEY`, `COMMON_LETTERS`, `CONSTRUCT`, `CROSSWORD_ANSWERIZE`, `CROSSWORD_LETTER`, `CROSSWORD_NUMBER`, `DIGITAL_ROOT`, `DOUBLE_ACROSTIC`, `FLIP_H`, `FLIP_V`, `GROUPS`, `IS_PERIODIC`, `ITERATE`, `LEGO_SET`, `LETTER_BANK`, `LETTER_SUBTRACT`, `LETTER_XOR`, `LIFE`, `LOOP_INDEX`, `MAKE_CROSSWORD`, `MORSE`, `PERMUTE`, `PROGRESS`, `REPUNCT`, `RESPACE`, `SCRABBLE`, `SCRABBLE_ITER`, `SCRABBLE_TILE`, `SELF_PAD`, `SEMAPHORE`, `SPIRAL`, `STATES`, `TERNARY`, `VIGENERE_DECRYPT`, `VIGENERE_ENCRYPT`, `WORD_VALUE`.

**Left alone on purpose:** `NGRAMS`/`GROUPS` (only NGRAMS cleans the text), `SUBTRACT`/`LETTER_SUBTRACT`
(order kept / sorted), `CONTAINS_LETTERS` and `ALPHABETIZE` (`LETTER_BANK` could replace both if it
ignored case, spaces and punctuation), `BASE_10` (allows negative bases; Google's `DECIMAL` does not).

## Rejected
- Renaming the BFG functions one by one while keeping them as a separate set.
- `BRAILLE_TO`/`BRAILLE_FROM`: the two do not even read the same kind of braille.
- `RESHAPE` for `SHARPEN`, `MATCHING_LETTERS` for `EIGENLETTER`.

## Plan from here
1. New formulas into the edit copy (suggested cut-off 5 January; later ones wait until after MIT).
2. Reconciliation pass (below), then one final name list agreed with the BFG author and the team. The
   test copy's "Proposed changes" tab is the list to send round; whether it has been sent is not known.
3. The edits by hand, from a checklist page like the small-fixes one: deletes first, then renames (below).
4. Update REFERENCE (examples, the author credit), then check: diff the export, run every example.
5. The user makes a restricted copy, shares it with the bot as editor, and sets `master_spreadsheet` on
   test, then live (suggested by 10 January). Re-export into `ops/sheet-template/` and commit.

**Renaming is safe (tested 2027-01-01).** Renaming a named function in Sheets updates every function that
calls it and every cell formula. It does not update names typed as text (REFERENCE column F). Checked with
`BFG_ALPHABET` and its five callers; not checked for a function that calls itself (`BFG_FACTORIAL`-style), so look
at one of those in the first export.

So the merge needs no pasting: 15 deletes, then 57 renames (before any new formulas). Delete first, because a
rename needs its name free: `ATOMIC`, `CYCLE_EXTRACT`, `SORT_BY_LENGTHS`, `BFG_LETTER_AND`, `BFG_ENUMERATE`, `BFG_FACTORIAL`, `SCRABBLE`, `ALPHABET`, `MAKE_CROSSWORD`, `CROSSWORD_LETTER`, `BRACKET_SPLIT`, `MISSING_LETTERS`, `MORSE_TO`, `MORSE_FROM`, `BFG_BRAILLE`. Then rename as listed below. `BRAILLE` already
has the joined formula, and the renames carry the small fixes along. Repoint the REFERENCE examples of the
deleted functions before deleting them.

## Next reconciliation pass
1. New formulas go in the shared edit copy, each with a description, argument help and a REFERENCE example.
2. Export it (`../export_master.py --id <id> --out <dir>`) and diff against `../named-functions.txt`.
3. For each new function: is the formula the same as an existing one? Does it do the same job? Is the
   name free, here (including the proposed names) and among Google's own functions? Does it use VLOOKUP
   on single characters (`?`, `*` and `~` need escaping)? Does it cope with an empty cell?
4. Agree names with everyone once, then make all the edits by hand in one go, and swap the master.

## Files
`proposed-functions.txt` is the full proposed set; `small-fixes.txt` is already in the edit copy. The scripts built and checked the test copy; they are
one-offs tied to the 2026-12-31 export (row numbers are hard-coded), so adapt them, do not just re-run.
WORK is a folder holding `master/` (an export) and `new/`; `id` in it holds the test copy's id.
`build.py WORK` writes `new/`; `../restore_master.py --from WORK/new` makes the sheet; `post.py WORK` fixes
REFERENCE and shares it view-only by link; `compare.py WORK <master id>` and `edge.py WORK` check it;
`list_tab.py WORK` adds the change list. `small_fixes.py WORK` writes and tests the small fixes as
`WORK/small.json`; `checklist_page.py WORK` turns that into the page (into `WORK/page/`; put the sheet's link in
place of EDIT_COPY_URL); `check_edit_copy.py <id>` runs the edge cases in a throwaway Drive copy. All but `build.py` and `checklist_page.py` run from the main checkout with pipenv.

Checked 2026-12-31: all 95 resolve, and the kept examples match the master apart from intended changes.
Pictures (maps, flags) were not checked by eye.
