# Hand-test: jigsaw boards

**Status: checks 1 to 15 run on test on 2026-12-22, all passed** (check 5's reload a day
later was not reported either way). The checks added after that (15 onwards) were run by
the user before 2026-12-26 and passed (reported that day, with
`2026-12-25-combined-run.md`, Part J).

Spec: `docs/superpowers/specs/2026-12-20-jigsaw-boards-design.md`.

## Where

On **test** (puzzbot.com, deployed from `staging`), never live. Migration 085 must have
been applied there. Two people (or two browsers/profiles, A and B) on the same hunt team,
both able to edit puzzles. Windows machine (stetson) for checks 8 and 9.

## Setup

1. In a test hunt make a puzzle "Plum Meta" and add four pictures: Screenshot 1 to
   Screenshot 4 (caption each). Any four different images will do.
2. A is signed in on one browser, B on another (not two tabs of one browser).
3. A clicks **New jigsaw** beside Plum Meta's pictures, picks **Dark grey**, **Select all**,
   **Create**. A "Jigsaw" picture appears and opens in mark-up with four pieces in a grid.
   Close it. B opens the same "Jigsaw" picture in mark-up (Move tool, key 7).

## Checks, in order

Do 1 to 5 first: they rest on live sync, locks and the media sweep, which the suite only
fakes.

1. A drags Screenshot 1 to a new spot. B sees it move without reloading.
2. A selects Screenshot 1, clicks **Lock**. B sees the lock badge appear live.
3. B tries to drag, resize, rotate Screenshot 1 and to Remove it. Nothing changes, for A
   or B.
4. B selects Screenshot 1 and clicks **Unlock**. A sees the badge go. B can now move it.
5. Remove Screenshot 3 from Plum Meta's pictures (A). The piece still shows on the board.
   **Come back a day later** (after the clean-up has run) and reload: it still shows.
6. A clicks **Post to Discord** on the board. It lands in Plum Meta's own Discord channel
   (the puzzle's channel). The posted picture shows the board with all pieces, in
   position, under any ink.
7. Draw a line over a piece and use the **Erase** tool across a piece: the line goes, the
   piece stays. **Undo** after **Add pieces** (Screenshot 2 again) removes only the newly
   added piece, not a move you made.
8. On stetson, in mark-up: trackpad pinch zooms about the pointer; **Space**+drag pans;
   plain wheel pans; **Shift+wheel** pans sideways; **Fit** and **F** return to the whole
   board; zoom stops at about half of Fit and 8x.
9. Same on stetson in the **Overlay** (Overlay button, two pictures): pinch, Space+drag,
   middle-button drag, wheel pan. With a layer selected, the **+** key resizes the layer
   and the **+** button zooms the view.
10. In the overlay picker, **Select all** ticks every picture except the one chosen as
    background.
11. Open an evidence image's mark-up from the Evidence view (not from the puzzle's
    pictures): there is no **Add pieces** button. Evidence opened from the puzzle's own
    picture strip does offer **Add pieces**.
12. Use the "Jigsaw" picture as an overlay layer (Overlay button, with another picture as
    background): it shows with its pieces, in position.
