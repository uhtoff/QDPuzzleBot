# Hand test: finished categories go last

**Status: NOT RUN.** Written from the code; the setup has not been tried. On **test** only, never live. Real
Discord ordering is what the automated tests imitate. Allow five seconds after each solve.

**You need:** a hunt called "HT Order", then in its main channel `!mp Plum`, `!mp Fig`, `!mp Kiwi`. The categories
under the main one read Kiwi, Fig, Plum. In Kiwi's channel `!p Seed`. In any puzzle's channel `!voice`, so there is
an "HT Order Voice" category.

- [ ] **FC1** Solve Kiwi with Seed still unsolved. Order: main, Fig, Plum, Kiwi, voice.
- [ ] **FC2** Solve Fig from the dashboard. Order: main, Plum, Kiwi, Fig, voice (newest lowest).
- [ ] **FC3** `!unsolve` in Fig's channel. Order: main, Plum, Fig, Kiwi, voice.
- [ ] **FC4** `!mp Lime`. It appears just below the main category.
- [ ] **FC5** Drag Kiwi's category to the top by hand, then `!reconcile`: the report has `category_order: 1` and nothing moves. `!reconcile apply`: Kiwi is back above voice.
- [ ] **FC6** With a second hunt on the server, solve Plum: it stays above everything belonging to the second hunt.
