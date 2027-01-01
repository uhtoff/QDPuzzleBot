# Puzzle Chat 1.9: linking pages, group pages and the Reference icon

Status: approved by the user 2026-12-31. Wanted live before MIT 2027 (user, 2026-12-31),
so it is an agreed exception to the feature freeze. Everything is built and tested together on the
test site before anything goes to the stores (user, 2026-12-31); review has never taken over 3 days.

## How this works in real life

- A round opens as a page on the hunt site. That page belongs to the round (our group), not to a
  puzzle, though some hunts put the metapuzzle on it as well.
- Solvers link pages by hand while reading them. They expect the panel to change at once.
- One tab often moves through several pages: a round page, a puzzle, another puzzle.
- Every group with its own Discord category has a general chat (user, 2026-12-31; built separately,
  see "Depends on"). A meta made in place inside another round's category has none.
- A wrong link costs a chat shown on the wrong page, for everyone, until someone corrects it.
- Solvers update the extension at different times, so 1.8.0 and 1.9 are both in use at once.

## Goals

1. Linking a page is worded clearly, and the result shows at once.
2. A page can be linked to a group, and then shows that group's general chat.
3. The hunt's Reference sheet is one click away from any puzzle.

**Not goals:** arranging groups by hand (after MIT); changing how pages are matched by words or ids.
**Must not happen:** a post going to a different chat from the one on screen; 1.8.0 breaking.

## What is wrong today

Found by reading the code on 2026-12-31. Reproduce each in a failing test before fixing it.

- **Wrong button.** `classifyPress` (`extension/src/lib/linkRequest.js`) answers "relink" whenever
  the tab is remembered (`pageTabs.get(tab.id)`), without checking that the tab is still on the page
  it was remembered for. After moving to another page, an unlinked page is offered "Link this page to
  a different puzzle".
- **Heading.** `renderPuzzleList` (`extension/src/panel.js`) runs "This is the page for…" straight
  into the hunt's name. `huntLabel` can also repeat the hunt's name inside the team's.
- **Not sticking.** `linkedPage` (`extension/src/background.js`) redraws the panel from the key
  table it already holds. `unlinkedPage` reloads that table first; `linkedPage` does not. Until a
  board update and the 5-second debounce, an old match to another puzzle beats the new link, and a
  puzzle with no sheet shows nothing.

## Behaviour

### Linking

- Pressing the toolbar button on a page with no link opens the list directly.
- On a linked page the panel shows "Linked to **Bad Leads**" with **Change**, which opens the list.
  "Linked" means this page is a puzzle's or group's stored link, or the tab is remembered for this
  same page. A match by words or id is not a link, so that page opens the list.
- The right-click item reads "Link this page to…".

```
Link this page to…                          ×
Puzzle Boat 13 - Queen's Dreadnoughts · Change hunt
[ Filter puzzles and groups               ]

  Bad Leads           [Show its chat here] [Make this its page]
  Plum        group   [Show its chat here] [Make this its page]
  Cherchez      set   [Show its chat here] [Make this its page]
  Olive   group set   [Show its chat here] [Make this its page]
```

- **Order (user, 2026-12-31):** everything not yet set comes first, then everything set by hand.
  Puzzles and groups are mixed. Within each half, today's order: title match, unsolved, name.
- The existing rows for General (hunt chat) and "This isn't X's page" stay at the top.
- **Hunt line:** hunt and team, but the team alone when it already starts with the hunt's name.
- After saving, the panel shows the chosen chat at once and reloads the key table. The choice holds
  until a table loaded after the save arrives. If that load fails, it holds until the next one.

### Group pages

- A page that is exactly a group's link shows the group's general chat, **even when it is also a
  puzzle's link** (user, 2026-12-31).
- On such a shared page (user, 2026-12-31): "Show its chat here" on a puzzle switches that page to the
  puzzle's chat, for that solver only, so it is offered there and beats the group's link. "Make this
  its page" on a puzzle saves the link, but the page keeps showing the group's chat, and the panel
  says so.
- If the group has no general chat, its page shows its target's chat.
- With no group link, everything matches as it does today, including a group's words leading to its
  target puzzle.
