# Hand test: Change role and the Helping page (on test)

> **Run `2026-12-27-combined-run.md` instead:** it holds every check still open here.

**Results so far (user, on test, 2026-12-27):** checks 6 to 9 pass, and re-picking the current role
repairs `#general`. Check 3 failed: nothing was posted to the bot channel; fixed in `d2e152ee`, to be
run again once that is on test. No result recorded yet for 2, 4 and 5, or for the rest of 1.

The first role change found channels left behind, fixed in `cb6d669a`. The setup is written from the code. Needs: your root account, a test server with
two roles that each have a member (call them **Right** and **Wrong**, with you in neither), and a
throwaway hunt **HelpTest** gated to **Wrong** (`!hunt HelpTest:https://example.com, Wrong`, then
take yourself out of **Wrong**, leaving a second person in it). Add one group and one puzzle.

First the checks that rest on real Discord:

1. Menu → **Helping** → HelpTest → **Change role** → **Right**. Every category of the hunt (main,
   group, any voice ones) now shows **Right** and not **Wrong** in its permissions, **and so does every
   channel in them**: `#general` shows Private Channel on. Picking **Right** again is allowed and changes
   nothing else.
2. You are still not in **Right**, and HelpTest is still not on your front page.
3. The server's bot channel has one line saying you changed the role, even if everyone can
   see that channel. It pings nobody. If it can't be posted, the page shows a yellow message saying so.
4. Someone in **Right** sees the hunt and can open its spreadsheet; someone only in **Wrong** can't
   see the channels.

Then:

5. As an admin who is in the team, Manage → **Team role** → **Change role** back to **Wrong**: you
   are added to **Wrong**.
6. `!set_hunt_role HelpTest, Nonsense` in the bot channel is refused and creates no role.
7. Reload the Helping page: it loads again (not a 404).
8. **Archive**, then **Unarchive** from Helping: each is posted to the bot channel.
9. **Delete** from Helping: the button waits for the hunt's name; channels, categories and the
   Drive folder go.

Added 2026-12-27 after the review (needs migration 094, which the deploy applies):

10. Archive HelpTest, then **Change role** from Helping: a yellow message says to unarchive it first, and no
    dialog opens.
11. On a team server, **Change role** (Helping or Manage): `mod` is not in the list.
    `!set_hunt_role Hunt Name, mod` is refused, saying Join would make everyone an admin.

Not hand-tested: finishing a change Discord refused partway. It can't be caused on demand, so it rests on
the automated tests.
