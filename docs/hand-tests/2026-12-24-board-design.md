# Hand-test: the board's design pass

**Status: not run. The setup itself has not been run either**, so if a step misbehaves,
suspect the script before the code.

A design pass over the hunt board, in steps. This file gains a section as each step lands.
The automated tests cover the layout and the buttons against a fake server
(`frontend/e2e/board-header.e2e.ts`); what is left here needs a real browser on the real site.

## Where

On **test** (puzzbot.com, deployed from `staging`), never live. One person is enough, plus a
phone for the last check.

## Setup

1. Open any hunt on the test dashboard that has a website, a shared username and password,
   and an end time in the future. Set them under **Manage → Hunt details** if it has none.
2. Make sure the hunt has at least one working sheet: **Hunt working sheets → Add**.

## Step 1: the compact header

Do check 1 first: copying uses the browser's clipboard, which the automated tests cannot
reach.

1. Click the copy button beside the username, then paste somewhere. The username is pasted,
   and the button shows a tick for a moment. Do the same for the password: the password is
   pasted although it is still shown as dots.
2. Click the eye. The password is shown. Click it again: dots.
3. Hover the clock ("Ends …"). The tip gives the start and the end in full, in your own
   time zone.
4. Leave the page open for two minutes. The "(in …)" part has counted down without a reload.
5. Click **Hunt working sheets**. The list opens under the button with the Add box. Add a
   sheet: it appears in the list and the count on the button goes up by one. Press Escape:
   the list closes.
6. Pick a Status filter and a Sort. **Reset filters**, the direction button and **Reset
   sort** appear; each reset removes its own button again.
7. Narrow the window to about half the screen. The hunt info and the filters wrap onto more
   lines; nothing is cut off and the page does not scroll sideways.
8. On a phone, open the same hunt. The hunt info wraps onto a few lines, the copy buttons
   work, and **Hunt working sheets** opens within the screen's width.

## Step 2: quieter rows

Use a hunt with at least one solved puzzle, one Stuck or In Progress, one Unstarted, and one
puzzle with a note and a second sheet (so both count chips show).

9. On **By group**, the row icons are grey; the play button (**Work on this puzzle**, shown
   when Puzzle Chat is installed) is the only one in blue.
10. Point at **Mark solved**: it turns green. Point at **Mark unsolved** on a solved row,
    and at a group's bin: each turns red. Tab to them with the keyboard: the same colours
    show with the focus ring.
11. A solved row has no green background. Its name is grey and its answer is bold.
12. Status reads "In Progress", "Needs Extraction", "Stuck", "Solved" in pills, and
    "Unstarted" as plain grey text. Click "Unstarted": the status menu still opens.
13. On **All puzzles**, "Medium" priority is plain grey text and still opens its menu;
    High and Low keep their dots.
14. Switch the browser or system to dark. The count chips on the sheet and notes icons are
    readable, and so are the grey icons.
15. On a phone, every row button is visible without pointing at anything.

## Step 3: the theme

Use the same hunt, with someone sitting in a puzzle's voice channel for check 17.

16. Text is in the new face (a slashed zero in "10/21" is the quick tell) and answers are in
    its mono. Reload with the network tab open: the font files come from the dashboard's own
    address, none from another host.
17. Unsolved rows are light blue. The row with someone in voice is a stronger, more violet
    blue and is easy to pick out among them. Solved rows have no background.
18. Point at an unsolved row: it still highlights.
19. On **Arrange**, unsolved cards are light blue and solved cards are plain with a grey name
    and a bold answer.
20. Links are underlined and not blue. **New puzzle**, **Add**, and the drawer's **Work on
    this puzzle** are blue; **New hunt** on the hunt list is dark grey.
21. Open a picture in the mark-up tool, add a text mark, and export it. The text in the
    export matches what was on screen, in the new face. Open a picture that already had text
    marks: they are where they were.
22. Switch to dark and repeat 17 and 20.

## Step 4: the board on a phone

On a real phone (the automated tests use a desktop browser at phone width, with no touch).

23. The hunt's name is followed by one row of links ending in **Login**, then **Hunt working
    sheets**, then the "Ends …" line with "n/m solved" at its end. There is no green bar and
    no voice badge beside the name.
24. Tap **Login**: the username and password open under it. Tap each copy button and paste
    somewhere: the right text is pasted. Tap outside: it closes.
25. Beside the view picker, tap **New**: Puzzle and Group are offered. Tap Puzzle: the New
    puzzle window opens. Sign in as someone who cannot make groups: they see a plain **New
    puzzle** button instead.
26. Tap **Filter and sort**: Status, Priority, Type, Hide solved and Sort open, two pickers to
    a line. Set a status and a sort: the button reads "Filter and sort (2)". Tap it again:
    they fold away and the count stays.
27. Turn the phone sideways. Nothing is cut off and the page does not scroll sideways.

## The hunt list's cards

On the test dashboard's front page, with at least one running hunt that has an end time
and some solved puzzles, and one old hunt.

28. A running hunt's card shows "n/m solved" with a green bar, and the same numbers as the
    top of its own board. Solve a puzzle on the board in another tab: the card's count goes
    up without a reload.
29. The card's line about when matches the board's ("Ends …" and the time left). A running
    hunt with no end time has no such line.
30. The server's name is the heading above the cards and is not on them. A hunt with a team
    name shows it under the hunt's name.
31. Running hunts are light blue. Open **Old hunts**: those cards are plain with a grey
    name, show their final count and the month the hunt was held, and have no bar and no
    "Archived" label.
