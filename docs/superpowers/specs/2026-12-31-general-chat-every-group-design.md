# A general chat for every group

Status: approved by the user 2026-12-31. Wanted live before MIT 2027 (an agreed exception to
the feature freeze). Built first of four: then group links, then Puzzle Chat 1.9
(`2026-12-31-extension-1-9-design.md`), with priority following on its own.

## How this works in real life

- A round opens as a group. Its meta often turns up later, and may be one of its puzzles.
- People talk about the round as a whole, and separately about its meta. Those are two chats.
- What was said in a channel can't be got back once the channel is deleted. That is the costliest
  mistake here. A spare empty channel costs almost nothing.
- Discord allows 500 channels in a server and 50 in a category.
- Solvers can rename or delete channels by hand if their Discord role lets them.

## The rule

**Every group with its own Discord category has a general chat** (user, 2026-12-31).

- Plum, made as a Metapuzzle: `#plum-general` and the meta's own channel.
- Fern, a puzzle in Plum made into a meta in place: no category, so no general chat. Fern's channel
  and Plum's chat are enough.
- Fern later extracted to its own category: it gets `#fern-general`.

**One exception:** a chat people have used is never deleted by a fold (see "Fold").

## Why this makes things simpler

These go:

- finding a group's chat by its channel name (`category_layout.group_chat_channel`)
- handing the group's chat to a new meta as its channel (`_promote_group_to_target`)
- turning a deleted meta's channel into the group's chat (`_teardown_group_target`)
- guessing whether the bot made a meta (`_target_is_bot_made`, `group_convert_deletes_target`,
  `bot_made_meta_names`)

## Behaviour

**Stored channel.** `tag_group` gains `chat_channel_id` (nullable). It is the only record of which
channel is the chat. If that channel no longer exists, the group has no chat until `!reconcile`
makes one. A plain group that has no category and lives in a single channel stores that channel,
unless the channel is a puzzle's: a channel is never both a puzzle's and a group's chat.

**Name.** The group's name plus `-general`: `#plum-general`. Renaming the group renames the chat. A
clash takes the next free number (`#plum-general-1`), as puzzle channels do.

**Make a group,** of any type: the general chat first, then the target's channel, then the solved
divider. The group's welcome is pinned in the chat and the meta's in its own channel. If any step
fails, everything made so far is removed, as now.

**Change type, plain Group to Metapuzzle, Capstone or Runaround:** the chat is untouched. When no
member has the group's name, a new puzzle is made, with a channel of its own.

**Going back offers the puzzle that was kept** (user, 2026-12-31). Plum is a Metapuzzle; it is made
a plain group keeping the puzzle Plum, then made a Metapuzzle again: "Plum is already in this group.
Make it the meta?", or make a new one. Without this a misclick left two puzzles called Plum.
- "Has the group's name" is the duplicate-name rule's comparison (case and accents ignored), or the
  name `!r` gives a meta ("Plum - meta"). Never a mini, nor another group's target. Of two matches,
  the one with the group's exact name.
- The kept one (the default) becomes the target as "Make this the meta" does it: it keeps its
  channel, sheet, answers and notes, and nothing is made. A new one is made as above.
- No such member: no question.
- A request that sends no choice (an old dashboard tab, or confirmed before the dialog had checked)
  takes the kept one.
- The choice is checked again under the lock. If that puzzle has left the group, was renamed or
  deleted, or the group has gained another target, nothing changes and the user is told.
- Discord asks with buttons (that one, a new one, Cancel); no answer changes nothing.
- The result, in Discord and on the dashboard, names the puzzle used and says when it is a new one.

**Change type to plain Group: always ask** (user, 2026-12-31).
- **Keep the puzzle** (default): it stays in the group as an ordinary puzzle.
- **Delete the puzzle:** its record, sheet and channel all go. The confirmation says that its chat
  goes too, and says so more strongly when people have posted there.
- The general chat, if there is one, stays either way.
- **A group with no category** (Fern, made a meta in place, or a folded group) is offered only
  "Keep the puzzle": the puzzle's channel is the group's only home. It gains no chat. Most people
  undoing a meta made in place want "Convert to feeder" instead.
- On the dashboard this is a choice in the Change type dialog. In Discord, `!convert_to_group` asks
  with buttons. An answer that never comes changes nothing.
- When `!convert_to_group` was typed in the meta's channel and that is deleted, the reply goes to
  the general chat.