13. Pieces from a real computer (not run yet; the e2e suite cannot read a folder's bytes):
    on a folder of about 10 piece pictures (a few PNGs with transparent corners, names like
    `piece1.png` ... `piece10.png`, plus a `notes.txt`), and the same folder as a zip made on
    your own machine (Windows Explorer's "Send to > Compressed folder" or macOS Compress, which
    adds `__MACOSX`): **New jigsaw > Choose a folder…**, then again with **Choose a zip…**. Each
    lists the pictures only, in order `piece1`, `piece2` ... `piece10`, all ticked; **Create**
    shows "Uploading n of N…", the dialog will not close meanwhile, the board opens with the
    pieces in that order at their relative sizes, and none appears in the puzzle's picture strip.
    Repeat with **Add pieces** on an existing board, and drag the folder onto the box instead.
14. See-through click (not yet run, on the real server): on a board with two pieces that
    have transparent corners, overlap them so one piece's transparent corner covers part of
    the other. With **Move**, press and drag on that covered part: the piece beneath is
    selected and moves, not the one on top. Press on a solid part of the top piece: the top
    piece moves.
15. Add pieces at a zoomed-in view (not yet run, on the real server): zoom the board in to a
    small area, **Add pieces** with two pictures of clearly different sizes (say 400 and 800
    px wide). Both land inside what is on screen, none overlapping, and the larger is twice
    the width of the smaller. Fit to the whole board to confirm the ratio.
16. Add images in the overlay (added 2026-12-22, not yet run on the real server; the e2e suite
    covers files and a zip, not a folder or a drop). Open the **Overlay** on Plum Meta, choose
    Screenshot 1 as the background, **Start**, then **Add images**:
    - the dialog lists all four screenshots with a **Layer** tick and no **Background** choice;
    - **Choose a folder…** with the folder from check 13 lists `piece1` ... `piece10` only, all
      ticked; untick two; tick Screenshot 2; the button reads **Add 9 images**; click it;
    - the layer list gains Screenshot 2 and the eight pieces, and Plum Meta's picture strip is
      unchanged;
    - **Add images** again starts with nothing ticked; drop the zip from check 13 onto the box
      and the same ten are listed; **Cancel** adds nothing.
17. Picking up a mostly see-through piece (rule changed 2026-12-22, not yet run on the real
    server): on a board with a piece that is thin lines or small letters on a transparent
    background, sitting alone, press **Move** and drag from a gap between the lines: the piece
    moves. Then lay it over a solid piece and press on a gap: the solid piece beneath moves,
    as in check 14.
18. Stacking pieces (added 2026-12-22, not yet run on the real server): on a board put two
    pieces so they overlap, with a third far away from both. Select the lower one with **Move**:
    **Backward** is greyed, **Forward** is lit. Click **Forward**: it now covers the other, and
    a click in the overlap selects it. Click **To back**: it goes under both. **Lock** it: all
    four buttons grey out ("Unlock to move it" on hover). With a second window open on the same
    board, each change shows there without a reload, and reloading keeps the order. In **Post to
    Discord** the picture shows the same order.
19. Same width for all (added 2026-12-22, not yet run on the real server): save six flag PNGs
    of clearly different sizes (say from 120 to 1200 px wide). **New jigsaw**, **Choose
    files…** with all six, choose **Same width for all**, **Create with 6 pieces**: the six
    pieces are laid out in a grid and are all the same width on the board. Open **Add pieces** on
    the board and add the same six again with the default **Keep their sizes**: they land at the
    board's existing scale (about the size of the first six), larger flags clearly bigger
    than smaller ones, running past the screen if need be.
18. Several pieces at once (added 2026-12-23, not yet run on the real server; the e2e suite
    covers one browser, so the teammate's view is what to look at here). On a board with at
    least five pieces, A and B both in mark-up with **Move**:
    - A clicks one piece, then **Shift+clicks** two more: all three are outlined, the handles go,
      and a bar under them reads "3 pieces" with **Lock all** and **Remove**;
    - A drags one of the three: all three move together, keeping their layout, and B sees all
      three land in their new places without reloading;
    - A drags a box on empty board round two other pieces: those two are selected instead;
      with **Shift** held, a second box adds to the selection;
    - B locks one of A's selected pieces; A drags the group: the locked piece stays, the rest
      move, and there is no error message;
    - A clicks **Lock all**: B sees every badge appear; **Unlock all** clears them;
    - A selects about 20 pieces with a box and drags them: they all move, and B's view catches
      up within a second or two with no pieces left behind;
    - A clicks **Remove** on a group with one locked piece in it: the others go and the locked
      one stays, for A and B.
19. The board grows (added 2026-12-23, not yet run on the real server). On a **New jigsaw**
    board (light grey) with a few wide, short pieces, A and B both in mark-up with **Move**:
    - A drags a piece below the bottom edge and lets go: the grey board extends down under it
      with spare room, the same colour with no line where the old edge was, and nothing A is
      looking at moves; B sees the board grow without reloading;
    - A drags another piece further down than the first could go, three or four times, building
      a vertical stack; **Fit** shows the whole stack each time;
    - A picks up a piece near the bottom of the stack (well below the original board) and
      moves it: it moves (this failed in development until fixed);
    - A closes and reopens the board: it opens showing the whole grown board;
    - the puzzle's thumbnail shows the tall board with the stack on it;
    - **Post to Discord**: the posted picture is the whole grown board, grey all the way
      down, pieces in place (the export's colour fill is unit-tested only);
    - A moves every piece back onto the original board: it shrinks back to its first size;
    - on an ordinary screenshot with one piece dragged off its edge, the extra room is grey,
      not white.
20. Marks with pieces (added 2026-12-23, not yet run on the real server). On a jigsaw board
    with a few pieces, A and B both in mark-up:
    - A draws a line and types a text on one piece, then with **Move** drags a box round the
      piece: the piece, the line and the text are all outlined and the bar reads
      "1 piece, 2 marks";
    - A drags the piece: line and text go with it, exactly in place on the piece, and B sees
      all three land without reloading;
    - A drags the group down past the board's edge, twice: the board grows and the marks stay
      on the piece;
    - on the grown part, A draws a line, types a text, places a stamp and erases the line: all
      work as they do on the original board, and B sees each;
    - A **Shift+clicks** two lines: the bar reads "2 marks" with **Remove** and no lock button;
      **Remove** deletes both for A and B;
    - A moves every piece back onto the original board, leaving a text on the grown part: the
      board stays grown just far enough to keep that text; erase the text and it shrinks back;
    - an older picture with notes in its margin (made before this change) looks as it did:
      same line breaks, same margin.
