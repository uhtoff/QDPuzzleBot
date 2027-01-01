# Hand test: a group's page, without the extension

**Status: DONE. GA1 to GC4 all passed on test 2027-01-01 (user). GD1, deleting the hunt, was not ticked.** Commit
86fb1844, on **test** (puzzbot.com) only. Tick-list page: <https://claude.ai/artifact/HWeG1z2XEGcifSWdmexB5Z>, run
`2027-01-01-group-links-everywhere`.

One note, on GB2: "Empty group doesn't show up". That was this script's fault. **By group** leaves out a group with no
puzzles, as the user guide says, and the setup as run left Olive empty. The user added a puzzle by hand and carried on;
GA2 below now does the same.

You need: to be an organiser on a test server. Wikipedia stands in for the hunt site.

## GA: setup

- [ ] **GA1** {do} Make the hunt.
  ```discord In your test server's bot channel
  !hunt HT Links:https://en.wikipedia.org
  ```
- [ ] **GA2** {do} Make a round with a meta and a plain group, one command at a time.
  ```discord In HT Links's main channel
  !mp Plum
  !new_group Olive
  ```
  ```discord In #olive-general, and confirm if it asks
  !p Fig
  ```
- [ ] **GA3** {do} Open **HT Links**'s board on the dashboard, on **By group**. Keep it open throughout.

## GB: from Discord

- [ ] **GB1** Set Olive's page. The bot answers "Olive's page is now" and the address. The pinned message in
  `#olive-general` now has a **Group page** link under **Links**, and it opens the Wikipedia page.
  ```discord In #olive-general
  !link https://en.wikipedia.org/wiki/Olive
  ```
- [ ] **GB2** On the board, without reloading, Olive's heading has a **globe** that opens the same page, and a pencil.
  Plum's has only a globe with a plus.
- [ ] **GB3** Ask for the same page for Plum, and press **Cancel**. The bot names Olive and asks whether to move the page
  to Plum. After Cancel it says no link was changed, and Olive still has its globe.
  ```discord In #plum-general
  !link https://en.wikipedia.org/wiki/Olive
  ```
- [ ] **GB4** The same again, but press **Move it here**. Plum's pinned message gains the **Group page** link, and
  Olive's loses it. On the board the globe has moved from Olive to Plum.
  ```discord In #plum-general
  !link https://en.wikipedia.org/wiki/Olive
  ```
- [ ] **GB5** Something that is not an address. The bot says it isn't a web address it can use, and Plum's page is as it
  was.
  ```discord In #plum-general
  !link plum
  ```
- [ ] **GB6** In the meta's own channel, `!link` still sets the **puzzle's** link. On the board the puzzle icon on the
  Plum **meta's row** opens the Plum page, and the globe in Plum's **heading** still opens the Olive one.
  ```discord In the Plum meta's channel (not #plum-general)
  !link https://en.wikipedia.org/wiki/Plum
  ```

## GC: from the board

- [ ] **GC1** Press the globe with a plus in Olive's heading, paste the address and press **Save**. The globe appears,
  and the pinned message in `#olive-general` has the link.
  ```text Into the box
  https://en.wikipedia.org/wiki/Fig
  ```
- [ ] **GC2** Press Plum's pencil, put the same address in and press **Save**. The box says the page is already linked to
  Olive. Press **Move it here**. Plum has it, Olive does not, and both pinned messages agree.
  ```text Into the box
  https://en.wikipedia.org/wiki/Fig
  ```
- [ ] **GC3** Press Plum's pencil, then **Remove link**. The globe goes, and so does the link in Plum's pinned message.
- [ ] **GC4** The icons make sense without being told: the globe opens the page, the pencil changes it, and the globe
  with a plus sets one. Say so in the note if any does not.

## GD: clearing up

- [ ] **GD1** {do} Delete the hunt, and confirm.
  ```discord In HT Links's main channel
  !delete_hunt
  ```