- A group and a puzzle may share an address, so linking one never offers to clear the other. Two
  groups in one hunt may not: that is a move, confirmed as for puzzles.
- Any member of the hunt can set a group's link, as for a puzzle's.
- A group's page names no puzzle, so Close solved never closes it.
- In a hunt several teams share, a group's link is copied to the other teams' group of the same name
  when theirs has none (user, 2026-12-31). It never replaces one, and clearing a link is not shared.

### Reference icon

- A fourth icon in the panel header, after Puzzle page, labelled "Reference sheet". It opens the
  hunt's own spreadsheet, reusing a tab already showing it, as existing links to it do.
- It shows on every chat in a hunt that has such a spreadsheet, the hunt's and groups' included.

## What the extension asks the server for

| Request | Change |
|---|---|
| `GET /api/page-keys` | `groups` gains plain groups, and each group gains `url`. 1.8.0 skips a group whose target it cannot find, so this is safe for it. |
| `POST /api/page-match` | A new `groups` list beside `puzzles`: `id, name, url, solved, score`. `puzzles` rows gain `score`, so the two can be merged. |
| `GET /api/groups/<id>/chat` | New. The puzzle-chat shape with `id: null`, `group_id` and `group_chat: true`. Falls back to the target's chat. |
| `POST /api/groups/<id>/link` | New. Same body and refusals as the puzzle link route, with `clear_group_ids` for a move. One more refusal: 409 `page_taken` with `group_ids`, when other groups of the hunt have the page and the move did not name them. |
| Puzzle, hunt and group chat replies, and `POST /api/hunts/<uid>/unread` | Gain `hunt_sheet_url`. Unread rows for group chats have `kind: "group"`. |

With an older server, a missing `groups` list means no group rows, and a missing `hunt_sheet_url`
means no icon. Nothing else changes.

## Depends on

The server part needs these from the "general chat for every group" work:

- **A stored chat channel per group.** Today it is found by name (`category_layout.group_chat_channel`).
- **Group chats mirrored by the bot.** `bot/cogs/bridge.py` mirrors puzzle and hunt channels only, and
  `data.get_hunt_by_channel_id` authorises only those. Without both, the panel can neither show a
  group chat nor post to it. Messages sent before mirroring starts will not be in the panel.
- **Group chats in the unread list**, named after the group.

The group's link is a new column on `tag_group`; migration 096 (`docs/superpowers/plans/2027-01-01-group-links.md`).

## Approaches

- **Chosen: fix the picker and add groups to it.** One list and one way to link anything.
- **Set group links only on the dashboard.** Less extension work, but it means leaving the page you
  are on and copying its address, which is what linking from the page was built to avoid.
- **Ship the fixes now and group pages in a later version.** Safer for each release, but it needs two
  store reviews before MIT.

## Testing

- Unit tests for each of the three faults, failing first.
- Matching: a group's link against the same puzzle link, a group with no chat, and 1.8.0's
  `matchPage` given the new `groups` rows.
- The panel in a real browser: link, see the chat change, move to another page in the same tab.
- By hand on the test site: a real round page in Chrome and in Firefox.

## Order of work

1. General chats, with the stored channel and mirroring.
2. The group link column and the server routes above.
3. Extension 1.9 against the real routes.
4. All of it tested together on the test site, in Chrome and Firefox.
5. Store submission, about a week before MIT.

## Calls made here, for the user to check

- "Linked to X" with **Change** appears on a button press, as the relink button does today. "Not this
  puzzle?" stays as it is.
- On a site the solver has not allowed, a tab linked to a group is remembered for that page, as a
  tab linked to a puzzle is. The remembered record must learn to hold a group.
- A group with no puzzles yet is in the list and can have a link: a round that has just opened is
  the usual case.
- Choosing a group is not written to the page-match correction log, which is about puzzles.
- `hunt_sheet_url` names the Reference tab itself, not only its spreadsheet. In a tabs hunt puzzles
  are tabs in that same spreadsheet, so a link without a tab could do nothing, or land on another
  puzzle. The bot has to find that tab's id, for existing hunts too; how is left to the builder.

## Left to the builder

Exact wording of errors, the icon's drawing, and how the panel holds a choice while the table loads.
