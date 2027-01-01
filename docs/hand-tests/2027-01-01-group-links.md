# Hand test: group links, the server part

**Status: LA1, LB1 to LB4, LC1, LC3 and LC4 passed 2027-01-01; LC2 and LC5 not run.** LC was run with Wikipedia as the hunt
site (hunt HT Old Pages). A page named like a puzzle shows that puzzle with no link, through its guessed address, so LC3
and LC4 need a page that matches none (`/wiki/Medlar`). Branch `group-links`, migrations 096 and 097. Tick-list page: <https://claude.ai/artifact/HWeG1z2XEGcifSWdmexB5Z>, run `2027-01-01-group-links`. On **test** (puzzbot.com) only. The SQL has been run
against the local test database; the rest of the script has not been tried.

Nothing on screen uses this until Puzzle Chat 1.9, so this only checks that the deploy is sound and that **1.8.0 still
works**. Linking a page to a group is tested with 1.9.

You need: Puzzle Chat **1.8.0** from the store, signed in, with **Dashboard origin** `https://puzzbot.com`; and any
active hunt on test with a round that has a linked puzzle on a real hunt site.

## LA: before the push

- [x] **LA1** Pre-flight for both migrations (only reads). Each result should be as its label says.
  ```bash Paste into a root shell on the Plesk server (sudo -i)
  MYSQL_PWD="$(cat /etc/psa/.psa.shadow)" mysql -u admin -t puzzbot_new_test <<'SQL'
  SELECT 'PASS: n = 0 (neither column is there yet)' AS `check`;
  SELECT COUNT(*) AS n FROM information_schema.columns
  WHERE table_schema = DATABASE()
    AND ((table_name = 'tag_group' AND column_name = 'url')
      OR (table_name = 'hunts' AND column_name = 'reference_sheet_page_id'));
  SELECT 'PASS: one row, 095_tag_group_chat_channel.sql' AS `check`;
  SELECT * FROM schema_migrations ORDER BY 1 DESC LIMIT 1;
  SQL
  ```

## LB: after the deploy, a few minutes after the bot has started

- [x] **LB1** The Reference tabs were found (only reads). Each result should be as its label says.
  ```bash Paste into a root shell on the Plesk server (sudo -i)
  MYSQL_PWD="$(cat /etc/psa/.psa.shadow)" mysql -u admin -t puzzbot_new_test <<'SQL'
  SELECT 'PASS: one row, 097_hunt_reference_tab.sql' AS `check`;
  SELECT * FROM schema_migrations ORDER BY 1 DESC LIMIT 1;
  SELECT 'PASS: no rows. A hunt listed here has no tab called REFERENCE, or its spreadsheet is gone' AS `check`;
  SELECT id, name, google_sheet_id FROM hunts
  WHERE archived = 0 AND google_sheet_id <> '' AND reference_sheet_page_id IS NULL;
  SELECT 'PASS: n = 0 (nobody can link a group yet)' AS `check`;
  SELECT COUNT(*) AS n FROM tag_group WHERE url IS NOT NULL;
  SQL
  ```
- [x] **LB2** Signed in to the dashboard, open <https://puzzbot.com/api/page-keys>. A page of plain text appears. Under
  your hunt, `groups` lists its rounds and its plain groups, each with `"url": ""`.
- [x] **LB3** In the same page of text, copy your hunt's `uid`. Open `https://puzzbot.com/api/hunts/THE-UID/chat` with it
  in place of `THE-UID`. Find `hunt_sheet_url`, and open that address. The hunt's spreadsheet opens **on its Reference
  tab**.
- [x] **LB4** The same as LB3 for a hunt where each puzzle has a spreadsheet of its own. Its main spreadsheet opens on the
  Reference tab.

## LC: Puzzle Chat 1.8.0 is unchanged

- [x] **LC1** Open a puzzle's linked page on the hunt site. The panel shows that puzzle's chat.
- [ ] **LC2** Open another page of the same round that is no puzzle's own. The panel shows what it did before the
  deploy: the meta's chat if the address has the round's word in it, else nothing.
- [x] **LC3** Press the toolbar button on a page with no link. The list opens and lists the hunt's puzzles, and no groups.
- [x] **LC4** Link that page to a puzzle. Its chat shows, and the dashboard's page icon for that puzzle opens the page.
- [ ] **LC5** Open the unread list on the hunt's board. It lists the hunt's chats as before, a group's general chat included.
