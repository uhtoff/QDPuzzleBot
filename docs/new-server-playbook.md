# New Discord server playbook

The ordered checklist for standing up a Discord server for a hunt. It assumes the bot
itself is already deployed and running — that is the README's
[Deploying on a Linux server](../README.md#deploying-on-a-linux-server) section, done once
per *bot instance*, not per server. Everything here is done once per *Discord server*.

One bot instance serves many servers, so running **a server per hunt** means running this
list per hunt. Two steps in it are manual and nothing in the code performs them — step 4
(pin the authorisation roles) and step 5 (the hunt role overwrite). Both are easy to miss
and neither fails loudly.

---

## 1. Invite the bot

From the [Discord Developer Portal](https://discord.com/developers/applications) →
**OAuth2 → URL Generator**, with the `bot` scope and: Manage Channels, Manage Roles, Send
Messages, Read Message History, Manage Messages, and — only if you use voice channels —
Connect / Move Members.

The three privileged gateway intents (Presence, Server Members, Message Content) are set
on the *application*, not per server, so they are already on if the bot works elsewhere.
**Server Members** is what makes the dashboard's role-based hunt visibility work; without
it every hunt looks invisible to everyone.

The bot creates the server's settings row automatically when it joins (`on_guild_join` in
`bot/cogs/settings.py`), so there is nothing to run by hand for that.

## 2. Create the roles

Three kinds, and they are separate things:

| Role | What it gates |
|---|---|
| **Team role** (e.g. `Team A`) | Which hunt a member can see on the dashboard, via the hunt's `role_id`. |
| **Organiser role** | The organiser tier: retagging, group changes, reconcile, the destructive routes. |
| **Admin role** | The admin tier: hunt lifecycle (`!hunt`, `!delete_hunt`, `!set_hunt_role`), settings, dashboard admin. |

Name them whatever suits the server — step 4 pins the tiers by role **id**, so the names
carry no meaning once that is done.

## 3. Point the bot at the right channel and Drive folder

On the dashboard under **Server settings**, or from any channel the bot can see:

```
!update_settings discord_bot_channel bot-commands
!update_settings drive_parent_id <Google Drive folder id>
!update_settings discord_use_voice_channels true         # optional, off by default
```

`!show_settings` dumps the current values. Once `discord_bot_channel` is set, most commands
must be run in that channel.

## 4. Pin the authorisation roles — **do not skip this**

The bot posts this as a message when it joins, and the dashboard shows a banner to
admins until the **admin** tier is pinned, so you should not be able to miss it. Pinning
the *organiser* tier is optional (see the note below); pinning the *admin* tier is not.

Either from Discord:

```
!set_admin_roles @Your Admin Role
!set_organiser_roles @Your Organiser Role
!show_auth_roles
```

…or on the dashboard: the avatar menu → **Server settings**
(`/guilds/<id>/settings`), which shows both tiers, whether each is pinned or still
matched by name, and refuses a save that would lock you out.

Until you do this, the tiers are matched by role **name** — `Moderator`, `mod`, `admin` for
the admin tier; `Organiser`/`Organisers`/`Organizer`/`Organizers` for the organiser tier.
That means **anyone in the server who can create a role can create one called `admin`,
self-assign it, and hold full bot and dashboard admin**, including `!delete_hunt`. The names
can also pre-exist for unrelated reasons and hand the tier to people who were never meant to
have it.

`!show_auth_roles` tells you which state the server is in. Run it and confirm both tiers read
*pinned by id* before the hunt starts.

Notes:

- `!set_admin_roles` refuses to store roles you do not hold yourself — that would lock you
  out of the only command that could undo it. Include one of your own roles.
- Running either command with **no** roles clears the list and reverts that tier to name
  matching. That is the escape hatch, not a normal state.
- If the organiser tier is left unpinned **and** the server has no Organiser-named role, the
  organiser tier is open to every member — including `delete_puzzle`, `delete_tag_group`,
  `media_sweep` and `reconcile apply-orphans`. This is deliberate (a convenience for small
  single-team servers; M9 in the 2026-08-07 review) and pinning an organiser role by id is
  what shuts it.

## 5. Create the hunt, then set the role overwrite by hand — **also manual**

```
!hunt hunt-name:https://hunt.example.com, Team A
```

The trailing `, Team A` gates the hunt to that team role (`!set_hunt_role hunt-name, Team A`
sets it afterwards).

**Then, manually, in Discord:** set the team role's permission overwrite on the hunt's
**initial category**. Nothing in the bot does this. Every later category the bot creates
`clone()`s that first one, and channels inherit from their category, so the whole hunt
inherits whatever you set here — and if you set nothing, the whole hunt is ungated in
Discord no matter what `role_id` says on the dashboard.

Because it is a one-time manual seam, searching the code for where the overwrite gets
applied turns up nothing and looks like a missing implementation. It is not.

## 6. Hunt settings

```
!set_start <unix timestamp>
!set_end <unix timestamp>         # optional; hunts default to no end date
!set_login username:password      # if the hunt has a shared login
!use_solved_sheet                 # tabs hunts only: move solved puzzles to a second spreadsheet
```

New hunts get one spreadsheet per puzzle, which needs no solved sheet. For a hunt created
with `, tabs`, `!use_solved_sheet` is worth it for a big hunt — it keeps the main
spreadsheet fast.

## 7. Sanity check before the hunt opens

- `!show_auth_roles` (or **Server settings** on the dashboard) → both tiers
  *pinned by id*.
- `!show_settings` → bot channel and Drive ids as intended.
- The team role's overwrite is on the hunt category (step 5), and someone *without* the
  role genuinely cannot see it.
- Log in to the dashboard as a normal team member and confirm the hunt is visible, and as
  someone outside the team and confirm it is not.
- `!reconcile` (report mode, no `apply`) → no surprises.

## Team servers (one per team per hunt)

For a multi-team hunt each team plays on its own server, made fresh from a guild
template. Sections 1–6 above do not apply: `!setup_server` does them.

**Once: build the template.** Using the shared group account (whoever generates the
template owns it, and only the owner can re-sync it), make a model server with exactly:

- **No default channels.** A new server comes with *Text Channels*/`#general` and *Voice
  Channels*/*General*; delete all four, or every clone inherits them.
- `@everyone`: **View Channels off** on the role itself (Server Settings → Roles →
  `@everyone`), not as a channel override — `!setup_server` reads the role permission and
  refuses a server where it is on.
- A role named exactly `mod` (one only): Manage Channels + Manage Messages, **not**
  Administrator, and View Channels left off so it sees only what overrides grant.
- `#lobby` at top level: `@everyone` allowed View Channel + Read Message History (the only
  channel newcomers see).
- `#bot-commands` at top level: `mod` allowed View Channel (only admin commands need it).
- Server Settings → **Engagement** (not Overview): System Messages off (or no system
  channel), Default Notifications = Only @mentions. Safety Setup: verification Low.
- Do **not** invite the bot to the model server — templates carry no bots, so it would
  only leave a stray settings row behind.

Then Server Settings → Server Template → generate the `discord.new/…` link. No hunt
category: the bot creates and gates it. Re-sync the template (same screen) when the model
drifts; existing team servers are unaffected.

**Pin the hub's admin roles first** (`!set_admin_roles` on the hub, once). Join grants
`mod` on team servers to anyone in the hub's Admin tier, and an unpinned tier is matched
by role *name* — anyone on the hub with Manage Roles could mint an `admin` role and
collect `mod` everywhere.

**Hide the hub's command channel from `@everyone`.** The hub's `discord_bot_channel` is
the hub admin channel: it receives the mod invite (`!mod_invite <hunt name>` re-posts it;
`!setup_server` posts it on a clean finish) and only the access lines a mod needs to see
(hand role changes, removals by the bot when someone loses the hub role or hub admin,
non-button mod changes, failures), plus a startup warning when a team server is missing the
bot, its Administrator, or its top role strictly above `mod`. If the hub can't be found the warning goes only to the log. While
`@everyone` can see the channel the bot refuses to post anything there (invites, access
lines, failures, warnings).

**Store the template link once.** On the hub, `!set_template_link <link>` (or the
**Team-server template link** field on the dashboard's Server settings) records it, so nobody
has to hunt for it. When making a team server, `!show_template_link` posts the link (and the
browser fallback) in the hub's admin channel. To check who has access to a team server
afterwards, use the **Team servers** page (Server settings → **Team servers**,
`/guilds/<id>/teams`, hub admins only): running and archived team hunts, who is on the
server now (running hunts only), who was invited but hasn't arrived, and the access history.

**Choose the emoji team servers get.** A template carries no custom emoji, and a new
server has 50 slots where the hub has more. So the hub keeps a **pinned** list, copied first
and in order (`!set_setup_emoji name, name, ...`, or **Emoji pinned for new team servers** on
the dashboard's Server settings), and a number (`!set_setup_emoji_fill 40`, or the field
beside it): after the pinned ones, the hub's newest still emoji are copied until the team
server has that many. `!show_setup_emoji` shows both. A hub that has never set a list pins
its status and mascot emoji (`backsolved`, `solved`, `presolved`, `skipped`, `what`, `QD` and
eleven more: the full list is in [commands.md](commands.md)). Names are exact, capitals
included. The default of 40 leaves ten slots free: mods can add the team's own emoji there.

**Per team, per hunt:**

1. On the hub, make the team's role by hand (e.g. `Team Rocket`) and copy its id.
2. Using the shared group account, open the template link (`!show_template_link` on the hub)
   to create the server. If the
   desktop app ignores the `discord.new/<code>` link, open
   `https://discord.com/template/<code>` in a browser instead.
3. Invite the bot with Administrator:
   `https://discord.com/oauth2/authorize?client_id=<bot application id>&scope=bot&permissions=8`
   (the id is the Developer Portal's **Application ID** for the instance you mean — test
   and live are different bots).
4. The bot recognises the template and posts the remaining steps in `#bot-commands`
   (players can't see it). If its greeting lands in `#lobby` instead, the server didn't
   match the template — check it against the list above, and delete that greeting.
5. In Server Settings → Roles, drag the bot's role above `mod`.
6. Set the server up. When the dashboard URL is configured, the greeting's step 2 links to
   the setup page (`/guilds/<id>/setup`): open it as the server's owner (or an admin there), pick the hub
   and the team's role, fill in the hunt name, URL and optional start time, login and
   solved sheet, and press **Set up**. **Send invites** is optional and off by default; it
   runs only if setup finished without error. The page shows each step and, if it stops,
   what to fix — press **Set up** again to finish. The command is the alternative: in
   `#bot-commands`, `!setup_server <hub id> <hub role id> <hunt url> <hunt name>` (server
   owner and hub admin; if it stops, fix what it says and re-run). Once setup reports
   complete it is locked on that server.

   Setup then copies the hub's emoji in the background and posts the result where you ran
   the command (from the setup page: in `#bot-commands`): how many pinned ones were copied,
   how many more were filled in, how many the server now has, and any that failed with the
   reason. It usually takes a minute or two. If Discord rate-limits it partway it stops and
   says so; `!copy_emoji` in `#bot-commands` carries on from there, and is also how a server
   set up before this existed gets its emoji. It never removes or replaces an emoji.

   If several teams are fielding this hunt, answer **Yes** to "Are we fielding more than
   one team?" on the setup page, or end the hunt name with `, multi-team` in the command
   (`... Big Hunt, multi-team`). Use the same hunt name on every team's server: the first
   starts the multi-team hunt on the hub, the rest join it. Its two channels go in the hub's
   **Multi-team hunt channels category** (hub Server settings; "general" by default, made
   if missing). The hub bot needs Manage
   Channels and Manage Roles (permission overwrites) on the hub to create the no-spoiler
   and finishers channels; setup reports a step that fails for want of them, and re-running
   retries it.
7. Click **Join** in `#lobby`. As a hub admin you also get `mod`, which you need for the
   next step (and for `!archive_hunt_to_hub` at hunt end).
8. Check the server looks right, then send invites (unless you ticked **Send invites** on
   the setup page): in `#bot-commands`, `!send_invites <hunt name>`.
   Everyone with the hub role gets a private, single-use invite by DM, and the bot gives
   them the team role as they arrive. The reply names anyone whose DMs are closed — run
   `!invite_player <user id>` for each (if their DMs are still closed, the invite is DM'd
   to you to pass on). Re-running is safe: anyone already here or invited is skipped. From
   then on, anyone given the hub role is DM'd an invite automatically.
9. Optionally transfer server ownership to a member of that team and have the group
   account leave.

Anyone who arrives holding the hub role gets the team role automatically, however they got
in. Someone who arrives without it lands in `#lobby` with nothing, and someone already on the
server who is later given the hub role clicks **Join** to get the team role. **Leave** removes the team role and `mod`;
someone given `mod` by hand who isn't a hub admin can't get it back through Join.

**Moving someone off a team:** take the team's role off them on the hub. The bot removes
them from that team server (or deletes their invite if they never arrived) and says so in
`#bot-commands`; give the role back and they get a fresh invite. A hub admin is not removed
this way, and someone who stops being a hub admin loses `mod` but keeps their team. The
server owner can't be removed, so they only lose their roles: transfer ownership first if
they're leaving.
`!post_role_panel <hunt name>` re-posts the panel if it goes missing.

For a multi-team hunt, `!hunt_complete` (hunt channel), the **Finished the hunt** switch or
the Team servers page marks a team finished and opens the hub's finishers channel to it;
nothing is archived. When the last team archives, the hub's two channels are condensed into
`{YYYY-MM} {name} - all teams` (or run `!archive_multi_team <hunt name>` on the hub, or **Archive now** on the Team servers
page; both refuse while a team is still playing. If the last team's hunt was deleted rather
than archived, only the command works: the dashboard group is gone).

At hunt end, `!archive_hunt_to_hub` (in any hunt channel, no id needed) moves the history to the hub.
The dashboard does the same: on the team hunt's panel press **Archive hunt**, type the hunt's name
in the dialog and press **Archive to hub**. Progress and the summary go to the hub's admin channel (the hub
archive channel if that is unusable), never only to the team server, whose channels the
archive deletes.

## Capacity, when planning a server per hunt

A Discord server holds **50 categories**, and the layout is one category per round or
metapuzzle, so one server tops out around **50 concurrent rounds**. Categories also hold
50 channels each (`max_channels_per_category` in `config.json`, defaulting to Discord's
own limit of 50); the bot auto-splits and overflows past that on its own, so the channel
cap is not the one to plan around — the category cap is.

---

## See also

- [Bot command reference](commands.md) — every command, its arguments and its tier.
- [User guide](user-guide.md) — day-to-day use once the server is up.
- [README → Deploying on a Linux server](../README.md#deploying-on-a-linux-server) —
  standing up the bot instance itself.
