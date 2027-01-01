# Midnight Carnival: the practice hunt's website

A small hunt site for the team to practise the dashboard and Puzzle Chat on before a real
hunt. It is the hunt the user guide's pictures and the team slides show: the same rounds
and puzzle names.

- **70 puzzles in 10 rounds, behind a gate.** Only the three puzzles at the gate are open at
  the start. Solving all three opens the first three rounds, and solving a round's meta
  opens the next rounds, so there is a real "a round has unlocked, add its puzzles" moment
  to practise, several times over.
- **Progress is shared by everyone**, as on a real hunt's site: one person enters an answer
  and it is solved for the whole team. No logins.
- **Start the hunt again** (the link at the foot of every page, `/reset`) forgets every
  answer and locks the later rounds. You type the word RESET to confirm. It changes nothing
  on the dashboard or in Discord.
- The gate puzzles and the first three rounds are tiny real puzzles, each with a
  **Just give me the answer** fold for people who only want to practise the tools. The six
  later rounds have no puzzle to solve: each page states its answer. Every meta takes one
  letter from each of its puzzles' answers, so the meta's roll-up table is what you solve it
  from. Metas never give their answers away. The flavour text hints at the way in and does
  not spell it out (the user asked for that, 2027-01-01).
- Four pages are **not where the bot will guess them**, on purpose, to practise fixing a
  link from the page (**Make this its page**): Duck Pond (`/puzzle/quack`), Sword Swallower
  (`/puzzle/down-the-hatch`), Claw Machine (`/puzzle/grabber`), The Parrot
  (`/puzzle/pretty-polly`).

## What is here

| File | What it is |
|---|---|
| `build.py` | The hunt: rounds, puzzles, answers, what opens what. Checks every puzzle and writes `hunt.json`. |
| `hunt.json` | What the site reads. Generated: edit `build.py` and run it, do not edit this. Holds the answers, so it sits outside the web folder. |
| `site/` | The web folder: `index.php` (every page), `style.css`, `logo.png`, `.htaccess`. |
| `data/state.json` | The team's progress. Made by the site, not tracked. Delete it, or use `/reset`, to start again. |
| `check.py` | Plays the whole hunt against a running copy and reports anything wrong. |

## Changing it

    python3 ops/practice-hunt/build.py

stops with an error if a puzzle's working does not give its answer or a meta's letters do
not spell its answer. Commit `hunt.json` with the change.

To try it on your own machine (PHP 7.4 or later, nothing to install):

    php -S 0.0.0.0:8392 -t ops/practice-hunt/site ops/practice-hunt/site/index.php

To check it end to end, against a copy nobody is using (it starts the hunt again):

    CARNIVAL_DATA=/tmp/carnival-check php -S 127.0.0.1:8393 -t ops/practice-hunt/site ops/practice-hunt/site/index.php &
    python3 ops/practice-hunt/check.py http://127.0.0.1:8393

Last run 2027-01-01 on redhat (PHP 8.4): "played 70 puzzles ... no problems". Removing the
locked-puzzle guard on purpose made it report 250 problems, so the check does bite.

## Hosting: carnival.puzzbot.com, on the Plesk box

Set up 2027-01-01. It is a subdomain of the puzzbot.com subscription in Plesk, and its
document root is `ops/practice-hunt/site` inside the test site's checkout.

It must be a different address from the dashboard's, or Puzzle Chat never asks "Show chat
on every *site* page?". The extension's permission for the dashboard covers that exact
address only, so a subdomain of the dashboard's domain counts as a different site.

The site updates with the bot: it is served straight from the test site's checkout, so a
push to `staging` is the deploy and there is no second method.

What it took, in case it has to be done again:

1. **The name is at Cloudflare, not in Plesk.** puzzbot.com's DNS is Cloudflare's, so the
   record for `carnival` is added there, proxied like the main site. Plesk's own DNS
   settings do nothing for it.
2. In Plesk, under the puzzbot.com subscription, add the subdomain and point its document
   root at `ops/practice-hunt/site`.
3. **Switch PHP on for the subdomain.** It was off at first, and the site handed out
   `index.php` as a file to download. It runs on PHP 8.4 there.