- An old dashboard tab that sends no choice gets "keep".

**Extract to own category:** makes the chat if the group has none. A chat it kept from an earlier
fold moves into the new category with it.

**Fold into another category** (user, 2026-12-31):
- Nobody has posted in the chat: it is deleted.
- Anybody has posted: it moves to the other category with the group's channels and stays the
  group's chat.
- "Posted" means any message that is not this bot's own. A message sent from the extension counts.
  If the history can't be read, the chat counts as used.

**Delete group:** the chat is deleted, as now.

**Convert to feeder / `!convert_to_puzzle`** ends the group, so its chat is deleted, as for Delete group
(user, 2026-12-31). When people have posted in the chat, the confirmation says so first.

**When the category a folded chat sits in goes away** (Fern's used chat is in Plum's category, and
Plum is deleted, folded or converted), Fern's chat is moved, never deleted. It is treated like Fern's
own puzzle channel: it travels with a fold, and otherwise goes to the hunt's general category.
Every teardown that clears a category must check stored chats of other groups as well as puzzles:
`delete_round`, `consolidate_to`, `_teardown_converted_group_categories`, `delete_group_categories`
and `!archive_group`.

**Make this the meta:** unchanged; the chat already stays.

**Commands** typed in the chat act on its group, not on the target. The group must be found from the
stored channel first, and only then from the category: in a folded `#fern-general` the category
belongs to Plum.

## Groups that already exist

1. **At start-up,** each group with nothing stored is looked up once and the channel found is stored.
   Nothing is made, renamed or deleted, so it is safe on any hunt. It looks, in order, for:
   - a channel with the group's name in its category, or in the category it was folded into
   - for a plain group with no category, its single channel
   - for a plain group, the only channel in its category that belongs to nothing else (a chat renamed
     by hand)

   A puzzle's channel is never taken. This is the only place the old name rules survive.
2. **`!reconcile`** on an active hunt then lists what is missing or misnamed: "group chat missing" and
   "group chat renamed". Applying makes the missing chats, with their welcome, and renames `#plum` to
   `#plum-general`. It is the same preview and apply as for puzzle channels, and it also mends a chat
   deleted or renamed by hand. If a plain group has no chat stored but its category holds channels
   that belong to nothing, it lists them and makes no chat: one of them is probably the chat, and
   treating it as a stray could delete it.

Archived hunts get step 1 only.

## The extension and the dashboard

The bot mirrors group chats as it does puzzle and hunt channels:

- `bot/cogs/bridge.py` mirrors messages in any stored chat channel, from its first message.
- `data.get_hunt_by_channel_id` finds the hunt from a group's chat, so reading and replying work under
  the rules already in force: hunt visibility, Discord permissions, archived hunts read-only.
- The unread list gains one row for each group chat, named "Plum (general)", `kind: "group"`.
  Check it with extension 1.8.0, which will be in use when this ships.

Messages from before this ships are not mirrored.

## Limits

One more channel per group. A category already splits before it is full, and the chat counts towards
that as any channel does. When a category splits, the chat stays in the first one. Making a group is
refused when the server has no room for all of its channels, before anything is made.

## Approaches

- **Chosen: store the chat's channel.** Removes the special cases above, survives a rename by hand,
  and mirroring needs it anyway.
- **Keep finding it by name and make more of them.** Less work, but keeps every special case.
- **Give existing groups no chat.** No clean-up step, but the old paths would have to stay for them.

## Testing

- For each action above, a test that would fail if the chat were lost, adopted or deleted. Fold needs
  three cases: unused, used, and history unreadable.
- Tests that pin the removed behaviour (`test_convert_service.py`, `test_group_chat_targeted.py`,
  `test_make_target_teardown_e2e.py` and others) change. Each change states what the rule was and is
  now, and must assert no less than before.
- `test_reconcile.py`: missing, misnamed, deleted by hand, and nothing to do. A second run finds nothing.
- The migration is checked before the push on test and live.
- Fold Fern into Plum with a used chat, then delete, fold, convert and archive Plum, with Plum's
  category split and not split. Fern's chat and its messages survive every one but the archive, which
  treats it as it does Fern's own channel.
- By hand on the test site: make, change both ways, fold both ways, extract, and `!reconcile` on a hunt
  made before this.

## Left to the builder

Message wording, the order of the steps inside each action, and how the start-up lookup is paced.
