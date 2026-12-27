# Hand test: the second batch of 27 December 2026

**Status: PARTLY RUN, 2026-12-27.** Everything passed except FC12 to FC17, which are
NOT RUN (no result on the page). HA4's output was as expected. On **test** (puzzbot.com) only, never live. Staging `a7ebe8eb`, no migration; FC12 to FC17, RS16 to
RS21 and SM3 need the fixes that followed it.

Run it from the tick-list page, <https://claude.ai/artifact/HWeG1z2XEGcifSWdmexB5Z>: run id `2026-12-27b`, built from
these files in this order (the `hand-test` skill has the command).

1. **FC**: `2026-12-27-finished-categories-last.md`
2. **RS**: `2026-12-27-register-sheet.md` (uses the hunt FC10 makes)
3. **HA**, **SM** and **CL**: this file

## HA: Hunt admin for people who aren't root

You need your root account, and a second account that is **not** root, in another browser. Alpha and Beta are any two
test servers with the bot on them.

- [ ] **HA1** {do} In Discord: give the second account Alpha's admin role. It must not be an admin on Beta. These steps are by hand because the roles live in Discord, not in the database.
- [ ] **HA2** {do} As root, make two gated hunts on Alpha. Each makes its own role and puts you in it; the second account gets neither.
  ```discord In Alpha's bot channel
  !hunt HA Gated:https://example.com, HA Team
  !hunt HA Second:https://example.com, HA Other Team
  ```
- [ ] **HA3** {do} As root, make one hunt on Beta.
  ```discord In Beta's bot channel
  !hunt HA Elsewhere:https://example.com
  ```
- [ ] **HA4** The setup is right. Run this on dedivps (it only reads). It lists HA Gated and HA Second on Alpha with two different `team_role` values, and HA Elsewhere on Beta with none. HT Order and HT Tabs show too if you made them, both with `sheet_mode` groups. The second table lists running hunts that have a hub, for HA11: if it is empty, skip HA11.
  ```sql Paste into a root shell on dedivps (sudo -i)
  MYSQL_PWD="$(cat /etc/psa/.psa.shadow)" mysql -u admin -t puzzbot_new_test <<'SQL'
  SELECT 'Expect: HA Gated + HA Second on one server with different roles; HA Elsewhere on another, NULL role' AS `check`;
  SELECT g.guild_name AS server, h.name AS hunt, h.role_id AS team_role, h.sheet_mode, h.archived, COUNT(p.id) AS puzzles
  FROM hunts h JOIN guilds g ON g.id = h.guild_id LEFT JOIN puzzles p ON p.hunt_id = h.id
  WHERE h.name IN ('HT Order', 'HT Tabs', 'HA Gated', 'HA Second', 'HA Elsewhere')
  GROUP BY h.id, g.guild_name, h.name, h.role_id, h.sheet_mode, h.archived ORDER BY g.guild_name, h.name;
  SELECT 'Hunts with a hub, for HA11 (none: skip it)' AS `check`;
  SELECT g.guild_name AS server, h.name AS hunt, h.roster_role_id AS hub_role
  FROM hunts h JOIN guilds g ON g.id = h.guild_id
  WHERE h.roster_role_id IS NOT NULL AND h.archived = 0 ORDER BY g.guild_name, h.name;
  SQL
  ```
- [ ] **HA5** Root: avatar menu, **Hunt admin**. It opens at `/admin/hunts` and lists every hunt on every server. Refresh the page: it loads again, not a 404.
- [ ] **HA6** Second account: the menu has **Hunt admin** and no **Load**. The page lists Alpha's hunts, HA Gated included, and not HA Elsewhere.
- [ ] **HA7** Second account: HA Gated is not on the front page, and its board address (copy it from root's browser) does not open.
- [ ] **HA8** Second account: **Change role** on HA Gated, pick **HA Other Team**. It is posted in Alpha's bot channel with their name, and they are not given the role.
- [ ] **HA9** Second account: **View as**, Organiser. **Hunt admin** leaves the menu. Back to Admin: it returns.
- [ ] **HA10** Take the second account's admin role away on Alpha and reload. Alpha's hunts are gone from `/admin/hunts`.
- [ ] **HA11** With a hub and a team server: make the second account an admin on the hub only. The team server's hunt is listed, even if they aren't on that server.

## SM: small ones

- [ ] **SM1** Root, Hunt admin: archive HA Second and leave HA Gated as it is. The three buttons line up in both rows.
- [ ] **SM2** Open HT Order and then **Matching**: **Show** offers Non-target puzzles, Target puzzles and All puzzles, starting on Non-target puzzles, and the number on the button follows the choice.
- [ ] **SM3** Refresh the pins, then open HT Tabs's pinned message in its main channel. **Dashboard** is the first link in it, the title is a link too, and both open the hunt's board.
  ```discord In HT Tabs's main channel
  !refresh_pins
  ```

## CL: tidy up

- [ ] **CL1** {do} Once every failure is written up, delete HT Order, HT Tabs, HT Third, HA Gated, HA Second and HA Elsewhere from root's **Hunt admin**, and the roles HA Team and HA Other Team in Discord if they are still there.
