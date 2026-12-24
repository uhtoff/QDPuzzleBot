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
