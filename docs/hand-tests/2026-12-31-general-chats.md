# Hand test: a general chat for every group

**Status: DONE. Run on test 2026-12-31 and 2027-01-01: all 65 checks pass.** GA1 to GJ6 ran on 0ed836e2 and found one
fault (GF3); GF4 to GF6 passed on its fix (5fef8bd1, deployed as 7c89ede1); the test hunts are deleted (GK1). Branch `group-chats`, migration 095. On
**test** (puzzbot.com) only, never live, and only in the throwaway hunts named here.

What was noted on the way:

- **GF3**: Fern's channel landed under the solved line. Extract moved the channels one at a time, each worked out from
  a list of channels that was behind. Fixed by sending one order; the same fix went into every other place that moves a
  channel (solve, reopen, create, delete a group and keep its puzzles, split and merge a category, move to top).
- **GD5**: no new tab: right. The link goes to the hunt board that is already open. The script was wrong; corrected.
- **GC5**: checked by the second account not being in Discord's list of who can see the channel. That is enough.
- Channel names here lacked the ⭐ and the hyphen, and GD6 did not say where to post from. Both corrected.

Run it from the tick-list page, <https://claude.ai/artifact/HWeG1z2XEGcifSWdmexB5Z>: run id `2026-12-31`, built from
this file.

Run the parts in this order. **GA must be done before the branch is pushed to test**: it makes the old hunts that
`!reconcile` is checked against, on the code from before. GB to GK need the branch deployed.

You need: your own account on a test server; a **second account** in the same server that holds no role of the test
hunt; Puzzle Chat **1.8.0** from the store, with **Dashboard origin** set to `https://puzzbot.com`; and the dashboard
open in a browser. Install Puzzle Chat and sign in **before GA**: it only counts messages posted after its first run.

Puzzle Chat's unread list is **for one hunt at a time**, the one whose board you last opened, and has a row only for a
chat holding a message you have not read, from someone else. Your own posts and the bot's never make a row, and
neither does a line starting `!`. Opening a chat reads it, so its row goes.

