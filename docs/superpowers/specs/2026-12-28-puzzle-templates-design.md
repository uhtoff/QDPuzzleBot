# Adding a puzzle template to a puzzle: design

2026-12-28. Asked for by the user. Decided with the user: the bot copies from a workbook the user
owns, and templates must be self-contained. **Not built.** It goes to the templates' author for
comment first. It is a new feature, so it falls under the freeze before MIT 2027; when to build it
is the user's decision.

## How this works in real life

- A teammate has made spreadsheet templates for recurring puzzle types (crosswords, acrostics,
  marching bands). A solver who recognises the type wants that layout beside the puzzle's own tab.
- The author keeps improving the templates in workbooks of their own, sometimes mid-edit.
- Hunts already running hold spreadsheets made long before any given template.
- A wrong pick costs one unwanted tab, which an organiser can remove.

## What it does

- Dashboard: the drawer's Sheets section gains a template list beside today's Add.
- Discord: `!add_template acrostic` in a puzzle's channel; with no name, or one that fits none or
  several, it offers the templates as buttons, as `!register_sheet` does.
- The new tab is "Acrostic (Puzzle Name)", placed after the puzzle's own tab and announced in its channel.
  Anyone can add one, as with `!add_sheet`; a solved puzzle refuses, as it does there.

## Rules

1. **The template workbook** is the user's reviewed copy, named by a new `config.json` key
   (`template_spreadsheet`). The bot only needs to read it. Unset: no list, and the command says so.
2. **Visible tabs are the list**, in tab order, by tab name; hidden tabs (examples, notes) are not
   offered. No table in the database and no migration.
3. **A template uses no custom named functions.** `copyTo` turns their names into `#REF!`, even when
   the destination defines the same function.
4. **The bot never writes cells in the tab.** It is recorded as an `additional_sheets` row with
   `solver_tab = 1` and a stored tab title that differs from its name, exactly like a registered tab, so the
   existing code renames, moves and greens it, and deleting the puzzle leaves the tab.
5. Changes reach the workbook only after a check: copy every visible tab to a blank throwaway
   spreadsheet, and report any `#REF!`, `#NAME?` or changed value. Include a filled-in tab, because
   an empty Dropquote copies "clean" and fails on its first use.

## Where it goes

- `PuzzlesGsheet.copy_tab` already does the copy, naming, placement and clean-up on failure.
- One service method beside `PuzzleService.add_sheet`, called by both edges under the puzzle's lock.
- Web: a route listing the templates, and a template choice on `POST /puzzles/<id>/sheets`. The list is cached briefly.
- Also `docs/commands.md`, the user guide, and before/after pictures of the drawer before committing.

Left to the builder: cache length, the exact control in the drawer, route names.
Not included: templates for hunt working sheets, choosing one when a puzzle is created, uploading templates.

## What was tested (2026-12-28, throwaway spreadsheets, since deleted)

- Unchanged after copying: Split Ends, Acrostic, Wordle, Word Bank, Hex Grid, Marching Band 7, 9,
  11, 13 and 15. About a second each; Hex Grid 2.4 to 3.5 s.
- Broken by rule 3: Basic Crossword, 1-2-3 Crossword, Dropquote, Rows Garden.
- Rows Garden rewritten (below): same grid as the original in five cases, same highlighted answers,
  and the grid formula survives a copy to a blank spreadsheet. Tested on the example tab, not the blank one.
- One edit, median of five, through the API: 1.83 s original, 1.02 s new grid, 0.50 s with the
  new highlighting too; about 0.47 s of that is the round trip. Browser lag was not measured.
- Known difference: a multi-letter square such as `[SE]` stays "SE" in a reversed bloom (was "ES").

First release: the ten that work plus Rows Garden. The other three follow as they are rewritten.

## Approaches

1. **Self-contained formulas (chosen).** Work in every spreadsheet, old or new. Three templates still need rewriting.
2. Add the functions to the master and re-enter each formula after the copy. Proven for Basic
   Crossword, but it fails in every spreadsheet made before the master changed.
3. Read the author's workbook directly. No review step, so an edit or a sharing change could break a
   hunt. The user chose a copy they own.

## Rows Garden formulas

Grid, in `C4`:

```
=LET(answers,AA4:AA,labels,Z4:Z,dim,COLUMNS(C4:W15),n,ROWS(C4:W15),clean,LAMBDA(s,REGEXREPLACE(REGEXREPLACE(UPPER(s),"[^A-Z\[\]\{\}?]+",""),"\{[^}]*\}","")),cells,LAMBDA(t,ARRAYFORMULA(REGEXREPLACE(SPLIT(REGEXREPLACE(t,"(\[[^\]]*\]|.)","$1|"),"|"),"[\[\]?]",""))),slots,ARRAYFORMULA(IF(MOD(SEQUENCE(1,dim,0),6)<3,1,MOD(SEQUENCE(1,dim,0),3)+2+3*INT(SEQUENCE(1,dim,0)/6))),line,LAMBDA(r,LET(edge,OR(r=1,r=n),w,IF(edge,(dim-3)/2,dim),j,"~"&TEXTJOIN("~",FALSE,IFERROR(FILTER(answers,labels=CHAR(64+r)),""))&"~",lc,ARRAY_CONSTRAIN(cells(clean(REGEXREPLACE(j,"~~.*$",""))&REPT("?",w)),1,w),ra,cells(REPT("?",w)&clean(REGEXREPLACE(j,"^.*~~",""))),rc,CHOOSECOLS(ra,SEQUENCE(1,w,COLUMNS(ra)-w+1)),m,ARRAYFORMULA(IF(lc=rc,lc,IF(lc="",rc,IF(rc="",lc,lc&"/"&rc)))),IF(edge,CHOOSECOLS({"",m},slots),m))),REDUCE(line(1),SEQUENCE(n-1,1,2),LAMBDA(acc,r,VSTACK(acc,line(r)))))
```

Bloom list, in a helper column at `AG4` (add the column; it can be hidden):

```
=LET(g,C4:W15,TOCOL(MAKEARRAY(INT(ROWS(g)/2),INT(COLUMNS(g)/3),LAMBDA(r,c,LET(t,2*r-IF(ISEVEN(c),1,0),k,3*(c-1),IFERROR(LET(a,INDEX(g,t,k+1),b,INDEX(g,t,k+2),d,INDEX(g,t,k+3),e,INDEX(g,t+1,k+3),f,INDEX(g,t+1,k+2),h,INDEX(g,t+1,k+1),s,a&b&d&e&f&h,z,h&f&e&d&b&a,s&s&"|"&z&z),""))))))
```

Conditional formatting on `AD4:AD`:

```
=AND(LEN(AD4)=6,COUNTIF($AG$4:$AG,"*"&AD4&"*")>0)
```
