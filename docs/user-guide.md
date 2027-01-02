# Puzzbot User Guide

Puzzbot is Quarantine Decrypter's puzzle-hunt organisational aide. During a hunt it keeps
four things in step, so you never have to copy anything between them:

- **The web dashboard** is where you run the hunt from: every puzzle, its status and its
  answer on one live page, with a button for nearly everything.
- **Puzzle Chat**, a browser extension, puts a puzzle's chat beside its spreadsheet and its
  page on the hunt site, opens the right tabs for you and closes them when the puzzle is
  solved.
- **Google Sheets**: every puzzle gets a sheet of its own, made for you, and each meta gets
  a table that gathers its feeders' answers.
- **Discord** is where the team talks: a text channel for every puzzle, and voice channels
  when you want them.

Do the organising on the dashboard and the talking in Discord (or in the Puzzle Chat panel,
which is the same conversation). Almost everything can also be typed as a `!` command in
Discord if you prefer: those are collected on one page,
[Discord — chat, voice and commands](#discord--chat-voice-and-commands).

### Start here

1. **Log in.** Open the dashboard and click **Log in with Discord**.
2. **Install Puzzle Chat** in Chrome or Firefox: see
   [Installing Puzzle Chat](#installing-puzzle-chat). Optional, but it is how most of the
   team works.
3. **Open your hunt** from the front page and find a puzzle nobody has started.
4. **Click the puzzle's *Work on this puzzle* icon.** Its sheet opens with the chat beside
   it. (Without the extension, click the **Spreadsheet** icon instead.)
5. **Got the answer?** Click the **✓** on the puzzle's row, type it, press **Solve**.

That is a whole hunt for most people. The rest of this guide is for when you want more.

### Find it fast

| I want to… | Go to |
|---|---|
| See what needs doing | [The hunt board](#the-hunt-board) |
| Add a puzzle, set its status, leave a note | [Working on a puzzle](#working-on-a-puzzle) |
| Record an answer, or several | [Solving](#solving) |
| Chat without leaving the sheet or the puzzle page | [Puzzle Chat](#puzzle-chat--the-browser-extension) |
| Talk it through out loud | [Voice](#voice) |
| Say which meta an answer belongs to | [Metas and groups](#metas-and-groups) |
| Log a clue, draw on a picture, lay one picture over another | [Evidence](#evidence) and [Images](#images) |
| Understand what the bot does in the spreadsheets | [Google Sheets](#google-sheets) |
| Use `!` commands | [Discord](#discord--chat-voice-and-commands) |
| Reorganise groups and metas | [Organisers](#organisers--arranging-a-hunt) |
| Start, set up or archive a hunt | [Admins](#admins--running-a-hunt) |
| Fix something that looks wrong | [Quick answers](#quick-answers) |

### Who can do what

- **Everyone on the team** can add puzzles, solve, set status, take notes, log clues, tag
  puzzles to metas and place answers.
- **Organisers** can also create groups, rename and delete things, and rearrange the hunt
  (the **Arrange** and **Manage** views). On a server that has no organiser role, everyone
  counts as an organiser.
- **Admins** start, set up, archive and delete hunts, and look after server settings.

If a button this guide mentions isn't on your screen, it is probably for one of the other
two.

> **Getting help:** this guide is a click away on the dashboard (**User guide**, at the top
> of the page on a computer; on a phone, under the menu icon). Use the search box in the
> guide's side menu to find a word. In Discord, `!help` lists every command you can use
> and `!help solve` (or any command name) shows how to use it.

### How a hunt goes

The whole thing, start to finish, for whoever is keeping the hunt in order:

1. **An admin starts the hunt** with **New hunt** on the front page.
2. **Puzzles open.** An organiser clicks **New group** and names it.
   The type starts on **Metapuzzle**; pick **Group** if you don't yet know how the group
   works (see below).
3. Anyone clicks **New puzzle** for each one and picks its group under
   **Meta**. Each gets a sheet and a Discord channel straight away.
4. **People solve.** Status, notes and chat keep everyone in step; answers go in through
   the **✓**.
5. **The group's shape becomes clear.** The meta appears, or one of the puzzles turns out
   to *be* the meta. An organiser changes the group to match: its type, or which puzzle is
   its meta. Nothing is lost, and the answers already in are gathered onto the meta's
   sheet.
6. **Answers that could belong to more than one meta** are placed in the **Matching**
   view.
7. **The hunt ends.** An admin archives it; the board and the chat stay readable.

> **If in doubt, file it as a plain Group.** When a group opens you rarely know whether
> it has one meta, several, a capstone, or which puzzle the meta will be. A plain
> **Group** commits you to nothing: it is a category and a chat channel to put the group's
> puzzles in. **New group** starts on *Metapuzzle*, which makes a meta puzzle, with a
> channel and a sheet, that may turn out not to exist.
>
> Switching later is quick and safe. In **Arrange**, the group's `⋮` menu has **Change
> type** (Metapuzzle, Capstone, Runaround), and a puzzle's `⋮` menu has **Make this the
> meta…** for when the meta was among the puzzles all along. The puzzles, their channels,
> sheets and chat all stay, and the answers already recorded are placed on the new meta
> for you. See [Changing what a puzzle or a group is](#changing-what-a-puzzle-or-a-group-is).

---

## Getting started

### Logging in

Open the dashboard site and click **Log in with Discord**. It uses your Discord account to
check you're on the team; there's no separate password.

![Login page](img/userguide/01-login.png)

### Your hunts

The front page lists active hunts by server. Each hunt's card shows how many of its puzzles
are solved, with a bar, and what comes next for it ("Ends Sat 5 Dec, 18:00 (in 1d 18h)", or
when it starts). A team name set on the hunt shows under its name. Click a card to open the
hunt's board. Finished hunts move to a folded **Old hunts** list underneath, where their
boards and chat stay readable; their cards show the final count and the month the hunt was
held.
Admins also get a **New hunt** button here.

![Hunt list](img/userguide/02-hunt-list.png)

### Get Puzzle Chat

The Puzzle Chat extension is the second half of the dashboard: it shows a puzzle's chat
beside whatever you are working on and manages your tabs. Install it now if you use Chrome
or desktop Firefox: [Installing Puzzle Chat](#installing-puzzle-chat) takes a minute.

### Linking your Google account (optional)

If your server has Google linking enabled, click your avatar at the top right and choose
**Link Google account**. Linking is completely optional — a Google account is never required
to view or edit puzzle sheets. When linked, Puzzbot silently shares your active hunts' Google
Drive folders or spreadsheets with your Google email (without sending Drive notification
emails) so other solvers see your name on Google Sheets cursors instead of "Anonymous
Animal". Once linked, the menu item reads **Google account** with a *Linked* badge; you can
switch accounts or unlink from there at any time.

The first time you link, Google emails you "You shared some Google Account data with" this
site. That is Google's standard notice for signing in with Google, and Puzzbot only receives
your email address. Drive's activity panel may also show "Due to a change in a parent folder,
an item was shared" when a hunt is shared with you. Neither needs any action.

### On a phone

The dashboard works on a phone, laid out to get the puzzles as high up the screen as it
can:

- The row of views becomes a dropdown with **New puzzle** beside it. Organisers get one
  **New** button there instead: tap it for **Puzzle** or **Group**.
- The hunt site's shared login opens from **Login**, beside the links to the hunt website
  and the Drive folder.
- The search box stays in view. Status, Priority, Type, **Hide solved** and the sort open
  from **Filter and sort**; a number on that button, such as *(2)*, says how many are set.
- "N/M solved" is at the end of the line that says when the hunt ends. The progress bar
  and the hunt's headphones badge are left off; join voice from Discord.
- Each puzzle's name and answer sit above its icons and buttons, and the wider tables
  scroll sideways.

The menu icon at the top left has the **User guide** and **Privacy** links. Puzzle Chat needs
a desktop browser (Chrome, or Firefox 140 or later), as does the image
[Overlay](#overlaying-images) tool.

<img src="img/userguide/15-board-phone.png" alt="The board on a phone" width="320">

---

## The hunt board

Click a hunt on the front page to open its board: the whole hunt on one page, updating
live as people work.

### The top of the board

- **All hunts** goes back to the front page. The hunt's name is a link to the hunt's
  website.
- On the right, **N/M solved** and a progress bar.
- A headphones badge beside the name shows how many people are in the hunt's voice
  channel; click it to join them.
- The **hunt info line** under the name has, in order:
  - **Hunt website**, and a link to the hunt's own spreadsheet: **Google Sheet** when every
    puzzle is a tab in it, **Reference sheet** when puzzles or groups have spreadsheets of
    their own.
  - **Meta Matching**, once the hunt has that tab: straight to it, in the same spreadsheet.
  - **Solved puzzles sheet**, on a hunt that moves solved puzzles' tabs to a second
    spreadsheet.
  - **Drive folder**, when puzzles or groups have spreadsheets of their own: the folder
    that holds them all.
  - **Hunt working sheets**, with a count. Click it for the scratch sheets that belong to
    no puzzle; to add one, type a name (optional) and click **Add**.
  - **Login**: the hunt site's shared username and password. The two-squares button beside
    each copies it; the eye shows the password.
  - When the hunt ends and how long is left, or when it starts if it has not yet. Hover it
    for both times in full.
- A bar switches between the board's **views**: **All puzzles**, **By group**,
  **Evidence**, **Canvas** when the hunt uses one, and **Matching** (not on an archived
  hunt, where there is nothing left to match). Organisers see
  **Arrange** and **Manage** as well (Arrange takes the place of Matching for them). On a
  narrow window the bar becomes a dropdown. The first time you open a hunt it shows **All
  puzzles**; after that it opens on the view you last used there, in that browser.
- **New puzzle** is at the right of that bar, with **New group** for organisers, and
  **Close solved tabs** if you have Puzzle Chat.

### By group

This view groups puzzles under their meta, mirroring the Discord categories. Each
group's header shows its code, its answer once solved, and how far along it is: the answers
in so far out of the number the meta expects (`9/10 answers`, or `9/10?` if that number is a
guess), or, until an expected number is set, how many of its feeders are solved. You set
that number in the **Expect** column of **Matching**.
A puzzle that is not solved yet has a light blue row. A solved one has a plain row, a grey
name and its answer in bold, and sinks to the bottom of its group; solved groups fold away
(click a header to fold or unfold any group, or **Collapse all** at the end of the filter
row; your choices are remembered for that hunt). Puzzles that
aren't in a group yet are under **Unassigned Feeders**, and answers that feed no meta are
under **Feeds Nothing**.

Groups are in order of [priority](#what-priority-a-puzzle-has), highest first, and then oldest
first within each kind (runarounds, metas of metas, metas, capstones, plain groups). Unassigned
Feeders and Feeds Nothing come after them, and solved groups last. **Arrange** uses the same
order, with Unassigned first.

![Board by group](img/userguide/03-board-by-group.png)

The line down a group's left side says what kind of group it is: purple for a meta, violet
for a meta of metas, orange for a capstone, red for a runaround, and green for a plain
group with no meta. The same colours are on the [badges](#a-puzzles-row) beside puzzles'
names, on the cards in **Arrange** and in **Matching**.

A group's header also has:

- **Group file**, when the group has a spreadsheet of its own: it opens that spreadsheet,
  and says how long ago anyone typed in it (see
  [Groups mode](#groups-mode-one-spreadsheet-per-group));
- **Open group as a tab group**, with Puzzle Chat (see
  [Buttons it adds to the dashboard](#buttons-it-adds-to-the-dashboard));
- **View aggregated answers**: every answer feeding that meta in one list, with **Copy to
  clipboard**, for pasting into a solver or a scratch sheet;
- for organisers, a bin, **Delete this group…** (see
  [Renaming and deleting](#renaming-and-deleting)).

A puzzle with several answers that feeds more than one meta appears under each of them;
the answers placed on a *different* meta are greyed out.

### A puzzle's row

Each row shows the puzzle's status, answer and recent activity, and a set of icons:

| Icon | What it does |
|---|---|
| **Spreadsheet** | Opens the puzzle's sheet. Once it has extra sheets, a small number shows how many sheets it has in all. |
| **Chat** | Opens the puzzle's chat in a window on the dashboard. |
| **Puzzle page** | Opens the puzzle on the hunt site. |
| **Work on this puzzle** | With Puzzle Chat: goes to the puzzle's sheet (opening it if needed) with its chat beside it. |
| **Open puzzle as a tab group** | With Puzzle Chat: opens the sheet and the puzzle page together in a tab group named after the puzzle. |
| **✓** (*Mark solved*) | Opens the [solve window](#the-solve-window). It turns green when you point at it. On a solved puzzle it is an **✕** (*Mark unsolved*) that turns red and opens the same window. |
| **Notes** | Opens the [puzzle drawer](#the-puzzle-drawer). A small number counts its notes. |
| Headphones | Someone is in the puzzle's voice channel (hover for how many). The row is a deeper, more violet blue than the other unsolved rows. |
| Person | How many teammates have this puzzle's sheet or puzzle page in front right now, or its drawer open on the dashboard (hover for details). Sheet and page counts need Puzzle Chat; an open drawer counts without it, but only while that dashboard tab is the one in front. |

A badge before a puzzle's name says what it is to its group: **META**, **METAMETA** (a
meta of metas), **CAPSTONE** or **RUNAROUND**, each in its own colour, and **MINIMETA**
for a [puzzle with minis](#puzzles-with-minis). An ordinary puzzle has none.

The icons are grey, apart from **Work on this puzzle**, which is blue. On a wide screen you
can change a puzzle's status straight from its row: click it. "Unstarted" is plain grey
text and the other statuses are coloured pills, but both are clickable.

### All puzzles — search and filter

One flat table of every puzzle with search, and filters by status, priority and type (plus
**Hide solved**). This is the quickest way to find "that puzzle with FUR COAT in the
answer" or everything currently *Stuck* or *Needs Extraction*. You can set status, priority
and type straight from the table, and the **Len** column counts the letters in each answer.

![All puzzles](img/userguide/04-all-puzzles.png)

Search looks at the name, the answer and the group names, and compares letters and digits
only: punctuation, spaces, capitals and accents are ignored, so `worlds best` finds
"World’s Best Crossword" and `cafe` finds "Café". The same search and filters appear on
**By group**, and stay set when you switch between the two views. There a puzzle matches on
its own name or answer, and a group whose name matches shows all of its puzzles.

The status, priority, type and hide-solved settings are remembered for each hunt in your
browser, so they survive a reload; the search box starts empty each time. **Reset filters**
appears beside them once any is set, and clears them all.

**Sorting.** On **All puzzles**, click a heading (Puzzle, Solution, Len, Status, Priority,
Type or Activity) to sort by it; click again to reverse it, and a third time to go back to the
usual order. Activity sorts the most recently active puzzles first (reverse it to find the
quiet ones) and keeps re-sorting as chat and sheet edits come in. On **By group**, pick a column
in the box that says **Sort: usual order**, and use the button that appears beside it to
reverse it: puzzles are sorted within each group, and the group's target puzzle stays on
top. Sorting only reorders what the filters leave, and solved puzzles are sorted like any
other (tick **Hide solved** to drop them). Puzzles with nothing in that column, such as no
answer yet, always go last. **Reset sort**, which appears while a sort is set, returns to
the usual order. Each view remembers
its own sort for each hunt in your browser.

Sorting by a name skips a leading "The", "A" or "An": *The Withered Lover* sorts under W.
The same goes for the matching panel and the evidence table's Source and Target columns.

### The Activity column

The **Activity** column shows each unsolved puzzle's whole life since it was added as a
small bar chart, beside the time since anyone last chatted or edited its sheet. Bar height
is how busy the puzzle's Discord channel was; an **orange** bar means someone (not the bot)
edited the puzzle's spreadsheet then. So you can tell a puzzle nobody has started (flat)
from one people gave up on (busy, then flat) or are stuck on (a steady trickle) without
anyone having to mark it. Sheet edits only show for hunts whose puzzles each have their own
spreadsheet; history starts from when this feature was installed.

### Linking to a puzzle

While a puzzle's drawer is open, the address in your browser names that puzzle. Copy it
into chat to send someone straight to it. The links in a puzzle's pinned message in Discord
work the same way.

---

## Working on a puzzle

### Adding a puzzle

Click **New puzzle** at the top right of the hunt board, type its name, and pick the meta
it belongs to under **Meta** (or *Unassigned (no meta)*). The bot creates the puzzle's
Discord channel and its sheet and posts a welcome message with all the links. The dialog
closes at once, so you can carry on (or add another) while a notice in the corner follows
each one: "Making puzzle…", then "Created puzzle…" or the reason it failed.

To add several, click **Add several at once** under the name box, press **Shift+Enter** in
it, or paste a list into it, and type one name per line, up to 20 at a time.
**Ctrl+Enter** creates from either box. The button says how many will be made, and a note
names any that already exist (they are skipped). One notice then follows the whole list and says what
was created and what was not. The same link is in the **New group** dialog and under the
**Add mini** box.

<img src="img/userguide/09-new-puzzle-modal.png" alt="New puzzle" width="500">

Every puzzle gets a channel of its own. If its channel name is already taken in that
category (a puzzle called "General" next to the hunt's `#general`, or "Foo Bar" next to an
existing "Foo-Bar"), the bot asks first: **Accept** names the new channel `#general-1`
(the next free number), **Cancel** creates nothing. The puzzle's own name is unchanged,
and the `-1` stays on the channel through later tidying. Renaming works the same way.

*From Discord:* `!p Puzzle Name` in the hunt's main channel, or in a group's channel to put
it in that group.

### Opening a puzzle

- **With Puzzle Chat:** click **Work on this puzzle** on the puzzle's row (or the button
  of the same name in its drawer). Its sheet comes to the front, opened if it wasn't, and
  the chat panel shows that puzzle. **Open puzzle as a tab group** opens the sheet and the
  hunt page side by side in a named tab group.
- **Without it:** the **Spreadsheet** and **Puzzle page** icons open each in a new tab.

### The puzzle drawer

Click a puzzle's **Notes** icon to open its drawer, the one place for everything about
that puzzle:

- **Work on this puzzle** and **Open puzzle as a tab group**, if you have Puzzle Chat
- **Join voice**, or **Create voice channel**
- **Status**, **Priority** and **Type**
- **Link**: the puzzle's page on the hunt site
- **Mark solved** (a solved puzzle shows its answer here instead)
- **Minis** and **Given answers** (see [Puzzles with minis](#puzzles-with-minis))
- **Images**: pictures of the puzzle (see [Images](#images))
- **Sheets**: extra working sheets
- **Notes**
- **Delete puzzle…**, for organisers, at the bottom

![Puzzle drawer](img/userguide/05-puzzle-drawer.png)

On an archived hunt the drawer is read-only.

### Status, priority and type

Set them in the drawer, or straight from the **All puzzles** table. They show on the
dashboard, in the puzzle's pinned message in Discord and on its sheet.

- **Status:** *Unstarted, In Progress, Stuck, Needs Extraction, Needs Submission*; once a
  puzzle is solved, *Solved* or *Backsolved*. (*Unsolved* and *Partially Solved* also
  appear, set by solving and unsolving, not by you.)
- **Priority:** *Low, Medium, High, Very High*: how much the team needs the answer. See
  [below](#what-priority-a-puzzle-has).
- **Type:** any label you like, such as `crossword` or `image quiz`.

*From Discord:* `!status stuck`, `!priority high`, `!type crossword` in the puzzle's
channel.

#### What priority a puzzle has

Most puzzles need nobody to set one: **a puzzle follows what it feeds.** Set a metapuzzle to
High and every unsolved puzzle feeding it is High too, and so are the puzzles feeding those.

- You can set a puzzle **higher** than what it feeds, never lower. In the list, what is too low
  is grey, with the reason: *No lower: Plum Meta is High*.
- A puzzle somebody set by hand keeps that, unless what it feeds goes higher. To let it follow
  again, pick **Not set by hand** in the same list.
- When everything a puzzle feeds is solved it goes to *Low*, unless it expects more answers than
  it has metapuzzles to feed. You can raise it again. If the metapuzzle is reopened, the old
  priority comes back.
- A solved puzzle's priority is *Solved*. It can't be changed; unsolving brings the old one back.
- A puzzle that only *informs* a capstone follows it if that is the only group it is in. A mini
  follows its puzzle.

**A group has a priority too**, shown at the right of its header on **By group**: click it to
change it. For a group with a metapuzzle it *is* the metapuzzle's, so changing either changes
both. A plain group has its own, *Medium* to start, which the puzzles in it follow if nothing
else decides theirs. Raise a plain group above Medium and its puzzles can't be lower than it.

*From Discord:* `!priority high` in a group's general chat sets the group's, and
`!priority follow` undoes what was set by hand.

### A group's own page

A round often has a page of its own on the hunt site, apart from its meta's. On **By group**,
the globe with a plus at the right of the group's header (**Set group page**) takes its address.
The header then has a plain globe (**Group page**) that opens it, and a pencil to change or remove it.
Two groups can't share a page: if another group has it, you are asked whether to move it.
On a phone the header only opens the page; set it from a computer or from Discord.

The link is also in the pinned message of the group's [general chat](#the-idea), and with
Puzzle Chat the page [shows that chat](#link-a-page-to-its-puzzle).

*From Discord:* `!link https://hunt.example/rounds/plum` in the group's general chat.

### Notes

Notes are at the bottom of the drawer: type in *Add a note…* and click **Add note** (or
press **Ctrl/⌘+Enter**). The bin on a note deletes it, after a confirmation.

Notes take Discord's formatting — `**bold**`, `*italic*`, `__underline__`, `~~strike~~`,
`` `code` ``, code blocks, `>` quotes, `-` lists, `#` headings and links
(`[text](https://…)` or a plain address) — and look the same on the dashboard as in Discord.
Canvas region notes, clue notes and picture captions take it too.

*From Discord:* `!note some text` adds one, `!notes` lists them, `!erase_note 2` removes
one.

### Chatting about a puzzle

Every puzzle has its own Discord text channel, and there are three ways into it. They are
all the same conversation.

- **The Puzzle Chat panel** beside your sheet or puzzle page: read and reply without
  switching windows. See [Puzzle Chat](#puzzle-chat--the-browser-extension).
- **The Chat icon** on the puzzle's row opens a read-only **chat viewer** on the
  dashboard, drawn Discord-style (avatars, replies, images, embeds and `:shortcode:`
  emoji). For a live hunt it shows the recent history and keeps updating as people talk,
  with an **Open in Discord** button to jump to the real channel. For an **archived**
  hunt, whose Discord channels have been condensed into threads or deleted, it shows the
  **captured transcript**, so the discussion stays readable long after the hunt is over.

  <img src="img/userguide/19-chat-viewer.png" alt="The chat viewer" width="640">
- **Discord itself.** The channel's pinned message links back to the dashboard, the sheet
  and the puzzle page.

Capturing messages for the viewer and the panel is something an admin turns on when the
bot is deployed; until then the viewer has no history to show.

A [group's general chat](#the-idea) is a Discord channel too, for talk about the group as a
whole. You can read and reply to it in Puzzle Chat's [unread list](#the-unread-list); the
dashboard's chat viewer is for puzzles only. Messages are captured from when the bot
started capturing that chat, so for an older group the earlier talk is in Discord only.

### Voice

Each hunt has one voice channel, and any puzzle can have its own.

- **Join or start one:** in the puzzle's drawer, **Join voice** takes you to the puzzle's
  voice channel in Discord; if it has none yet, **Create voice channel** makes one. An
  admin can instead have every new puzzle get one automatically.
- **See who's talking:** a headphones badge on a puzzle's row (and beside the hunt's name,
  for the hunt's own channel, except on a phone) counts the people in voice. The drawer
  says "N in voice".
- **When a puzzle is solved,** its voice channel closes 15 minutes later. Anyone still in
  it is mentioned in the puzzle's text channel, then moved to the hunt's voice channel 15
  seconds after that. Unsolving the puzzle in that time keeps the channel.

Solved puzzles, minis and archived hunts can't have a voice channel made for them (a
mini's solvers use its puzzle's).

*From Discord:* `!voice` (or `!vc`) in the puzzle's channel makes the voice channel or
links to it.

### The puzzle's link

The bot guesses each puzzle's page from the hunt's address and the puzzle's name. When the
guess is wrong, fix it either way:

- **From the page itself (Puzzle Chat):** open the puzzle's real page, press the extension's
  toolbar button and pick the puzzle. See
  [Link a page to its puzzle](#link-a-page-to-its-puzzle).
- **In the drawer:** click the link next to **Link** (or *set link*), paste the right
  address and **Save**.

*From Discord:* `!link https://hunt.example/puzzles/actual-page` in the puzzle's channel.

### Extra sheets

Need a scratch sheet, a grid copy, a second workspace? In the puzzle's drawer, under
**Sheets**, type a name (optional) and click **Add**. Each extra sheet is listed there with
a link. Extra sheets can be added while the puzzle is unsolved.

For some types of puzzle there is a ready-made sheet: crosswords, acrostics, marching bands
and more. Click **Add a template** under **Sheets** and pick one. A copy is added to the
puzzle's spreadsheet, right after its own tab, and listed with its other sheets. If you don't
see the button, this site has no templates set up.

Organisers have two buttons beside each one, and they do the same whoever made the tab:

- **Unlink** takes it off the list. The tab stays in Google Sheets, and can be registered
  again, for this puzzle or another.
- **The bin** deletes the tab from Google Sheets, after a confirmation.

A tab you add yourself inside a puzzle's spreadsheet shows up in the list too, within about
five minutes. Rename or delete the tab in Google Sheets and the list follows.

A tab added to a spreadsheet that several puzzles share (a group's, or the hunt's) isn't
listed by itself, because nothing says whose it is. Type `!register_sheet Grid copy` in the
puzzle's channel: the tab is renamed *Grid copy (Puzzle Name)* and joins the puzzle's list,
and from then on it turns green and moves with its puzzle. With no name, the bot offers the
tabs it doesn't know. If the tab was in a different spreadsheet from the puzzle it is moved
there, so its link changes. An organiser can do several at once
(see [Maintenance](#maintenance)). If a tab was matched to the wrong puzzle, an organiser can
unlink it and register it again.

Sheets that belong to no puzzle (something found in the hunt's alt text before you know
which puzzle it is for) go under **Hunt working sheets**, in the hunt info line at the top
of the board, with the same two buttons.

*From Discord:* `!add_sheet grid-copy` in the puzzle's channel (anywhere else in the hunt
it makes a hunt working sheet); `!add_template acrostic` adds a template, and with no name
offers them all; `!list_sheets` lists the sheets with their numbers. Organisers:
`!unlink_sheet 2` takes number 2 off the list and keeps its tab; `!remove_sheet 2` deletes
the tab, without asking first.

### Renaming and deleting a puzzle

These are for organisers: click the puzzle's name at the top of its drawer to rename it
(Enter or the green **✓** saves, Escape or **✕** cancels; clicking elsewhere does not
save), and delete a puzzle with **Delete puzzle…** at the bottom of its drawer or from its
card's `⋮` menu in **Arrange**. See [Organisers](#renaming-and-deleting).

---

## Solving

### The solve window

Click the **✓** (*Mark solved*) on the puzzle's row, or **Mark solved** in its
drawer. The solve window shows each recorded answer as a chip and one **Answer** box with
**Solve**, **Partial** and **Add answer** buttons (hover one to see what it does). Type
the answer and press **Solve**, or just press Enter.

<img src="img/userguide/13-solve-window.png" alt="The solve window" width="500">

The window closes at once and the board shows the answer straight away, while a notice in
the corner follows it: "Solving…", then "Marked … solved" and the line the bot has picked
to celebrate with. If the answer is refused, the window reopens with what you typed still
in the box.

Got the answer by working backwards from the meta? Switch **Backsolved** on before you press
Solve. It is an ordinary solve in every way, recorded with the status *Backsolved*, and the
bot teases you about it.

*From Discord:* `!s ANSWER` in the puzzle's channel, or `!backsolve ANSWER` (`!bs`).

### What happens when a puzzle is solved

The bot records the answer, updates the sheet, celebrates in the puzzle's channel and
moves the channel to the solved section of its category. The celebration opens with a line
picked at random, and everyone with the hunt's board open sees a notice in the corner with
the same line and who solved it. A backsolve gets a teasing line of its own and, if your
server has a custom emoji named `backsolved`, that emoji. The answer appears on the roll-up
table of every meta it is placed on, and one line is posted in each of those metas'
channels (`✅ #feeder solved: APPLE`), so meta solvers see answers arrive without watching
the sheet. Nobody is pinged.

If the hunt has one spreadsheet per puzzle, the puzzle's file moves to the hunt's
**Solved** folder (its link stays the same). With Puzzle Chat, **Close solved tabs** on
the board then shuts the tabs you no longer need.

A [puzzle with minis](#puzzles-with-minis) takes its minis' sheets with it when it is
solved, and solving a mini leaves its sheet beside its puzzle.

### More than one answer, and fixing mistakes

Most puzzles have one answer and you never need this table.

| You want to… | In the solve window | From Discord |
|---|---|---|
| Record the answer | type it, then **Solve** | `!s ANSWER` (short for `!solve`) |
| Record one answer of several | type it, then **Partial** | `!partial ANSWER` |
| Say how many answers there are | **Advanced** → **Expected answers**, switch **guess** off if you are sure (it starts on), **Save** | `!answers 3` (or `!answers 3?` for a guess) |
| Add another valid answer | type it, then **Add answer** | `!add_answer ANSWER` |
| Fix one recorded answer | the pencil on its chip | `!change_solution FIXED` on a puzzle with one answer; with several, `!remove_answer` the wrong one and `!add_answer` the right one |
| Take back one answer | the ✕ on its chip (if that reopens a solved puzzle, confirm with **Take back and reopen**) | `!remove_answer ANSWER` or `!remove_answer 2` (asks the same) |
| Mark solved when there's no text answer | **Advanced** → **Mark complete (no answer)** | `!mark_as_complete` |
| Undo a solve | on a solved puzzle, **Mark unsolved** | `!unsolve` |

A mini takes several answers like any puzzle: its window has **Expected answers** too (`!answers 2` in its thread).

**One entry is one answer**, and a `/` you type is part of it: entering `AC/DC` records
the one answer `AC/DC` (likewise `1/2` or `N/A`). For several answers, enter each
separately: **Partial** with `AC`, then **Solve** with `DC`. The sheet and the dashboard
show them joined with `/` (`AC/DC`); when one of a puzzle's answers itself holds a `/`,
they are joined with ` / ` instead, so `FIG/APPLE` and `PEAR` read `FIG/APPLE / PEAR`.

**The expected count.** A puzzle is solved once its answers reach the expected count,
which starts at one. If you **Solve** a puzzle that would still be short of a count you
were sure of (saved with **guess** off; a guessed count never asks), you're told "this
puzzle is expecting N answers and this would only be the k-th"
and asked to choose: **Solve with k answers** (the count drops to the answers in), **Just
add the answer**, or **Cancel**.

**Metas hear about every change.** A meta may use only one of a puzzle's answers, so each
partial answer, added or corrected answer, answer taken back, reopening and unsolve is
posted in the channel of every meta the answer is placed on, the puzzle a mini belongs to included.
Puzzles that only *inform* a meta stay quiet.

### Where the answer goes

A puzzle that feeds **one** meta has its answers placed there automatically. A puzzle
tagged to **several** metas (or none) leaves each new answer unassigned until someone says
where it goes: see [Which answer feeds which meta](#which-answer-feeds-which-meta).

Once a puzzle is complete (all its expected answers in) and every answer is placed on a
meta or marked as feeding nothing, the bot drops its tag to any meta that holds none of
its answers, so the puzzle stops showing under that meta. If its channel was in that meta's
category, it moves to the first meta it still feeds (or the hunt's general area), unless
another meta it feeds shares that category. While a puzzle is unfinished, or one of its
answers isn't placed yet, its tags stay, since an answer may still go there. Moving an
answer to another meta, or removing it from one, is different: the puzzle leaves a meta
that now holds none of its answers straight away, finished or not. A meta never leaves its
own group: if it was feeding itself, it stops once none of its answers is there, and is just
that group's meta again. To stop a meta feeding itself before it has an answer, use **Stop
feeding itself** in its card's ⋮ menu in Arrange.

---

## Puzzle Chat — the browser extension

Puzzle Chat puts a puzzle's Discord channel in a panel beside whatever you are working on:
its Google Sheet, its page on the hunt site, or the dashboard. You read and answer chat
without switching windows, see which puzzles have new messages, and let the extension open,
group and close tabs for you. It works in **Chrome**, as a side panel, and in **Firefox**
140 or later on the desktop, as a sidebar.

<img src="img/userguide/20-panel-chat.png" alt="The Puzzle Chat panel" width="400">

### Installing Puzzle Chat

- **Chrome:** install it from the
  [Chrome Web Store](https://chromewebstore.google.com/detail/jadkkcgfeaadaobdmcgcafikblnkiand).
  It is unlisted, so use this link: it won't turn up in a Store search.
- **Firefox:** open
  [puzzle-chat-firefox-1.9.0.xpi](https://quarantinedecrypters.com/extension/puzzle-chat-firefox-1.9.0.xpi)
  in Firefox and click **Add**. Firefox for Android isn't supported (it has no sidebar).

Then, in either browser:

1. **Let it reach the dashboard.** The extension's **Options** page opens by itself the
   first time, saying "Puzzle Chat does not have access to https://quarantinedecrypters.com
   yet". Click **Save** and accept the browser's prompt. (Closed it too soon? Right-click
   the toolbar button → Options.)
2. **Stay logged in to the dashboard** in the same browser profile. The extension uses
   that login and has no password of its own.
3. **Reload any dashboard tabs** that were already open, so the extension's buttons
   appear. Do the same after each extension update.
4. **Click the extension's toolbar button** to open the panel. In Chrome, pin the button
   to the toolbar first (the jigsaw-piece menu → pin), so it is always one click away.

Both browsers keep the extension up to date by themselves. When your copy is behind, the
panel and the hunt board say so ("Update available: 1.9.0" in the panel), with what the
new version adds and how to update straight away.

<img src="img/userguide/26-panel-update.png" alt="The update notice in the panel" width="400">

This guide describes version **1.9.0**; an older copy has no group pages and no **Reference
sheet** icon. A few things are worth setting once in the
extension's **Options** (right-click the toolbar button → Options, or your browser's
extensions page):

- **Desktop notifications**, both off to begin with. We recommend turning on **Solves**
  and leaving **Chat messages** off: new messages already show in the panel's unread list.
- **Hunt sites**: allow your hunt's site so the panel follows you there. See
  [Chat on the puzzle's own pages](#chat-on-the-puzzles-own-pages).
- **Dashboard origin**: leave it as `https://quarantinedecrypters.com` unless you use a
  different dashboard (the test instance is `https://puzzbot.com`). **Save** beside it is
  what lets the extension reach the dashboard, so press it again if the panel ever says
  "Grant access to the dashboard in the extension Options."

<img src="img/userguide/24-extension-options.png" alt="Puzzle Chat options" width="600">

### What the panel shows

Once open (and, in Chrome, pinned) the panel follows the tab you are looking at:

| You are on… | The panel shows… |
|---|---|
| A puzzle's sheet | that puzzle's chat |
| The hunt board on the dashboard | the hunt's general channel; while a puzzle's drawer is open, that puzzle's chat |
| The hunt's own spreadsheet (Reference, Meta Matching) | the hunt's general channel |
| A puzzle's page on the hunt site | that puzzle's chat, once the page is known to be that puzzle's (see below) |
| A group's own page on the hunt site | that group's [general chat](#the-idea), once the page is linked to the group, even if it is also a puzzle's page. A group with no general chat shows its meta's chat |
| Anything else | "This page isn't linked to a puzzle or a group", with the unread bar still on top |

A page on the hunt site is known to be a puzzle's when you opened it from the dashboard
(the **Puzzle page** icon or **Open puzzle as a tab group**), when you have
[linked it yourself](#link-a-page-to-its-puzzle), or when you have
[allowed the hunt's site](#chat-on-the-puzzles-own-pages), which covers every page however
you got there.

The panel's header has the same icons wherever you are: **Spreadsheet**, **Open in Discord**,
**Puzzle page** (the puzzle piece; **Group page** on a group's chat) and **Reference sheet**
(the book: the hunt's Reference tab), each shown when there is one. The first three belong to
the chat the panel is showing: while you [read another puzzle's chat](#the-unread-list),
they go to that puzzle, not the one in your tab. Each switches to a tab already showing it and only
opens a new tab when there is none (Ctrl+click or middle-click always opens a new one).
The first time you click **Discord**, the browser asks to let Puzzle Chat see your
discord.com tabs; allow it to have a Discord tab reused (moved to the puzzle's channel), or
decline and each click opens a new tab.

**Firefox:** only you can open the sidebar, with the toolbar button (or the shortcut or
right-click item below); Firefox never lets an extension open it for you. It opens on the
left; to move it, use the sidebar's own menu (**Move Sidebar to Right**) or Firefox's
sidebar settings.

### Replying

Type in the box at the bottom of the panel and press Enter (Shift+Enter for a new line).
The bot posts your message into the puzzle's channel under your server name and avatar,
with Discord's APP tag.

- Links in chat are clickable, and attachments show as links (the file name) that open in
  a new tab.
- Messages starting with `!` are refused: run commands in Discord. So are messages over
  2000 characters and replies from timed-out members.
- Mentions are disabled, you must be able to see and post in that channel in Discord, and
  archived hunts refuse replies.
- The first reply you send may show the default Discord avatar in the panel; later ones
  are fine.

### The unread list

A bar at the top of the panel counts the hunt's chats with new messages ("New in 4
chats · 9 unread"). Click it to unfold the list: every puzzle, each group's
[general chat](#the-idea) (listed as "Plum (general)") and the hunt's general channel, not
only ones you have open, newest first, five to a page, with a count, the latest message and
how long ago. Click the bar again to fold it away.

- **A puzzle that has just been solved** shows a tick and "Solved: ANSWER (who solved
  it)", and stays listed for ten minutes after the solve; messages arriving after the
  solve show on a third line.
- **Click a row** to read that chat in the panel without leaving your tab. A bar says
  you're looking at a different chat: **← Back to** returns to your tab's puzzle, **Go to
  puzzle ↗** (**Go to its tab ↗** for a general chat) goes to the one you're reading. The
  header's **Spreadsheet**, **Discord** and **Puzzle page** icons are that puzzle's too.

  <img src="img/userguide/25-panel-peek.png" alt="Reading another puzzle's chat" width="400">
- **A group's general chat** reads and replies like any other. It has no sheet of its own;
  its header shows **Discord**, **Reference sheet** and, once the group has a page,
  **Group page**. Going to it (**Go to its tab ↗**, or **↗** on its row) opens the hunt
  board, as for the hunt's general channel.
- **Ctrl/⌘-click, middle-click or ↗** on a row goes straight to the puzzle's tab, opening
  its sheet if needed.
- **Mark all read** clears the list (with **Undo** for a few seconds).
- On a tab outside the hunt (any other website), the list stays, with the hunt's name
  above it.

The **badge on the toolbar button** counts new messages in puzzles you have open in tabs,
except the one showing in an open panel.

### Notifications

Both are off until you turn them on in Options.

- **Solves** notifies once for every puzzle solved in the hunt you're working on, not only
  the ones you have open.
- **Chat messages** notifies for people's messages in puzzles you have open in a tab.

Neither fires for a chat the panel is showing. Clicking a notification switches to the
puzzle's tab, or opens its sheet. (**Firefox:** open the sidebar yourself if it is
closed.)

### Buttons it adds to the dashboard

These appear on the dashboard only while the extension is installed.

- **Work on this puzzle** (an icon on the puzzle's row, a button in its drawer; for
  puzzles that have a sheet): switches to the puzzle's sheet, opening it if needed, and
  opens the panel. **Firefox:** it switches to the sheet, but you open the sidebar
  yourself.
- **Open puzzle as a tab group** (an icon on the row, a button in the drawer): opens the
  puzzle's sheet and its hunt page in a tab group named after the puzzle, or goes to that
  group if it is already open.
- **Open group as a tab group** (an icon in each group's header): opens the sheets of the
  group's puzzles in a named tab group, reusing tabs that are already open.
- **Close solved tabs** (at the top of the board): closes the tabs of puzzles that have
  been solved. See [Keeping your tabs tidy](#keeping-your-tabs-tidy).
- **The Puzzle page icon** opens the hunt page through the extension, so the panel shows
  that puzzle's chat there. Ctrl/⌘/Shift-click or middle-click opens it as an ordinary
  link instead.

**Open group as a tab group** needs puzzles in spreadsheets of their own or of their
group (the usual kind of hunt). On a hunt that keeps every puzzle as a tab of one spreadsheet it is absent, and the
chat panel follows the sheet tab you are on. **Close solved tabs** works there too, and
always leaves you one tab of the shared spreadsheet.

**Chrome:** Chrome hides saved, closed tab groups from extensions, so reopen a closed
group's tabs from Chrome's saved-groups bar rather than the dashboard, or you'll get a
second saved group.

### Chat on the puzzle's own pages

Allow your hunt's website once and the panel shows the right puzzle's chat on that
puzzle's page, its PDF or its solution page, however you opened it.

**Allowing a site.** The quickest way is the extension's Options: **Hunt sites** lists
the sites your active hunts use, each with **Allow** (or **Remove**). The panel also
offers it when it meets a hunt site it can't read yet (on a puzzle page you opened from
the dashboard, or when you press the toolbar button on a page there): "Show chat on every
*site* page?" with **Allow** and **Not now**. Either way, confirm your browser's own
question. **Not now** hides the offer until you restart the browser.

<img src="img/userguide/23-panel-allow-site.png" alt="Allowing a hunt site" width="400">

**How it knows which puzzle.** On an allowed site:

- A page exactly at a puzzle's link always shows that puzzle.
- Once three or more puzzles in the hunt have links set by hand on the same site, other
  pages that share a puzzle's distinctive words or id with its own link match too (its PDF
  and its HTML page, for example). A puzzle whose link is only the bot's guess matches
  only at exactly that address.
- A page whose address ends the same way as exactly one puzzle's link (a hunt that answers
  `/puzzles/duck-pond` at `/solve/duck-pond`, say) shows that puzzle.
- A site such as Puzzle Boat, whose addresses don't name the puzzle, needs each puzzle's
  page or PDF linked once (see [Link a page to its puzzle](#link-a-page-to-its-puzzle)).
  After that, other teams get the link too.

The extension never reads what is on a page. It looks only at the addresses of your tabs
on sites you have allowed, and matches them to puzzles inside your browser.

### Not this puzzle?

When the panel shows a puzzle's chat on a page of a hunt site you have allowed, **Not
this puzzle?** sits under the panel's heading:

<img src="img/userguide/22-panel-not-this-puzzle.png" alt="Not this puzzle? under the panel's heading" width="400">

Press it if the match is wrong and pick from the list:

- **Show its chat here** shows that puzzle's chat on this page, for you, and changes
  nothing else. Use it for a page that belongs to a puzzle but isn't *the* puzzle's page.
- **Make this its page** sets this address as that puzzle's link, for everyone.
- **General (hunt chat)** → **Show here** shows the hunt's general channel: the right
  choice for a list or index page.

<img src="img/userguide/22b-panel-not-this-puzzle-picker.png" alt="Choosing the right puzzle" width="400">

If the panel can't decide between several puzzles it asks "Which puzzle is this page?"
with **Choose a puzzle**, which opens the same list.

**When the page is a puzzle's link by mistake.** A page that is exactly some puzzle's
link always shows that puzzle, so the list there starts with **Linked here: X** →
**Remove its link** instead. After a confirmation that puzzle is left with no link, and
the page goes back to matching by its words or id. Or press **Make this its page** on the
right puzzle to move the link straight to it. On a group's page the button under the heading
is **Not this group?**, and the same list lets you remove the group's link.

<img src="img/userguide/22c-panel-remove-link.png" alt="Removing a wrong link" width="400">

### Link a page to its puzzle

If the bot guessed a puzzle's address wrongly, or the puzzle has no address yet, fix it
from the page itself. A group can have a page too: link a round's own page to the group, and
the group's general chat shows there. Open the page on the hunt site, then do any one of these:

- press the extension's toolbar button,
- right-click the page and choose **Link this page to…**, or
- press **Alt+Shift+L**.

The panel lists the hunt's puzzles and groups together under **Link this page to…**. A
group carries a **GROUP** badge, in the colour its line has on the board (green for a plain
group, purple for a meta's, and so on); puzzles carry none, since a group and its meta often
share a name. Those with no address yet, or still on the bot's guess, come first,
best title match first; those whose link was set by hand follow, marked *set*. Type in
**Filter puzzles and groups** to narrow the list, then press **Make this its page** on the
right one. Its chat shows at once. (If the list is for the wrong hunt, **Change hunt** under
the hunt's name picks another.)

<img src="img/userguide/21-panel-link-page.png" alt="Linking a page to its puzzle" width="400">

- If that puzzle or group already has a hand-set link, the panel asks whether to **Replace** it.
- If the address is already another puzzle's link (or several puzzles'), the panel asks
  whether to move it: the puzzle you picked gets the link and the others' links are
  cleared. Cancel leaves everything as it was. Clearing does not reach other teams. The same
  goes for a group and another group's page.
- One page can be a puzzle's and a group's at once, and linking one leaves the other alone.
  It shows the group's general chat; the puzzle's chat is still on its sheet.
- If the panel says the link saved but the puzzle's sheet still shows the old one, choose
  the puzzle again to update the sheet.

**Right-click a link** (to a PDF, say) and choose the same item to link the address the
link points to, without opening it first. The link then opens in a new tab beside the
page, with the puzzle's chat on the new tab.

On a page that is already linked, pressing the toolbar button says what it is
("Linked to Duck Pond") with **Change** beside it, which opens the list. On a hunt site you
have not allowed, that press also brings up the puzzle's chat.

**Other teams get your links.** On a hunt that several teams share, the link also reaches
the other teams' puzzle of the same name when theirs has no address or is still the bot's
guess, and the other teams' group of the same name when theirs has none. A puzzle or group
another team creates later picks up the link. Once a team's puzzle has a
link, another team's change never replaces it, so if you correct a link you shared, the
other teams keep the earlier one until they fix it.

### Keeping your tabs tidy

The extension reuses tabs you already have instead of opening duplicates:

- **Sheets:** opening a puzzle's sheet that is already open switches to the existing tab
  and closes the duplicate (unless it is the only tab in its window). A link to the hunt's
  own spreadsheet (Reference, Meta Matching) does the same.
- **The hunt board:** a link to a hunt whose board is already open (from a Discord pin,
  say) is handed to that tab.
- **Puzzle pages,** on a hunt site you have allowed: the dashboard's **Puzzle page** icon
  switches to a tab in that window already on the page, and a new tab that duplicates an
  open puzzle page is folded into it.

On a hunt that keeps every puzzle as a tab of one spreadsheet, a new tab is closed only when
another tab is already on that puzzle's sheet. A link to a different puzzle opens in a new
tab as usual, so you can keep several puzzles open side by side.

**Close solved tabs** closes, for the hunt whose board you pressed it on:

- the sheets of solved puzzles, in a hunt with one spreadsheet per puzzle;
- in a hunt that keeps every puzzle as a tab of one spreadsheet, the tabs that are showing a
  solved puzzle's sheet when you press it (a tab you have since moved to another puzzle
  stays, and you always keep one tab of the spreadsheet);
- the hunt pages of solved puzzles that you opened from the dashboard (with **Open puzzle
  as a tab group** or the **Puzzle page** icon), even if you moved them to another window;
- on a hunt site you have allowed, solved puzzles' pages that you opened by hand as well,
  their answer-submission (solve) pages included.

Pages on sites you haven't allowed that you opened from Discord or the sheet stay open. A
window is never left empty, and a page you told the panel belongs to a different puzzle is
kept. So is a group's page, even when it is also a solved puzzle's.

### If you are in more than one hunt

The extension follows one hunt at a time for the whole browser: the hunt whose board you
last looked at (or the one you chose in the **Link this page to…** list). On that
hunt's own site only its chat is shown, and the unread list is that hunt's whenever your
tab isn't a puzzle of another. To switch hunts, open the other hunt's board.

### What the extension can see

- The **address** of your Google Sheets tabs, to work out which puzzle each is. It sends
  the sheet's id to the dashboard to look the puzzle up. If every tab says it isn't a
  puzzle (most likely in Firefox), open Options and click **Allow access to Google
  Sheets**.
- On hunt sites you have allowed, the **addresses** of your tabs there. They are matched
  to puzzles inside your browser and not sent anywhere.
- **Which puzzles are in front.** When a puzzle's sheet or page is the tab in front in one
  of your windows, the extension tells the dashboard which puzzle it is, so the board's
  **Person** count can show how many teammates are on it. It sends the puzzle, not the
  address.
- A page's address and title are sent to the dashboard when you ask to link it (the
  toolbar button, **Alt+Shift+L** or the right-click item, on a page that isn't a sheet or
  the dashboard: they are sent to build the list of puzzles and groups, even if you then cancel) and
  when you correct a match with **Not this puzzle?**.

It never reads the contents of a sheet or a page. The full policy is the **Privacy** link
at the top of the dashboard.

---

## Metas and groups

### The idea

- A **group** is a set of puzzles that belong together: a round, usually. Each group has
  its own Discord category and a 6-character **code** (shown on the board, e.g. `SULXHX`).
- A group with a category of its own also has a **general chat**, named after it
  (`#plum-general`), for talk about the group as a whole. A meta has a second channel of
  its own, so talk about the meta stays apart. A puzzle made into a meta where it sits,
  inside another group's category, has only its own channel until it is
  [extracted](#discord-categories).
- Most groups have a **meta**: the puzzle that the others' answers go into. A puzzle that
  contributes its answer **feeds** the meta.
- A **capstone** is a meta fed by *information* rather than answers; puzzles **inform**
  it. A **runaround** is an end-of-hunt group.
- A plain **group** has no meta puzzle at all: just a place to keep related puzzles.

In Discord's channel list a leading emoji marks each kind: 🧩 a metapuzzle, 🧩🧩 a meta
whose feeders are themselves metas, 👑 a capstone, 🏃 a runaround. Ordinary puzzles have
none.

A puzzle can feed more than one meta, and a puzzle with several answers can send each one
to a different meta.

None of this has to be right first time. A round can start life as a plain group and
become a metapuzzle, a capstone or a runaround once you know what it is, and any puzzle
in it can be made its meta: see [How a hunt goes](#how-a-hunt-goes).

### Putting a puzzle in a group

- **When you create it:** pick the group under **Meta** in the **New puzzle** dialog.
- **Afterwards:** use the [Matching view](#the-matching-view): tap the puzzle, then tap
  its meta, or the plain group it belongs in. Metas of metas are listed there too.
  Capstones and runarounds are not: to put a puzzle in one, an organiser drags its card in
  [Arrange](#the-arrange-board), or anyone can use the commands under
  [Tagging and placing answers](#tagging-and-placing-answers).

Creating groups is for organisers: see [Creating a group](#creating-a-group).

### Which answer feeds which meta

Each of a puzzle's answers is **placed** on the metas it feeds. A meta's roll-up table has
one row for each answer placed on it. Most of the time you never think about it:

- A puzzle that feeds **one** meta: every answer is placed there as it comes in.
- Tagging a puzzle that already has answers places them on that meta: all of them for a
  puzzle with one answer; for a puzzle with several, the ones not already on another meta
  and not marked as feeding nothing. **Move to** (or `!feeds_only`) brings every answer.
- A puzzle that feeds **several** metas (or none): a new answer is left unassigned until
  someone places it. This goes for a puzzle with a single answer too.

> **Tagged to several metas before it was solved?** Its answer then waits as unassigned
> when it comes in, and reaches no roll-up until you say where it goes. This is deliberate:
> the bot can't know which meta an answer is for. Place it in the
> [Matching view](#the-matching-view): tap the answer, then the meta.

**Feeds nothing** is for answers that no meta uses. The answer (or the whole puzzle) stops
counting as unassigned but is not deleted. On a whole puzzle it also drops the puzzle's
tags to metas, moves its channel to the hunt's general area, and covers answers that arrive
later. A meta can be marked this way too: it stays its own group's meta (it stops feeding
itself, if it was) and its channel stays where it is.

When an answer is placed on a meta by hand, the meta's channel gets a line saying so
(`📌 #feeder's answer APPLE now feeds this meta.`).

### The Matching view

**Matching** is the dashboard's way of deciding which answer feeds which meta. Everyone
has it as a view of the hunt; organisers open the same panel from the **Matching** button
above the **Arrange** board, where it slides out beside the board.

![Matching](img/userguide/14-matching.png)

It lists one row per answer (and, under **Unsolved puzzles**, one for each puzzle with no
answer yet) beside a table of metas showing how many answers each has
(**Assigned**), expects (**Expect**) and still needs (**Need**).

- **Two taps.** Tap a row, then tap the meta it belongs to. It is applied at once, and a
  small **Undo** appears for a few seconds.
- **Fill mode.** Tap a meta first, then tap rows one after another to put each of them
  there. Press **Done** or Escape to leave fill mode.

  ![Filling The Midway: red rows are already on it, green ones can be added](img/userguide/14c-matching-fill.png)
- **More than one meta.** Once a row is on a meta, its **⋯** menu (or right-click, or a
  long press) has **Also feeds…** for an answer that two metas use.
- **Taking it off a meta.** With a row selected, the metas it is already on show red. Tap a
  red one and confirm to take it off that meta; tapping a green one moves it there instead.
  In fill mode, rows already on the meta show red the same way. Once none of a puzzle's
  answers is on a meta, the puzzle leaves it.

  ![A selected answer: red is the meta it is on, green the places it can go](img/userguide/14b-matching-selected.png)
- **Groups with no meta** are listed under the metas, with the number of puzzles in each. A
  puzzle in one is not unassigned. Tap a row, then the group, to put the whole puzzle in it
  (every answer it has), or tap the group first and fill it. If the puzzle is in another such
  group already it moves; tapping the group it is in takes it out, after asking. Putting an
  answer on a meta later leaves the puzzle in its group.
- **Other targets.** Under those, **Feeds nothing** marks an answer as used by no
  meta, and **Back to unassigned** takes a placement away.
- **Finding things.** The list starts on what is still **Unassigned**; the **All** and
  **Feeds nothing** chips show the rest. **Find a puzzle or answer** searches the rows;
  click a column heading to sort, and a meta's **Assigned** count to see just its
  answers. While a meta or group is selected, what is already on it is listed first (under
  **All**), so it is easy to take off; a row you tap stays where it is until you finish.
- **Metas' own answers.** A meta's answer is an answer like any other: it is
  **Unassigned** until you place it (on a metameta, or on its own meta to make it feed
  itself) or mark it **Feeds nothing**, and an unsolved meta that feeds nothing yet is
  listed under *Unsolved puzzles* the same way. These rows carry a small **target** tag.
  **Show** starts on **Non-target puzzles**, which leaves them out; choose **Target
  puzzles** to see only them, or **All puzzles** for both. The **Unassigned** number at the
  top follows it. A list opened from a meta's **Assigned** count, or under **Feeds
  nothing**, always shows every row.
- **Which metas are listed.** Every meta that takes feeding answers, metametas included.
  The coloured bar at the left of each row is the same colour as its card on the board,
  and a metameta says so under its name. Capstones and runarounds are not listed: they
  are tagged differently and take no count.
- **Expected counts.** Type the number of answers a meta takes in its **Expect** cell (a
  trailing `?` marks it as a guess). **Need** then counts down as answers arrive.
- **The over-fill question.** If a meta's count is definite and a placement would take it
  over, you are asked first ("Over the expected count… **Place anyway**"). Guesses and
  unknown counts never ask, and placing anyway leaves the expected count alone.
- **Moving a solved puzzle.** Moving an answer of a finished puzzle to another meta can
  move the puzzle's Discord channel too. Undo puts the answer back but leaves the channel
  where it now is.

On a phone the view has **Answers** and **Metas** tabs, and tapping an answer brings up
the list of metas to place it on.

The same numbers appear on the hunt's [Meta Matching tab](#the-meta-matching-tab) in the
spreadsheet, which is the place to leave your own notes.

*From Discord:* `!feeds CODE` in the puzzle's channel tags it to a meta; `!feeds CODE
ANSWER` places one answer. The full set is under
[Tagging and placing answers](#tagging-and-placing-answers).

---

## Puzzles with minis

A puzzle can hold **minis**: small puzzles that each want their own sheet and answer but not
their own channel. A puzzle becomes a puzzle with minis the moment it gets its first mini;
there is nothing to switch on first. (The team calls this a *minimeta*, and the board badge
says `MINIMETA`.) On the
board, such a puzzle shows the badge and a solved-count (e.g. `2/5`).

![A puzzle with minis](img/userguide/10-minimeta-board.png)

### Adding and solving minis

Click the puzzle's row to show its minis: a numbered list with each mini's answer once it
is solved. There you can:

- **add a mini:** type a name in the box under the list and press Enter (or **Add mini**);
  **Add several at once** takes one name per line;
- **solve a mini:** click its green tick and enter the answer in the
  [solve window](#the-solve-window). A mini can take several answers: the window has
  **Expected answers** for it, as for any puzzle;
- **change a solved mini's answer, or unsolve it:** click its red cross, then the pencil on
  the answer (or **Mark unsolved**);
- **open a mini's drawer:** click its name or its **Notes** icon. It is the ordinary
  [puzzle drawer](#the-puzzle-drawer), headed with the puzzle's name and then the mini's:
  status, priority, type, link, images, extra sheets and notes. A mini has no voice
  channel of its own, and the Puzzle Chat buttons are on its puzzle.
- **rename a mini** (organisers): open its drawer and click its name at the top;
- **delete a mini** (organisers): **Delete puzzle…** at the bottom of its drawer.

**From the puzzle's drawer:** a puzzle's [drawer](#the-puzzle-drawer) has a **Minis** row:
"2 of 5 solved" (or "No minis"), and **Add mini**, which asks for a name. Organisers with
minis to remove also get **Delete all minis…**: type the puzzle's name to confirm. The
puzzle goes back to an ordinary one, and if it is a group's meta, capstone or runaround
it stays one, with its roll-up table.

*From Discord,* in the puzzle's channel (any puzzle's):

```
!add_mini Mini Name     (adds a mini: a thread + its own sheet; makes the puzzle one with minis)
!add_mini One, Two      (adds several: the bot shows the list and asks before making them)
!list_minis             (numbered list with solve state)
!solve_mini 2 ANSWER    (as !solve: a mini with several answers asks about a short count)
!unsolve_mini 2
!answers 2              (in the mini's thread: it takes two answers)
!ps ANSWER              (in the mini's thread: a partial answer)
!change_solution NEW    (in the mini's thread: fix its answer)
!rename_puzzle New Name (organisers; in the mini's thread)
!delete_mini 2          (organisers; or with no number in the mini's thread)
!delete_minis           (organisers; deletes every mini of the puzzle)
```

In a mini's thread, `!p name` asks
whether you meant a new mini of the puzzle or a puzzle in its group, with **New mini**,
**Puzzle in the group** and **Cancel**.

### Where a mini's sheet is

Each mini gets its own sheet and a thread in the puzzle's Discord channel, and its answer
goes on the puzzle's roll-up table as it is solved. A mini's own answers show only there
and in its own answers box.

A puzzle and its minis stay together. A mini's sheet is a tab right beside its puzzle's:
the puzzle's own tab first, then its matching tab if it has [given answers](#given-answers),
then the minis still unsolved, then the solved ones. Solving a mini turns its tab green and
drops it to the end of that group of tabs; it does not go anywhere else. When the *puzzle*
is solved, all of its tabs go together, the unsolved minis included, and they come back
together if it is unsolved. So you never have to hunt for one of a puzzle's minis: they are
wherever the puzzle is. (In a hunt with one spreadsheet per puzzle that is the puzzle's own
file; in a tabs hunt with a solved-puzzles spreadsheet, the puzzle moves there 15 minutes
after it is solved, and the minis follow a few seconds after it moves.)

### A puzzle with minis in a group

A puzzle with minis can be made a group's meta, capstone or runaround, either way:
**Convert to meta** (or capstone, runaround) on its card, or **Make this the meta** in the
group's column. Its minis follow it. A mini can't be made one, or tagged into a group.

**Counts:** when such a puzzle is a group's target, **Expect**, **Assigned** and **Need**
count its minis along with the feeders. Expect is worked out from the minis and feeders
unless you set it by hand; it can't be set below the minis' own total (you're told how
many), and a hand-set value keeps its margin as minis come and go. A mini's answers still
to come count as on their way, so **Need** is 0 once every mini is known. The badge counts
minis and feeders together.

### Given answers

Some puzzles hand you a list of answers to sort onto its minis. Keep that list in the
puzzle's [drawer](#the-puzzle-drawer), in a **Given answers** section (below Minis, above
Images). They are not the puzzle's own answers: they never solve it or show in its answers.
Sorting them means putting each one on the mini it belongs to, so you can see which mini
still needs answers.

<img src="img/userguide/10b-given-answers.png" alt="The Given answers section of a puzzle's drawer" width="440">

**Keeping the list.**

- **add some:** click **Add given answers** (or **Add more** once there are some), paste
  the list, one per line or separated by commas, and click **Add**. If any are already on
  the list or repeated, you're asked: **Add all**, **Add without duplicates** or **Cancel**;
- **change or remove one:** click its chip, then **Edit** or **Remove**.

A mini has no given answers of its own: the section shows on the puzzle only.

*From Discord:* `!add_given ARIEL, BAKER, CAROL` in the puzzle's channel (not a mini's
thread); `!given` (or `!givens`) lists them; `!edit_given ARIEL = ARIEL B` or
`!edit_given 3 = ARIEL B` changes one; `!remove_given ARIEL` or `!remove_given 2` removes one.

### Sorting given answers onto minis

Once the puzzle has given answers and at least one mini, the **Given answers** section
shows a **Sort onto minis**
button. (With given answers but no minis it says *Add minis to sort these onto.* instead. On an archived hunt the button is not shown at all.) Click
the button to open a **Matching: Puzzle name** window with two tables side by side: the given
answers on the left, the minis on the right. On a phone the window fills the screen and the two
tables are two tabs, **Answers** and **Minis**.

![Sorting given answers onto minis: LANTERN is picked, and the minis it can go on are green](img/userguide/10c-given-sorting.png)

At the top are two counts. **Still needed** adds up what the minis still need (a mini with too
many does not take anything off it). **Unplaced** counts the given answers that are neither on a
mini nor marked as feeding nothing. A line beside them always says what the next tap does.

The answers table starts on **Unplaced**, so it only shows what is left to do. The chips above it
switch to **All** or **Feeds nothing**, and the box *Find a given answer* narrows it by text. Each
answer shows its length (spaces not counted) and the minis it is on. Click a heading (Answer, Len
or On) to sort by it, again to reverse it, and a third time to go back to the order the answers were
given in. While a mini is selected, the answers already on it are listed first under **All**. The minis table shows, for each
mini, how many are **Assigned**, the count it **Expect**s and what it still **Need**s. Under the minis
are two extra rows: **Feeds nothing**, and, while an answer that is placed or marked is selected,
**Back to unplaced**.

You work it by tapping, never dragging:

- **Put an answer on a mini:** tap the answer, then the mini. An answer that is on no mini goes on
  that one. An answer that is already on other minis *moves* to that mini alone. Tap the answer
  again to let go of it, or tap another answer to pick that one instead.
- **Fill one mini:** tap the mini first. The window says *Filling Mini name*, and each answer you
  tap is added to it, or taken off if it was already on it. Click **Done** (or tap the mini again)
  to stop.
- **Put an answer on a second mini:** click the **⋯** at the end of its row and choose **Also on…**,
  then the mini. The same menu has **Take off Mini name** for each mini it is on, and **Edit** and
  **Remove** for the answer itself.
- **Feeds nothing:** tap the answer, then the **Feeds nothing** row, if it belongs on no mini.
  **Back to unplaced** undoes that, or takes a placed answer off all its minis.
- **Set how many a mini expects:** tap the number in its **Expect** column, type it and press
  Enter. `2` is a count you are sure of; `2?` is a guess; leave it empty to forget it. It must be
  from 1 to 200.
- **Too many:** if you put an answer on a mini that has a confirmed count and is already full, you
  are asked first (**Place anyway**). A guess, or no count, never asks.

On a phone, tap an answer and a panel slides up from the bottom listing the minis, *Feeds nothing*
and (when it applies) *Back to unplaced*. Choose one to place the answer. Closing the panel lets
go of the answer.

Press Escape to let go of a selected answer; press it again, with nothing selected, to close the
window.

What you do shows on screen at once and is saved in the background, and it stays put however fast
you tap. If a save fails, the row goes back as it was and a red message says why. Every change
reaches everyone else's open dashboard, and the sheet's matching tab and the minis' own tables
follow a few seconds later; the window does not wait for them. Sorting a long list in a hurry is about the heaviest thing you can ask of the server, so go at
a steady pace on a big hunt.

The window has **Open matching tab** (the sheet's tab, in a new browser tab) and, for organisers,
**Rebuild tab**, which repairs the sheet's tab as `!rebuild_matching` does (see below).

*From Discord:* type these in the puzzle's channel. Name the mini by its name or its number
(`!list_minis` shows the numbers), then the given answer, spelled as it is on the list:

- `!feeds Oxtail ARIEL` puts ARIEL on Oxtail. One answer can be on several minis.
- `!feeds_only Oxtail ARIEL` puts it on Oxtail and takes it off every other mini.
- `!remove_from Oxtail ARIEL` takes it off Oxtail.
- `!feeds_nothing CAROL` says CAROL belongs on no mini; `!feeds_something CAROL` undoes that.
  If CAROL is also one of the puzzle's own answers, the bot asks which one you mean.
- `!given` lists the answers and shows where each is placed.
- If the same answer is on the list twice (you chose **Add all**), Discord cannot tell which
  one you mean, since it names a given answer by its text. The bot says so and changes
  nothing: place that one from the dashboard window, or take the extra off the list with
  `!remove_given` and its number from `!given`.
- In a mini's own thread, `!feeders 4` says how many given answers that mini expects
  (`!feeders 4?` for a guess, `!feeders clear` to forget it, `!feeders` to see where it
  stands). If you put more on it than a confirmed count, the bot warns you.

Putting an answer on a mini sends no message and does not touch the puzzle itself; it only
updates the puzzle's matching tab and that mini's own table (both below). Deleting a mini takes its given answers back off it;
they stay on the list. The dashboard window and the Discord commands do the same thing and can be
mixed freely.

### The matching tab

This section and the next say what the bot keeps in the spreadsheet; you don't need them to
sort answers.

A puzzle that holds given answers gets its own sheet tab for sorting them,
called **Matching (Puzzle name)**. It sits right after the puzzle's own tab, before its minis'
tabs, in the same spreadsheet. You do not make it: it appears a few seconds after the first given answer is added, and the bot keeps
it up to date from then on. It has two tables, one above the other:

- **Minis** (top): one row per mini. *Mini* is its name, a link to its tab; *Answer* is its answer
  once it is solved; *Assigned* is how many given answers are on it; *Expected* is the count set
  with `!feeders` (`4?` if that was a guess); *Need* is Expected minus Assigned (blank until there
  is an Expected, negative when there are too many).
- **Given answers** (bottom): one row per given answer, in the order of the list. *Length* counts
  the letters (spaces are not counted). *Assigned to* names the minis it is on, or says
  **Feeds nothing**; blank means it is not placed yet.

A row that is placed turns grey and italic. It is never removed, so the list stays complete.
At the top of the tab, **Answers still needed:** adds up the minis that still need answers (a mini
with too many does not take anything off it), and **Unplaced:** counts the given answers that are
neither on a mini nor marked as feeding nothing.

The **Notes** column at the end of each table is yours: a note stays beside its row when answers
are placed, moved, edited, added or removed. You can add your own columns, but only **after**
Notes, never between the bot's columns.

To see only the unplaced answers, filter **Assigned to** by condition, then **Is empty** (do not
tick Blanks). If a filter hides an unplaced row (an answer was taken off its last mini while the
filter was on), a warning appears at the top right of the tab: turn the filter off and on again.

The tab follows the puzzle: when you rename the puzzle its title follows, when the puzzle is solved
it moves with the puzzle's own tab, and it comes back if the puzzle is unsolved. It stays, with
every row, when everything is placed. Please do not rename its two tables (the bot finds them by
name; one it cannot find is not updated). It cannot be removed, from Discord or from the dashboard:
it goes when its puzzle is deleted. If you delete the tab by hand the bot makes a new one at the
next change, without your notes.

The bot updates the tab in the background, a few seconds after each change. If it ever looks out of
date, make another change or ask an organiser to type `!rebuild_matching` in the puzzle's channel (or
to click **Rebuild tab** in the puzzle's sorting window). If something is in the way, the reply
(a yellow message on the dashboard) says which table and what to do: usually to rename a table
back to the name it gives, or to delete the tab so that it is made again (notes typed on it are
lost). The same rebuild repairs the minis' own tables.

### Each mini's own table

The answers sorted onto a mini also appear on that mini's own tab, so
whoever is working the mini has them in front of them. Under the header there is a small table:

- **Answer**: each given answer placed on this mini, in the order of the puzzle's list;
- **Length**: its letters, spaces not counted;
- **Notes**: yours. A note stays beside its answer, and goes with it if the answer is taken off.

The bot keeps it in step as answers are placed, moved and taken off, on the dashboard or in
Discord. A new answer goes in at its place in the list, and what is below moves down; an answer on
two minis is in both tables. The table stays when the mini has nothing on it.

The table sits in a few columns of its own at the left of the tab, with your working space to the
right of it, exactly as a meta's roll-up table does. The grey cells underneath it, in those
columns, are the bot's: rows move up and down there as answers come and go, so keep your own work
to the right. If the table is renamed the bot renames it back at the next change; don't
rename or move its Answer, Length and Notes columns.

A mini is given its table when its puzzle has given answers:

- a mini made *after* the given answers were added has the table from the start;
- a mini that already existed gets it when the first given answers are added. Its tab gains the
  columns at the left at that moment, and whatever was already typed there moves four columns to
  the right, formulas and all. It happens once. To avoid it, add the given answers before making
  the minis.

A puzzle with no given answers leaves its minis' tabs as they are.

---

## Evidence

The **Evidence** view is the hunt-wide clue log: every fact, observation and picture the
team has recorded, with where it came from (its **source**) and which puzzle it helps (its
**target**). It mirrors the Evidence tab in the hunt's spreadsheet.

![Evidence](img/userguide/06-evidence.png)

### Logging a clue

In the row of boxes above the table, pick the **Source** (the puzzle or hunt sheet the
clue came from), type the clue in *Log a clue…* and click **Log clue** (or press
**Ctrl/⌘+Enter**). Notes can run to **several lines**: Enter starts a new line.

**Clues can be pictures.** Pick a file in the *Image (or paste)* box, or simply **paste a
screenshot** — the usual way you'll capture a chunk of a puzzle. A clue can be an image
with no text at all.

- **Extract text** runs the image through text recognition and offers the result for the
  note, so you don't retype a wall of letters. It asks before replacing anything you have
  already typed. It is a machine reading a picture: expect to correct it.
  A clue already logged with a picture, here or with `!clue`, has its own **Extract text**
  under the thumbnail, with the same rule: an empty note is filled, a note with text is
  only replaced once you say so.
- **Click a clue's thumbnail** to open it full-screen and
  [mark it up](#marking-up-an-image).

*From Discord:* `!clue some fact` in a puzzle's channel logs it against that puzzle
(attach an image to log a picture); `!clues "multi word one" second third` logs several.
Outside a puzzle channel, `!clue` logs a hunt-wide fact with no source puzzle.

### Finding and fixing clues

- The **All sources** and **All targets** dropdowns and **Search note text…** narrow the
  table; click a column heading to sort. The dropdowns also offer **No source** and
  **Unassigned** when there are clues like that.
- **Click a note** to edit it: clicking away or **Ctrl/⌘+Enter** saves, **Escape** cancels
  (Enter alone starts a new line). **Assign target…** on a row says which puzzle the clue is
  *for*, once you know.
- **Replace** swaps the picture while keeping the note, the target and the row's place in
  the table — for when someone produces a clearer scan of the same thing. You can also
  click the image cell and paste. **Add image** gives a text-only clue a picture. The old picture is kept for a while, not deleted
  straight away (see [Maintenance](#maintenance)).
- The bin deletes a clue, after a confirmation. That can't be undone.

The **Source** column says where a clue came from: a puzzle, a sheet, or a **canvas**
region, so a clue carved off a hunt sheet still says which part of which sheet it was.

### Marking clues as used

Once a clue has done its job it is clutter, so the Evidence view hides **used** clues. A
clue counts as used once the puzzle it is assigned to is **solved**, so solving a meta
tidies its clues away by itself. Unsolving the puzzle brings them back.

You can also decide for yourself, for anyone on the team: each row's tick button marks the
clue **used** (it disappears) or **not used** (it stays, even when its puzzle is solved).
A clue you have marked shows a second button, a curved arrow (**Follow puzzle solved**),
to hand the decision back to the puzzle. A clue with no target puzzle is only used if someone marks it.

Switch on **Show used** above the table to see used clues again, dimmed. Hiding is only
for this table: used clues still appear in their puzzle's image strip, in the
[overlay](#overlaying-images) chooser and in the meta's roll-up, and nothing is deleted.

---

## Images

The dashboard holds pictures as well as text: a puzzle's own images in its drawer, clue
pictures in Evidence, and, for hunts that hand out one huge sheet, a shared canvas to cut
it up on.

### A puzzle's images

The drawer's **Images** strip holds the puzzle as a picture, rather than clues about it.
Three things put an image there:

- adding one yourself: click the **+** tile, or just **paste a screenshot** anywhere in
  the open drawer;
- drawing a box round the puzzle on a [canvas](#canvas) and linking it as that puzzle,
  which crops that part of the sheet automatically;
- logging a picture clue about the puzzle: it appears in the strip with an *Evidence*
  badge;
- a picture clue from somewhere else that is **assigned to** this puzzle (its target):
  it appears with the *Evidence* badge too, and hovering over it says where it came from
  ("Evidence from Feeder Two"). It has no remove button here, because removing it would
  delete another puzzle's clue; manage it in [Evidence](#evidence).

Click any of them to open it full-screen and mark it up. Drag the thumbnails to reorder
them — useful when a puzzle is spread across several bits of a sheet and you want them in
reading order.

Removing an image that came from a canvas only takes it off the puzzle; the region stays
on the canvas, and the image comes back the next time that region's link changes.
Removing an *Evidence* picture deletes the clue. A picture nothing points at any more
isn't deleted straight away: there is a day's grace to put it back before an organiser's
clean-up reclaims it (see [Maintenance](#maintenance)).

The puzzle's pictures are also listed in its pinned message in Discord, each as a link
that opens it on the dashboard.

### Marking up an image

Any image the dashboard holds — a clue's picture, or a puzzle's own picture in the drawer
— can be drawn on. Click its thumbnail to open it full-screen.

![Marking up an image](img/userguide/12-markup.png)

The tools are what you would expect: **Pen**, **Line**, **Arrow**, **Highlight**,
**Text** and **Erase**, plus a colour and a size. Some details worth knowing:

- Hold **Shift** while drawing with the pen or highlighter to snap the stroke straight.
- The **size** slider sets line thickness, text size, and how wide the eraser bites.
- **Text**: click where you want it, type, then **Ctrl/⌘+Enter**.
- You can draw in the blank margin around the picture, for notes beside it.
- **Zoom and pan** work the same here and in the [overlay](#overlaying-images). **Ctrl+scroll**
  (or a trackpad pinch) zooms about the pointer; so do the **+** and **−** buttons.
  **Fit** (key **F**) returns to the whole picture. The plain scroll wheel pans, and
  **Shift+scroll** pans sideways. To pan by dragging, hold **Space**, **Ctrl** or the
  middle button while you drag; the **Pan** button does the same without a key. You can
  zoom out to half of Fit and in to 8×.
- **Erase** is a circle, shown around the pointer: it takes every mark it touches, and
  you can drag it across several. Make it bigger or smaller with the size slider.
- **Undo** (**Ctrl/⌘+Z**) removes what you just drew, most recent first.
- **Save** closes the image. Marks are saved as you draw them, so nothing is lost if you
  close it another way.

**Move** (key **7**) drags any mark to a new place; with Move selected, **double-click** a
text mark to change its wording (clear it to delete it). **Stamp** (key **8**) places
logic-puzzle symbols centred where you click: white and black circles (Masyu, Hashi), a
shaded cell, a cross for ruling a cell out, a dot, a star (Star Battle) and a tick. Pick
the symbol from the row that appears beside the toolbar; the size slider sets its size
and the colour applies (the circles keep their white or black fill).

Keyboard shortcuts pick a tool by its position in the toolbar: **1** pen, **2** line,
**3** arrow, **4** highlight, **5** text, **6** erase, **7** move, **8** stamp. **Tab**
steps through the colours (**Shift+Tab** goes back), and the one you are drawing in is
ringed in the toolbar — so you can change colour without letting go of the mouse. All of
these are ignored while you are typing a text mark, so a "1" mid-word will not swap the
tool under you, and Tab indents as usual. Press **Escape** to close the image.

Markup is **shared and live**: two people can annotate the same image at once and each
sees the other's marks appear. It is also purely visual — a circle round an answer is not
a clue, and never turns into one. Marks belong to the image you drew them on, so ink on a
clue's picture does not appear on the puzzle's picture, even when the two came from the
same sheet.

### Jigsaw boards

When a puzzle is several screenshots that have to be fitted together, build the jigsaw
where the whole team can see it. Everyone sees the same board live, and anyone can come
back later and carry on.

**New jigsaw.** The **New jigsaw** button beside the puzzle's pictures asks for a board
colour (white, light grey or dark grey) and which of the puzzle's pictures to start with
(**Select all** ticks every one, including pictures from its evidence). **Create** makes a
plain board, adds it to the puzzle's pictures captioned "Jigsaw", lays the pieces out in a
grid on it, and opens it in mark-up.

**Add pieces.** Any picture opened in mark-up *from a puzzle's pictures* (including
evidence shown there) has an **Add pieces** button. Choose pictures (**Select all** ticks
them all) and each becomes a piece on that picture. It is not offered when mark-up is
opened from the hunt board or from the Evidence view. Add pieces keeps the pieces' sizes
relative to each other. On a board that already has pieces, a new batch keeps the board's
existing scale (the typical size of its pieces), so it may run past the screen: zoom out to see it all.
On an empty board it fits the batch to what is on screen, wherever you have zoomed to.

**Pieces from your computer.** Both dialogs also have a **From your computer** box: **Choose
files…**, **Choose a folder…** or **Choose a zip…** (or drop any of them onto the box). The
pictures are listed in filename order (`piece2` before `piece10`), ticked, and used as pieces
at their natural sizes relative to each other; they are *not* added to the puzzle's pictures.
Anything that is not a picture, or is over the upload limit, is left out, and the ones that
were refused are named once at the end. About 30 pieces at a time is comfortable.

**Keep their sizes / Same width for all.** Both dialogs offer this choice (the default is
**Keep their sizes**). **Same width for all** treats every picture in the batch as being as wide as the
widest one, so differently-sized screenshots of the same thing become pieces of one width.

![A jigsaw board with four pieces, one selected](img/userguide/27-jigsaw-board.png)

Clicking a see-through part of a piece (a transparent corner, say) reaches the piece beneath it, when a piece is solid there; with nothing solid beneath, the click picks up the piece itself.

With the **Move** tool selected:

- **Drag** a piece to move it.
- The **corner** handles resize it, keeping its shape. The handle above it **rotates** it
  (hold **Shift** for 15° steps).
- Under a selected piece, **Lock** pins it where it is and **Remove** takes it off the
  board.
- When pieces overlap, **Forward** and **Backward** (the chevron buttons beside Lock) move the
  selected piece past the next piece it overlaps, and **To front** and **To back** put it above
  or below every piece; a locked piece keeps its place.
- **Several things at once:** **Shift+click** a piece, or a line, text or stamp, to add it to
  the selection (or take it out), or **drag a box** on empty board to select everything it
  touches (hold **Shift** to add to what is already selected). Drag any one of them and they
  all move together, keeping their layout, so the marks you drew on a piece go with it; locked
  pieces stay where they are. Under the group, **Lock all** locks its pieces (**Unlock all**
  when every one is locked) and **Remove** takes off the marks and the unlocked pieces.
  Resizing, rotating and stacking are for one piece at a time. A plain click on one piece of
  the group selects just that piece; a click on empty board, or **Esc**, lets them all go.

**The board grows to fit.** Drop a piece past the edge of the board and the board gets bigger
on that side to hold it, with some spare room, so the next piece can go further still. Nothing
on screen moves when it grows; press **Fit** (or **F**) to see the whole board again. Move the
pieces back in and the board shrinks back, never smaller than it started. A board can reach
about four times its own size in each direction. Lines, text and stamps can be drawn anywhere
on the grown board and in the band around it, and the board stays big enough to keep them. On a picture that is not a plain board (a photo with
pieces on it) the working area grows in the same way but the extra room is left grey.
**Post to Discord** and the thumbnail on the puzzle show the grown board.

A **locked** piece cannot be moved, resized, rotated or removed by anyone until somebody
unlocks it, so a piece you have fitted stays fitted. Pieces sit *under* lines, text and
stamps, and the **Erase** tool never touches them. **Undo** removes pieces you added, but
does not undo moving, resizing, rotating or locking. A piece keeps its picture stored even
if the picture is later removed from the puzzle. If its picture can no longer be loaded,
the piece shows "Image removed" and can still be removed. **Post to Discord** includes the
pieces.

A jigsaw board used as a picture in the [overlay](#overlaying-images) shows with its
pieces.

### Captions and posting to Discord

**Captions.** A picture can carry a caption, written in the same Discord formatting as
puzzle notes. Add or edit it with the pencil next to **Mark up** at the top of the
full-screen view (Enter for a new line, **Ctrl/⌘+Enter** to save, **Escape** to cancel).
The caption belongs to the picture, so it shows wherever that picture does: a thumbnail
with a caption has a small speech-bubble badge (hover for the caption), and the puzzle's
pinned message in Discord uses it to label the picture.

**Post to Discord** in the mark-up toolbar sends the picture, with your marks drawn on
it, to the puzzle's channel (or the hunt's channel, for a picture with no puzzle). Add a
message if you like; it starts with the caption.

### Overlaying images

The **Overlay** button in a puzzle's image strip (beside the **+** tile) lays pictures
over one another: stickers onto a map, a grid onto its solution, two versions of a picture
to spot the difference. It is a mouse-and-keyboard tool for a desktop browser.

![Overlaying images](img/userguide/17-overlay.png)

If the puzzle already has pictures, it opens on a chooser showing the puzzle's own images
and then the images on its evidence: clues taken from this puzzle, and picture clues from
other puzzles assigned to it (labelled "Evidence from …"). Pick one as the **background** and tick any others as
**layers**; a picture with mark-up offers **Include mark-up** (ticked by default), which
brings it in with its mark-up drawn on. **Select all** ticks every picture except the
background. **Start** opens the overlay with them; **Skip** starts empty. Either way you can add more
at any time: **paste** (Ctrl/⌘+V), drop files onto the window, or use **Add images**. The
first picture in is the background; every later one is a layer.

**Add images** opens the same kind of chooser as a jigsaw's **Add pieces**: tick any of the
puzzle's pictures to add as layers (one already in the overlay can be added again), and bring
pictures **from your computer** as files, a folder or a zip, chosen or dropped onto the box.
Pictures from your computer are listed in name order, each with a tick. They stay in the
overlay only; nothing joins the puzzle until **Save to puzzle**.

The background stays put. Each layer can be moved, resized, stretched, rotated, faded and
cropped:

- **Click** a layer to select it; click the same spot again to reach the layer underneath.
  **Tab** steps through the layers.
- **Drag** inside the box to move it. **Corner** handles resize it evenly, **side** handles
  stretch one way only, and the handle above the box **rotates** it (hold **Shift** for 15°
  steps).
- The panel on the right sets **opacity** and the **blend**: **Normal**, **Multiply**
  (white disappears, dark lines stay — for line art on a white page), **Screen** (black
  disappears) and **Difference** (where two pictures match, it goes black). It also has
  exact X, Y, width, height and rotation, **Flip horizontal**, **Crop**, **Reset
  transform**, **Use as background**, and **Copy size** / **Paste size** to make several
  layers the same width.
- **Crop** puts a frame on the layer: drag it to the part you want. **Apply crop** (or
  **Enter**) keeps it, **Cancel crop** (or **Escape**) drops it, and **Reset crop** brings
  the whole picture back.
- The **layer list** shows the stack, top first: drag to reorder, click the eye to hide a
  layer, **Shift+click** an eye to see that layer alone (and again to bring the rest back).
  The background is at the bottom of the list with an opacity slider of its own, for
  fading it under the layers.

Keys, when you are not typing in a field: **arrows** nudge (with **Shift**, further),
**+ / −** resize, **[ / ]** rotate, **0–9** set opacity (1 = 10% … 9 = 90%, 0 = 100%),
**H** hides or shows, **Delete** removes the layer, **F** fits the view, **Ctrl/⌘+Z**
undoes and **Ctrl/⌘+Shift+Z** redoes. **Escape** leaves crop mode, then deselects.

Zoom and pan work as they do in [mark-up](#marking-up-an-image): **Ctrl+scroll** or a
trackpad pinch zooms about the pointer, the **+ / − / Fit** buttons do the same, the plain
wheel pans (**Shift+wheel** sideways), and dragging with **Space** held, the middle button
or **Ctrl** pans. You can zoom from half of Fit to 8×. With a layer selected, the **+** and
**−** *keys* still resize the layer; the buttons zoom the view.

**Jigsaws.** To piece several pictures together, park them anywhere: layers can sit off the
background's edge, and **Fit** (**F**) zooms out far enough to show every visible piece.
Pictures assigned to the puzzle as clues are already in the chooser, so a jigsaw of clue
screenshots needs no copying and pasting.

When it looks right, **Copy** puts the result on the clipboard, **Save to puzzle** adds it
to the puzzle's images, and **Download** saves a file. The result grows to take in layers
that hang over the background's edge, hidden layers are left out, and small layers are
kept sharp. **Save to puzzle** keeps the text as sharp as the upload limit allows: if the
picture is too big as a PNG (photos usually are), it is saved as a high-quality JPEG at full
sharpness; only if that is still too big is it saved a little less sharp, and the notice
says so. If nothing fits, it says so straight away; **Download** always gives the full PNG.
The arrangement itself is not kept: closing the tool asks first if you have unsaved changes.

### Canvas

Some hunts hand you one enormous image — an extravaganza sheet with forty puzzles printed
on it — rather than a puzzle per page. The **Canvas** view is for those.

The view is **off for new hunts**, since most hunts never need it. An organiser turns it
on from the hunt's **Manage** view (**Canvas view**, under **Advanced**). Turning it off
hides the view; any canvases are kept and come back when it is turned on.

An organiser uploads the image, and then anyone on the team can draw boxes round the
puzzles on it. Pan by dragging, zoom with **Ctrl+scroll** or the zoom buttons; large
sheets are served in tiles, so a 14,000-pixel-wide sheet stays usable.

![Canvas](img/userguide/11-canvas.png)

Click **Draw a region** and drag a box round something. Under **Link to a puzzle** you
then say what it is:

- **No puzzle** — just a box for now. Perfectly reasonable while you are still working
  out what is on the sheet. Link it later by reopening it.
- **Existing puzzle** — pick the puzzle, then its **Role**. **Informs**, which it starts
  on, means it is a *clue for* that puzzle: it becomes a row in the Evidence log, carrying
  the cropped picture with it. **Locates** means this part of the picture *is* that puzzle,
  and its picture appears on the puzzle in the drawer, ready to work on. Pick **Locates**
  when you want the picture on the puzzle itself.
- **Create a new puzzle** — name it and choose its group in one go; the bot makes the
  channel and the sheet as usual. It has the same **Role** choice, also starting on
  **Informs**.

**Extract text** works here too, reading whatever is inside the box.

Boxes are tinted by their puzzle's status, so a glance at the sheet shows what is solved,
in progress, stuck, or not started. Hovering a box lights up every other box belonging to
the same puzzle, and the toolbar's puzzle picker pins that highlight while you hunt around
a busy sheet for the rest of it. Boxes are shared: everyone sees them as they are drawn.

*From Discord:* `!canvas` links to this view and lists the hunt's canvases (or says the
view is off); organisers can use `!canvas on` and `!canvas off`.

---

## Google Sheets

The bot makes and looks after the hunt's spreadsheets. You only ever need the links on the
dashboard, but it helps to know what it writes where, and which parts are yours.

This page is about how it works, not what to click. Where a hunt keeps its sheets is its
**mode**, which an admin chooses: a spreadsheet for each group (what a new hunt starts
with), a spreadsheet for each puzzle, or every puzzle a tab in one spreadsheet. Whichever
it is, a puzzle's **Spreadsheet** icon opens its sheet, its drawer says where that sheet
is, and a group's **Group file** link on the board opens the group's spreadsheet.

### Groups mode: one spreadsheet per group

A new hunt starts in this mode: **one spreadsheet per group**, with each of the group's
puzzles a tab in it. It gives a short tab bar holding just that group's puzzles, and
ordinary formulas between a target puzzle and the puzzles that feed it.

- The hunt gets a Drive folder named after it, with a **Solved** subfolder, and a
  `<hunt> Reference` spreadsheet in it for what belongs to the whole hunt: REFERENCE, Meta
  Matching, Evidence and any hunt working sheets.
- A group gets its spreadsheet when it is made. A group with a target puzzle: the target
  gets a spreadsheet of its own, which is the group's file. A group with no target gets a
  spreadsheet with one tab, a notes tab named after the group, which stays first.
- The spreadsheet has the group's name, so that is what its browser tab says. If the
  target puzzle has the same name, it says what kind of group it is as well: "Plum's Meta
  Sheet", "Cedar's Capstone Sheet". One that several groups share has their names ("Plum
  and Big Top"). Within a few seconds it follows a rename or a change of type.
- When you make a group with a target you can put the target's sheet in **another group's
  spreadsheet** instead, so a cluster of groups is one file: in the dashboard's new-group
  dialog, **Its target puzzle's sheet**; from Discord, `!mp Big Top sheet=Plum`. The new
  group still gets its own Discord category.
- Making an existing puzzle a target leaves its sheet where it is. If it is in a group's
  spreadsheet, the new group shares that spreadsheet.
- In a spreadsheet that holds several groups, the target puzzles' tabs are kept together
  at the far left.
- A puzzle made in a group is a tab in the group's file. A puzzle made outside any group is
  a tab in the hunt's **Reference spreadsheet**, beside the other puzzles still waiting for
  a group. An admin can change that in the hunt's **Manage** view (Sheets, **Puzzles with
  no group share the Reference spreadsheet**) so that each gets a spreadsheet of its own
  instead; from Discord, `!update_settings shared_unassigned_sheet off`.
- If a puzzle that is a tab in the Reference spreadsheet is made a group's target, its tab
  stays there, and puzzles made in that group join it in the Reference spreadsheet. To give
  the group a spreadsheet of its own, use **Extract to own category…** and tick **Give it
  a spreadsheet of its own too** in the dialog (left unticked, the group gets the new
  category and no sheet moves). `!extract_target_to_category` asks the same with two
  buttons, **Give it its own spreadsheet** and **Leave its sheet where it is**. The target's
  tab moves into a new file and its link changes that once.
- The first time a puzzle with no group is given a target to feed, its sheet becomes a tab
  in that group's file, and **its link changes that one time**. That is so however the tag
  is made (Move to meta, dragged onto a group in Arrange, or **Add**): the puzzle's first
  feed tag gives it its home, so its Discord channel moves into the group's category and
  its sheet follows the channel. After that it stays put, whatever it is tagged onto later:
  adding a second target moves nothing, and an informs tag never moves anything.
- Removing a puzzle's last feed tag sends its sheet back to where puzzles with no group
  live (the Reference spreadsheet, or a file of its own), unless it still has another tag
  into a group of the file it is in. So does deleting its group and keeping its puzzles,
  or converting the group's target back to an ordinary puzzle.
- A solved puzzle's tab turns green and goes to the end of its file. A puzzle and its minis
  stay together: solving a mini turns its tab green where it is, and the whole set goes to
  the end when the puzzle itself is solved.
- The file moves to the **Solved** folder when every group in it has a solved target
  puzzle, and back if one is unsolved. Its link does not change.

### Files mode: one spreadsheet per puzzle

An admin can choose to give every puzzle its own Google spreadsheet instead. What goes
where:

- The hunt gets a Drive folder named after it, with a **Solved** subfolder, and a
  `<hunt> Reference` spreadsheet in the folder. The Reference spreadsheet holds REFERENCE,
  Meta Matching, Evidence and any hunt working sheets, but not the roll-ups: a meta's or
  a puzzle with minis' roll-up table lives in that puzzle's own file.
- Each puzzle is its own file in the folder, named after the puzzle. Minis are tabs in
  their puzzle's file, and extra sheets are tabs in their puzzle's file.
- A tab you add to a puzzle's file by hand in Google Sheets becomes one of its extra
  sheets within about five minutes, listed in the drawer and the pinned message (in a
  file with minis, it belongs to the puzzle, not a mini). Renaming or deleting an extra sheet's tab
  in Google Sheets is followed the same way.
- A tab added by hand stays yours: the bot never writes in it. It only turns the tab green
  when the puzzle is solved (and back when unsolved). Removing it from the list leaves the
  tab in the file, and the bot doesn't list it again.
- Solving a puzzle moves its file into the **Solved** folder; unsolving moves it back. The
  file keeps its link either way.
- If a file ends up in the wrong folder, is misnamed, or goes missing, an organiser's
  **Reconcile** repairs it (see [Maintenance](#maintenance)): it moves or renames a live
  file and only recreates one that is really gone. Stray files in the folders are listed,
  never deleted.

### Tabs mode: one spreadsheet for the whole hunt

The oldest arrangement keeps the whole hunt in one spreadsheet, with a tab per puzzle; an
admin chooses it when creating the hunt. A tabs hunt can also have a second,
**solved puzzles** spreadsheet that solved puzzles' tabs move to, which keeps the main one
fast. A solved puzzle's tab turns green and goes to the end of the main spreadsheet straight
away, its minis' tabs with it, and moves to the solved-puzzles spreadsheet **15 minutes
later**, so anyone still working in it keeps a working link for that time. The move gives
the tab a new link; the dashboard and the pinned message in the puzzle's channel always
have the current one, and with Puzzle Chat a browser tab open on the sheet is sent on to
its new place (and back again if the puzzle is unsolved later).
Unsolving the puzzle before the 15 minutes are up cancels the move. A puzzle's tabs are kept side by side there as everywhere: its own tab, its matching
tab, then its minis. A solved mini stays beside its unsolved puzzle, and the whole group
moves to the solved-puzzles spreadsheet only when the puzzle itself is solved (see
[Puzzles with minis](#puzzles-with-minis)). A new puzzle's tab is never put in the middle
of another puzzle's group.

### Moving a sheet on purpose

In any hunt that has a Drive folder, an organiser can move sheets by hand:

- **Move sheet into a group's file…**, in a puzzle's drawer under Sheets
  (`!move_sheet_to <group>`): that puzzle's sheet, with its extra sheets and its minis'
  tabs, becomes tabs in the group's spreadsheet. If the group has no spreadsheet yet, its
  target puzzle's own file becomes it. The drawer offers this, and **Give it its own file
  again…**, only while the puzzle is unsolved.
- **Collect this group's sheets…**, in a group's `⋮` menu in Arrange
  (`!collect_sheets`), for a group that has a target puzzle: every puzzle in the group, solved ones included. It says how many
  links will change before it starts, moves them one at a time, and posts a summary in the
  hunt's general channel. New puzzles made in that group are tabs there from then on.
- **Give it its own file again…**, in the drawer (`!own_file`): undoes a move. It then stays
  in its own file. A group's target puzzle stays in its group's file.
- **Fold into another category…** carries sheets too when the group you fold into has a
  spreadsheet of its own; the dialog says how many. It carries the sheets that are in
  files of their own. Tick **Also move the N sheets already in another file** to bring
  those along as well.

Whenever a sheet moves, its link changes. The dashboard and the pinned message in the
puzzle's channel have the new link at once; the old place keeps a **Moved** note with the
new link for an hour (after that an old file is deleted; if the puzzle itself is deleted,
its note goes at once); and anyone with Puzzle Chat has an open tab sent on to the new
place. A bookmark to the old link is sent on too, as long as Puzzle Chat is installed.
When a tab leaves a spreadsheet that other puzzles share, Google Sheets itself shows you
the tab next to it for a moment before Puzzle Chat takes you on. The puzzle drawer says where each sheet is: "In a file of its
own", "In Plum's file", or "A tab in the hunt's spreadsheet".

### Changing the mode

An admin can change a hunt's mode at any time, in the hunt's **Manage** view (Sheets, **New
sheets**) or with `!sheet_mode tabs|files|groups`. The mode only decides what happens next:
every sheet that already exists stays where it is, with the same link. A tabs hunt switched
to one of the other modes keeps its puzzles as tabs, and they keep going to the
solved-puzzles spreadsheet if it has one. A solved-puzzles spreadsheet can only be turned on
while the mode is tabs.

### The top of a puzzle's sheet

The bot keeps a small header at the top of every puzzle sheet up to date:

- **Compact header** (the default): cell A1 is the puzzle's name, linked to its page; A2
  its status, or its answer once solved; A3 a **Feeds:** line linking to the sheets of the
  metas it feeds. A meta's sheet has its header in column B, as does a mini's once it has
  [its own table](#given-answers) of given answers, and extra sheets carry A1 and
  A2 only (not tabs added by hand, which the bot never writes in).
- **Full header:** the original labelled layout, with the **Feeds:** line under
  **Solution**.

Everything below and beside the header is yours. An admin picks the style per hunt; a
change applies only to puzzles created afterwards.

### Roll-up tables on a meta's sheet

A meta's sheet (and a puzzle with minis') has a table that gathers whatever feeds it: answers from
feeders, facts from puzzles that inform it. There is one row per placed answer, and each
puzzle's name links to its own sheet. The bot rewrites this table as answers arrive.

**Puzzles with several answers.** Each answer row is named with its place in the puzzle's
answers: "Hall of Mirrors (1 of 2)". While a puzzle is unsolved and nobody has confirmed how
many answers it has, the count allows for one more to come and is marked as a guess:
"(1 of 3?)", "(2 of 3?)".

**Answers still to come.** An unsolved puzzle tagged to a meta, with none of its answers
there yet, has a blank row waiting for one, named "(? of 3)" for a puzzle with several
answers. A solved puzzle with none of its answers on the meta has no row there.

**Pictures in the roll-up.** A clue's note goes in **Content**. The first time a clue
*with a picture* reaches the table, the bot adds an **Image** column straight after
Content, holding an "image" link that opens the picture; until then the table stays four
columns. When the column goes in, everything to its right moves one column right together
(your own columns and any work beside or below the table), so nothing comes apart. The
column then stays, even if the picture is later removed.

**Working notes on a roll-up:** add your own columns *inside* the table, to the right of
**Content** (or of **Image**, once there is one; right-click that column → *Insert 1
column right*), rather than typing in loose cells beside it. A column inside the table
belongs to its row, so your note stays with that puzzle as the bot updates the table. When
a puzzle leaves the table, its row (your columns included) is removed and the rows below
move up. Don't put columns between Source, Type, Content and Image: the bot rewrites
those columns, and anything inserted among them will be overwritten. Don't name a column
of your own "Image" directly after Content either: the bot would take it for its own.

**If someone renames a roll-up table,** from the small toolbar Google Sheets shows at its
top-left corner, the bot renames it back at the next refresh. It recognises its table by
where it sits and by its first column headings (Source, Type, Content), so don't move the
table and don't rename or reorder those columns. If both the table's name and one of those
headings have been changed, the bot no longer recognises it: the table stops updating and
the puzzle's row on the board shows a warning that says which headings to put back. Put
them back and the next refresh repairs it. Sorting, filtering and resizing columns are
fine. The Evidence table is looked after the same way.

### The Meta Matching tab

Each hunt has a **Meta Matching** tab, pinned far left, for deciding which feeder goes to
which meta. It shows the same thing as the dashboard's
[Matching view](#the-matching-view), in a form you can annotate. It holds two tables:
**Metas** on top (one row per meta, with how many answers it has, needs and is still
missing) and **Feeders** below it (one row per answer, or one row for a puzzle with no
answer yet). A feeder's **Assigned to** cell names the meta or metas it feeds, or, if it
feeds none, the plain group its puzzle is in; rows that are already assigned are greyed
rather than removed. Metas' own answers are rows too, and a metameta has a row in the Metas
table. A meta that is assigned nowhere says **Meta answer** under **Assigned to**.

**Count meta answers**, the tick box under the counts, says whether those **Meta answer**
rows are part of the **Unassigned** number. Untick it to leave them out, which greys them
too; tick it when the metas themselves need placing. Everyone on the sheet shares the box. A
tab made before the box existed gets it from an organiser's **Reconcile** (or
`!rebuild_matching`).

On a tab made from December 2026 on, a **Target of** column sits before Notes: it names
the group a puzzle is the meta of, and is blank for every other puzzle. Filter it by
condition **Is empty** (or **Is not empty**) to see only ordinary puzzles, or only metas.
A tab made before then does not have the column.

Row 1 shows the counts, and a warning if a filter is hiding rows (so you know the counts
are not the whole picture). To see only the feeders still to place, filter the Feeders
table's **Assigned to** column by condition **Is empty**; metas are not among them, whatever
the tick box says.

Add your own notes in the **Notes** column of either table. A note stays with its row for
the life of the row; assigning the feeder never removes it. You can add more columns of
your own **after Notes** (they stay part of the table, and a row's cells go with it if the
row is removed). Don't insert a column between the bot's columns: the bot (and the row 1
counts) use its columns by position, so it would write into yours.

If something goes wrong with the tab:

- **Row 1 shows an error:** an organiser's **Reconcile** (or `!rebuild_matching` in
  Discord) rewrites it.
- **Someone renamed one of the two tables:** the next refresh renames it back.
- **A table was deleted:** Reconcile (or `!rebuild_matching`) renames the damaged tab
  **Meta Matching (old)** (or **(old 2)**, and so on, if that name is taken), builds a
  fresh Meta Matching tab, and copies the Notes from both tables across into empty Notes
  cells. It says when it has done this. The old tab stays for you to check and delete.
  Don't delete the Meta Matching tab yourself to rebuild it, since that loses its notes.

On a hunt that already had the old **Unassigned Feeders** tab, the first refresh renames it
**Unassigned Feeders (old)** (nothing writes to it any more) and copies each of its Notes
across once, to that puzzle's first row on the new tab.

### Your name on the sheet

Sheets are open to anyone with the link, so Google shows solvers as "Anonymous Animal".
To appear under your own name, [link your Google account](#linking-your-google-account-optional).

---

## Discord — chat, voice and commands

Discord is where the team talks. Everything the dashboard does appears there (channels are
created, moved and renamed for you), and anything you can do on the dashboard you can
usually also type as a command.

### How a hunt looks in Discord

- Each hunt is a set of **categories**: one for the hunt, with its main channel, and one
  per group.
- Each group's category is headed by its **general chat**, `#<group>-general`, above the
  meta's channel. Renaming the group renames the chat; if the name is taken it gets a number
  (`#plum-general-1`). The group's welcome is pinned there, and the meta's in the meta's own
  channel.
- Every puzzle gets **its own text channel** in its group's category. Meta channels carry
  an emoji (🧩 metapuzzle, 🧩🧩 a meta of metas, 👑 capstone, 🏃 runaround), with a ⭐ in
  front when the category is that meta's own (`⭐🧩-plum-meta`). A meta whose channel sits in
  another group's category has the emoji without the star.
- Solved puzzles sink below a `———solved———` divider in their category.
- When every target puzzle in a group's category is solved, the whole category moves to the end
  of the hunt's categories, just above its voice channels, even if some feeders are still
  unsolved. Reopening the target brings it back up. A group with no target stays put. On a hunt that
  was already under way, **Reconcile** puts the finished ones last.
- A mini is a thread in its puzzle's channel.
- When a category fills up (Discord allows 50 channels in one), the bot makes room by
  itself, so creating puzzles keeps working.

### The pinned message

Every puzzle channel has a pinned info message. Its title opens the puzzle on the
dashboard, and it carries:

- **Links** to the dashboard, the puzzle page, the Google Sheet, the Reference sheet and
  the voice channel;
- the puzzle's status, answers, type and priority;
- its pictures, extra sheets and minis, when it has any;
- the commands you are most likely to need there.

The hunt channel, each group's chat and each meta have a pin of the same shape, coloured
by kind as on the dashboard. A group's pin shows its **code**, and links the group's
spreadsheet when it has one (the only way to it while the group is still empty, since an
empty group is not on the board yet); the hunt's pin has the hunt
site, the start and end times and the shared login. The bot rewrites a pin whenever what
it shows changes. `!info` in a channel posts an up-to-date copy of its pin as a new
message (the pin itself is left as it is); if pins are out of date, an organiser's
`!refresh_pins` in the hunt's main channel rewrites every one.

### Voice channels

The hunt's own voice channel sits in the hunt's main category. Puzzle voice channels live
in a separate "*hunt* Voice" category and are named after their puzzle; they follow a
rename and close after the solve. [Voice](#voice) has the whole story.

### Everyday commands

Type these in the **puzzle's own channel** unless it says otherwise. Most also work as `/`
slash commands, which autocomplete as you type.

| You want to… | Type |
|---|---|
| Add a puzzle | `!p Puzzle Name` (in the hunt's main channel, or a group's channel to put it in that group) |
| Add several puzzles | `!p Alpha, Beta, Gamma`: the bot shows the list and asks before making them. For one puzzle whose name has a comma, press **One puzzle with the whole name**, or put the name in quotes: `!p "Hello, World"` |
| Record the answer | `!s ANSWER` |
| Record a backsolved answer | `!backsolve ANSWER` (or `!bs`) |
| Record one answer of several | `!partial ANSWER` |
| Undo a solve | `!unsolve` |
| Set the status | `!status stuck` (*Unstarted, In Progress, Stuck, Needs Extraction* or *Needs Submission* on an unsolved puzzle; *Solved* or *Backsolved* on a solved one; capitals don't matter) |
| Set the priority or type | `!priority high` (`!priority follow` to [follow what it feeds](#what-priority-a-puzzle-has) again; in a group's general chat it sets the group's) · `!type crossword` |
| Add a note | `!note some text` (`!notes` lists them, `!erase_note 2` removes one) |
| Log a clue | `!clue some fact` (attach an image for a picture clue) |
| Fix the puzzle's link | `!link https://hunt.example/puzzles/actual-page` (in a group's general chat it sets the [group's own page](#a-groups-own-page)) |
| Start or find the voice channel | `!voice` (or `!vc`) |
| Add a scratch sheet | `!add_sheet grid-copy` (`!list_sheets` lists them) |
| Add a ready-made sheet, such as a crossword | `!add_template crossword` |
| List the group's puzzles | `!list_puzzles` |
| See the pinned message again, up to date | `!info` (posts a fresh copy) |
| Get help | `!help`, or `!help solve` for one command |

The rest of the answer commands (`!answers`, `!add_answer`, `!remove_answer`,
`!change_solution`, `!mark_as_complete`) are in the table under
[More than one answer](#more-than-one-answer-and-fixing-mistakes), and the mini
commands under [Puzzles with minis](#puzzles-with-minis), as are the given-answer commands
(`!add_given`, `!edit_given`, `!remove_given`, `!given`: see [Given answers](#given-answers)).

### Tagging and placing answers

Run these in the **puzzle's** channel, naming the target group by its 6-character code or
just its name (or a unique part of it; the bot lists candidates if it's ambiguous).

| You want to… | Type |
|---|---|
| Make this puzzle feed a meta | `!feeds CODE` (all its answers are placed there) |
| Make it feed this meta only, and move its channel there | `!feeds_only CODE` |
| Say it *informs* a capstone | `!informs CODE` (works before the puzzle is solved) |
| Group it for tidiness, contributing nothing | `!groups_with CODE` |
| Take it out of a group | `!remove_from CODE` (its channel leaves that group's category: to another group it is in, else back to the hunt's general area) |
| Place one answer on a meta, as well as wherever it already is | `!feeds CODE ANSWER` (tags the puzzle to the meta if it wasn't) |
| Make one answer feed this meta only | `!feeds_only CODE ANSWER` (the channel doesn't move and no tags are removed) |
| Take one answer off a meta | `!remove_from CODE ANSWER` (the puzzle leaves the meta once none of its answers is there) |
| Say an answer feeds no meta at all | `!feeds_nothing ANSWER` |
| Say the whole puzzle feeds no meta | `!feeds_nothing` |
| Undo either of those | `!feeds_something ANSWER` or `!feeds_something` |
| Say how many answers a meta takes | `!feeders 5` in the **meta's** channel (`!feeders 5?` for a guess, `!feeders clear` to forget it, `!feeders` alone for a report) |

Give an answer by its text, or by its number as `!remove_answer` takes it. Without an
answer, `!feeds`, `!feeds_only` and `!remove_from` act on the whole puzzle and on all of
its answers, overriding any one-by-one placements on that meta. When a puzzle gets its
first meta, by any of these or from the dashboard, its channel moves into that meta's
category; a second meta leaves the channel where it is, and a meta with a category of its
own stays there when it feeds another (only `!feeds_only`, or a drag, moves it). A group's name works
unquoted even when an answer follows (`!feeds Ocarina Temple GREY WHALE`); the bot asks for
quotes only when the words could mean more than one group.

`!informs` and `!groups_with` have no dashboard button: on the dashboard, converting a meta
to a capstone turns its feeders' tags into *informs* for you.

### Commands for organisers and admins

Organisers and admins have commands for everything in the
[Organisers](#organisers--arranging-a-hunt) and [Admins](#admins--running-a-hunt)
chapters, mentioned there beside the dashboard way. The ones you'll meet most:

| You want to… | Type |
|---|---|
| Create a metapuzzle | `!mp Meta Name` (hunt's main channel) |
| Create a plain group | `!new_group Name` (or `!group Name`, `!g Name`) |
| Create a capstone or a runaround | `!cs Name` · `!ra Name` |
| Create a group with a meta named `Name - meta` | `!r Name` |
| Rename | `!rename_puzzle New Name` (puzzle channel) · `!rename_group New Name` (group's general chat, or its meta's channel) |
| Delete | `!delete_puzzle` · `!delete_group` · `!delete_hunt` (each asks first) |
| Make this puzzle its group's meta | `!make_target` |
| Heal Discord and Sheets | `!reconcile apply` |

A command typed in a group's general chat acts on that group (`!p` adds a puzzle to it,
`!info` re-posts its pin), even when the chat sits in another group's category after a
[fold](#discord-categories). Commands that work on a whole category (`!sync`,
`!archive_group`, `!archive_category`) do nothing from such a chat, and say what to do
instead.

The **[command reference](commands.md)** lists every command with its arguments, where to
run it and who may use it.

---

## Organisers — arranging a hunt

Organisers shape the hunt: they create groups, move puzzles between them, say what is a
meta, and rename and delete things. On the dashboard that is the **Arrange** view, plus
part of **Manage**.

Who is an organiser is decided by Discord roles, which an admin sets under
[Server settings](#server-settings). On a server with no organiser role at all, everyone
is one.

### Creating a group

Click **New group** at the top right of the hunt board, name it and pick its **Type**:

<img src="img/userguide/16-new-group-modal.png" alt="New group" width="500">

> **Not sure which? Pick Group.** The dialog starts on **Metapuzzle**, but a plain group is
> the safe way to file a new round: it makes no meta puzzle, and you can turn it into any
> of the other types later (or make one of its puzzles the meta) without losing anything.
> Once you pick another type, the dialog keeps it for the next group you
> make on that visit to the board.

- **Metapuzzle** (the default): a group with a meta puzzle of the same name.
- **Group**: a category and its general chat, with no meta puzzle. Its
  puzzles count as assigned: they are not listed under **Unassigned Feeders**.
- **Capstone**: fed by *information* rather than answers.
- **Runaround**: an end-of-hunt group.
- **Round (Metapuzzle, meta named "X - meta")**: a metapuzzle group whose meta puzzle is
  named `Name - meta`, for a round whose meta hasn't a name of its own yet.

Every group gets a Discord category with a **general chat** in it (`#plum-general`); a group
with a meta also gets the meta's own channel below the chat. If the Discord server has no
room for all of them, nothing is made and you are told. Every group gets a 6-character
**code** too, shown on the board and on its pinned message in Discord.

*From Discord,* in the hunt's main channel: `!mp`, `!new_group`, `!cs`, `!ra` and `!r`
make those five kinds, in that order.

### The Arrange board

**Arrange** shows every group as a column of puzzle cards, to drag between.

![Arrange](img/userguide/07-arrange.png)

- **Drag a card onto a group** to move the puzzle there. In a meta's group it now feeds
  the meta, and its Discord channel moves to that group's category too; in a capstone's
  it *informs* the capstone, and in a plain group it is simply a member.
- **Drag it onto Unassigned Feeders** to take it out of every group (you're asked first),
  or onto **Feeds Nothing** to say it feeds no meta at all. Drag it back to **Unassigned
  Feeders** to undo that. A meta can't go in either.
- **A card's `⋮` menu** does the same without dragging, which is the way to do it on a
  touch screen: **Add to group…** (feed an *additional* meta), **Move to group…**,
  **Remove from** a group it is in, and **Feeds nothing** / **Feeds something**.
- A card in several groups carries an orange **N groups** badge. Dragging it asks first,
  because a move takes it out of the others.
- Dropping a card on a meta that is already full asks the
  [over-fill question](#the-matching-view) first.

Click a group's name to rename it.

### Answer chips

A card with two or more answers (or expecting two or more) shows a green chip for each
answer that belongs in that column, so a puzzle feeding two metas shows each answer under
its own meta. A chip that also feeds another meta says *also* and its name. A meta's own
card, in its own group, shows every one of its answers as a chip, including ones placed on
another meta (those say *on* and that meta's name) or on none. Answers not
yet placed are under **Unassigned Feeders**, and answers marked as feeding nothing are
under **Feeds Nothing**.

- **Click a chip** for **Move to…**, **Also feeds…**, **Remove from** each meta it is on,
  and **Feeds nothing** / **Feeds something**.
- **Drag a chip** onto a group to make that answer feed only that group's meta, or onto
  **Unassigned Feeders** to unplace it.
- Dragging the card still moves the whole puzzle, and a card with one answer has no chips
  for that reason.

### Matching, beside the board

The **Matching** button above the board (it reads something like *Matching ▸ 3 unassigned
· 5 needed*, counting what the panel's **Show** is set to) slides the
[Matching panel](#the-matching-view) out beside the columns, and remembers whether you left
it open. While it is open, the Unassigned Feeders and Feeds
Nothing columns step aside, since the panel lists the same things. On a phone it is a
**Matching | Board** switch at the top instead.

For placing answers the panel is quicker than dragging; the board is better for seeing
the whole shape of the hunt.

### Changing what a puzzle or a group is

**A puzzle card's `⋮` menu** has **Convert to meta**, **Convert to capstone**, **Convert
to runaround**, and, in a group's column, **Make this the meta**
(next section).

**A group's `⋮` menu** has:

- **Change type**: Metapuzzle, Group, Capstone or Runaround. The group's puzzles stay in
  it: converting to a capstone turns their tags into *informs*, and converting to a plain
  group leaves them as members that feed nothing. The group's general chat stays as it is.
- **Convert to feeder (keep puzzle)…**: the meta goes back to being an ordinary puzzle,
  and its sheet goes back to a plain puzzle's. This ends the group, so **its general chat is
  deleted** (the dialog says in red when people have posted there) and **the puzzles tagged
  to it are left with no meta**: the dialog names them. You type the meta's name to confirm.
- **Sheets**: **Collect this group's sheets…** (see
  [Moving a sheet on purpose](#moving-a-sheet-on-purpose)).
- **Discord category**: **Extract to own category…** or **Fold into another category…**
  (see [Discord categories](#discord-categories)).
- **Delete group…**

A plain group, with no target puzzle, has only **Change type** and **Delete group…** there.

**Changing a meta group to Group** always asks what happens to the meta:

- **Keep … in the group** (chosen to start with): it stays as an ordinary puzzle, with its
  channel, sheet, answers and notes.
- **Delete …: its chat, sheet and record**: the puzzle's channel and chat history, sheet
  and record all go, with any minis. This can't be undone, and the dialog warns you first,
  saying so if people have posted in its chat.

A group with no Discord category of its own (a meta made where it sat) can only keep the
puzzle: its channel is all the group has. To undo a meta made that way, **Convert to
feeder** is usually what you want.

**Changing a plain Group to Metapuzzle, Capstone or Runaround** asks you to confirm. A new
meta puzzle named after the group is made, with a sheet and a channel of its own. The
group's puzzles then feed it, with the answers already in placed on it (for a capstone they
*inform* it instead). If a puzzle named after the group (or `Name - meta`) is already in
it, such as one you kept when you made the group plain, you are asked "Plum is already in
this group. Make it the meta?": **Make Plum the meta** keeps its channel, sheet, answers and
notes and makes nothing; **Make a new meta** makes a second puzzle of the same name.

*From Discord,* in the meta's channel: `!convert_to_capstone`, `!convert_to_runaround`,
`!convert_to_metapuzzle`, `!convert_to_group` and `!convert_to_puzzle`, following the same
rules. All but `!convert_to_puzzle` also work from the group's general chat.
`!convert_to_group` asks with buttons
(**Keep … in …**, **Delete …**, **Cancel**), asks again before deleting, and changes
nothing if you don't answer. If it deletes the channel you typed in, the reply goes to the
group's general chat. `!convert_to_puzzle` asks before deleting a group's general chat
(**Convert to puzzle**). In a plain group's chat, `!convert_to_meta`,
`!convert_to_metapuzzle`, `!convert_to_capstone` and `!convert_to_runaround` change the
group's type, asking about the kept puzzle in the same way. In an ordinary puzzle's channel
`!convert_to_meta` makes that puzzle a meta where it sits.

### Making a different puzzle the meta

If the wrong puzzle became a group's meta, or a plain group's real meta turns up as one of
its puzzles, use **Make this the meta** in that puzzle's card menu (it reads *capstone* or
*runaround* in a group of that kind).

- **In a plain group,** the group becomes a meta group with that puzzle as its meta. The
  other puzzles now feed it, with the answers already in placed on it. The dialog's
  **Type** makes it a capstone or runaround instead. The group keeps its general chat
  above the new meta's channel.
- **In a group that already has a meta,** you choose what happens to the old one: **Keep**
  it in the group as an ordinary puzzle, **Remove** it from the group, or **Delete** it.
  Delete suits the placeholder meta made before the real one turned up: it deletes the
  old meta's channel (with its chat history), its sheet and its record, asks you to
  confirm first, and can't be undone.

The other puzzles keep their tags: only the meta moves. Tags are reset to the type's
default (feeds for a meta or a runaround, informs for a capstone) only if you also change
the type. Unless you choose delete, nothing is deleted or renamed: both channels and
sheets stay, and the group's chat keeps its history either way. The new meta's channel
moves into the group's category if it was elsewhere; an old meta you remove moves out, to
another group it's tagged to or the hunt's general category.

*From Discord:* `!make_target` in that puzzle's channel; add `capstone` or `runaround` for
those types, and the group's code if the puzzle is tagged to several groups
(`!make_target BOG001`). It is also the one command for "this is the group's meta": in a
plain group's chat channel it turns the group into a meta group, and in the meta's own
channel or the group's chat a different type word retypes the group (`!make_target
capstone`).

### Discord categories

Discord allows 50 channels in a category, and a server 50 categories, so a busy hunt
sometimes needs rearranging.

- **Extract to own category…** (the group's `⋮` menu) moves that meta and the puzzles that
  feed *only* it into a fresh Discord category — useful when a meta you promoted in place
  has outgrown the category it was sharing. The group gets a general chat at the top of the
  new category (the one it kept from an earlier fold, else a new one). The dialog lists
  exactly which channels move and how many category slots are free. Shared feeders and
  nested metas stay where they are.
- **Fold into another category…** (shown once the meta has its own category) is the
  reverse: it moves the meta and its puzzles into the destination group's category and
  deletes this meta's category — handy when you're short on categories but have channel
  room to spare. If the destination would overflow, you're asked to confirm first. If the
  destination sits in another group's category and that is full, the fold is refused; so is
  a fold into a group that sits in this meta's own category.
- **The general chat in a fold:** if nobody but the bot has posted in it, it is deleted. If
  anybody has (a message sent from Puzzle Chat counts), or its history can't be read, it
  moves with the other channels and stays the group's chat. If the category it then sits
  in goes away (that group is deleted or folded), the chat is moved, never deleted.

You usually won't need to extract by hand: when a category fills up, the bot automatically
gives a promoted-in-place meta its own category (the one you're adding to, or the fullest
nested meta in the group) so puzzle creation keeps working instead of erroring. It only
does this when it actually frees up space.

*From Discord,* in the meta's own puzzle channel: `!extract_target_to_category` and
`!consolidate_to <destination>`. If a category's channels end up out of order (solved
puzzles above the `———solved———` divider, say), `!tidy_category` in any of its channels
puts them right: the general chat on top (the group's, or the hunt's), then the meta while
unsolved, then unsolved puzzles, the divider, and solved puzzles below it.

### Renaming and deleting

**Renames:** click a puzzle's name at the top of its drawer, or a group's name in
**Arrange**, then Enter or **✓** to save (Escape or **✕** cancels). Renaming a group renames
its Discord category and general chat, not its meta.

**Deleting:** a puzzle from its drawer (**Delete puzzle…**) or its `⋮` menu in
**Arrange**, a group from its `⋮` menu in **Arrange** or the bin on its header in **By
group**. Each asks for confirmation — and
really does delete channels and sheets. Removing an extra sheet or a hunt working sheet is
an organiser's job for the same reason.

**Deleting a group** offers two choices:

- **Keep the puzzles** (the button reads *Keep it*, *Keep both* or *Keep all N*): this
  still deletes the group's own meta (its channel, chat history and sheet) and its general
  chat channel. Every other puzzle is kept and moves to another group it's in, or else the
  hunt's general category.
- **Delete the puzzles too** (*Delete it*, *Delete both*, *Delete all N*): deletes them as
  well, except puzzles shared with another group and other groups' metas, which are kept
  and moved the same way.

Either way, a general chat that another group left in this category when it was
[folded](#discord-categories) into it is moved to the hunt's general category, not deleted.

Each choice counts only what it really deletes, and the dialog names the puzzles it keeps
and why. When deleting the puzzles too would delete nothing more (say, a meta of metas
whose only other members are its sub-metas), only the keep choice is offered.

*From Discord:* `!rename_puzzle New Name`, `!rename_group New Name`, `!delete_puzzle`, and
`!delete_group keep` / `!delete_group all` (with neither, it asks with buttons).

### Canvases

With the [Canvas](#canvas) view switched on, organisers **Upload an image** to start a
canvas, and can rename or delete one. Everyone can draw regions on it.

### Maintenance

The **Manage** view's **Maintenance** section repairs things. Organisers who aren't admins
see only this section and the **Canvas view** switch.

- **Unregistered tabs** is for tabs people added by hand to a spreadsheet that several
  puzzles share. **Find tabs** lists the ones that belong to nothing yet, each with a link
  and the spreadsheet it is in. Choose the puzzle each belongs to (it is filled in already
  when the tab's name contains the puzzle's), or **The hunt** to make it a hunt working
  sheet, then press **Register**. Rows with nothing chosen are left alone.
- **Reconcile Discord ↔ Database** is a self-repair pass: it finds missing channels, sheets
  and tabs and puts them right, mends each group's general chat (see below), refreshes the
  roll-up tables, the Meta Matching tab and the **Feeds:** links, and in a files-mode hunt
  puts misplaced or misnamed puzzle files back. **Report (dry run)** shows what it would do;
  **Apply fixes** does it. Deleting leftovers that belong to nothing (tabs too, so register
  any worth keeping first) is a separate step that asks you to type `delete orphans`. One
  that has come into use since the report is kept. Reconcile can do just one half: choose **Discord only** or **Sheets only** before pressing Report or
  Apply (**Both** is the default). Discord only checks channels and categories and makes no
  Google Sheets calls, so it is the one to use when the Sheets quota is tight; Sheets only
  checks tabs and files and refreshes the tables, and leaves Discord's channels alone. The
  report says which half was run.
  On a hunt that isn't archived, the Discord half lists **group_chat_create** (a group with
  its own category has no chat: one is made, with its welcome), **group_chat_rename** (the
  chat isn't named `<group>-general`) and **group_chat_move** (the chat is outside its
  group's category). **group_chat_unclear** is for a plain group with no chat on record
  whose category holds channels that belong to nothing: one of them is probably the chat,
  so no chat is made and nothing is deleted. It names them; delete or move all but the real
  chat and run it again. Applying then says that item needs a person.
- **Reclaim image storage** deletes pictures nothing points at any more (replaced clue
  pictures, images taken off a puzzle, a deleted canvas). **Report** counts them first;
  the sweep asks you to type `sweep images`. Only pictures more than a day old are
  touched.
- A group whose roll-up is out of date shows a **sheet stale** badge on the board, with
  **Rebuild this meta sheet** beside it to rebuild that one table. A puzzle with minis shows the
  badge on its row: **Apply fixes** above (or `!rebuild`) puts it right.

A few tidy-ups exist only as Discord commands, because they are about Discord itself:

| Command | Where | Does |
|---|---|---|
| `!sync` | a group's channel | Tags every channel in the category into the group. Does nothing from a general chat outside its group's own category. |
| `!rebuild` | a group's channel, or the hunt's | Regenerates meta roll-up tables. |
| `!refresh_pins` | hunt's main channel | Re-posts every pinned message in the hunt with the current layout; run it once on a hunt started before the pins were redesigned. It works in the background, then names any it couldn't refresh. |
| `!tidy_category` | any channel of the category | Puts the category's channels back in order. A group's category without a solved divider (groups made before 27 November 2026) gets one first. |
| `!backfill_glyphs` | any hunt channel | Adds the emoji to meta channels on a hunt created before they existed. |
| `!reconcile apply` | hunt's main channel | The same repair as **Apply fixes**. Add `discord` or `sheets` for one half only, for example `!reconcile apply sheets`. `!media_sweep` is the image clean-up. |

---

## Admins — running a hunt

### Starting a hunt

Click **New hunt** on the dashboard's front page and fill in the **Discord server**,
**Hunt name**, **Website URL** and **Start time**. The other choices:

- **No end date**, ticked to start, for hunts that just carry on. Untick it to give an
  **End time**.
- **Team name**: the team playing this hunt. It starts filled in with the name from this
  server's last hunt, so check it and correct it if this time you're playing as someone
  else. It shows under the hunt's name on the hunt list and the board, and in the hunt's
  pinned info, and it names the hunt's channel when it's archived. Leave it blank if you
  don't want one.
- **Voice channel for every puzzle**: each new puzzle gets its own voice channel
  automatically (see [Voice for the whole hunt](#voice-for-the-whole-hunt)).
- **Header style**: compact (the default) or the original labelled header on each
  puzzle's sheet.
- Under **Advanced**: a **Team role name** to hide the hunt from everyone without that
  role, the hunt site's **Shared username** and **Shared password**, and **Spreadsheets**:
  one spreadsheet per group (the default), one per puzzle, or tabs in one spreadsheet
  (which then offers **Move solved feeders to their own sheet**). With one per group, a
  switch chooses whether puzzles with no group share the Reference spreadsheet (the
  default) or get a spreadsheet each. See [Google Sheets](#google-sheets). Both can be
  changed later.

The bot creates the hunt's category and main channel in Discord, its Drive folder and its
Reference spreadsheet.

*From Discord:* `!hunt Hunt Name:https://hunt.example` in the bot channel. Append
`, RoleName` to gate it to a team role, then any of `, files` (one spreadsheet per puzzle)
or `, tabs` (a single spreadsheet; without either you get one spreadsheet per group),
`, voice` (a voice channel per puzzle) and `, full` (the labelled sheet header); the role
name comes first, the keywords after it. Then, in the new hunt's channel, `!set_start
TIMESTAMP` (and `!set_end TIMESTAMP` if the hunt has an end; hunts default to none) and
`!set_login user:pass`. The team name is copied from the server's last hunt; check it in
the hunt's pinned info and change it with `!set_team Team Name` (`!set_team` alone clears
it).

### Manage

The hunt board's **Manage** view is one column of sections, top to bottom:

![Manage](img/userguide/08-manage.png)

- **Hunt details**: website, start time and timezone, end time (or **No end date**), the
  **Team name** and the shared login. Press **Save settings**. Changing the team name of
  an archived hunt doesn't rename its archived channel.
- **Advanced** (folded away): **Header style** and **Voice channel for every new
  puzzle**, and the **URL separator** and **Puzzle prefix** the bot uses to guess puzzle
  addresses (all saved with **Save settings**). Below those, under **Change straight
  away**: the hunt's **Sheets** mode, which can be changed at any time and only decides
  where new sheets go (see [Changing the mode](#changing-the-mode)); in groups mode,
  **Puzzles with no group share the Reference spreadsheet**; **Move solved feeders to
  their own sheet** on a tabs hunt; and the **Canvas view** switch.
- **Maintenance**: see [Maintenance](#maintenance). Admins also have **Remove puzzle
  voice channels** here.
- **Hunt status**: **Archive hunt**, **Finished the hunt** for a multi-team hunt, and
  **Team role** to gate an open hunt behind a Discord role. On a gated hunt, **Change
  role** moves it to another of the server's roles: you pick from a list, you are added to
  the new role, nobody is copied from the old one, and permissions added to the hunt's
  categories by hand are replaced. Its channels move with them; picking the current role
  again repairs any that were left behind. On a team server an admin role such as `mod` can't be
  the team role, because the lobby's Join gives that role to everyone. From Discord: `!set_hunt_role Hunt Name, Role` in the
  bot channel. A gated hunt can't be opened up to everyone again.
- **Danger zone**: **Delete hunt**, which deletes every puzzle, channel and spreadsheet
  after you type the hunt's name. It cannot be undone.

### Server settings

Avatar menu → **Server settings**, one page per Discord server:

- **Admin tier** and **Organiser tier**: which Discord roles grant each. *Pin* the admin
  tier to specific roles: while it is only matched by role *name*, anyone who can create a
  role can make themselves an admin, and the front page nags you about it ("admin roles
  are not pinned"). The page refuses a choice that would lock you out. Leaving the
  organiser tier unpinned is fine; with no organiser role at all, everyone is an
  organiser.
- **Bot behaviour**: the **Bot command channel**, the **Google Drive parent folder id**
  new hunts' folders are made in, **New hunts get a voice channel for every puzzle by
  default**, and the **Archive category** that archived hunts' channels go into.
- **Team servers**: the **Team-server template link**, the **Multi-team hunt channels
  category**, and a button to the **Team servers** page. On a hub, also the **emoji new
  team servers get**: a pinned list, copied first and in order, and the number of emoji a
  team server is filled up to (40 to begin with) with the hub's most recently added ones.
  Names are exact, capitals included. On a team server, **Copy emoji from the hub** copies
  them again and posts the result in that server's `#bot-commands`.

*From Discord:* `!set_admin_roles @Role`, `!set_organiser_roles @Role`, `!show_auth_roles`
and `!update_settings key value` (for a server setting, run it outside any hunt's
channels: inside one it changes that hunt's settings instead). For the emoji, on the hub:
`!show_setup_emoji`, `!set_setup_emoji name, name, …` (a name the hub doesn't have is
refused, so a typo can't be saved) and `!set_setup_emoji_fill 40`; on a team server,
`!copy_emoji`.

### Hunt admin

Avatar menu → **Hunt admin** lists every hunt on the servers you are an admin on, and on the
team servers of any hub you are an admin on, **including hunts you aren't on the team of**.
Use it to put right a hunt you can't open: a wrong team role, for example.

- It shows each hunt's name, server, team role and number of puzzles, and nothing about the
  puzzles themselves, so it won't spoil a hunt for you.
- **Change role**, **Archive** and **Delete** do what the same buttons in **Manage** do, but
  **Change role** here doesn't add you to the team.
- Every change is posted to that server's bot channel with your name.
- Archiving a team server's hunt copies it to the hub, so you need to be an admin on the hub.

### Voice for the whole hunt

Any solver can start a voice channel for one puzzle ([Voice](#voice)). To give **every
new puzzle** one automatically, tick **Voice channel for every puzzle** when creating the
hunt, or switch on **Voice channel for every new puzzle** in **Manage → Advanced**. The
server setting above decides the starting value for new hunts.

- Turning it on doesn't add channels to existing puzzles; turning it off doesn't remove
  any.
- Voice channels copy the hunt category's permissions at the moment the voice category is
  made, so gate the hunt to its team role *before* turning voice on.
- Automatic channels stop when the server is within 25 channels of Discord's 500-channel
  limit; solvers can still make one by hand.
- The bot needs Discord's **Move Members** permission to move people out of a closing
  channel. Without it they are disconnected instead.
- **Remove puzzle voice channels** (Manage → Maintenance) removes every puzzle's voice
  channel and turns the setting off. People still in one get the 15-second warning and
  are moved to the hunt's voice channel, which is never removed.

*From Discord:* `!voice_per_puzzle on` / `off` and `!voice_cleanup`.

### Setting up a team server, step by step

Some hunts are played on a server of their own: one fresh Discord server per team, per hunt,
tied to your main server (the **hub**), where the team's role decides who is on the team. This
is how several teams field the same hunt without seeing each other's work. A hub admin does
the steps below once for each team. They assume the hub is already prepared (a stored
template link, pinned admin roles, a bot command channel hidden from `@everyone`); the
[new server playbook](new-server-playbook.md#team-servers-one-per-team-per-hunt) covers that
one-off preparation.

1. **Register the team** (or teams) on the hunt's website.
2. **Make a role for the team on the hub**, one per team. You don't need to hand it out or
   decide who is on which team yet. Don't name it after a permission tier (`admin`, `mod`,
   `Moderator`, `Organiser`): setup refuses those.
3. **Create the server from the template.** `!show_template_link` on the hub posts the link
   in the hub's bot command channel (pin it there so it is easy to find next time). Open the
   link while signed in to the generic team account, so the new server isn't owned by one
   person's own account. If the Discord app ignores the link, use the browser link posted
   beside it.
4. **Name the server `Hunt - Team`** (for example `Big Hunt - Team Rocket`) and give it an
   icon. The dashboard lists hunts by server, so a clear name helps there too.
5. **Invite the bot.** `!invite` on the hub posts the bot's invite link: follow it, choose
   the new server and leave Administrator ticked. The bot greets you in the new server's
   `#bot-commands` with the remaining steps and a link to the setup page.
6. **Move the bot's role above `mod`** (the new server's Server Settings → Roles).
7. **Follow the greeting's link to the dashboard setup page**, as the server's owner or as a
   hub admin, and fill it in:

   ![The team-server setup page](img/userguide/18-server-setup.png)

   - **Hub** and **Hub role**: your main server, and the team's role from step 2.
   - **Team name**: leave it blank to use the hub role's name, or type the team's name if
     it's different.
   - **Are we fielding more than one team?** Answer **Yes** for a multi-team hunt and use the
     same hunt name on every team's server. The first team starts the multi-team hunt; for
     the rest, click its button under **Running on this hub** to join it. See
     [Multi-team hunts](#multi-team-hunts) for what that adds on the hub.
   - **Hunt name** and **Hunt website**.
   - Under **Advanced**: the start time, the hunt site's shared username and password, and
     which spreadsheets it uses: one per group (the default), one per puzzle, or tabs in one.
     Choosing tabs adds **Create a solved-puzzle sheet**.
   - **Send invites when setup finishes**: leave it off if you want to look the server over
     first.

   The page checks the server first and says what is wrong if it doesn't match the
   template. Press **Set up**. The page lists each step as it happens; if it stops, fix
   what it names and press **Set up** again. A minute or two after setup finishes the new
   server gets the hub's emoji: the pinned ones, then the hub's newest, up to 40, which
   leaves ten slots for the team's own. The result is posted in `#bot-commands`. Nothing
   already on the server is removed or replaced, and `!copy_emoji` (or **Copy emoji from
   the hub** on the server's settings page) repeats it later. Other hunt settings (sheet header style,
   voice channels, the canvas view) are on the hunt board's **Manage** view afterwards.
8. **Click Join in `#lobby`.** That gives your account the team role and, because you are a
   hub admin, `mod`, which you need to run commands on the team server. (**Leave** takes
   both away again.)
9. **Give the team's hub role to everyone on the team.**
10. **Invite the team:** `!send_invites <hunt name>` in the team server's `#bot-commands`
    (skip this if you switched on **Send invites** in step 7). Everyone holding the hub role
    gets a private, single-use invite by DM and the team role when they arrive. They go out
    one every couple of seconds. If Discord says the bot is sending DMs too fast, it says so
    in `#bot-commands`, waits, and carries on. The report there names anyone whose DMs are
    closed: run `!invite_player <user>` for each. If it had to stop early, it names who is
    left; run `!send_invites` again later, and nobody is invited twice.

From then on the hub role is the membership list. Give it to someone and they are DM'd an
invite; take it away and the bot removes them from the team server. Someone already on the
server who gets the role later clicks **Join** in `#lobby`. You can optionally hand server
ownership to a member of the team once it is running.

On the hub, **Team servers** (in the avatar menu, and on Server settings) shows each team
hunt's members, outstanding invites and access history. `!setup_server` is the command
alternative to the setup page.

### Multi-team hunts

When several teams field the same hunt, answer **Yes** to "Are we fielding more than one
team?" on the setup page (or end the `!setup_server` hunt name with `, multi-team`). Teams
that use the same hunt name join one multi-team hunt, and the hub gets two private
channels:

- a **no-spoiler** channel that every team's hub role and the hub's admin roles can see;
- a **finishers** channel that only teams marked complete can see.

(Roles with Discord's Administrator permission see every channel regardless.) The two
channels go at the bottom of the hub's **general** category (made if the hub has none);
change it per hub under Server settings → **Multi-team hunt channels category** (or
`!update_settings multi_team_category "<name>"`; empty for top level).

**Marking a team complete:** the **Finished the hunt** switch in the hunt's **Manage →
Hunt status**, the button on the **Team servers** page, or `!hunt_complete` in the team's
hunt channel (`!hunt_not_complete` undoes it). Marking complete archives nothing. It
congratulates the team in its own general channel (with its finishing place and who
finished before it), and its hunt board shows **Complete · 3rd of 5**.

When the last team archives, both channels are condensed into threads on
`{YYYY-MM} {name} - all teams` and deleted. **Archive now** on the Team servers page (or
`!archive_multi_team <hunt name>`) does it sooner, but only once every team has archived
to the hub. If the last team's hunt was deleted rather than archived, the dashboard group
disappears, so use `!archive_multi_team` for that case.

### After the hunt

There are two different things called archiving.

**Archive hunt** on the dashboard (**Manage → Hunt status**, confirmed by typing
`archive`) makes the hunt read-only and moves it to **Old hunts**. It doesn't touch
Discord. **Unarchive hunt** reverses it.

**`!archive_hunt`** in any hunt channel tidies Discord: it condenses every channel into
threads under one channel, deletes the hunt's categories, and marks the hunt archived.
Sheets are kept, and the chat stays readable on the dashboard.

- For a hunt on its own **team server**, `!archive_hunt` lands the threads on the hub and
  then removes the bot from the team server. The dashboard's **Archive hunt** button does
  the same for a team hunt (**Archive to hub**; type the hunt's name to confirm). Either
  way you must be an admin on the hub too.
- If the server (the hub, for a team hunt) has an **Archive category** set in Server
  settings, the archive channel goes at the top of it, made if missing; empty leaves it at
  the top level.
- `!archive_group` and `!archive_channel` do the same for smaller scopes. `!archive_group`
  does nothing from a general chat that sits outside its own group's category. Archiving a
  group's category also archives the general chat of any folded group that sits in it; the
  thread keeps a copy.

Apart from archiving a team hunt to its hub, condensing channels is a Discord-only
clean-up and deliberately has no dashboard button.

### Odds and ends

- **Sheet header style:** new hunts use the compact header (see
  [The top of a puzzle's sheet](#the-top-of-a-puzzles-sheet)). Choose the full header when
  creating the hunt, or change it later in **Manage → Advanced**; a change applies only to
  puzzles created afterwards. Hunts created through server setup get the compact header
  too.
- **Solve lines for particular people:** whoever runs the bot can give someone lines of
  their own in the bot's `config.json`, under `solve_lines_by_user`, keyed by that person's
  Discord user id: `{"solve": ["…"], "backsolve": ["…"]}`. One of their lines is used about
  one solve in four, and the general pool the rest of the time. The bot reads the file
  when it starts, so restart it after a change. There is no command or dashboard setting
  for this.
- **Links between sheets on an older hunt:** on a hunt started before the **Feeds:** lines
  and linked puzzle names existed, run **Reconcile → Apply fixes** once to add them.
- **A solved-puzzles spreadsheet** (tabs hunts only): **Move solved feeders to their own
  sheet** in Manage, or `!use_solved_sheet`, moves solved puzzles to a second spreadsheet
  to keep the main one fast.
- **Reminders:** `!start_reminders` / `!stop_reminders` turn on and off a tip posted in
  the hunt channel every two hours. Each tip pings `@here`. The bot keeps one set of
  reminders for all its servers: starting them for another hunt moves them there, and
  `!stop_reminders` stops them wherever they are. So with several teams' servers, only one
  hunt has them at a time.
- **Standing up a new Discord server:** follow the
  [new server playbook](new-server-playbook.md) — it covers the two steps nothing in the
  code performs, pinning the admin and organiser roles and setting the team role's
  overwrite on the hunt's initial category.

---

## Quick answers

### Dashboard problems

**I can't see my hunt on the front page.** The hunt is probably gated to a team role you
don't have yet: ask an admin for the role. Finished hunts are under **Old hunts**.

**A button in this guide isn't on my screen.** Creating groups, **Arrange**, renaming and
deleting are for organisers; **New hunt**, most of **Manage** and **Server settings** are
for admins. The extension's buttons appear only with [Puzzle Chat](#installing-puzzle-chat)
installed, after reloading the dashboard tab.

**The puzzle's link goes to the wrong page.** Fix it from the page with Puzzle Chat's
toolbar button, or in the drawer: see [The puzzle's link](#the-puzzles-link).

**I solved a puzzle but the answer isn't on the meta's sheet.** The puzzle is tagged to
several metas (or none), so the bot is waiting to be told where the answer goes. Place it
in the [Matching view](#the-matching-view).

**I typed the wrong answer.** Open the solve window again (the red icon on a solved
puzzle's row) and use the pencil on the answer's chip, or **Mark unsolved**.

### Puzzle Chat problems

**The panel says "Grant access to the dashboard in the extension Options."** The extension
has not been allowed to reach the dashboard yet. Right-click its toolbar button → Options,
click **Save** and accept the browser's prompt: see
[Installing Puzzle Chat](#installing-puzzle-chat).

**The panel says "This page isn't linked to a puzzle or a group".** On a sheet: the sheet isn't one
of the hunt's puzzle sheets, or the extension can't see Sheets tabs (Options → **Allow
access to Google Sheets**). On the hunt site: allow the site, or press the toolbar button
and pick the puzzle or group. See [What the panel shows](#what-the-panel-shows).

**The panel shows the wrong puzzle's chat.** On a hunt site you have allowed, press
[Not this puzzle?](#not-this-puzzle) under the panel's heading. Anywhere else, press the
toolbar button and press **Change**.

**The panel says "Log in to the dashboard".** Log in to the dashboard in the same browser
profile. If it says it can't reach the dashboard, check the address in the extension's
Options.

**The extension's buttons aren't on the dashboard.** Reload the dashboard tab. They need
reloading after the extension is installed or updated.

**Chrome's panel is there but chat never updates live.** An admin needs to list the
Chrome extension on the server (`web.extension_origins` in the bot's configuration).
Firefox needs nothing.

### Sheets and Discord problems

**People show as "Anonymous Animal" on the sheet.** That is Google's name for someone it
can't identify. [Link your Google account](#linking-your-google-account-optional) to
appear under your own name.

**A puzzle has no channel, or no sheet, or its sheet is in the wrong folder.** Ask an
organiser to run **Reconcile** ([Maintenance](#maintenance)).

**I can't find a group's spreadsheet.** Click **Group file** on the group's header in
**By group**. A group with no puzzles yet is not on the board: its spreadsheet is linked
from the pinned message in the group's general chat.

**A sheet's link has changed.** A sheet gets a new link when it moves: see
[Moving a sheet on purpose](#moving-a-sheet-on-purpose). The dashboard and the puzzle's
pinned message always have the current one, and Puzzle Chat sends an open tab on.

**A meta's table has stopped updating.** Someone may have moved the table or renamed one
of its first columns (the warning on the puzzle's row says which to put back): see
[Roll-up tables on a meta's sheet](#roll-up-tables-on-a-metas-sheet). An organiser can
rebuild it from the **sheet stale** badge on the board.

**The pinned message in Discord looks out of date.** Type `!info` in that channel for an
up-to-date copy. To put the pins themselves right, an organiser runs `!refresh_pins` in the
hunt's main channel.

---

*This guide covers Puzzbot as of January 2027: the web dashboard, Puzzle Chat 1.9.0,
answers placed per meta, voice channels and team servers. The old pre-upgrade guide
remains available as a Google Doc for historical reference.*
