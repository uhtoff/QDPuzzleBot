# The team decks

Three slide decks about Puzzbot, for a team meeting before a hunt. Someone presents them live,
then the same file is sent round for people to read afterwards.

| Deck | For | Open this file |
|---|---|---|
| One night at the Midnight Carnival | everyone who solves | `one-night-at-the-carnival.html` |
| Puzzbot for organisers | people with the organiser role | `puzzbot-for-organisers.html` |
| Puzzbot for admins | people who start and close hunts | `puzzbot-for-admins.html` |

Each is one HTML file with its pictures inside it. It opens in any browser and needs nothing
else, apart from the internet for its two fonts (without it the browser's own fonts are used).
To send a deck round, send that one file.

These are living documents: when the bot changes, the decks change with it. See "Keeping them
true" below.

## Presenting

| Key | What it does |
|---|---|
| → or Space, ← | next, back (in the solver deck a slide may show its lines one at a time first) |
| Home, End | first slide, last slide |
| N | the speaker notes, beside the slide |
| P | the speaker notes in a window of their own, with what comes next and a clock |
| E | edit the words on the slides; Ctrl+S then saves a copy of the file |

On a Discord screen share, press P, then share only the window with the slides. The notes window
stays yours, and the arrow keys work in either window.

The notes are written to be said aloud. The presenter is assumed to know the bot reasonably well
without being an expert in it.

The pictures and examples come from the Midnight Carnival, the practice hunt in
`ops/practice-hunt/`. People can try everything there afterwards.

## Changing a deck

1. Edit the source, never a built file (a built file is overwritten by the next build).

   | To change | Edit |
   |---|---|
   | the solver deck, and how every deck works (keys, notes, edit mode) | `solver-deck.src.html` |
   | the organiser deck's slides | `organiser.slides.html` |
   | the admin deck's slides | `admin.slides.html` |
   | the look of the organiser and admin decks | `sober.css` |

2. Build: `python3 docs/decks/build.py`. It writes the three files. It needs nothing installed.
3. Check that nothing runs off a slide, once for each deck you changed:
   `tools-node docs/decks/shoot.mjs $PWD/docs/decks/puzzbot-for-organisers.html /tmp/deck-shots`
   It should end "nothing outside its slide; no page errors". Then
   `tools-python docs/decks/sheet.py /tmp/deck-shots` makes contact sheets to look through.
4. If you touched how the decks work, or added or removed slides:
   `tools-node docs/decks/check-notes.mjs` tries the notes window, the notes panel and the keys in
   the organiser and admin decks.
5. Commit the sources and the built files together.

`tools-node` and `tools-python` are the shared toolbox on the development machine. Anywhere else,
use any Node that has Playwright and any Python that has Pillow.

`python3 docs/decks/build.py --check` writes nothing and says whether the built files still match
their sources. It is not run by the automatic checks on a push: run it yourself before you commit.

The organiser and admin decks borrow the solver deck's workings. `build.py` finds each borrowed
part in `solver-deck.src.html` by the comment that starts it (for example "FIXED 16:9 STAGE"). If
one of those comments is renamed, the build stops with an error instead of guessing.

## Pictures

The pictures in `img/` are cut from the user guide's pictures in `docs/img/userguide/` by
`crop.py`, which lists each one with the box it is cut from. When a guide picture is regenerated,
run `tools-python docs/decks/crop.py`, look at the slides that use it, then build. A box is
measured in the guide picture's pixels: if the screen in the picture was rearranged, the box needs
moving.

`img/bot.webp` is the one picture `crop.py` does not make. It is the bot as Discord shows it
(the name PuzzleHuntBot, its own picture), cut from a small screenshot, so it is a little soft.

## Rules for the words

These came from the team's reading of the first drafts. They apply to any new slide.

- Assume everyone can already find and solve a puzzle. Say what people do not work out alone. No
  slide announces what level the deck is pitched at.
- The dashboard and the Puzzle Chat extension come first. Say that there is a bang command for the
  same thing, and give it, but do not lead with it.
- A slide's title is a plain sentence a person would say. No slogans.
- Solvers are told that organisers will do most of the rearranging.
- Linking a Google account is optional, and the deck says so.
- Priorities are set by people and follow the metas. The bot does not work them out.
- The solver deck is a story of one hunt night, in the carnival look. The organiser and admin
  decks are plain and full of features: each slide is a job, where its button is, and the Discord
  command for it along the bottom.
- Every fact comes from `docs/user-guide.md`. If the guide does not say it, check the code, and
  put it in the guide first if it belongs there.
- Nothing about real people, real past hunts or team jokes is made up. If a slide wants a real
  moment, ask the team for one.

## The New markers

The organiser and admin decks mark what is new with a small yellow **New**: before a point, in a
card's heading, or beside the section name when the whole slide is new. There is no line explaining
it, on purpose. In the source it is `<span class="nw">New</span>`.

As the decks stood on 1 January 2027, New meant "reached the live bot since Christmas 2026": the
three spreadsheet modes, a sheet moving into its group's file, unregistered tabs, group general
chats, priority that follows the meta, plain groups counting as assigned, Hunt admin, Change role,
the emoji copied to new team servers, and the Discord-only half of Reconcile.

Before the decks are next presented, take off the markers that are no longer news to that
audience and add them for whatever has arrived since. The solver deck marks things differently, as
new since the last hunt, and needs the same look through.

## Keeping them true

The decks say the same things as the user guide, in fewer words. So:

- a change to `docs/user-guide.md` that changes what a person clicks, what a command is called or
  what happens afterwards probably changes a slide. Search the three source files for the old
  wording.
- a regenerated guide picture may need `crop.py` run again (see Pictures).
- a fact found to be wrong in a deck is usually wrong in the guide too. Fix both.

## What has not been tried

A real projector, a real phone, Discord's own window sharing, and edit mode in the organiser and
admin decks. The rest was tried in a browser by script on 1 January 2027.