Discord allows two renames of a channel in ten minutes. A channel that is renamed again and again here (Plum's and
Cedar's emoji in part GE) may change late.

"Changes" or "Deletes" at the start of a check says it writes to the test hunt. A check with neither only looks.

## GA: before the push (old code)

- [ ] **GA1** Migration 095's pre-flight (only reads). Each result should be as its label says.
  ```bash Paste into a root shell on the Plesk server (sudo -i), before the push
  MYSQL_PWD="$(cat /etc/psa/.psa.shadow)" mysql -u admin -t puzzbot_new_test <<'SQL'
  SELECT 'PASS: n = 0 (tag_group has no chat_channel_id column yet)' AS `check`;
  SELECT COUNT(*) AS n FROM information_schema.columns
  WHERE table_schema = DATABASE() AND table_name = 'tag_group' AND column_name = 'chat_channel_id';
  SELECT 'PASS: one row, 094_hunts_leaving_role_ids.sql' AS `check`;
  SELECT * FROM schema_migrations ORDER BY 1 DESC LIMIT 1;
  SQL
  ```
- [ ] **GA2** {do} Changes. Make two old hunts.
  ```discord In your test server's bot channel
  !hunt HT Old Chats:https://example.com
  !hunt HT Old Shelf:https://example.com
  ```
- [ ] **GA3** {do} Changes. Make the groups. On the old code Rowan gets no general chat; the others get a chat named after the group.
  ```discord In HT Old Chats's main channel
  !mp Rowan
  !new_group Willow
  !new_group Aspen
  !new_group Hazel
  ```
  ```discord In HT Old Shelf's main channel
  !new_group Poplar
  ```
- [ ] **GA4** {do} Changes. By hand in Discord: rename `#aspen` to `aspen-chat`; rename `#hazel` to `hazel-chat`; and in Hazel's category make one more text channel, `hazel-extra`.
- [ ] **GA5** {do} Changes. Post `said before the update` in `#willow`.
- [ ] **GA6** {do} Changes. On the dashboard, archive **HT Old Shelf** (Manage, Hunt status, **Archive hunt**, type `archive`). Do not use `!archive_hunt`.

## GB: the groups that already exist (after the deploy)

- [ ] **GB1** Right after the restart, the chats of the old groups are recorded and nothing in Discord has changed.
  Willow, Aspen and Poplar have a number in `chat_channel_id`; Rowan and Hazel have NULL. The bot's `discord.log` has
  a line ending `group chats at start-up: recorded 3 in 2 hunts, 0 hunts failed`, with larger numbers if the test bot
  has other hunts with older groups. It must say `0 hunts failed`, with nothing after it. If the bot has started again
  since, that start's own line says `recorded 0 in 0 hunts`: look at the first one after the deploy.
  ```bash Paste into a root shell on the Plesk server (sudo -i)
  MYSQL_PWD="$(cat /etc/psa/.psa.shadow)" mysql -u admin -t puzzbot_new_test <<'SQL'
  SELECT 'PASS: Willow, Aspen, Poplar have an id, and Rowan and Hazel are NULL' AS `check`;
  SELECT h.name AS hunt, tg.name AS grp, tg.type, tg.chat_channel_id
  FROM tag_group tg JOIN hunts h ON h.id = tg.hunt_id
  WHERE h.name IN ('HT Old Chats', 'HT Old Shelf') AND tg.type <> 'Minimeta'
  ORDER BY h.name, tg.name;
  SQL
  ```
- [ ] **GB2** The preview lists: `group_chat_create: 1` (Rowan), `group_chat_rename: 2` (`willow` and `aspen-chat`) and `group_chat_unclear: 1 (nothing done, needs a person)`, with a line naming Hazel, `#hazel-chat` and `#hazel-extra`. No chat is offered as an orphan channel, and nothing in Discord changes.
  ```discord In HT Old Chats's main channel
  !reconcile
  ```
- [ ] **GB3** Changes. Apply. Rowan's category now has `#rowan-general` at the top, above the meta, with a pinned welcome naming the meta. `#willow` is now `#willow-general` and `#aspen-chat` is `#aspen-general`, with their old messages. Hazel's two channels are untouched.
  ```discord In HT Old Chats's main channel
  !reconcile apply
  ```
- [ ] **GB4** Deletes `#hazel-extra`: delete it by hand, then preview. It lists `group_chat_rename: 1` for Hazel and no `unclear`. Apply: `#hazel-chat` becomes `#hazel-general`.
  ```discord In HT Old Chats's main channel
  !reconcile
  !reconcile apply
  ```
- [ ] **GB5** Run the preview once more. No line mentions `group_chat_`.
  ```discord In HT Old Chats's main channel
  !reconcile
  ```
- [ ] **GB6** Changes. By hand, delete `#rowan-general`, and drag `#willow-general` into Rowan's category. The preview lists `group_chat_create` (Rowan) and `group_chat_move` (Willow). Apply: a new `#rowan-general` is made and `#willow-general` is back in Willow's category, on top.
  ```discord In HT Old Chats's main channel
  !reconcile
  !reconcile apply
  ```
- [ ] **GB7** In the dashboard's **Manage** view, Maintenance, **Report (dry run)** on HT Old Chats. It reports no group chat change.
- [ ] **GB8** Changes. Open HT Old Chats's board. With the second account post `after the update` in `#willow-general`. In the Puzzle Chat panel the row **Willow (general)** appears: open it. It shows `after the update` and does **not** show `said before the update` (that message is in Discord only); then press **Back to**.

## GC: new groups

- [ ] **GC1** {do} Changes. Make the gated hunt. It makes the role **HT Chats Team** and puts you in it; the second account does not get it yet.
  ```discord In your test server's bot channel
  !hunt HT Chats:https://example.com, HT Chats Team
  ```
- [ ] **GC2** {do} Changes. Make one group of each type.
  ```discord In HT Chats's main channel
  !mp Plum
  !new_group Nutmeg
  !cs Cedar
  !ra Maple
  !r Birch
  ```
- [ ] **GC3** Order in Discord, top to bottom, in Plum's category: `#plum-general`, the meta `#⭐🧩-plum`, then the solved divider. Cedar and Maple the same with their own emoji; Birch has `#birch-general` then `#⭐🧩-birch-meta`; Nutmeg has `#nutmeg-general` then the divider.
- [ ] **GC4** Each chat has one pinned welcome headed with the group's name, and Plum's names `#⭐🧩-plum` as its meta. The meta channel has its own pin.
- [ ] **GC5** With the second account (no team role): none of the five categories or their chats can be seen. Open `#plum-general`'s channel settings as yourself: its permissions are synced with its category.
- [ ] **GC6** {do} Changes. Now give the second account the **HT Chats Team** role. It can see the chats.
- [ ] **GC7** Changes. Add two puzzles from the chat (press **Create 2**). Both go into Plum's category, below the meta, and feed Plum on the board.
  ```discord In #plum-general
  !p Fig, Date
  ```
- [ ] **GC8** Changes. On the dashboard, rename the group Nutmeg to **Clove** (click its name in Arrange). The category becomes Clove and the chat `#clove-general`.

## GD: reading and replying in Puzzle Chat 1.8.0

- [ ] **GD1** Changes. Open **HT Chats**'s board, then the panel. With the **second** account post `hello from the other side` in `#clove-general`. The unread list has a row **Clove (general)** with that message and a count of 1. This was the chat's first message from a person.
- [ ] **GD2** Click the row. The panel shows the chat. The header's only link to the chat is the **Discord** icon, and a bar says you are looking at a different chat, with **Go to puzzle** and **Back to**.
- [ ] **GD3** Changes. Reply from the panel. The reply appears in `#clove-general` under your name with the APP tag.
- [ ] **GD4** Press **Back to**. The panel returns to your tab, and Clove (general) has no row.
- [ ] **GD5** Changes. With the second account post `again` in `#clove-general`. Press the new row's **↗**. The hunt board comes to the front: in the tab where it is already open, else in a new one. Nothing errors.
- [ ] **GD6** Changes. Keep the hunt board and the Puzzle Chat panel open on your own account, only to watch. **In Discord**, as the second account, post in `#plum-general`, `#cedar-general` and `#⭐🧩-plum`. Each shows in its own row (`Plum (general)`, `Cedar (general)`, `Plum`), and none in another's.

## GE: change type, both ways

- [ ] **GE1** {do} Changes. Solve Fig, and leave a mark in Plum's meta sheet tab: type `keep me` in an empty cell to the right of the table. Add a note in the meta's channel.
  ```discord In #fig
  !s FIGANSWER
  ```
  ```discord In #⭐🧩-plum
  !note plum note
  ```
- [ ] **GE2** A question with buttons **Keep Plum in Plum**, **Delete Plum** and **Cancel**. Press **Cancel**: "Cancelled — nothing changed."
  ```discord In #plum-general
  !convert_to_group
  ```
- [ ] **GE3** Changes. Ask again and press **Keep Plum in Plum**. The reply says Plum is now a plain group and Plum stays in it. `#plum-general` is as it was; `#⭐🧩-plum` loses its emoji.
  ```discord In #plum-general
  !convert_to_group
  ```
- [ ] **GE4** Changes. Back again. It asks "Plum is already in this group. Make it the meta?" with **Make Plum the meta**, **Make a new meta**, **Cancel**. Press **Make Plum the meta**. The reply names Plum and its channel. The board has **one** Plum. Its sheet tab still has the answer FIGANSWER and `keep me`, and `!notes` in `#⭐🧩-plum` still lists `plum note`.
  ```discord In #plum-general
  !convert_to_metapuzzle
  ```
- [ ] **GE5** Changes. In Arrange, Plum's `⋮`, **Change type**, **Group**. The dialog asks "Make Plum a plain group? Its puzzles stay in it, untagged, and its general chat stays as it is.", with **Keep Plum in the group** already chosen. Press **Change type**. Keep is what happens, and `#plum-general` stays.
- [ ] **GE6** Changes. Change type to **Metapuzzle**. The dialog asks "Plum is already in this group. Make it the meta?" with **Make Plum the meta** chosen. Confirm. A message says Plum is its meta; no new puzzle or channel appears.
- [ ] **GE7** Changes. Change type to **Group** (keep), then to **Metapuzzle** choosing **Make a new meta**. A second puzzle named Plum is made with a channel of its own in the category (its name may have a number), and the message says it is a new puzzle. (Two puzzles of one name is expected here.)
- [ ] **GE8** Deletes the new Plum. Post something in the **new** Plum's channel with the second account, then in Arrange, the Plum group's `⋮`, **Change type**, **Group**, and choose **Delete Plum: its chat, sheet and record**. The dialog says people have posted in its chat. Press **Delete Plum and change type**. The new Plum and its channel are gone, the old Plum and `#plum-general` remain.
- [ ] **GE9** Changes. On Clove (a plain group with no puzzle of its name), Change type to **Capstone**. The dialog says a target puzzle is made. A `#⭐👑-clove` channel appears below `#clove-general`, which is unchanged with its messages. Change type back to **Group** (keep).
- [ ] **GE10** Deletes Maple's meta. Post in `#⭐🏃-maple` with the second account, then delete from Discord: **Delete Maple**, and the second question says people have posted in its chat; press **Delete Maple** again. The channel you typed in is gone, and the reply is in `#maple-general`.
  ```discord In #⭐🏃-maple
  !convert_to_group
  ```
- [ ] **GE11** Changes. Cedar is a capstone; change it from its general chat. The reply starts "I've converted Cedar into a runaround." On the board Cedar's group is a Runaround, its meta's emoji becomes 🏃, and `#cedar-general` stays.
  ```discord In #cedar-general
  !convert_to_runaround
  ```
- [ ] **GE12** Changes. The reply starts "I've converted Cedar into a metapuzzle.", and on the board Cedar's group is a Metapuzzle.
  ```discord In #cedar-general
  !convert_to_metapuzzle
  ```
- [ ] **GE13** Changes. The reply starts "I've converted Cedar into a capstone.", and on the board Cedar's group is a Capstone again.
  ```discord In #cedar-general
  !convert_to_capstone
  ```
- [ ] **GE14** It refuses: "Nothing was changed. Run this in", then a link to Cedar's meta channel. `#cedar-general` and Cedar's group are still there.
  ```discord In #cedar-general
  !convert_to_puzzle
  ```

## GF: a meta made where it sits, then extracted

- [ ] **GF1** Changes. Make Fern a puzzle in Plum, then a meta. No `#fern-general` appears.
  ```discord In #plum-general
  !p Fern
  ```
  ```discord In #fern
  !convert_to_meta
  ```
- [ ] **GF2** In Arrange, Fern's `⋮`, **Change type**, **Group**: only **Keep Fern in the group** is offered, with "Fern can only be kept: the group has no Discord category of its own." Close the dialog.
- [ ] **GF3** Changes. Extract Fern (if offered a spreadsheet of its own, press **Leave its sheet where it is**). The new category reads, top to bottom: `#fern-general`, `#⭐🧩-fern`, the solved divider. `#fern-general` has its pinned welcome.
  ```discord In #🧩-fern
  !extract_target_to_category
  ```

- [ ] **GF4** Re-check of GF3, **after the fix is on test**; needs HT Chats. Changes. Make the puzzles and say yes to the list; make Spruce a meta; in Arrange, move One, Two, Three and Four from Larch to **Spruce**; then solve Two and Four. Extract Spruce (**Leave its sheet where it is**, if asked). Its new category reads, top to bottom: `#spruce-general`, `#⭐🧩-spruce`, One and Three, the solved divider, Two and Four (each pair in either order).
  ```discord In HT Chats's main channel
  !mp Larch
  ```
  ```discord In #larch-general
  !p Spruce, One, Two, Three, Four
  ```
  ```discord In #spruce
  !convert_to_meta
  ```
  ```discord In #two
  !s TWOANSWER
  ```
  ```discord In #four
  !s FOURANSWER
  ```
  ```discord In #🧩-spruce
  !extract_target_to_category
  ```
- [ ] **GF5** Changes. Solves close together. Make four more puzzles in Larch, then solve Five and Six as fast as you can, one straight after the other (two Discord windows, or paste and switch). In Larch's category Seven and Eight are above the solved divider, Five and Six below it, and `#larch-general` is still on top.
  ```discord In #larch-general
  !p Five, Six, Seven, Eight
  ```
  ```discord In #five
  !s FIVEANSWER
  ```
  ```discord In #six
  !s SIXANSWER
  ```
- [ ] **GF6** Deletes Larch and its meta, keeping its other puzzles. Press **Confirm delete**. Five to Eight move to HT Chats's own category: Seven and Eight above its solved divider, Five and Six below it. Spruce's category is as it was.
  ```discord In #larch-general
  !delete_group keep
  ```

## GG: folding, unused and used

- [ ] **GG1** {do} Changes. Make a host and three groups to fold into it.
  ```discord In HT Chats's main channel
  !mp Alder
  !mp Elm
  !mp Oak
  !mp Yew
  ```
- [ ] **GG2** {do} Changes. Make Oak's and Yew's chats used, in two different ways. For Oak, post `oak talk` in `#oak-general` from Discord. For Yew, the only post left must be one sent from Puzzle Chat: open HT Chats's board; with the second account post `for now` in `#yew-general`; open **Yew (general)** from its row in the panel and reply `yew talk`; then, in Discord, delete the `for now` message with the second account. Post nothing in `#elm-general`. Then press **Back to** in the panel: a chat left open there counts as read, so it would get no row later.
- [ ] **GG3** Deletes Elm's chat. In Arrange, Elm's `⋮`, **Fold into another category…**, into **Alder**. The dialog says a used general chat moves and an unused one is deleted. `#elm-general` is gone; Elm's meta channel is in Alder's category.
- [ ] **GG4** Changes. Fold **Oak** into Alder, then **Yew** into Alder. `#oak-general` and `#yew-general` move into Alder's category and keep their messages. Then post `after the fold` in both with the second account: each gets a row in Puzzle Chat, and opening it shows the earlier message too. After each one, press **Back to**.

## GH: commands in a folded chat

**Read GH3 before pressing anything**: in a folded chat, delete commands act on the folded group, not on the group whose category you see.

- [ ] **GH1** Changes. A new welcome is posted for **Oak**, not Alder. Then add a puzzle: it is Oak's on the board.
  ```discord In #oak-general
  !info
  !p Acorn
  ```
- [ ] **GH2** It refuses: the chat is in Alder's category, `!sync` can't tell which puzzles there are Oak's, "Nothing was changed", and it says to run `!extract_target_to_category` in Oak's meta channel. The pin has no `!sync` line.
  ```discord In #oak-general
  !sync
  ```
- [ ] **GH3** It refuses: archiving here would take everything in Alder's category. It names `!archive_group` in `#alder-general` for Alder and `!archive_channel` for this chat alone. Nothing is archived. (`!delete_group` here would delete **Oak**: in the next check press **Cancel**.)
  ```discord In #oak-general
  !archive_group
  ```
- [ ] **GH4** The question is about **Oak**, not Alder. Press **Cancel**: nothing is deleted.
  ```discord In #oak-general
  !delete_group
  ```

## GI: the host group goes

- [ ] **GI1** Deletes Alder and all its puzzles. In Arrange, Alder's `⋮`, **Delete group…**, type the name and confirm. `#oak-general` and `#yew-general` are **not** deleted: they are in the hunt's general category with their messages, as are the meta channels of Elm, Oak and Yew and the channel `#acorn`. `#alder-general` and Alder's category are gone.
- [ ] **GI2** Changes. With the second account post `after the delete` in `#oak-general` and `#yew-general`. Each gets a row in Puzzle Chat, and opening it shows the earlier messages too. After each one, press **Back to**.

## GJ: ending a group, the last tab, and archiving

- [ ] **GJ1** {do} Changes. Make four groups.
  ```discord In HT Chats's main channel
  !mp Teak
  !mp Sage
  !mp Ivy
  !mp Rue
  ```
- [ ] **GJ2** Changes. Post in `#teak-general` with the second account. A question says Teak's group ends and its general chat is deleted, "People have posted in its general chat." The buttons include **Convert to puzzle**: press **Cancel**, and nothing changes.
  ```discord In #⭐🧩-teak
  !convert_to_puzzle
  ```
- [ ] **GJ3** Deletes Teak's chat. On the dashboard, the Teak group's `⋮` in Arrange, **Convert to feeder (keep puzzle)…**. The dialog says the general chat is deleted and, in red, that people have posted there. Type `Teak` and press **Convert to feeder**. `#teak-general` is gone; Teak is an ordinary puzzle.
- [ ] **GJ4** Deletes Sage's meta. Sage has no other puzzle, so its spreadsheet has one tab, `Sage`. Note the file's link (in the pin in `#⭐🧩-sage`), then delete from Discord (**Delete Sage**, twice). The reply is in `#sage-general`, without an error. Open the old link: the file is there, not in the bin, with one blank tab, `Sage (2)`.
  ```discord In #⭐🧩-sage
  !convert_to_group
  ```
- [ ] **GJ5** Deletes Ivy's category. Post `rue talk` in `#rue-general`, fold **Rue** into **Ivy** from Arrange, then archive Ivy's category from `#ivy-general` (it does not ask first). The channels are copied into threads and deleted; there is a thread in the hunt's general channel named `rue-general (Ivy)`, containing `rue talk`.
  ```discord In #ivy-general
  !archive_group
  ```
- [ ] **GJ6** Deletes a group's chat. `!delete_group keep` in Birch's chat, then **Confirm delete**: `#birch-general` and `#⭐🧩-birch-meta` are gone.
  ```discord In #birch-general
  !delete_group keep
  ```

## GK: tidy up

- [ ] **GK1** {do} Deletes the three test hunts, once every failure is written up and **GF4 to GF6 are done** (they need HT Chats). Press **Confirm delete** each time. If the bot refuses in HT Old Shelf, unarchive it from the dashboard first. Delete the role HT Chats Team if it is left.
  ```discord In HT Chats's main channel
  !delete_hunt
  ```
  ```discord In HT Old Chats's main channel
  !delete_hunt
  ```
  ```discord In HT Old Shelf's main channel
  !delete_hunt
  ```

## Not covered by hand

A chat whose history cannot be read (it then counts as used), a full Discord server (making a group is refused) and
a split category are covered only by the automated suite.
