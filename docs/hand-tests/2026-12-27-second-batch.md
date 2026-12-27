# Hand test: the second batch of 27 December 2026

**Status: NOT RUN.** Written from the code; no setup here has been tried, so a step that misbehaves may be a
mistake in the script. On **test** (puzzbot.com) only, never live. Staging `a7ebe8eb`, no migration.

Do the parts in this order:

1. **FC**: `2026-12-27-finished-categories-last.md` (real Discord ordering, which the automated tests imitate)
2. **RS**: `2026-12-27-register-sheet.md` (real Google Sheets; RS4 to RS7 first if time is short)
3. **HA**, below (needs a second Discord account)
4. **SM**, below (two small checks)

## HA: Hunt admin for people who aren't root

**You need:** your root account, and a second account that is **not** root, in another browser. The second account
is an admin on test server Alpha, and holds no team role there. On Alpha: a hunt "HA Gated", gated to a team role that
someone else holds and the second account doesn't. The bot is also on a server where the second account is not an
admin, with at least one hunt.

- [ ] **HA1** Root: avatar menu, **Hunt admin**. It opens at `/admin/hunts` and lists every hunt on every server. Refresh the page: it loads again, not a 404.
- [ ] **HA2** Second account: the menu has **Hunt admin** and no **Load**. The page lists Alpha's hunts, HA Gated included, and none from the other server.
- [ ] **HA3** Second account: HA Gated is not on the front page, and its board address does not open.
- [ ] **HA4** Second account: **Change role** on HA Gated, pick another role with a member. It is posted in Alpha's bot channel with their name, and they are not given the role.
- [ ] **HA5** Second account: **View as**, Organiser. **Hunt admin** leaves the menu. Back to Admin: it returns.
- [ ] **HA6** Take the second account's admin role away on Alpha and reload. Alpha's hunts are gone from `/admin/hunts`.
- [ ] **HA7** With a hub and a team server: make the second account an admin on the hub only. The team server's hunt is listed, even if they aren't on that server.

## SM: small ones

- [ ] **SM1** Hunt admin with an archived and an unarchived hunt: the three buttons line up in both rows.
- [ ] **SM2** Open **Matching**: **Show** offers Non-target puzzles, Target puzzles and All puzzles, starting on Non-target puzzles, and the number on the button follows the choice.
