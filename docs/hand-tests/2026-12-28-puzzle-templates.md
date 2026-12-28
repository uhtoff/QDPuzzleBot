# Hand test: adding a puzzle template

**Status: NOT RUN.** Adding a ready-made sheet to a puzzle, on the test site. The copying was run against
Google with a stand-in for Discord and the database (2026-12-28); these steps as written have not been run.
Page: <https://claude.ai/artifact/HWeG1z2XEGcifSWdmexB5Z>, run `2026-12-28`.

- [ ] **PT1** {do} Tell the test bot which workbook holds the templates: add this line under
  `"master_spreadsheet"` in the test site's `config.json`, with the workbook's id, then restart the bot.
  ```lines In the test site's config.json
  "template_spreadsheet": "ID-OF-THE-TEMPLATE-WORKBOOK",
  ```
  ```bash On the server, as the test site's user
  systemctl --user restart puzzbot
  ```
- [ ] **PT2** {do} Make the hunt and two puzzles. Say yes to the list.
  ```discord In your test server's bot channel
  !hunt HT Templates:https://example.com, groups
  ```
  ```discord In HT Templates's main channel
  !p Tango, Waltz
  ```
- [ ] **PT3** In Tango's drawer, under **Sheets**, press **Add a template**. It lists fourteen, from Basic Crossword to Marching Band 15x15, and none called an example.
- [ ] **PT4** Pick **Rows Garden**. A message says it is being added and then that it was. "Rows Garden" is in Tango's list, and the bot announces it in Tango's channel.
- [ ] **PT5** Open it. The tab is "Rows Garden (Tango)", right after Tango's own. Type `SETTLER` as an answer in row B: its letters appear in the grid.
- [ ] **PT6** Add one by part of its name. It is added without a question.
  ```discord In Waltz's channel
  !add_template acros
  ```
- [ ] **PT7** Use a name that fits two. Buttons offer Basic Crossword and 1-2-3 Crossword; press one and it is added.
  ```discord In Waltz's channel
  !add_template crossword
  ```
- [ ] **PT8** Rename the puzzle. The tab becomes "Acrostic (Foxtrot)".
  ```discord In Waltz's channel
  !rename_puzzle Foxtrot
  ```
- [ ] **PT9** Solve Tango. Both its tabs go green, and its drawer no longer offers **Add a template**.
  ```discord In Tango's channel
  !solve TANGO
  ```
- [ ] **PT10** On a phone, open Foxtrot's drawer and add **Marching Band 15x15**, which is at the bottom of the list. The list scrolls.
- [ ] **PT11** {do} Delete the hunt.
  ```discord In HT Templates's main channel
  !delete_hunt
  ```