4. Nothing else: the `.htaccess` is read, and the site made `ops/practice-hunt/data/`
   itself on the first answer.

Plesk could not issue its own Let's Encrypt certificate for the subdomain. The site works
without it, because visitors get Cloudflare's certificate. Not looked into further.

**A new name takes up to half an hour to work for anyone who tried it too early.** A
"no such name" answer is remembered for 30 minutes (the zone's setting), by the computer
and by the home router. On Windows, `ipconfig /flushdns` clears the computer's copy.

**Cloudflare keeps `style.css` and `logo.png` for four hours.** The page links the
stylesheet with the file's time on the end, so a changed stylesheet shows at once. A
changed logo does not: give it a new file name, or clear it in Cloudflare.

To check the real site (this starts the hunt again, so not while people are playing):

    python3 ops/practice-hunt/check.py https://carnival.puzzbot.com

Last run 2027-01-01, after it was set up: "played 70 puzzles ... no problems". The check
gives its own name as its user agent, because Cloudflare turns away Python's default one
(error 1010), and every request then fails in a way that looks like a broken site.

If it goes wrong on another host:

- **Every page but the front one is a 404:** the `.htaccess` is not being read (nginx is
  serving PHP directly). Add this under the subdomain's additional nginx directives:
  `location / { try_files $uri /index.php?$args; }`
- **A blank page or a 500:** PHP is not allowed to read one folder up. The subdomain's
  `open_basedir` must include `ops/practice-hunt/`, not only `site/`.
- **"The site could not save that":** the subscription's user cannot write to
  `ops/practice-hunt/`. Make `ops/practice-hunt/data/` by hand, owned by that user.

## The hunt on the dashboard

Hunt website `https://carnival.puzzbot.com`, with the puzzle prefix and the separator left
at their defaults (`puzzle` and `-`). The bot's guesses then land on the right pages for
every puzzle except the four listed above.

To start it, in Discord. Each list is shown back for a yes before anything is made.

In the bot channel:

    !hunt Midnight Carnival:https://carnival.puzzbot.com

In the hunt's channel, the three puzzles at the gate:

    !p Welcome to the Carnival, Ticket Booth, Lost Property

That is all that is open at the start. The rest can be left for the team to add as the
site opens it, which is the practice. To have the first three rounds ready instead, in the
hunt's channel:

    !mp The Midway, The Big Top, Sideshow Alley

In The Midway's channel (Calliope Organ is left out: it is the one the slides add by hand):

    !p Ring Toss, Hall of Mirrors, Cotton Candy Colours, Guess Your Weight, Duck Pond, Strongman's Bell

In The Big Top's channel:

    !p Trapeze Artists, Clown Car, Lion Tamer, Tightrope

In Sideshow Alley's channel:

    !p The Two-Headed Coin, Fortune Teller's Cards, Sword Swallower, The Bearded Cipher

Each round's page on the site has its puzzles' names in a box, ready to paste into **New
puzzle** → **Add several at once**.

Things the hunt is built to show:

- **The Two-Headed Coin has two answers for two rounds:** HEADS goes to Sideshow Alley,
  TAILS to The Midway.
- **Hall of Mirrors is used twice:** by The Midway, and again by The Ringmaster's Secret.
- **The Ringmaster's Secret** opens when the other nine rounds are solved, and takes a
  letter from each of their answers.

What opens what: the gate opens The Midway, The Big Top and Sideshow Alley. The Midway opens
Concession Row and The Menagerie. The Big Top opens Penny Arcade, which opens The Funhouse.
Sideshow Alley opens The Ghost Train, which opens The Carousel.

## Playing it again

There is no way to wind a hunt back. To play again from the start:

1. `!delete_hunt` in the hunt's channel (it asks first; nothing is recoverable).
2. The commands above, again.
3. **Start the hunt again** on the site.

## Answers

They are in `hunt.json` (`puzzles` → each one's `answers`). The metas: The Midway GOLDFISH,
The Big Top SPOTLIGHT, Sideshow Alley HOAX, Concession Row POPCORN, The Menagerie ESCAPED,
Penny Arcade JACKPOT, The Ghost Train PHANTOM, The Funhouse LAUGHTER, The Carousel GALLOP,
The Ringmaster's Secret SLEIGHT OF HAND.
